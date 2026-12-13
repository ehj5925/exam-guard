"""카메라 구도 맞추기: 노트북 브라우저로 젯슨 카메라 화면 보기.

사용법 (젯슨, main.py는 끈 상태):  python3 preview.py
노트북 브라우저:  http://젯슨IP:8000
끝내기: Ctrl + C
"""
import http.server
import os
import threading
import time

import cv2

DIR = "/tmp/exam_preview"
os.makedirs(DIR, exist_ok=True)
with open(os.path.join(DIR, "index.html"), "w") as f:
    f.write('<html><head><meta http-equiv="refresh" content="1"></head>'
            '<body style="margin:0;background:#000">'
            '<img src="p.jpg" style="width:100%"></body></html>')


def grab():
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    while True:
        ok, frame = cap.read()
        if not ok:
            time.sleep(0.2)
            continue
        h, w = frame.shape[:2]
        cv2.line(frame, (w // 2, 0), (w // 2, h), (0, 0, 255), 3)
        cv2.putText(frame, "seat 1", (30, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 255), 3)
        cv2.putText(frame, "seat 2", (w // 2 + 30, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 255), 3)
        cv2.imwrite(os.path.join(DIR, "tmp.jpg"), frame)
        os.replace(os.path.join(DIR, "tmp.jpg"), os.path.join(DIR, "p.jpg"))
        time.sleep(0.3)


threading.Thread(target=grab, daemon=True).start()
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=DIR, **k)
http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
print("노트북 브라우저에서 http://<젯슨IP>:8000 을 여세요. 끝내기: Ctrl + C")
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), handler).serve_forever()
