"""🔧 시험 지킴이 전체 부품 점검 (젯슨에서 실행, main.py는 끈 상태로)

점검 순서
  1. USB 장치 찾기      : 알림 상자(Uno), 귀 ESP32 L / R
  2. 귀 ESP32 L / R     : 핫스팟 찾음(found=1), 신호 줄(S,...)이 들어오는지
  3. 알림 상자          : 대답(HELLO), LCD 연결, LED 1→8, RGB 색, LCD 글자, 확인 버튼
  4. 카메라 (C270)      : 화면 한 장 찍어서 저장
  5. 자세 모델 (YOLO)   : 그 화면에서 사람 몇 명 찾는지
  6. 눈 모델 (RF)       : eye/models/eye_rf.joblib 읽히는지
  7. 귀 기준값 파일     : ear/models/ear_threshold.json
  8. 블루투스 (BLE)     : 5초 동안 주변 기기 몇 개 들리는지
  9. LLM 서버           : /health, 그리고 [단서] 한 줄로 함수 호출이 나오는지

사용법
  cd ~/exam_guard
  python3 check_all.py              # 전부 (사람이 눈으로 보고 y/n 답하는 단계 포함)
  python3 check_all.py --auto       # 묻지 않고 자동으로 되는 것만
  python3 check_all.py --only box   # 상자만 (box / ear / camera / yolo / eye / ble / llm)

결과: 화면 맨 아래 표 + check_result.txt
"""
import argparse
import glob
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
RESULTS = []          # (부품, 결과 OK/FAIL/SKIP/WARN, 설명)
AUTO = False


def res(part, ok, note=""):
    mark = {True: "OK", False: "FAIL", None: "SKIP"}.get(ok, ok)
    RESULTS.append((part, mark, note))
    icon = {"OK": "✅", "FAIL": "❌", "SKIP": "⏭️ ", "WARN": "⚠️ "}[mark]
    print(f"   {icon} {part}: {note}")


def title(t):
    print(f"\n━━━━━━━━ {t} ━━━━━━━━")


def ask(q):
    """사람이 눈으로 본 결과를 y/n으로 묻는다. --auto면 묻지 않음."""
    if AUTO:
        return None
    while True:
        a = input(f"   👀 {q} (y/n, 모르겠으면 s): ").strip().lower()
        if a in ("y", "n", "s"):
            return {"y": True, "n": False, "s": None}[a]


# ───────────────────────── 1. USB 장치 ─────────────────────────
def open_port(port, wait):
    import serial
    s = serial.Serial(port, 115200, timeout=0.2)
    time.sleep(wait)                      # Uno·ESP32는 포트를 열면 다시 켜짐
    return s


def read_lines(s, sec):
    out, end = [], time.time() + sec
    while time.time() < end:
        line = s.readline().decode(errors="ignore").strip()
        if line:
            out.append(line)
    return out


def identify(port):
    """포트에 무엇이 꽂혀 있는지: ('box', 시작줄들) / ('ear', 'L'|'R', 줄들) / ('?', 줄들)"""
    try:
        s = open_port(port, 2.2)
    except Exception as e:
        return ("err", str(e))
    try:
        boot = read_lines(s, 0.8)
        s.write(b"HELLO\n")
        lines = boot + read_lines(s, 2.5)
        for l in lines:
            p = l.split(",")
            if len(p) > 1 and p[0] == "READY" and p[1] == "ALERTBOX":
                return ("box", lines)
        for l in lines:
            p = l.split(",")
            if len(p) > 1 and p[0] in ("S", "INFO", "READY") and p[1] in ("L", "R"):
                return ("ear", p[1], lines)
        return ("?", lines)
    finally:
        s.close()


def find_devices(box_port=None, ear_ports=None):
    title("1. USB 장치 찾기")
    found = {"box": box_port, "L": None, "R": None, "ear_lines": {}}
    if ear_ports:
        cands = list(ear_ports)
    else:
        cands = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
        if box_port in cands:
            cands.remove(box_port)
    if not cands and not box_port:
        res("USB 장치", False, "ttyUSB/ttyACM이 하나도 없어요 → 선(데이터 선인지), dialout 그룹, brltty 확인")
        return found
    print(f"   찾은 포트: {', '.join(cands + ([box_port] if box_port else []))}  (하나에 약 5초)")
    results = {}
    ths = [threading.Thread(target=lambda p=p: results.__setitem__(p, identify(p))) for p in cands]
    [t.start() for t in ths]
    [t.join() for t in ths]
    for p in cands:
        r = results.get(p, ("?", []))
        if r[0] == "box" and not found["box"]:
            found["box"] = p
            found["box_lines"] = r[1]
            print(f"   {p}: 🔔 알림 상자")
        elif r[0] == "ear":
            found[r[1]] = p
            found["ear_lines"][r[1]] = r[2]
            print(f"   {p}: 👂 귀 ESP32 {r[1]}")
        elif r[0] == "err":
            print(f"   {p}: 열 수 없음 ({r[1]}) → main.py나 다른 프로그램이 쓰고 있지 않은지 (sudo fuser -v {p})")
        else:
            print(f"   {p}: 대답 없음 (상자 코드가 안 올라갔거나 다른 장치)")
    res("USB: 알림 상자", bool(found["box"]),
        found["box"] or "못 찾음 (Uno가 꽂혀 있지 않거나 alert_box.ino가 안 올라감)")
    res("USB: 귀 L", bool(found["L"]), found["L"] or "못 찾음")
    res("USB: 귀 R", bool(found["R"]), found["R"] or "못 찾음")
    return found


# ───────────────────────── 2. 귀 ─────────────────────────
def check_ear(found):
    title("2. 귀 ESP32 L / R (핫스팟을 먼저 켜 두세요)")
    for side in ("L", "R"):
        port = found.get(side)
        if not port:
            res(f"귀 {side}", None, "포트가 없어서 건너뜀")
            continue
        try:
            s = open_port(port, 0.5)
            lines = found["ear_lines"].get(side, []) + read_lines(s, 6)
            s.close()
        except Exception as e:
            res(f"귀 {side}", False, f"포트 열기 실패: {e}")
            continue
        info = [l for l in lines if l.startswith("INFO") and "found=" in l]
        s_lines = [l for l in lines if l.startswith(f"S,{side},")]
        found_flag = None
        if info:
            found_flag = "found=1" in info[-1]
            print(f"   [{side}] {info[-1]}")
        if found_flag is False:
            res(f"귀 {side}", False, "핫스팟을 못 찾음(found=0) → 핫스팟 켜고(2.4GHz) 보드 다시 꽂기")
        elif s_lines:
            res(f"귀 {side}", True, f"6초 동안 신호 줄 {len(s_lines)}개" + ("" if found_flag else " (켜질 때 줄은 못 봤지만 동작 중)"))
        else:
            res(f"귀 {side}", "WARN", "신호 줄(S,...)이 없음 → 주변 Wi-Fi가 조용하거나 핫스팟 채널 문제. 보드 다시 꽂고 재시도")


# ───────────────────────── 3. 알림 상자 ─────────────────────────
class Box:
    def __init__(self, port):
        import serial
        self.s = serial.Serial(port, 115200, timeout=0.2)
        self.lines = []
        self.lock = threading.Lock()
        self.stop = False
        threading.Thread(target=self._rx, daemon=True).start()
        threading.Thread(target=self._ping, daemon=True).start()

    def _rx(self):
        while not self.stop:
            try:
                l = self.s.readline().decode(errors="ignore").strip()
            except Exception:
                return
            if l:
                with self.lock:
                    self.lines.append(l)

    def _ping(self):                       # 10초 넘게 조용하면 상자가 'JETSON LINK?'를 띄우므로
        while not self.stop:
            time.sleep(2)
            try:
                self.s.write(b"PING\n")
            except Exception:
                return

    def send(self, cmd, expect=None, wait=1.5):
        with self.lock:
            self.lines.clear()
        self.s.write((cmd + "\n").encode())
        end = time.time() + wait
        while time.time() < end:
            with self.lock:
                got = [l for l in self.lines if l != "PONG" or expect == "PONG"]
            if expect and any(l.startswith(expect) for l in got):
                return True, got
            time.sleep(0.05)
        with self.lock:
            got = [l for l in self.lines if l != "PONG" or expect == "PONG"]
        return (not expect) or any(l.startswith(expect) for l in got), got

    def wait_for(self, prefix, sec):
        end = time.time() + sec
        while time.time() < end:
            with self.lock:
                hit = [l for l in self.lines if l.startswith(prefix)]
            if hit:
                return hit[0]
            time.sleep(0.05)
        return None

    def close(self):
        self.stop = True
        time.sleep(0.1)
        self.s.close()


def check_box(port, first_lines=()):
    title("3. 알림 상자 (상자를 보면서 답해 주세요)")
    if not port:
        res("상자", None, "포트가 없어서 건너뜀")
        return
    try:
        b = Box(port)
    except Exception as e:
        res("상자 연결", False, f"포트 열기 실패: {e}")
        return
    try:
        boot = b.wait_for("READY,ALERTBOX,1,LCD", 3.5)  # Uno가 다시 켜지며 보내는 줄 (LCD 주소 포함)
        if not boot:
            boot = next((l for l in first_lines if "LCD=" in l), None)
        ok, got = b.send("HELLO", "READY,ALERTBOX", 2.0)
        res("상자 대답 (HELLO)", ok, "READY,ALERTBOX 받음" if ok else f"대답 없음: {got}")
        if not ok:
            return
        if boot and "LCD=" in boot:
            lcd = boot.split("LCD=")[1]
            res("LCD 연결 (I2C)", lcd != "NONE",
                f"주소 0x{lcd}" if lcd != "NONE" else "LCD=NONE → SDA→A4, SCL→A5, VCC→5V, GND→GND 선 확인")
        else:
            res("LCD 연결 (I2C)", "WARN", "켜질 때 줄을 못 받음 (R4 보드는 다시 켜지지 않아 정상일 수 있음) → 아래 글자 확인으로 판단")
        ok, _ = b.send("PING", "PONG", 1.5)
        res("상자 PING", ok, "PONG" if ok else "대답 없음")

        print("\n   ▶ 좌석 LED가 1번 → 8번 차례로 한 번씩 켜집니다. 지금 보세요!")
        time.sleep(1.0)
        ok, _ = b.send("TEST", "OK,TEST", 3.0)
        a = ask("LED 8개가 차례로 켜졌나요?")
        res("좌석 LED 1~8", a if ok else False, "확인함" if a else ("대답은 왔지만 사람이 확인 안 함" if a is None and ok else "안 켜짐 → LED 방향(긴 다리가 핀 쪽), GND 줄, 저항 확인"))

        b.send("START,2", "OK,START")
        print("\n   ▶ RGB가 파랑이어야 해요 (평소 모습 익히기)")
        time.sleep(1.5)
        a1 = ask("RGB가 파랑인가요?")
        b.send("STATE,ON", "OK,STATE")
        print("   ▶ RGB가 초록이어야 해요 (감시 중)")
        time.sleep(1.5)
        a2 = ask("RGB가 초록인가요?")
        rgb = None if (a1 is None or a2 is None) else (a1 and a2)
        res("RGB 상태 LED", rgb, "파랑·초록 확인" if rgb else ("미확인" if rgb is None else "색이 다름 → alert_box.ino의 RGB_COMMON_ANODE 값, R/G/B 선(D9/D10/D11) 확인"))

        ok, _ = b.send("ALERT,1,PHONE,C", "OK,ALERT")
        print("\n   ▶ 1번 LED 켜짐, RGB 노랑, LCD 'SEAT 1 PHONE?' / 'CHECK'")
        time.sleep(2.0)
        a = ask("1번 LED가 켜지고 LCD에 SEAT 1 PHONE? 글자가 보이나요?")
        res("알림 check (LED+LCD)", a if ok else False,
            "확인함" if a else ("대답 OK, 미확인" if a is None else "LCD 글자가 안 보이면 뒤 파란 나사(대비)를 돌리기, 백라이트 점퍼 확인"))

        ok, _ = b.send("ALERT,2,EARPHONE,U", "OK,ALERT")
        print("\n   ▶ 2번 LED 깜빡임, RGB 빨강, LCD에 2.5초마다 알림이 번갈아 나옴")
        time.sleep(3.0)
        a = ask("2번 LED가 깜빡이고 RGB가 빨강인가요?")
        res("알림 urgent (깜빡임)", a if ok else False, "확인함" if a else "미확인/안 됨")

        ok, got = b.send("SHOW", "LIST", 1.5)
        lst = next((l for l in got if l.startswith("LIST")), "")
        res("알림 목록 (SHOW)", ok and "1C" in lst and "2U" in lst, lst or "대답 없음")

        ok, _ = b.send("MSG,CHECK OK", "OK,MSG")
        time.sleep(0.5)
        a = ask("LCD 아랫줄에 CHECK OK 글자가 보이나요?")
        res("LCD 글자 (MSG)", a if ok else False, "확인함" if a else ("미확인" if a is None else "대비(파란 나사) 조정"))

        if AUTO:
            res("확인 버튼", None, "--auto라 건너뜀")
        else:
            print("\n   ▶ 지금 상자의 확인 버튼을 한 번 누르세요 (15초 안에)")
            with b.lock:
                b.lines.clear()
            hit = b.wait_for("ACK,", 15)
            res("확인 버튼", bool(hit), f"{hit} 받음" if hit else "신호 없음 → 버튼 대각선 다리가 A0·GND에 꽂혔는지 확인")

        ok, _ = b.send("CLEARALL", "OK,CLEARALL")
        res("알림 모두 끄기", ok, "OK" if ok else "대답 없음")
        b.send("END", "OK,END")
    finally:
        b.close()


# ───────────────────────── 4~6. 카메라·YOLO·눈 ─────────────────────────
def check_camera(dev, skip_yolo):
    title("4. 카메라")
    try:
        import cv2
    except Exception as e:
        res("카메라", False, f"cv2를 못 불러옴 ({e}) → source ~/venvs/jetson/bin/activate 했는지")
        return None
    cap = cv2.VideoCapture(int(dev) if str(dev).isdigit() else dev)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    frame = None
    for _ in range(15):                       # 처음 몇 장은 어두워서 버림
        ok, f = cap.read()
        if ok:
            frame = f
    cap.release()
    if frame is None:
        res("카메라", False, f"화면을 못 읽음 → ls /dev/video*, 다른 프로그램(main.py, preview.py)이 쓰는지 확인")
        return None
    path = os.path.join(ROOT, "check_camera.jpg")
    cv2.imwrite(path, frame)
    h, w = frame.shape[:2]
    bright = float(frame.mean())
    res("카메라", True if bright > 20 else "WARN", f"{w}x{h}, 밝기 {bright:.0f}, 사진 저장: check_camera.jpg" + ("" if bright > 20 else " (너무 어두움)"))

    if skip_yolo:
        return frame
    title("5. 자세 모델 (YOLO11n-pose)")
    try:
        from ultralytics import YOLO
        pt = os.path.join(ROOT, "eye", "yolo11n-pose.pt")
        if not os.path.exists(pt):
            pt = os.path.join(ROOT, "yolo11n-pose.pt") if os.path.exists(os.path.join(ROOT, "yolo11n-pose.pt")) else "yolo11n-pose.pt"
        m = YOLO(pt)
        m(frame, verbose=False, device=0)
        t0 = time.time()
        r = m(frame, verbose=False, device=0)[0]
        ms = (time.time() - t0) * 1000
        n = 0 if r.keypoints is None else len(r.keypoints)
        res("YOLO 자세", True, f"사람 {n}명 찾음, 한 장 {ms:.0f}ms (GPU)")
    except Exception as e:
        res("YOLO 자세", False, f"{type(e).__name__}: {e}")
    return frame


def check_eye_model():
    title("6. 눈 모델 (RF)")
    p = os.path.join(ROOT, "eye", "models", "eye_rf.joblib")
    if not os.path.exists(p):
        res("눈 모델", False, f"{p} 없음")
        return
    try:
        import joblib
        pack = joblib.load(p)
        res("눈 모델", True, f"읽기 성공 ({type(pack).__name__})")
    except Exception as e:
        res("눈 모델", False, f"{type(e).__name__}: {e} → NumPy 에러면 pip install --upgrade pandas scikit-learn")


def check_threshold():
    title("7. 귀 기준값 파일")
    p = os.path.join(ROOT, "ear", "models", "ear_threshold.json")
    if not os.path.exists(p):
        res("귀 기준값", "WARN", "파일 없음 → main.py는 기본값 15로 돌아감")
        return
    d = json.load(open(p))
    res("귀 기준값", True, f"{d.get('burst_threshold', 0):.1f} 신호/초, 좌우 차이 {d.get('side_margin_db', 4)}dB")


# ───────────────────────── 8. 블루투스 ─────────────────────────
def check_ble():
    title("8. 블루투스 (5초 듣기)")
    try:
        import asyncio
        from bleak import BleakScanner
        devs = asyncio.run(BleakScanner.discover(timeout=5.0))
        res("블루투스", True, f"주변 기기 {len(devs)}개 들림")
    except Exception as e:
        res("블루투스", False, f"{type(e).__name__}: {e} → bluetoothctl power on / sudo systemctl start bluetooth")


# ───────────────────────── 9. LLM ─────────────────────────
def check_llm(url):
    title("9. LLM 서버")
    try:
        import requests
    except Exception as e:
        res("LLM", False, f"requests 없음: {e}")
        return
    try:
        r = requests.get(url + "/health", timeout=3)
        ok = r.ok and "ok" in r.text
        res("LLM 서버 /health", ok, r.text.strip()[:60])
        if not ok:
            return
    except Exception:
        res("LLM 서버 /health", False, "서버 없음 → cd ~/exam_guard/brain && bash start_server.sh ft-exam")
        return
    try:
        sys.path.insert(0, os.path.join(ROOT, "brain"))
        from fc_b_tools_api import chat
        from fc_c_arduino_agent import SYSTEM_PROMPT, TOOLS
        clue = "[단서 12:00:00] seat=1 pose=DOWN(4.5s) rf=BURST(L,-50dBm) ble=NONE phone=no"
        t0 = time.time()
        msg, _ = chat(url, [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": clue}], TOOLS)
        sec = time.time() - t0
        calls = msg.get("tool_calls") or []
        if calls:
            fn = calls[0]["function"]
            good = fn["name"] == "alert_proctor" and "urgent" in str(fn.get("arguments"))
            res("LLM 함수 호출", True if good else "WARN", f"{fn['name']}({fn.get('arguments')}) {sec:.2f}초" + ("" if good else " (기대: alert_proctor urgent)"))
        else:
            res("LLM 함수 호출", False, f"함수 호출 없음: {str(msg.get('content'))[:60]}")
    except Exception as e:
        res("LLM 함수 호출", "WARN", f"시험 호출 못 함 ({type(e).__name__}: {e}) — /health는 정상")


# ───────────────────────── 정리 ─────────────────────────
def summary():
    title("결과 요약")
    w = max(len(p) for p, _, _ in RESULTS) + 2
    lines = [f"시험 지킴이 부품 점검 {time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
    for p, m, n in RESULTS:
        lines.append(f"{m:5s} {p.ljust(w)} {n}")
    bad = [p for p, m, _ in RESULTS if m == "FAIL"]
    lines.append("")
    lines.append("👉 고칠 것: " + ", ".join(bad) if bad else "🎉 실패 없음")
    text = "\n".join(lines)
    print(text)
    open(os.path.join(ROOT, "check_result.txt"), "w", encoding="utf-8").write(text + "\n")
    print("\n저장: check_result.txt")


def main():
    global AUTO
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", action="store_true", help="사람에게 묻는 단계 건너뛰기")
    ap.add_argument("--only", nargs="*", default=None,
                    help="일부만: box ear camera yolo eye ble llm")
    ap.add_argument("--box-port", default=None, help="상자 포트 직접 지정 (예: /dev/ttyACM0)")
    ap.add_argument("--ear-ports", nargs="*", default=None, help="귀 포트 직접 지정")
    ap.add_argument("--camera", default="0")
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    a = ap.parse_args()
    AUTO = a.auto
    want = set(a.only or ["box", "ear", "camera", "yolo", "eye", "ble", "llm"])
    print("🔧 시험 지킴이 부품 점검 시작 (main.py, preview.py는 꺼 두세요)")

    if want & {"box", "ear"}:
        found = find_devices(a.box_port, a.ear_ports)
        if "ear" in want:
            check_ear(found)
        if "box" in want:
            check_box(found["box"], found.get("box_lines", []))
    if "camera" in want or "yolo" in want:
        check_camera(a.camera, skip_yolo="yolo" not in want)
    if "eye" in want:
        check_eye_model()
        check_threshold()
    if "ble" in want:
        check_ble()
    if "llm" in want:
        check_llm(a.url)
    summary()


if __name__ == "__main__":
    main()
