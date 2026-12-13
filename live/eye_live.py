"""👀 눈 실시간: 카메라 → YOLO11n-pose(17개 점) → 좌석별 10초 특징 → RF 판단(normal/head/down/side).

학습 때와 똑같이 eye/features.py로 특징을 만들고, 시험 시작 후 calib_sec초(30초)를
각 좌석의 '평소 모습'으로 삼아 d_ 특징(평소와의 차이)을 만든다.
1초마다 좌석별로 판단하고, 최근 3번 중 2번 이상 같은 판단일 때만 인정한다(깜빡임 줄이기).

--phone 을 켜면 YOLO11n(물체 찾기)으로 1초에 한 번 '휴대폰'을 찾아 phone=yes 단서를 만든다.
"""
import json
import os
import sys
import threading
import time
from collections import Counter, deque

import numpy as np

from .common import ROOT
REC_DIR = os.environ.get("EG_RECORD", "")

sys.path.insert(0, os.path.join(ROOT, "eye"))
from features import ALL_FEATURES, FEATURES, clip_features  # noqa: E402

WINDOW = 10.0   # 학습 조각 길이(초)


class SeatJudge:
    """좌석별 판단기: 점 기록을 받아 1초마다 normal/head/down/side 를 낸다. (카메라 없이도 시험 가능)"""

    def __init__(self, model_path, n_seats, calib_sec=30.0, min_prob=0.5, smooth=3):
        import joblib
        pack = joblib.load(model_path)
        self.model = pack["model"]
        self.features = pack.get("features", ALL_FEATURES)
        self.n_seats, self.calib_sec, self.min_prob = n_seats, calib_sec, min_prob
        self.smooth = smooth
        self.restart(0.0)

    def restart(self, now):
        self.calib_end = now + self.calib_sec
        self.calib = {}            # seat -> [특징 dict ...]
        self.base = None           # seat -> {특징: 평소 값}
        self.hist = {}             # seat -> 최근 판단 (smooth개)
        self.last = {}             # seat -> (판단, 확률) 화면 표시용

    def calibrating(self, now):
        return now < self.calib_end

    def _baseline(self):
        allf = [f for lst in self.calib.values() for f in lst]
        fallback = {c: float(np.nanmedian([f[c] for f in allf])) if allf else 0.0 for c in FEATURES}
        base = {}
        for s in range(1, self.n_seats + 1):
            lst = self.calib.get(s, [])
            base[s] = {c: float(np.nanmedian([f[c] for f in lst])) if lst else fallback[c] for c in FEATURES}
            for c in FEATURES:
                if np.isnan(base[s][c]):
                    base[s][c] = fallback[c] if not np.isnan(fallback[c]) else 0.0
        self.base = base

    def step(self, seat, rows, fps, now):
        """rows: 최근 10초의 점(장면마다 51개 값). → 'normal'/'head'/'down'/'side' 또는 None(보정 중·사람 없음)."""
        expected = WINDOW * fps
        if len(rows) < expected * 0.3:
            self.hist.pop(seat, None)
            self.last[seat] = ("away", 0.0)
            return "normal"
        feat = clip_features(rows, dt=1.0 / fps, expected=expected)
        if self.calibrating(now):
            if len(rows) >= expected * 0.6:
                self.calib.setdefault(seat, []).append(feat)
            self.last[seat] = ("calib", 0.0)
            return None
        if self.base is None:
            self._baseline()
        b = self.base[seat]
        full = dict(feat)
        for c in FEATURES:
            full["d_" + c] = feat[c] - b[c]
        x = np.array([[full.get(c, 0.0) for c in self.features]], dtype=float)
        x = np.nan_to_num(x, nan=0.0)
        proba = self.model.predict_proba(x)[0]
        classes = list(self.model.classes_)
        i = int(np.argmax(proba))
        cls, p = classes[i], float(proba[i])
        if cls != "normal" and p < self.min_prob:
            cls = "normal"
        h = self.hist.setdefault(seat, deque(maxlen=self.smooth))
        h.append(cls)
        top, cnt = Counter(h).most_common(1)[0]
        out = top if (top == "normal" or cnt >= 2) else "normal"
        self.last[seat] = (out, p)
        return out


def load_seats(path, n_seats, w, h):
    """seats.json(학습 때 그린 좌석 칸)을 지금 카메라 크기에 맞춘다. 없으면 화면을 세로로 n등분."""
    if path and os.path.exists(path):
        d = json.load(open(path))
        sx, sy = w / d.get("width", w), h / d.get("height", h)
        seats = [{"seat": s["seat"], "x1": s["x1"] * sx, "y1": s["y1"] * sy, "x2": s["x2"] * sx, "y2": s["y2"] * sy}
                 for s in d["seats"] if s["seat"] <= n_seats]
        if seats:
            return seats, f"{path} (좌석 {len(seats)}개)"
    step = w / n_seats
    return ([{"seat": i + 1, "x1": i * step, "y1": 0, "x2": (i + 1) * step, "y2": h} for i in range(n_seats)],
            f"seats.json이 없어 화면을 세로로 {n_seats}등분")


def seat_of(x, y, seats):
    for s in seats:
        if s["x1"] <= x <= s["x2"] and s["y1"] <= y <= s["y2"]:
            return s["seat"]
    return None


def anchor(k):
    ls, rs, nose = k[5], k[6], k[0]
    if ls[2] > 0.3 and rs[2] > 0.3:
        return (ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2
    if nose[2] > 0.3:
        return nose[0], nose[1]
    return None


class EyeLive(threading.Thread):
    def __init__(self, source, fusion, log, clock, n_seats, model_path, seats_path=None,
                 pose_model="yolo11n-pose.pt", device=None, calib_sec=30.0, fps_cap=10.0,
                 phone=False, show=False, min_prob=0.5):
        super().__init__(daemon=True)
        self.source, self.fusion, self.log, self.clock = source, fusion, log, clock
        self.n_seats, self.seats_path = n_seats, seats_path
        self.pose_model, self.device, self.fps_cap = pose_model, device, fps_cap
        self.phone, self.show = phone, show
        self.judge = SeatJudge(model_path, n_seats, calib_sec, min_prob)
        self.judge.restart(clock.now())
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.fps = fps_cap
        self.error = None

    def restart(self, n_seats=None):
        """시험 시작: 좌석 수 바꾸고 30초 보정을 다시 한다."""
        if n_seats:
            self.n_seats = n_seats          # 좌석 칸은 카메라 실이 다음 장면에서 다시 읽는다
            self.judge.n_seats = n_seats
        self.judge.restart(self.clock.now())

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.error = e
            self.log.say("눈", f"멈춤: {e}")
            self.ready.set()

    def _run(self):
        import cv2
        from ultralytics import YOLO
        model = YOLO(self.pose_model)
        det = YOLO("yolo11n.pt") if self.phone else None
        src = self.source
        is_file = not str(src).isdigit()
        if is_file:
            cap = cv2.VideoCapture(src)
        else:
            cap = cv2.VideoCapture(int(src), cv2.CAP_V4L2) if sys.platform.startswith("linux") else cv2.VideoCapture(int(src))
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            cap.set(cv2.CAP_PROP_FPS, 30)
        if not cap.isOpened():
            raise RuntimeError(f"카메라/영상을 열 수 없음: {src}")
        vfps = cap.get(cv2.CAP_PROP_FPS) or 30
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError("첫 장면을 못 읽음")
        h, w = frame.shape[:2]
        self.seats, how = load_seats(self.seats_path, self.n_seats, w, h)
        seats_n = self.n_seats
        self.log.say("눈", f"카메라 {w}x{h} 열림, 좌석 칸: {how}")
        model(frame, verbose=False, device=self.device)        # 처음 한 번 데워 두기
        self.ready.set()

        buf = {}                     # seat -> deque[(t, 51개 값)]
        times = deque(maxlen=50)
        next_judge = self.clock.now() + 1.0
        next_phone = 0.0
        file_t0 = self.clock.now()
        frame_i = 0
        last_proc = 0.0
        while not self.stop.is_set():
            if seats_n != self.n_seats:          # 시험 시작 때 좌석 수가 바뀜
                seats_n = self.n_seats
                self.seats, how = load_seats(self.seats_path, seats_n, w, h)
                buf.clear()
                self.log.say("눈", f"좌석 칸 다시 정함: {how}")
            if is_file:              # 영상 파일은 시계에 맞춰 장면을 건너뛴다 (실시간처럼)
                target = int((self.clock.now() - file_t0) * vfps)
                if frame_i > target:             # 앞서 가면 기다린다
                    time.sleep(0.005)
                    continue
                while frame_i < target - 1:
                    if not cap.grab():
                        self.log.say("눈", "영상 끝")
                        return
                    frame_i += 1
            ok, frame = cap.read()
            frame_i += 1
            if not ok:
                if is_file:
                    self.log.say("눈", "영상 끝")
                    return
                time.sleep(0.05)
                continue
            now = self.clock.now()
            if now - last_proc < 1.0 / self.fps_cap * 0.9:
                continue
            last_proc = now
            r = model(frame, verbose=False, device=self.device)[0]
            best = {}
            if r.keypoints is not None and len(r.keypoints) > 0:
                kps_all = r.keypoints.data.cpu().numpy()
                confs = r.boxes.conf.cpu().numpy()
                for kps, conf in zip(kps_all, confs):
                    a = anchor(kps)
                    if a is None:
                        continue
                    s = seat_of(a[0], a[1], self.seats)
                    if s is not None and (s not in best or conf > best[s][0]):
                        best[s] = (conf, kps)
            for s, (_, kps) in best.items():
                buf.setdefault(s, deque()).append((now, kps.reshape(-1).astype(float).tolist()))
            times.append(now)
            if len(times) > 5:
                self.fps = max(1.0, (len(times) - 1) / max(times[-1] - times[0], 1e-3))

            if det is not None and now >= next_phone:
                next_phone = now + 1.0
                d = det(frame, verbose=False, device=self.device, classes=[67], conf=0.4)[0]   # 67 = cell phone
                for b in (d.boxes.xyxy.cpu().numpy() if d.boxes is not None else []):
                    s = seat_of((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, self.seats)
                    if s is not None:
                        self.fusion.on_phone(s)

            if now >= next_judge:
                next_judge = now + 1.0
                for s in range(1, seats_n + 1):
                    q = buf.setdefault(s, deque())
                    while q and q[0][0] < now - WINDOW:
                        q.popleft()
                    cls = self.judge.step(s, [k for _, k in q], self.fps, now)
                    if cls is not None:
                        self.fusion.pose_step(s, cls, now)
            if self.show or REC_DIR:
                self._draw(cv2, frame, best, imshow=self.show)
                if REC_DIR:
                    if not hasattr(self, '_rec_t'):
                        os.makedirs(REC_DIR, exist_ok=True)
                        self._rec_t, self._rec_i = now, 0
                    while self._rec_t <= now:
                        cv2.imwrite(os.path.join(REC_DIR, f'f{self._rec_i:06d}.jpg'), frame)
                        self._rec_i += 1
                        self._rec_t += 0.1
                if self.show and cv2.waitKey(1) & 0xFF == 27:
                    self.show = False
                    cv2.destroyAllWindows()
        cap.release()

    def _draw(self, cv2, frame, best, imshow=True):
        for s in self.seats:
            lab, p = self.judge.last.get(s["seat"], ("-", 0))
            color = (0, 200, 0) if lab in ("normal", "calib", "-", "away") else (0, 0, 255)
            cv2.rectangle(frame, (int(s["x1"]) + 2, int(s["y1"]) + 2), (int(s["x2"]) - 2, int(s["y2"]) - 2), color, 2)
            cv2.putText(frame, f"{s['seat']}: {lab} {p:.2f}", (int(s["x1"]) + 10, int(s["y1"]) + 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        for _, kps in best.values():
            for x, y, c in kps:
                if c > 0.3:
                    cv2.circle(frame, (int(x), int(y)), 3, (255, 200, 0), -1)
        cv2.putText(frame, f"{self.fps:.1f} fps", (10, frame.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        if imshow:
            cv2.imshow("exam guard (proctor only) - ESC to hide", frame)


# 카메라 없이 시험할 때: 정해 둔 각본대로 자세를 흉내 낸다. (시작초, 좌석, 자세, 몇 초 동안)
DEMO_SCRIPT = [
    (40, 1, "head", 5),     # 1번: 귀 쪽 손 5초 + (가짜 기록의) 에어팟 블루투스 → 이어폰, 빨리 확인
    (75, 2, "down", 1.5),   # 2번: 책상 아래 잠깐 → 약한 단서, 기록만
    (100, 3, "side", 3),    # 3번: 옆 보기 3초 → 옆 사람 보기, 확인 필요
    (150, 2, "down", 4),    # 2번: 책상 아래 4초 + 가운데 Wi-Fi 폭발 → 휴대폰, 빨리 확인
    (215, 3, "side", 1),    # 3번: 옆 보기 1초 → 기록만
]


class FakeEye(threading.Thread):
    def __init__(self, fusion, log, clock, n_seats, script=None):
        super().__init__(daemon=True)
        self.fusion, self.log, self.clock = fusion, log, clock
        self.n_seats = n_seats
        self.script = script or DEMO_SCRIPT
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.error = None
        self.t0 = clock.now()
        self.calib_end = self.t0 + 30.0

    def restart(self, n_seats=None):
        """시험 시작: 각본 시간은 시험 시작부터 센다."""
        if n_seats:
            self.n_seats = n_seats
        self.t0 = self.clock.now()
        self.calib_end = self.t0 + 30.0

    def run(self):
        self.log.say("눈", f"가짜 눈(각본 {len(self.script)}개) 사용 — 카메라 없이 시험하는 모드")
        self.ready.set()
        nxt = self.clock.now() + 1.0
        while not self.stop.is_set():
            now = self.clock.now()
            if now < nxt:
                time.sleep(0.02)
                continue
            nxt += 1.0
            if now < self.calib_end:
                continue
            for seat in range(1, self.n_seats + 1):
                cls = "normal"
                for t0, s, c, d in self.script:
                    if s == seat and t0 <= now - self.t0 < t0 + d:
                        cls = c
                self.fusion.pose_step(seat, cls, now)
