"""👀 좌석 칸 자동으로 정하기 (마우스가 없는 Colab용).

영상 여러 장면에서 사람 위치를 찾아, 왼쪽부터 1·2·3번 좌석으로 나눈 세로 칸을 만든다.
사용법:  python auto_seats.py data/videos/all.mp4 --n 3
결과:   seats.json, seats_check.jpg (빨간 선과 좌석 번호를 그린 그림으로 꼭 확인)
"""
import argparse
import json

import cv2
import numpy as np
from ultralytics import YOLO

from extract_pose import anchor


def kmeans_1d(xs, k, iters=50):
    xs = np.sort(np.asarray(xs, dtype=float))
    centers = np.quantile(xs, [(i + 0.5) / k for i in range(k)])
    for _ in range(iters):
        idx = np.argmin(np.abs(xs[:, None] - centers[None, :]), axis=1)
        new = np.array([xs[idx == i].mean() if np.any(idx == i) else centers[i] for i in range(k)])
        if np.allclose(new, centers):
            break
        centers = new
    return np.sort(centers)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--n", type=int, default=3, help="좌석(사람) 수")
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--model", default="yolo11n-pose.pt")
    ap.add_argument("--device", default=None)
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    model = YOLO(args.model)
    xs, first = [], None
    for i in np.linspace(total * 0.02, total * 0.98, args.samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, frame = cap.read()
        if not ok:
            continue
        if first is None:
            first = frame.copy()
        r = model(frame, verbose=False, device=args.device)[0]
        if r.keypoints is None:
            continue
        for kps in r.keypoints.data.cpu().numpy():
            a = anchor(kps)
            if a is not None:
                xs.append(a[0])
    if first is None or len(xs) < args.n:
        raise SystemExit("사람을 충분히 찾지 못했어요. 영상 경로를 확인하세요.")

    h, w = first.shape[:2]
    centers = kmeans_1d(xs, args.n)
    bounds = [0] + [int((centers[i] + centers[i + 1]) / 2) for i in range(args.n - 1)] + [w]
    seats = [{"seat": i + 1, "x1": bounds[i], "y1": 0, "x2": bounds[i + 1], "y2": h} for i in range(args.n)]
    json.dump({"width": w, "height": h, "seats": seats}, open("seats.json", "w"), indent=1)

    for s in seats:
        cv2.rectangle(first, (s["x1"] + 3, 3), (s["x2"] - 3, h - 3), (0, 0, 255), 3)
        cv2.putText(first, f"seat {s['seat']}", (s["x1"] + 15, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 255), 3)
    cv2.imwrite("seats_check.jpg", first)
    print(f"seats.json 저장: 좌석 {args.n}개, 경계 x = {bounds[1:-1]}  → seats_check.jpg 로 확인하세요")


if __name__ == "__main__":
    main()
