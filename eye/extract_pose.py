"""👀 점 뽑기: 영상에서 좌석마다 사람의 17개 점(코, 눈, 귀, 어깨, 손목 ...) 위치를 뽑아 CSV로 저장한다.

사용법:
    python3 extract_pose.py                       # data/videos/*.mp4 전부
    python3 extract_pose.py --every 3             # 3장면마다 1번 (기본, 30fps → 10fps)
    python3 extract_pose.py --device 0            # GPU(CUDA)가 되면 더 빠름
결과: data/pose/<영상이름>.csv  (이미 있으면 건너뜀)

YOLO-pose는 새로 학습하지 않는다. 이미 학습된 yolo11n-pose.pt를 그대로 쓴다 (처음 실행 때 자동 다운로드).
"""
import argparse
import csv
import glob
import json
import os
import time

import cv2
from ultralytics import YOLO

KP = 17


def seat_of(x, y, seats):
    for s in seats:
        if s["x1"] <= x <= s["x2"] and s["y1"] <= y <= s["y2"]:
            return s["seat"]
    return None


def anchor(kps):
    """사람의 기준점: 양 어깨 가운데 (안 보이면 코)."""
    ls, rs, nose = kps[5], kps[6], kps[0]
    if ls[2] > 0.3 and rs[2] > 0.3:
        return (ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2
    if nose[2] > 0.3:
        return nose[0], nose[1]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", default="data/videos/*.mp4")
    ap.add_argument("--seats", default="seats.json")
    ap.add_argument("--every", type=int, default=3)
    ap.add_argument("--model", default="yolo11n-pose.pt")
    ap.add_argument("--device", default=None, help="0 = GPU, cpu = CPU (기본: 자동)")
    ap.add_argument("--out", default="data/pose")
    args = ap.parse_args()

    seats = json.load(open(args.seats))["seats"]
    os.makedirs(args.out, exist_ok=True)
    model = YOLO(args.model)
    header = ["video", "frame", "t", "seat"] + [f"k{i}_{c}" for i in range(KP) for c in "xyc"]

    for path in sorted(glob.glob(args.videos)):
        name = os.path.splitext(os.path.basename(path))[0]
        out_path = os.path.join(args.out, name + ".csv")
        if os.path.exists(out_path):
            print("이미 있음, 건너뜀:", out_path)
            continue
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        print(f"{name}: {total}장면, {fps:.0f}fps → {args.every}장면마다")
        t0 = time.time()
        with open(out_path + ".part", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            i = 0
            while True:
                ok = cap.grab()
                if not ok:
                    break
                if i % args.every == 0:
                    ok, frame = cap.retrieve()
                    if not ok:
                        break
                    r = model(frame, verbose=False, device=args.device)[0]
                    best = {}
                    if r.keypoints is not None and len(r.keypoints) > 0:
                        kps_all = r.keypoints.data.cpu().numpy()
                        confs = r.boxes.conf.cpu().numpy()
                        for kps, conf in zip(kps_all, confs):
                            a = anchor(kps)
                            if a is None:
                                continue
                            s = seat_of(a[0], a[1], seats)
                            if s is not None and (s not in best or conf > best[s][0]):
                                best[s] = (conf, kps)
                    for s, (_, kps) in sorted(best.items()):
                        w.writerow([name, i, round(i / fps, 3), s] + [round(float(v), 1 if j % 3 < 2 else 3)
                                                                    for j, v in enumerate(kps.reshape(-1))])
                    if (i // args.every) % 300 == 0:
                        done = i / max(total, 1) * 100
                        print(f"  {done:5.1f}%  ({time.time() - t0:.0f}초)", flush=True)
                i += 1
        os.replace(out_path + ".part", out_path)
        print(f"저장: {out_path}  ({time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()
