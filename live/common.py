"""공통 도우미: 시계와 화면/파일 기록."""
import json
import os
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Clock:
    """프로그램 시작부터 지난 시간(초). --speed 2 이면 2배 빨리 흐른다 (가짜 데이터 시험용)."""

    def __init__(self, speed=1.0):
        self.speed = speed
        self.t0 = time.time()

    def now(self):
        return (time.time() - self.t0) * self.speed

    def hms(self, t=None):
        t = self.now() if t is None else t
        return time.strftime("%H:%M:%S", time.localtime(self.t0 + t))

    def sleep(self, sec):
        time.sleep(max(sec, 0) / self.speed)


class Log:
    """화면에 한 줄 출력 + runs/<시각>/events.jsonl 에 기록."""

    def __init__(self, clock, folder):
        self.clock = clock
        self.lock = threading.Lock()
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.f = open(os.path.join(folder, "events.jsonl"), "a", encoding="utf-8")

    def say(self, who, text):
        with self.lock:
            print(f"{self.clock.hms()} [{who}] {text}", flush=True)

    def event(self, kind, **data):
        rec = {"t": round(self.clock.now(), 2), "time": self.clock.hms(), "kind": kind, **data}
        with self.lock:
            self.f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.f.flush()
        return rec
