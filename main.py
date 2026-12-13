#!/usr/bin/env python3
"""🛡️ 시험 지킴이 — 전체 실행 (눈 + 귀 + 두뇌 + 알림 상자)

    👀 카메라 → 자세 → RF ┐
    👂 ESP32 L/R + BLE    ├→ 🧩 [단서] 한 줄 → 🧠 LLM 함수 호출 → 🛡️ 안전장치 → 🔔 알림 상자
    📱 (선택) 휴대폰 찾기 ┘                     (LLM이 없으면 같은 규칙으로 대신)

사용 예
    python3 main.py --demo                     # 노트북 시험: 카메라·보드·LLM 없이 가짜 데이터로 끝까지
    python3 main.py --demo --speed 3           # 3배 빠르게
    python3 main.py --seats 3                  # Jetson 실제: 카메라 0번, ESP32·상자 자동 찾기, LLM 있으면 사용
    python3 main.py --seats 3 --show           # 카메라 화면도 보기 (감독관만 보이게!)
    python3 main.py --seats 3 --ear fake       # 보드 없이 카메라만 진짜로
    python3 main.py --seats 3 --llm off        # LLM 없이 규칙으로만

실행 중 키보드 (Enter로 보냄)
    아무 말        → LLM에게 감독관 명령으로 보냄 (예: "3번 확인했어", "보고서 만들어", "부저 울려")
    /help          → 짧은 명령 목록
    q              → 시험 끝내고 보고서 저장 후 종료
"""
import argparse
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from live.common import Clock, Log  # noqa: E402
from live.box_link import BoxLink, ConsoleBox, find_devices  # noqa: E402
from live.brain_live import Brain  # noqa: E402
from live.ear_live import BleReader, Ear, FakeEarReplay, SerialEarReader  # noqa: E402
from live.exam import ExamGuard  # noqa: E402
from live.fusion import Fusion  # noqa: E402
from live.rules import format_clue  # noqa: E402

HELP = """짧은 명령 (LLM 없이도 됨)
  /start 3          시험 시작 (좌석 3개)          /end            시험 끝 + 보고서
  /clear 3          3번 알림 끄기                  /clearall       모든 알림 끄기
  /show             켜진 알림 보기                 /report         보고서 만들기
  /map 2 4          좌석 배치 2줄 4칸              /register       감독관 기기 등록 (최근 30초에 들린 기기)
  /ack 3            상자 버튼 누른 것처럼 (상자 없을 때 시험용)
  /status           지금 상태
시험용 가짜 단서
  /pose 2 down 4    2번 좌석이 4초 동안 책상 아래 보는 척 (head/down/side)
  /burst L          왼쪽에서 Wi-Fi 폭발이 난 척 (L/C/R)
  /ble              새 블루투스 기기가 나타난 척
  /phone 2          2번 좌석에 휴대폰이 보인 척
  /clue 3 HEAD 4.1 L ble phone   [단서] 한 줄을 직접 만들어 보내기 (L/C/R, ble, phone은 넣고 싶을 때만)
  [단서 14:03:22] seat=3 pose=HEAD(4.1s) rf=NONE ble=NEW(-58dBm) phone=no   ← 이렇게 통째로 붙여 넣어도 됨"""


def parse_args():
    ap = argparse.ArgumentParser(description="시험 지킴이 전체 실행")
    ap.add_argument("--seats", type=int, default=3, help="좌석 수 (기본 3)")
    ap.add_argument("--demo", action="store_true", help="노트북 시험 모드: 가짜 눈 + 가짜 귀 기록 재생")
    ap.add_argument("--camera", default="0", help="카메라 번호(0) 또는 영상 파일, off = 끄기")
    ap.add_argument("--eye", default="auto", choices=["auto", "live", "fake", "off"],
                    help="눈: live=카메라, fake=정해 둔 각본, off=끄기 (auto: --demo면 fake)")
    ap.add_argument("--ear", default="auto", choices=["auto", "live", "fake", "off"],
                    help="귀: live=ESP32+블루투스, fake=기록 재생, off=끄기 (auto: --demo면 fake)")
    ap.add_argument("--ear-files", nargs="*", default=None, help="--ear fake 때 틀 기록 파일들")
    ap.add_argument("--ear-ports", nargs="*", default=None, help="ESP32 포트 직접 지정 (기본: 자동)")
    ap.add_argument("--no-ble", action="store_true", help="블루투스 듣기 끄기")
    ap.add_argument("--box", default="auto", help="알림 상자 포트 (auto / off / /dev/ttyACM0 / COM5)")
    ap.add_argument("--llm", default="auto", choices=["auto", "on", "off"], help="LLM 사용 (auto: 서버 있으면)")
    ap.add_argument("--url", default="http://127.0.0.1:8080", help="llama-server 주소")
    ap.add_argument("--speed", type=float, default=1.0, help="시간 빠르기 (가짜 데이터일 때만)")
    ap.add_argument("--show", action="store_true", help="카메라 화면 창 띄우기 (감독관 쪽에서만)")
    ap.add_argument("--phone", action="store_true", help="YOLO11n으로 휴대폰도 찾기 (조금 느려짐)")
    ap.add_argument("--device", default=None, help="YOLO 장치: 0 = GPU, cpu")
    ap.add_argument("--eye-model", default=os.path.join(ROOT, "eye", "models", "eye_rf.joblib"))
    ap.add_argument("--seats-json", default=os.path.join(ROOT, "eye", "seats.json"))
    ap.add_argument("--cooldown", type=float, default=60, help="감독관 확인 뒤 같은 알림을 다시 안 켜는 시간(초)")
    ap.add_argument("--no-autostart", action="store_true", help="시험을 자동으로 시작하지 않음 (/start 로 시작)")
    a = ap.parse_args()
    if a.eye == "auto":
        a.eye = "fake" if a.demo else ("off" if a.camera == "off" else "live")
    if a.ear == "auto":
        a.ear = "fake" if a.demo else "live"
    if a.speed != 1.0 and (a.eye == "live" or a.ear == "live"):
        print("※ --speed 는 가짜 데이터일 때만 써요. 1배로 돌립니다.")
        a.speed = 1.0
    return a


def default_fake_files(log):
    """가짜 전파 기록이 없으면 ear/make_fake_ear.py와 똑같이 12개를 만든다. 기본으로 틀 것: 위치(s4) + 에어팟(s2)."""
    folder = os.path.join(ROOT, "ear", "data", "ear_fake")
    files = [os.path.join(folder, "s4_position_1.csv"), os.path.join(folder, "s2_airpods_1.csv")]
    if not all(os.path.exists(f) for f in files):
        sys.path.insert(0, os.path.join(ROOT, "ear"))
        import make_fake_ear
        os.makedirs(folder, exist_ok=True)
        for k in range(1, 4):
            make_fake_ear.session(f"{folder}/s1_normal_{k}.csv", seed=10 + k)
            make_fake_ear.session(f"{folder}/s2_airpods_{k}.csv", airpods_at=25, seed=20 + k)
            make_fake_ear.session(f"{folder}/s3_camera_{k}.csv", cam_marks=[(30 + 20 * i, "") for i in range(7)],
                                  seed=30 + k)
            make_fake_ear.session(f"{folder}/s4_position_{k}.csv", seconds=340, seed=40 + k,
                                  cam_marks=[(30 + 20 * i, s) for i, s in enumerate("LLLLLCCCCCRRRRR")])
        log.say("귀", f"가짜 전파 기록 12개를 만들었어요: {os.path.relpath(folder, ROOT)}")
    return files


def load_threshold(log, fake):
    import json
    names = ["ear_threshold_fake.json", "ear_threshold.json"] if fake else ["ear_threshold.json", "ear_threshold_fake.json"]
    for n in names:
        for folder in (os.path.join(ROOT, "ear", "models"), os.path.join(ROOT, "models")):
            p = os.path.join(folder, n)
            if os.path.exists(p):
                d = json.load(open(p))
                if "fake" in n and not fake:
                    log.say("귀", f"⚠️ 진짜 기준값이 없어 가짜 기준값({d['burst_threshold']:.1f})으로 돌려요. "
                                 "녹음 후 analyze_ear.py를 돌리면 바뀝니다.")
                else:
                    log.say("귀", f"기준값 {d['burst_threshold']:.1f} 신호/초 ({os.path.relpath(p, ROOT)})")
                return d
    d = {"burst_threshold": 15.0, "learn_sec": 20, "side_margin_db": 4}
    log.say("귀", f"⚠️ 기준값 파일이 없어 기본값 {d['burst_threshold']}을 써요.")
    return d


class Hub:
    """키보드 명령을 처리하는 곳."""

    def __init__(self, exam, fusion, ear, eye, brain, box, clock, log):
        self.exam, self.fusion, self.ear, self.eye = exam, fusion, ear, eye
        self.brain, self.box, self.clock, self.log = brain, box, clock, log

    def fake_pose(self, seat, cls, sec):
        def run():
            self.fusion.hold(seat, sec + 1.5)
            end = self.clock.now() + sec
            while self.clock.now() < end:
                self.fusion.pose_step(seat, cls, manual=True)
                self.clock.sleep(1.0)
            self.fusion.pose_step(seat, "normal", manual=True)
        threading.Thread(target=run, daemon=True).start()

    def handle(self, line):
        p = line.split()
        cmd, rest = p[0].lower(), p[1:]
        ints = [int(x) for x in rest if x.lstrip("-").isdigit()]
        call = lambda name, **kw: self.exam.q.put(("call", (name, kw)))
        try:
            if cmd == "/help":
                print(HELP)
            elif cmd == "/start":
                call("start_exam", seats=ints[0] if ints else self.exam.seats)
            elif cmd == "/end":
                call("end_exam")
            elif cmd == "/clear":
                call("clear_alert", seat=ints[0])
            elif cmd == "/clearall":
                call("clear_all")
            elif cmd == "/show":
                call("show_alerts")
            elif cmd == "/report":
                call("make_exam_report")
            elif cmd == "/map":
                call("build_seat_map", rows=ints[0], cols=ints[1])
            elif cmd == "/register":
                call("register_proctor_device")
            elif cmd == "/ack":
                self.box.send(f"CLEAR,{ints[0]}") if not self.box.real else None
                self.exam.on_ack(ints[0])
            elif cmd == "/status":
                self.status()
            elif cmd == "/pose":
                self.fake_pose(int(rest[0]), rest[1].lower(), float(rest[2]) if len(rest) > 2 else 4)
            elif cmd == "/burst":
                self.fusion.on_burst((rest[0] if rest else "C").upper(), -50)
            elif cmd == "/ble":
                self.fusion.on_ble(f"manual{int(time.time()) % 1000:03d}", -55)
            elif cmd == "/phone":
                self.fusion.on_phone(ints[0])
            elif cmd == "/clue":
                seat, pose, dur = int(rest[0]), rest[1].upper(), float(rest[2]) if len(rest) > 2 else 0.0
                extra = [x.upper() for x in rest[3:]]
                side = next((x for x in extra if x in ("L", "C", "R")), None)
                line2 = format_clue(self.clock.hms(), seat, pose, dur, (side, -52) if side else None,
                                    -58 if "BLE" in extra else None, "PHONE" in extra)
                self.exam.submit_clue(line2)
            else:
                print("모르는 명령이에요. /help 를 보세요.")
        except (IndexError, ValueError):
            print("명령 모양이 맞지 않아요. /help 를 보세요.")

    def status(self):
        g = self.exam
        print(f"  상태: {g.state}  좌석 {g.seats}  LLM: {'연결됨' if self.brain.alive() else '없음(규칙 사용)'}  "
              f"상자: {'연결됨' if self.box.real else '화면'}")
        print("  켜진 알림: " + (", ".join(f"{s}번 {a['type']}({a['level']})" for s, a in sorted(g.active.items())) or "없음"))
        if self.ear is not None:
            print(f"  귀: Wi-Fi 줄 {self.ear.wifi_lines}개, 블루투스 {self.ear.ble_lines}개 받음, "
                  f"기준값 {self.ear.thr:.1f}, 원래 있던 기기 {len(self.ear.known)}개")
        if self.eye is not None and hasattr(self.eye, "fps"):
            print(f"  눈: {self.eye.fps:.1f} fps, 좌석 판단 " +
                  ", ".join(f"{s}:{v[0]}" for s, v in sorted(self.eye.judge.last.items())))
        print(f"  단서 {len(g.clues)}개, 알림 {len(g.alerts)}개, 기록만 {len(g.logs)}개, 막음 {len(g.blocked)}개")


def main():
    a = parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    clock = Clock(a.speed)
    run_dir = os.path.join(ROOT, "runs", time.strftime("%Y%m%d_%H%M%S"))
    log = Log(clock, run_dir)
    log.say("시작", f"시험 지킴이 — 눈:{a.eye} 귀:{a.ear} 두뇌:{a.llm} 상자:{a.box} 좌석:{a.seats}"
                    + (f" 속도:{a.speed}x" if a.speed != 1 else ""))

    # 1) USB 장치 찾기 (알림 상자, ESP32)
    need_probe = a.box == "auto" or (a.ear == "live" and a.ear_ports is None)
    found = {"box": None, "ear": []}
    if need_probe:
        log.say("USB", "USB 장치를 찾는 중... (5초쯤)")
        found = find_devices(log=log)
    if a.box == "off":
        box = ConsoleBox(log)
    elif a.box == "auto":
        if found["box"] is not None:
            box = BoxLink(found["box"], log)
        else:
            log.say("상자", "알림 상자를 못 찾아서 화면에 대신 보여 줘요 (/ack 3 = 버튼 누른 척)")
            box = ConsoleBox(log)
    else:
        import serial
        ser = serial.Serial(a.box, 115200, timeout=0.3)
        time.sleep(2.5)
        box = BoxLink(ser, log)
    box.start()
    box.send("HELLO")

    # 2) 두뇌
    brain = Brain(a.url, a.llm, log=log)
    if a.llm != "off":
        if not brain.alive(force=True):
            log.say("두뇌", f"LLM 서버({a.url})가 없어요 → 규칙으로 대신 판단 (서버를 켜면 30초 안에 자동 연결)")

    # 3) 단서 합치기 + 본체
    holder = {}
    fusion = Fusion(clock, log, emit=lambda line: holder["exam"].submit_clue(line), seats=a.seats,
                    box_msg=lambda t: box.send(f"MSG,{t}"))

    # 4) 귀
    ear = replay = None
    if a.ear != "off":
        thr = load_threshold(log, fake=(a.ear == "fake"))
        ear = Ear(clock, log, fusion.on_burst, fusion.on_ble, threshold=thr["burst_threshold"],
                  learn_sec=thr.get("learn_sec", 20), margin=thr.get("side_margin_db", 4))
        if a.ear == "fake":
            files = a.ear_files or default_fake_files(log)
            missing = [f for f in files if not os.path.exists(f)]
            if missing:
                sys.exit(f"기록 파일이 없어요: {missing}\n  먼저 (ear 폴더에서) python3 make_fake_ear.py 를 실행하거나 경로를 확인하세요.")
            replay = FakeEarReplay(files, ear, log, clock)      # 시험 시작과 함께 튼다 (아래)
        else:
            sers = list(found["ear"])
            if a.ear_ports:
                import serial
                sers = [(serial.Serial(p, 115200, timeout=1), p) for p in a.ear_ports]
            if not sers:
                log.say("귀", "⚠️ ESP32를 못 찾았어요 → Wi-Fi 폭발은 못 봐요 (블루투스만). ls /dev/ttyUSB* 확인")
            for ser, name in sers:
                SerialEarReader(ser, ear, log, name).start()
            if not a.no_ble:
                BleReader(ear, log).start()

    # 5) 눈
    eye = None
    if a.eye == "fake":
        from live.eye_live import FakeEye
        eye = FakeEye(fusion, log, clock, a.seats)
        eye.start()
    elif a.eye == "live":
        if not os.path.exists(a.eye_model):
            log.say("눈", f"⚠️ 눈 모델이 없어요: {a.eye_model}  → 눈 없이 돌려요 (Colab에서 받은 eye_rf.joblib를 넣으세요)")
        else:
            from live.eye_live import EyeLive
            pose_pt = os.path.join(ROOT, "eye", "yolo11n-pose.pt")
            eye = EyeLive(a.camera, fusion, log, clock, a.seats, a.eye_model, a.seats_json,
                          pose_model=pose_pt if os.path.exists(pose_pt) else "yolo11n-pose.pt",
                          device=a.device, phone=a.phone, show=a.show)
            eye.start()
            log.say("눈", "카메라와 YOLO를 여는 중... (처음엔 20~40초)")
            eye.ready.wait(120)
            if eye.error:
                log.say("눈", f"⚠️ 눈을 못 켰어요: {eye.error} → 눈 없이 계속")
                eye = None

    exam = ExamGuard(clock, log, box, brain, fusion, ear=ear, eye=eye, seats=a.seats, cooldown=a.cooldown,
                     run_dir=run_dir)
    holder["exam"] = exam
    threading.Thread(target=exam.worker, daemon=True).start()

    def ticker():
        while True:
            fusion.tick()
            if ear is not None:
                ear.tick()
            exam.tick()
            time.sleep(0.25)
    threading.Thread(target=ticker, daemon=True).start()

    if not a.no_autostart:
        exam.q.put(("call", ("start_exam", {"seats": a.seats})))
    else:
        box.send("STATE,WAIT")
        log.say("시험", "'/start 3' 또는 '시험 시작해 3명'으로 시작하세요.")
    if replay is not None:
        time.sleep(0.2)
        replay.start()
    hub = Hub(exam, fusion, ear, eye, brain, box, clock, log)
    print("\n명령을 쓰고 Enter (예: '3번 확인했어', /help, q = 끝)\n")
    try:
        while True:
            line = input().strip()
            if not line:
                continue
            if line.lower() in ("q", "/q", "/quit", "quit", "exit"):
                break
            if line.startswith("/"):
                hub.handle(line)
            else:
                exam.submit_command(line)
    except (KeyboardInterrupt, EOFError):
        pass
    if exam.state != "END":
        exam.end_exam(_source="종료")
    time.sleep(0.5)
    box.close()
    log.say("끝", f"기록 폴더: {run_dir}")


if __name__ == "__main__":
    main()
