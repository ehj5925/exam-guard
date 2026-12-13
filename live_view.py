"""main.py가 녹화 중인 화면(좌석 칸·관절 점·판단 결과)을 노트북 브라우저로 실시간 보기.

사용법 (main.py를 EG_RECORD=demo_video/take1 로 켠 상태에서, 다른 ssh 창):
    python3 live_view.py demo_video/take1
노트북 브라우저:  http://젯슨IP:8001
끝내기: Ctrl + C   (main.py와 녹화에는 영향 없음)
"""
import glob
import http.server
import os
import sys

FOLDER = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "demo_video/take1")
PAGE = (b'<html><head><meta http-equiv="refresh" content="1"></head>'
        b'<body style="margin:0;background:#000;color:#fff">'
        b'<img src="p.jpg" style="width:100%"></body></html>')


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/p.jpg"):
            files = sorted(glob.glob(os.path.join(FOLDER, "f*.jpg")))
            if len(files) < 2:
                self.send_response(404)
                self.end_headers()
                return
            data = open(files[-2], "rb").read()      # 마지막 장은 아직 쓰는 중일 수 있어서 그 앞 장
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE)


print(f"보는 폴더: {FOLDER}")
print("노트북 브라우저에서 http://<젯슨IP>:8001 을 여세요. 끝내기: Ctrl + C")
http.server.ThreadingHTTPServer(("0.0.0.0", 8001), H).serve_forever()
