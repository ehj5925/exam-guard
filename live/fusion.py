"""🧩 단서 합치기: 눈(자세)·귀(Wi-Fi, 블루투스)·휴대폰 감지를 좌석별 [단서] 한 줄로 묶는다.

흐름
  1) 무슨 일이 생기면(자세가 길어짐/끝남, Wi-Fi 폭발, 새 블루투스, 휴대폰 보임) 그 좌석에 '모으는 중' 표시
  2) GATHER초(기본 3초) 동안 다른 단서가 오기를 기다린다 (같은 순간의 단서를 한 줄에 담으려고)
  3) 최근 RECENT초(기본 10초) 안의 단서를 모두 담아 [단서] 한 줄을 만들어 보낸다

좌석 정하기
  - 자세·휴대폰: 카메라 좌석 칸으로 바로 안다.
  - Wi-Fi 폭발: 보드 L/R 신호 세기로 왼쪽(L)·가운데(C)·오른쪽(R)을 알고, 그 쪽 좌석으로 보낸다.
    (L 보드는 카메라 화면에서 1번 좌석 쪽 끝에 둔다.) 그 쪽에 좌석이 여러 개면 최근에 자세가 이상했던 좌석.
  - 새 블루투스: 위치를 모른다. 그래서 머리 쪽 손(HEAD) 자세가 나온 좌석의 것으로 본다.
    BLE_WAIT초 동안 그런 좌석이 없으면 LCD에 'NEW BT DEVICE'만 잠깐 띄우고 기록한다.
"""
import threading

STRONG_SEC = {"HEAD": 3.0, "DOWN": 3.0, "SIDE": 2.0}
EYE_TO_POSE = {"head": "HEAD", "down": "DOWN", "side": "SIDE"}


class PoseTracker:
    """좌석마다 1초에 한 번 받는 자세 판단(normal/head/down/side)을 '한 번의 행동(에피소드)'으로 묶는다."""

    def __init__(self, on_strong, on_weak_end, step=1.0):
        self.on_strong = on_strong          # 행동이 기준 시간(3초, 옆 보기 2초)을 넘은 순간 1번
        self.on_weak_end = on_weak_end      # 기준 시간을 못 넘고 끝난 행동 (→ 약한 단서, 기록만)
        self.step = step
        self.cur = {}                       # seat -> {"pose", "start", "last", "strong"}
        self.done = {}                      # seat -> [끝난 에피소드 ...]

    def dur(self, ep):
        return round(ep["last"] - ep["start"] + self.step, 1)

    def update(self, seat, cls, now):
        pose = EYE_TO_POSE.get(cls)
        ep = self.cur.get(seat)
        if ep and (pose is None or ep["pose"] != pose):
            self._finish(seat, ep)
            ep = None
        if pose is None:
            return
        if ep is None:
            ep = {"pose": pose, "start": now, "last": now, "strong": False}
            self.cur[seat] = ep
        ep["last"] = now
        if not ep["strong"] and self.dur(ep) >= STRONG_SEC[pose]:
            ep["strong"] = True
            self.on_strong(seat, pose, self.dur(ep))

    def _finish(self, seat, ep):
        self.cur.pop(seat, None)
        ep["end"] = ep["last"]
        lst = self.done.setdefault(seat, [])
        lst.append(ep)
        del lst[:-20]
        if not ep["strong"]:
            self.on_weak_end(seat, ep["pose"], self.dur(ep))

    def recent(self, seat, now, within):
        """최근 within초 안에 있었던(또는 지금 하고 있는) 행동 중 가장 긴 것 → (pose, dur) 또는 None."""
        cands = [ep for ep in self.done.get(seat, []) if ep["end"] >= now - within]
        if seat in self.cur:
            cands.append(self.cur[seat])
        if not cands:
            return None
        ep = max(cands, key=lambda e: (e["strong"] or self.dur(e) >= STRONG_SEC[e["pose"]], self.dur(e)))
        return ep["pose"], self.dur(ep)

    def last_active(self, seat, now, within, poses=None):
        """최근 within초 안에 이상한 자세가 있었으면 그 마지막 시각."""
        eps = list(self.done.get(seat, []))
        if seat in self.cur:
            eps.append(dict(self.cur[seat], end=now))
        ts = [ep["end"] for ep in eps if ep["end"] >= now - within and (poses is None or ep["pose"] in poses)]
        return max(ts) if ts else None

    def reset(self):
        self.cur.clear()
        self.done.clear()


class Fusion:
    def __init__(self, clock, log, emit, seats=3, gather=3.0, recent=10.0, ble_wait=10.0, box_msg=None):
        self.clock, self.log, self.emit = clock, log, emit
        self.gather, self.recent, self.ble_wait = gather, recent, ble_wait
        self.box_msg = box_msg or (lambda text: None)
        self.lock = threading.RLock()
        self.tracker = PoseTracker(self._pose_strong, self._pose_weak)
        self.set_seats(seats)

    # ---------- 설정 ----------
    def set_seats(self, n):
        with self.lock:
            self.seats = max(1, int(n))
            self.side_seats = side_groups(self.seats)
            self.reset()

    def reset(self):
        with self.lock:
            self.tracker.reset()
            self.pending = {}          # seat -> 보낼 시각
            self.bursts = []           # (t, seat, side, rssi)
            self.ble_devs = {}         # dev -> {"rssi", "last", "owner", "since", "noticed"}
            self.phone_seen = {}       # seat -> 마지막으로 휴대폰이 보인 시각
            self.phone_trig = {}       # seat -> 마지막으로 휴대폰 때문에 단서를 만든 시각
            self.override = {}         # seat -> 이 시각까지 눈 판단 무시 (/pose 시험)

    # ---------- 들어오는 단서 ----------
    def pose_step(self, seat, cls, now=None, manual=False):
        """눈: 좌석마다 1초에 한 번. cls = normal/head/down/side
        manual=True 는 키보드 /pose 시험용: 그동안은 그 좌석의 눈 판단을 무시한다."""
        with self.lock:
            now = self.clock.now() if now is None else now
            if not 1 <= seat <= self.seats:
                return
            if not manual and now < self.override.get(seat, -1):
                return
            self.tracker.update(seat, cls, now)

    def hold(self, seat, sec):
        """키보드 /pose 시험: sec초 동안 눈 판단 대신 손으로 넣은 자세를 쓴다."""
        with self.lock:
            self.override[seat] = self.clock.now() + sec

    def _pose_strong(self, seat, pose, dur):
        self.log.say("눈", f"{seat}번 {pose} {dur:.0f}초 넘음 → 단서 모으는 중")
        if pose == "HEAD":
            self._claim_ble(seat)
        self._trigger(seat)

    def _pose_weak(self, seat, pose, dur):
        if pose == "HEAD":
            self._claim_ble(seat)
        self._trigger(seat)

    def on_burst(self, side, rssi):
        """귀: Wi-Fi 신호 폭발. side = L/C/R"""
        with self.lock:
            now = self.clock.now()
            seat = self._seat_for_side(side, now)
            self.bursts.append((now, seat, side, rssi))
            self.bursts = [b for b in self.bursts if b[0] >= now - 60]
            self.log.say("귀", f"Wi-Fi 신호 폭발 ({side}쪽, {rssi}dBm) → {seat}번 좌석 쪽")
            self._trigger(seat)

    def on_ble(self, dev, rssi):
        """귀: 처음 보는 블루투스 기기가 계속 들림 (새로 나타났을 때 + 그 뒤로 들릴 때마다)."""
        with self.lock:
            now = self.clock.now()
            d = self.ble_devs.get(dev)
            if d is None:
                d = {"rssi": rssi, "last": now, "owner": None, "since": now, "noticed": False}
                self.ble_devs[dev] = d
                self.log.say("귀", f"새 블루투스 기기 {dev[:4]}.. ({rssi}dBm) → 머리 쪽 손 자세가 나온 좌석을 찾는 중")
                for seat in range(1, self.seats + 1):     # 이미 HEAD 자세를 하고 있던 좌석이 있으면 그 좌석
                    if self.tracker.last_active(seat, now, self.recent, ("HEAD",)) is not None:
                        self._claim_ble(seat)
                        self._trigger(seat)
                        break
            d["rssi"], d["last"] = rssi, now

    def on_phone(self, seat):
        """눈: 좌석 칸 안에서 휴대폰(물체)이 보임."""
        with self.lock:
            now = self.clock.now()
            if not 1 <= seat <= self.seats:
                return
            self.phone_seen[seat] = now
            if now - self.phone_trig.get(seat, -1e9) >= 30:
                self.phone_trig[seat] = now
                self.log.say("눈", f"{seat}번 좌석에 휴대폰 모양이 보임")
                self._trigger(seat)

    # ---------- 내부 ----------
    def _claim_ble(self, seat):
        now = self.clock.now()
        for dev, d in self.ble_devs.items():
            if d["owner"] is None and d["last"] >= now - self.recent:
                d["owner"] = seat
                self.log.say("귀", f"새 블루투스 기기 {dev[:4]}.. 를 {seat}번 좌석 것으로 봄 (머리 쪽 손 자세와 같은 때)")

    def _seat_for_side(self, side, now):
        group = self.side_seats.get(side) or list(range(1, self.seats + 1))
        scored = [(self.tracker.last_active(s, now, 30) or -1, s) for s in group]
        best = max(scored)
        return best[1] if best[0] >= 0 else group[len(group) // 2]

    def _trigger(self, seat):
        if seat not in self.pending:
            self.pending[seat] = self.clock.now() + self.gather

    def build(self, seat, now):
        pose = self.tracker.recent(seat, now, self.recent)
        rf = None
        for t, s, side, rssi in self.bursts:
            if s == seat and t >= now - self.recent and (rf is None or rssi > rf[1]):
                rf = (side, rssi)
        ble = None
        for d in self.ble_devs.values():
            if d["owner"] == seat and d["last"] >= now - self.recent:
                ble = d["rssi"] if ble is None else max(ble, d["rssi"])
        phone = self.phone_seen.get(seat, -1e9) >= now - self.recent
        from .rules import format_clue
        return format_clue(self.clock.hms(now), seat, pose[0] if pose else "NONE", pose[1] if pose else 0.0,
                           rf, ble, phone)

    def tick(self):
        """0.5초마다 불러 준다: 모으기가 끝난 좌석의 단서를 보낸다."""
        out = []
        with self.lock:
            now = self.clock.now()
            for seat, due in list(self.pending.items()):
                if now >= due:
                    del self.pending[seat]
                    out.append(self.build(seat, now))
            for dev, d in self.ble_devs.items():          # 주인 좌석을 못 찾은 새 블루투스 기기
                if d["owner"] is None and not d["noticed"] and now - d["since"] >= self.ble_wait:
                    d["noticed"] = True
                    self.log.say("귀", f"새 블루투스 기기 {dev[:4]}.. — 어느 좌석인지 몰라 LCD에만 잠깐 표시")
                    self.log.event("ble_unknown_seat", dev=dev, rssi=d["rssi"])
                    self.box_msg("NEW BT DEVICE")
        for line in out:
            self.emit(line)


def side_groups(n):
    """좌석 번호(왼쪽→오른쪽) → L/C/R 묶음. 3자리면 L=[1] C=[2] R=[3]."""
    g = {"L": [], "C": [], "R": []}
    for i in range(1, n + 1):
        p = (i - 0.5) / n
        g["L" if p < 1 / 3 else "R" if p > 2 / 3 else "C"].append(i)
    if not g["C"]:
        g["C"] = list(range(1, n + 1))
    if not g["L"]:
        g["L"] = g["C"]
    if not g["R"]:
        g["R"] = g["C"]
    return g
