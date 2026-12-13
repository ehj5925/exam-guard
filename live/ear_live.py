"""👂 귀 실시간: ESP32(L/R)의 Wi-Fi 신호 양 + Jetson 블루투스(BLE) → '폭발'과 '새 기기' 단서.

판단 방법은 ear/analyze_ear.py와 같다.
  - 시험 시작 후 learn_sec초(20초) 동안 들린 기기 = 원래 있던 기기 → 제외
  - 새 기기가 1초에 보낸 신호 수(L·R 중 큰 값)가 기준값(models/ear_threshold.json)을 넘으면 BURST
  - L·R 신호 세기 차이가 4dB보다 크면 그쪽, 아니면 가운데(C)
  - 블루투스: 원래 없던 기기가 신호 3번 이상, 평균 -75dBm 이상이면 NEW
통신 내용은 보지 않는다. 기기 주소는 해시만 쓴다.
"""
import asyncio
import csv
import hashlib
import os
import threading
import time
from collections import defaultdict


class Ear:
    def __init__(self, clock, log, on_burst, on_ble, threshold=15.0, learn_sec=20, margin=4,
                 ble_min_ads=3, ble_min_rssi=-75, merge=3):
        self.clock, self.log = clock, log
        self.on_burst, self.on_ble = on_burst, on_ble
        self.thr, self.learn_sec, self.margin, self.merge = threshold, learn_sec, margin, merge
        self.ble_min_ads, self.ble_min_rssi = ble_min_ads, ble_min_rssi
        self.lock = threading.Lock()
        self.wifi_lines = 0
        self.ble_lines = 0
        self.restart_learning()

    # ---------- 시험 시작 / 감독관 기기 등록 ----------
    def restart_learning(self):
        with self.lock:
            self.learn_start = self.clock.now()
            self.known = set()           # 원래 있던 Wi-Fi 기기
            self.ble_known = set()       # 원래 있던 블루투스 기기
            self.buckets = defaultdict(dict)   # 초 -> {dev: {"n", "L", "R"}}
            self.last_hit = {}           # dev -> 마지막으로 기준값을 넘은 초
            self.last_seen = {}          # dev -> 시각 (Wi-Fi)
            self.ble = {}                # dev -> {"n", "rssi": [..], "last", "new"}

    def learning(self, now=None):
        now = self.clock.now() if now is None else now
        return now < self.learn_start + self.learn_sec

    def register_recent(self, within=30):
        """감독관 기기 등록: 최근 within초 안에 들린 기기를 모두 '우리 편'으로."""
        with self.lock:
            now = self.clock.now()
            w = {d for d, t in self.last_seen.items() if t >= now - within}
            b = {d for d, a in self.ble.items() if a["last"] >= now - within}
            self.known |= w
            self.ble_known |= b
            for d in b:
                self.ble.pop(d, None)
        return len(w), len(b)

    # ---------- 들어오는 신호 ----------
    def feed_wifi(self, board, dev, n, rssi):
        with self.lock:
            now = self.clock.now()
            self.wifi_lines += 1
            self.last_seen[dev] = now
            if self.learning(now):
                self.known.add(dev)
                return
            if dev in self.known:
                return
            d = self.buckets[int(now)].setdefault(dev, {"n": 0, "L": None, "R": None})
            d["n"] = max(d["n"], int(n))
            if board in ("L", "R"):
                d[board] = int(rssi)

    def feed_ble(self, dev, n, rssi):
        with self.lock:
            now = self.clock.now()
            self.ble_lines += 1
            if self.learning(now):
                self.ble_known.add(dev)
                return
            if dev in self.ble_known:
                return
            a = self.ble.setdefault(dev, {"n": 0, "rssi": [], "last": now, "new": False})
            a["n"] += int(n)
            a["rssi"] = (a["rssi"] + [int(rssi)])[-20:]
            a["last"] = now
            avg = sum(a["rssi"]) / len(a["rssi"])
            ready = a["n"] >= self.ble_min_ads and avg >= self.ble_min_rssi
            report = ready
            if ready and not a["new"]:
                a["new"] = True
        if report:
            self.on_ble(dev, int(round(avg)))

    def side_of(self, d):
        l = d["L"] if d["L"] is not None else -100
        r = d["R"] if d["R"] is not None else -100
        if l - r > self.margin:
            return "L"
        if r - l > self.margin:
            return "R"
        return "C"

    def tick(self):
        """0.5초마다: 다 모인 초(2초 전)를 보고 폭발을 찾는다."""
        events = []
        with self.lock:
            now = self.clock.now()
            for s in sorted(k for k in self.buckets if k <= now - 2):
                for dev, d in self.buckets.pop(s).items():
                    if d["n"] <= self.thr:
                        continue
                    prev = self.last_hit.get(dev)
                    self.last_hit[dev] = s
                    if prev is not None and s - prev <= self.merge:
                        continue                      # 같은 폭발이 이어지는 중
                    rssi = max(v for v in (d["L"], d["R"], -100) if v is not None)
                    events.append((self.side_of(d), rssi, d["n"]))
        for side, rssi, n in events:
            self.log.event("burst", side=side, rssi=rssi, packets=n)
            self.on_burst(side, rssi)


# ---------------- 신호 읽는 실 (thread) ----------------
class SerialEarReader(threading.Thread):
    """ESP32 하나의 USB 시리얼 줄을 읽는다: S,<보드>,<초>,<기기>,<수>,<dBm>,<바이트>"""

    def __init__(self, ser, ear, log, name="?"):
        super().__init__(daemon=True)
        self.ser, self.ear, self.log, self.board = ser, ear, log, name
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                line = self.ser.readline().decode(errors="ignore").strip()
            except Exception as e:  # 선이 빠짐
                self.log.say("귀", f"ESP32 {self.board} 연결 끊김: {e}")
                return
            if not line:
                continue
            p = line.split(",")
            if p[0] == "S" and len(p) == 7:
                try:
                    self.ear.feed_wifi(p[1], p[3], int(p[4]), int(p[5]))
                except ValueError:
                    pass
            elif p[0] in ("INFO", "READY"):
                self.log.say("귀", f"ESP32: {line}")


class BleReader(threading.Thread):
    """Jetson 내장 블루투스로 BLE 광고 신호를 듣는다 (ear_logger.py와 같은 방법)."""

    def __init__(self, ear, log):
        super().__init__(daemon=True)
        self.ear, self.log = ear, log
        self.stop = threading.Event()

    def run(self):
        try:
            from bleak import BleakScanner
        except ImportError:
            self.log.say("귀", "bleak가 없어 블루투스는 건너뜀 (pip install bleak)")
            return
        agg, lock = {}, threading.Lock()

        def on_adv(device, adv):
            h = hashlib.sha1(("exam-guard" + device.address).encode()).hexdigest()[:8]
            with lock:
                a = agg.setdefault(h, [0, 0])
                a[0] += 1
                a[1] += adv.rssi

        async def loop():
            scanner = BleakScanner(on_adv)
            await scanner.start()
            self.log.say("귀", "블루투스 듣는 중")
            while not self.stop.is_set():
                await asyncio.sleep(1)
                with lock:
                    snap = dict(agg)
                    agg.clear()
                for h, (n, rs) in snap.items():
                    self.ear.feed_ble(h, n, int(rs / n))
            await scanner.stop()

        try:
            asyncio.run(loop())
        except Exception as e:
            self.log.say("귀", f"블루투스 시작 실패: {e} (bluetoothctl power on 확인)")


class FakeEarReplay(threading.Thread):
    """ear_logger.py 형식의 CSV(가짜 또는 진짜 기록)를 시간에 맞춰 다시 틀어 준다. 여러 파일을 동시에 틀 수 있다."""

    def __init__(self, files, ear, log, clock, offset=None):
        super().__init__(daemon=True)
        self.ear, self.log, self.clock = ear, log, clock
        self.rows = []
        for i, path in enumerate(files):
            with open(path, newline="") as f:
                for r in csv.DictReader(f):
                    dev = r["dev"]
                    if dev and i:            # 파일마다 기기 이름이 겹치지 않게
                        dev = f"{dev}#{i}"
                    self.rows.append((float(r["t"]), r["src"], dev, r))
        self.rows.sort(key=lambda x: x[0])
        self.files = files
        self.offset = offset
        self.stop = threading.Event()

    def run(self):
        names = ", ".join(os.path.basename(p) for p in self.files)
        self.log.say("귀", f"가짜 전파 기록 재생: {names} ({self.rows[-1][0]:.0f}초 분량)" if self.rows else "기록이 비었음")
        t0 = self.clock.now() if self.offset is None else self.offset    # 기록 0초 = 재생을 시작한 때
        for t, src, dev, r in self.rows:
            while not self.stop.is_set() and self.clock.now() < t0 + t:
                time.sleep(0.02)
            if self.stop.is_set():
                return
            if src in ("L", "R"):
                self.ear.feed_wifi(src, dev, int(r["count"]), int(r["rssi"]))
            elif src == "BLE":
                self.ear.feed_ble(dev, int(r["count"]), int(r["rssi"]))
            elif src == "MARK":
                self.log.say("귀", f"(기록 속 표시) 소품 버튼 누름 {r['note'].replace('MARK', '').strip()}")
        self.log.say("귀", "가짜 전파 기록 재생 끝")
