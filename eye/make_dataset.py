"""👀 자르고 이름 붙이기: 10초 조각마다 정답 이름을 붙인다.

방법 1 (쉬움, 추천) — 자세마다 영상을 따로 찍은 경우:
    영상 이름 = 자세 코드.  예: G1.mp4, E2.mp4, N.mp4  (같은 코드를 또 찍으면 G1_2.mp4)
    python3 make_dataset.py --clips --who A,B,C     # 1·2·3번 좌석에 앉은 사람
    → 영상 전체를 10초씩 잘라 모든 좌석에 그 코드 이름을 붙인다.

방법 3 — 자세별 구간을 잘라 붙인 긴 영상 + 구간표(segments.csv):
    python3 make_dataset.py --segments segments.csv --who A,B,C
    → 구간표의 시작~끝 사이를 10초씩 잘라 모든 좌석에 그 코드 이름을 붙인다.

방법 2 — 긴 영상 하나에 여러 자세를 라운드별로 찍은 경우 (기록지 필요):
    python3 make_dataset.py
입력:   data/pose/*.csv (extract_pose.py 결과), record_sheet.csv (촬영 기록지)
결과:   data/dataset.csv  (조각 하나 = 한 줄: 숫자 특징 + 정답)

record_sheet.csv 형식 (엑셀에서 'CSV UTF-8'로 저장):
    round,video,start,seat1,seat2,seat3,who1,who2,who3
    1,round_01,00:05,G1,N,n4,A,B,C
  - video : 영상 파일 이름 (.mp4 빼고)
  - start : 그 라운드가 시작된 '영상 시간' (분:초)
  - seat1~ : 좌석별 행동 코드 (codes.py 참고: G1, E2, N, n4 ...)
  - who1~ : 그 좌석에 앉은 사람 (A/B/C). 나중에 '사람별로 나눠 시험'할 때 쓴다.
"""
import argparse
import csv
import glob
import os

import numpy as np

from codes import to_class
from features import FEATURES, clip_features

KP_COLS = [f"k{i}_{c}" for i in range(17) for c in "xyc"]


def parse_time(s):
    s = str(s).strip()
    if ":" in s:
        parts = [float(p) for p in s.split(":")]
        sec = 0.0
        for p in parts:
            sec = sec * 60 + p
        return sec
    return float(s)


def read_segments(path, default_video):
    """구간표 읽기: CSV(video,code,start,end) 또는 엑셀 기록표(코드/시작/종료 열)."""
    keymap = {"코드": "code", "code": "code", "시작": "start", "start": "start", "종료": "end", "끝": "end",
              "end": "end", "video": "video", "영상": "video", "segment": "segment", "메모": "memo"}
    rows = []
    if path.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        ws = openpyxl.load_workbook(path, data_only=True).active
        header = None
        for vals in ws.iter_rows(values_only=True):
            cells = ["" if v is None else v for v in vals]
            if header is None:
                if any(str(c).strip() in ("코드", "code") for c in cells):
                    header = [keymap.get(str(c).strip(), "") for c in cells]
                continue
            r = {}
            for k, v in zip(header, cells):
                if not k:
                    continue
                if hasattr(v, "hour"):                    # 엑셀이 시간으로 바꿔 버린 칸 (분:초로 썼다고 보고 되돌림)
                    v = f"{v.hour}:{v.minute:02d}" if not getattr(v, "second", 0) else f"{v.hour * 60 + v.minute}:{v.second:02d}"
                r[k] = str(v).strip()
            if r.get("code"):
                r.setdefault("segment", r["code"])
                rows.append(r)
    else:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for raw in csv.DictReader(f):
                rows.append({keymap.get(k.strip(), k.strip()): (v or "").strip() for k, v in raw.items() if k})
    for r in rows:
        if not r.get("video"):
            r["video"] = default_video
    return rows


def load_pose():
    data = {}
    for path in glob.glob("data/pose/*.csv"):
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                key = (r["video"], int(r["seat"]))
                data.setdefault(key, []).append((float(r["t"]), [float(r[c]) for c in KP_COLS]))
    for k in data:
        data[k].sort(key=lambda x: x[0])
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default="record_sheet.csv")
    ap.add_argument("--dur", type=float, default=10.0, help="한 라운드 길이(초)")
    ap.add_argument("--skip", type=float, default=1.0, help="라운드 시작 뒤 버릴 시간(초): 동작 준비 시간")
    ap.add_argument("--fps", type=float, default=10.0, help="extract_pose의 장면 수 (30fps ÷ every)")
    ap.add_argument("--clips", action="store_true", help="방법 1: 영상 이름이 자세 코드")
    ap.add_argument("--who", default="A,B,C", help="방법 1: 1,2,3번 좌석에 앉은 사람")
    ap.add_argument("--segments", default=None, help="방법 3: 구간표 CSV (video,code,start,end)")
    ap.add_argument("--step", type=float, default=5.0, help="방법 1·3: 조각을 몇 초씩 옮기며 자를지 (10보다 작으면 겹쳐 잘라 데이터가 늘어남)")
    ap.add_argument("--video", default="all", help="방법 3: 구간표에 video 칸이 없을 때 쓸 영상 이름")
    ap.add_argument("--edge", type=float, default=1.0, help="방법 3: 구간 앞뒤에서 버릴 초")
    ap.add_argument("--head", type=float, default=7.0, help="방법 1: 영상 앞에서 버릴 초 (녹화 누르고 자리로 가는 시간)")
    ap.add_argument("--tail", type=float, default=7.0, help="방법 1: 영상 끝에서 버릴 초 (일어나서 멈추러 가는 시간)")
    args = ap.parse_args()

    pose = load_pose()
    if not pose:
        raise SystemExit("data/pose/ 에 CSV가 없어요. 먼저 extract_pose.py를 실행하세요.")
    rows_out, problems = [], 0
    if args.segments:
        who = args.who.split(",")
        segs = [r for r in read_segments(args.segments, args.video)
                if (r.get("code") or "").strip() and (r.get("start") or "").strip() and (r.get("end") or "").strip()]
        if not segs:
            raise SystemExit("구간표에 code, start, end가 채워진 줄이 없어요.")
        videos = {v for v, _ in pose}
        for r in segs:
            video = os.path.splitext((r.get("video") or "").strip())[0]
            code = r["code"].strip()
            cls = to_class(code)
            if video not in videos:
                print(f"  구간 {r.get('segment')}: 영상 '{video}'의 점 파일이 없음 → 건너뜀 (영상 이름 확인)")
                problems += 1
                continue
            if cls is None:
                print(f"  구간 {r.get('segment')}: 모르는 코드 '{code}' → 건너뜀")
                problems += 1
                continue
            s0, s1 = parse_time(r["start"]) + args.edge, parse_time(r["end"]) - args.edge
            if s1 - s0 < args.dur:
                print(f"  {code}: 시작 {r['start']} ~ 종료 {r['end']} 구간이 10초보다 짧거나 거꾸로예요 → 건너뜀 (시간 확인)")
                problems += 1
                continue
            for (v, seat), frames_t in sorted(pose.items()):
                if v != video:
                    continue
                t, k = s0, 0
                while t + args.dur <= s1:
                    frames = [kp for tt, kp in frames_t if t <= tt < t + args.dur]
                    expected = args.dur * args.fps
                    if len(frames) >= expected * 0.3:
                        feat = clip_features(frames, dt=1 / args.fps, expected=expected)
                        rows_out.append({"video": video, "round": f"{r.get('segment', '')}-{k}", "seat": seat,
                                         "who": who[seat - 1] if seat - 1 < len(who) else "", "code": code,
                                         "label": cls, **{kk: round(feat[kk], 4) for kk in FEATURES}})
                    t += args.step
                    k += 1
        save(rows_out, problems)
        return
    if args.clips:
        who = args.who.split(",")
        for (video, seat), frames_t in sorted(pose.items()):
            code = video.split("_")[0]
            cls = to_class(code)
            if cls is None:
                print(f"  {video}: 이름이 자세 코드가 아님 → 건너뜀 (예: G1.mp4, n4_2.mp4)")
                continue
            t_end = frames_t[-1][0]
            t, k = args.head, 0                      # 앞부분(자리로 가는 시간)은 버림
            while t + args.dur <= t_end - args.tail:  # 끝부분(멈추러 가는 시간)도 버림
                frames = [kp for tt, kp in frames_t if t <= tt < t + args.dur]
                expected = args.dur * args.fps
                if len(frames) >= expected * 0.3:
                    feat = clip_features(frames, dt=1 / args.fps, expected=expected)
                    rows_out.append({"video": video, "round": k, "seat": seat,
                                     "who": who[seat - 1] if seat - 1 < len(who) else "", "code": code, "label": cls,
                                     **{kk: round(feat[kk], 4) for kk in FEATURES}})
                t += args.step
                k += 1
        save(rows_out, problems)
        return
    with open(args.sheet, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            t0 = parse_time(r["start"]) + args.skip
            t1 = parse_time(r["start"]) + args.dur
            seat_cols = sorted([c for c in r if c.startswith("seat")], key=lambda c: int(c[4:]))
            for col in seat_cols:
                code = (r.get(col) or "").strip()
                if not code:
                    continue
                cls = to_class(code)
                seat = int(col[4:])
                if cls is None:
                    print(f"  라운드 {r['round']} 좌석 {seat}: 모르는 코드 '{code}' → 건너뜀")
                    problems += 1
                    continue
                frames = [k for t, k in pose.get((r["video"], seat), []) if t0 <= t < t1]
                expected = (t1 - t0) * args.fps
                if len(frames) < expected * 0.3:
                    print(f"  라운드 {r['round']} 좌석 {seat}: 사람이 거의 안 보임({len(frames)}장면) → 건너뜀")
                    problems += 1
                    continue
                feat = clip_features(frames, dt=1 / args.fps, expected=expected)
                rows_out.append({"video": r["video"], "round": r["round"], "seat": seat,
                                 "who": (r.get(f"who{seat}") or "").strip(), "code": code, "label": cls,
                                 **{k: round(feat[k], 4) for k in FEATURES}})

    save(rows_out, problems)


def save(rows_out, problems):
    if not rows_out:
        raise SystemExit("만들어진 조각이 없어요. 영상 이름과 seats.json을 확인하세요.")
    os.makedirs("data", exist_ok=True)
    with open("data/dataset.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)
    labels = [r["label"] for r in rows_out]
    print(f"\ndata/dataset.csv: 조각 {len(rows_out)}개 (건너뜀 {problems}개)")
    for c in sorted(set(labels)):
        print(f"  {c:8s} {labels.count(c)}개")


if __name__ == "__main__":
    main()
