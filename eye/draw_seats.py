"""👀 좌석 칸 그리기: 영상 첫 장면에 좌석마다 네모를 그려 seats.json 으로 저장한다.

사용법:  python3 draw_seats.py data/videos/round_01.mp4
  1) 창이 뜨면 1번 좌석 사람이 앉은 범위를 마우스로 드래그 → Enter
  2) 2번, 3번 좌석도 같은 방법으로 → 다 그렸으면 Esc
좌석 번호는 그린 순서대로 1, 2, 3 ...
"""
import json
import sys

import cv2

path = sys.argv[1] if len(sys.argv) > 1 else "data/videos/round_01.mp4"
cap = cv2.VideoCapture(path)
cap.set(cv2.CAP_PROP_POS_FRAMES, 30)
ok, frame = cap.read()
if not ok:
    sys.exit(f"영상을 열 수 없어요: {path}")

h, w = frame.shape[:2]
print("좌석 순서대로 드래그 → Enter. 다 그렸으면 Esc")
boxes = cv2.selectROIs("seats (drag + Enter, Esc = done)", frame, showCrosshair=False)
cv2.destroyAllWindows()

seats = []
for i, (x, y, bw, bh) in enumerate(boxes, 1):
    seats.append({"seat": i, "x1": int(x), "y1": int(y), "x2": int(x + bw), "y2": int(y + bh)})
    cv2.rectangle(frame, (int(x), int(y)), (int(x + bw), int(y + bh)), (0, 0, 255), 2)
    cv2.putText(frame, f"seat {i}", (int(x) + 5, int(y) + 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)

json.dump({"width": w, "height": h, "seats": seats}, open("seats.json", "w"), indent=1)
cv2.imwrite("seats_check.jpg", frame)
print(f"seats.json 저장: 좌석 {len(seats)}개. seats_check.jpg 로 확인하세요.")
