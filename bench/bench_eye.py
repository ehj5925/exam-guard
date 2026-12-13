"""👀 전문가 모델(YOLO11n-pose) 정밀도별 추론 지연시간 비교: PyTorch FP32 / TensorRT FP32 / FP16 / INT8

젯슨에서 (LLM 서버는 꺼 두면 더 정확해요):
    cd ~/exam_guard
    python3 bench/bench_eye.py --video demo_video/take1.avi
결과: bench/eye_results.md  (표), bench/engines/ (만든 엔진)

- 엔진 만들기: FP32·FP16은 각 3~10분, INT8은 5~15분 (INT8은 보정용 사진 coco8-pose를 받으려고 인터넷 필요)
- 같은 영상 장면 N장을 각 정밀도로 돌려서 평균·p95 지연시간, FPS, 메모리 증가량,
  그리고 PyTorch FP32 결과와 비교한 '사람 수 일치율', '관절점 평균 오차(px)'를 적어요.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def mem_used_mb():
    info = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":")
        info[k] = int(v.split()[0])
    return (info["MemTotal"] - info["MemAvailable"]) / 1024


def load_frames(video, n):
    cap = cv2.VideoCapture(video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1000
    idx = np.linspace(total * 0.05, total * 0.95, n).astype(int)
    frames = []
    for i in idx:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        if ok:
            frames.append(f)
    cap.release()
    if not frames:
        sys.exit(f"영상에서 장면을 못 읽었어요: {video}")
    return frames


def people(r):
    """결과 → [(중심x, 중심y, 관절 17x2)]"""
    out = []
    if r.keypoints is None or r.boxes is None or len(r.boxes) == 0:
        return out
    boxes = r.boxes.xyxy.cpu().numpy()
    kps = r.keypoints.xy.cpu().numpy()
    for b, k in zip(boxes, kps):
        out.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, k))
    return out


def compare(ref, got):
    """같은 장면에서 기준(FP32)과 비교: 사람 수 같음 여부, 짝지은 사람들의 관절 평균 오차"""
    same = len(ref) == len(got)
    errs = []
    used = set()
    for cx, cy, k in ref:
        best, bi = None, None
        for j, (gx, gy, gk) in enumerate(got):
            if j in used:
                continue
            d = (cx - gx) ** 2 + (cy - gy) ** 2
            if best is None or d < best:
                best, bi = d, j
        if bi is not None:
            used.add(bi)
            gk = got[bi][2]
            mask = (k.sum(1) > 0) & (gk.sum(1) > 0)
            if mask.any():
                errs.append(float(np.linalg.norm(k[mask] - gk[mask], axis=1).mean()))
    return same, errs


def build_engine(pt, kind, imgsz, out_dir):
    from ultralytics import YOLO
    dst = os.path.join(out_dir, f"yolo11n-pose_{kind}.engine")
    if os.path.exists(dst):
        print(f"   이미 있음: {dst}")
        return dst
    print(f"\n🔧 TensorRT {kind.upper()} 엔진 만드는 중... (몇 분 걸려요. 멈춘 게 아니에요)")
    t0 = time.time()
    kw = dict(format="engine", imgsz=imgsz, device=0, workspace=2, verbose=False)
    if kind == "fp16":
        kw["half"] = True
    if kind == "int8":
        kw["int8"] = True
        kw["data"] = "coco8-pose.yaml"
    path = YOLO(pt).export(**kw)
    shutil.move(path, dst)
    print(f"   완료 {time.time() - t0:.0f}초 → {dst}")
    return dst


def run(model_path, frames, imgsz, warm):
    from ultralytics import YOLO
    m0 = mem_used_mb()
    model = YOLO(model_path, task="pose")
    for f in frames[:warm]:
        model(f, imgsz=imgsz, device=0, verbose=False)
    m1 = mem_used_mb()
    inf, wall, res = [], [], []
    for f in frames:
        t0 = time.perf_counter()
        r = model(f, imgsz=imgsz, device=0, verbose=False)[0]
        wall.append((time.perf_counter() - t0) * 1000)
        inf.append(r.speed["inference"])
        res.append(people(r))
    del model
    return {"inf": np.array(inf), "wall": np.array(wall), "res": res, "mem": m1 - m0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--frames", type=int, default=150)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--warmup", type=int, default=15)
    ap.add_argument("--skip", nargs="*", default=[], help="건너뛸 것: trt32 fp16 int8")
    a = ap.parse_args()

    pt = os.path.join(ROOT, "eye", "yolo11n-pose.pt")
    if not os.path.exists(pt):
        pt = os.path.join(ROOT, "yolo11n-pose.pt")
    if not os.path.exists(pt):
        pt = "yolo11n-pose.pt"
    eng_dir = os.path.join(HERE, "engines")
    os.makedirs(eng_dir, exist_ok=True)

    try:
        mode = subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True, timeout=5).stdout.strip().replace("\n", " ")
    except Exception:
        mode = "(nvpmodel 확인 못 함)"
    print(f"전력 모드: {mode}")
    frames = load_frames(a.video, a.frames)
    print(f"장면 {len(frames)}장, 입력 크기 {a.imgsz}")

    variants = [("PyTorch FP32", pt)]
    for kind, label in (("fp32", "TensorRT FP32"), ("fp16", "TensorRT FP16"), ("int8", "TensorRT INT8")):
        key = "trt32" if kind == "fp32" else kind
        if key in a.skip:
            continue
        try:
            variants.append((label, build_engine(pt, kind, a.imgsz, eng_dir)))
        except Exception as e:
            print(f"   ⚠️ {label} 엔진 실패: {type(e).__name__}: {e}")

    rows, ref = [], None
    for label, path in variants:
        print(f"\n▶ {label} 재는 중...")
        r = run(path, frames, a.imgsz, a.warmup)
        if ref is None:
            ref = r["res"]
        same, errs = 0, []
        for rf, g in zip(ref, r["res"]):
            s, e = compare(rf, g)
            same += s
            errs += e
        size = os.path.getsize(path) / 1e6 if os.path.exists(path) else float("nan")
        row = (label, r["inf"].mean(), np.percentile(r["inf"], 95), r["wall"].mean(), 1000 / r["wall"].mean(),
               r["mem"], size, same / len(frames) * 100, (np.mean(errs) if errs else 0.0))
        rows.append(row)
        print(f"   추론 {row[1]:.1f}ms (p95 {row[2]:.1f}) | 전체 {row[3]:.1f}ms = {row[4]:.1f} FPS | 메모리 +{row[5]:.0f}MB | "
              f"사람 수 일치 {row[7]:.0f}% | 관절 오차 {row[8]:.1f}px")

    lines = ["# 전문가 모델 정밀도별 추론 지연시간 (YOLO11n-pose, Jetson Orin Nano)", "",
             f"- 측정: {time.strftime('%Y-%m-%d %H:%M')} / 전력 모드: {mode}",
             f"- 입력: {os.path.basename(a.video)}에서 고른 {len(frames)}장, imgsz {a.imgsz}, 워밍업 {a.warmup}장",
             "- 정확도: PyTorch FP32 결과를 기준으로 한 사람 수 일치율, 같은 사람 관절점(17개) 평균 위치 차이(px)", "",
             "| 정밀도 | 추론 평균 (ms) | 추론 p95 (ms) | 전처리 포함 (ms) | FPS | 메모리 증가 (MB) | 모델 크기 (MB) | 사람 수 일치 | 관절 오차 (px) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]:.1f} | {r[2]:.1f} | {r[3]:.1f} | {r[4]:.1f} | {r[5]:.0f} | {r[6]:.1f} | {r[7]:.0f}% | {r[8]:.1f} |")
    out = os.path.join(HERE, "eye_results.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
