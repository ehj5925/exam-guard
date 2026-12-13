"""👂 귀 기록: ESP32 2개(USB)의 Wi-Fi 신호와 Jetson 블루투스(BLE) 신호를 한 파일에 기록한다.

사용법:
    python3 ear_logger.py s1_normal_1            # ① 평소, 1번째
    python3 ear_logger.py s3_camera_2 --minutes 3
    python3 ear_logger.py s2_airpods_1 --no-ble  # 블루투스 없이
기록 중:
    Enter        → "지금 버튼 눌렀음" 표시 (MARK)
    L / C / R + Enter → 위치 표시 (④ 위치 기록 때: 소품 카메라를 왼쪽/가운데/오른쪽에 두고 누름)
    q + Enter    → 끝내기 (안 누르면 --minutes 뒤 자동 종료)
결과: data/ear/<이름>.csv

★ 시작하고 처음 20초는 '원래 있던 기기'를 등록하는 시간이다. 20초 동안은 아무것도 켜지 말 것.
"""
import argparse
import asyncio
import csv
import glob
import hashlib
import os
import queue
import sys
import threading
import time

import serial

rows = queue.Queue()
stop = threading.Event()
T0 = time.time()


def now():
    return round(time.time() - T0, 2)


def read_serial(port):
    try:
        ser = serial.Serial(port, 115200, timeout=1)
    except serial.SerialException as e:
        print(f"[{port}] 열 수 없음: {e}")
        return
    print(f"[{port}] 연결됨")
    while not stop.is_set():
        line = ser.readline().decode(errors="ignore").strip()
        if not line:
            continue
        parts = line.split(",")
        if parts[0] == "S" and len(parts) == 7:
            _, board, _, dev, n, rssi, by = parts
            try:
                rows.put([now(), board, dev, int(n), int(rssi), int(by), ""])
            except ValueError:
                continue
        elif parts[0] in ("INFO", "READY"):
            print(f"[{port}] {line}")
            rows.put([now(), parts[1] if len(parts) > 1 else "?", "", 0, 0, 0, line])


def ble_thread():
    try:
        from bleak import BleakScanner
    except ImportError:
        print("[BLE] bleak가 없어 블루투스는 건너뜀 (pip install bleak)")
        return
    agg = {}
    lock = threading.Lock()

    def on_adv(device, adv):
        h = hashlib.sha1(("exam-guard" + device.address).encode()).hexdigest()[:8]
        md = adv.manufacturer_data or {}
        tag = ""
        if 0x004C in md:
            data = md[0x004C]
            tag = "apple07" if len(data) > 0 and data[0] == 0x07 else "apple"   # 0x07: 에어팟류 근접 신호
        with lock:
            a = agg.setdefault(h, [0, 0, tag])
            a[0] += 1
            a[1] += adv.rssi

    async def run():
        scanner = BleakScanner(on_adv)
        await scanner.start()
        print("[BLE] 블루투스 듣는 중")
        while not stop.is_set():
            await asyncio.sleep(1)
            with lock:
                snap = dict(agg)
                agg.clear()
            for h, (n, rs, tag) in snap.items():
                rows.put([now(), "BLE", h, n, int(rs / n), 0, tag])
        await scanner.stop()

    try:
        asyncio.run(run())
    except Exception as e:
        print(f"[BLE] 시작 실패: {e}  (sudo systemctl start bluetooth / bluetoothctl power on 확인)")


def writer(path, minutes):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "src", "dev", "count", "rssi", "bytes", "note"])
        end = T0 + minutes * 60
        while not stop.is_set():
            try:
                w.writerow(rows.get(timeout=0.5))
            except queue.Empty:
                pass
            if time.time() > end:
                print(f"\n{minutes}분 지나서 자동 종료합니다. Enter를 누르세요.")
                stop.set()
        while not rows.empty():
            w.writerow(rows.get())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session", help="예: s1_normal_1, s2_airpods_1, s3_camera_1, s4_position_1")
    ap.add_argument("--ports", nargs="*", default=None, help="기본: /dev/ttyUSB* 전부")
    ap.add_argument("--minutes", type=float, default=3)
    ap.add_argument("--no-ble", action="store_true")
    args = ap.parse_args()

    os.makedirs("data/ear", exist_ok=True)
    path = f"data/ear/{args.session}.csv"
    if os.path.exists(path):
        sys.exit(f"{path} 이 이미 있어요. 뒤 번호를 바꾸세요 (예: _2).")
    ports = args.ports or sorted(glob.glob("/dev/ttyUSB*"))
    if not ports:
        sys.exit("ESP32가 안 보여요. USB 선(데이터 되는 선)을 확인하고 ls /dev/ttyUSB* 로 확인하세요.")

    threads = [threading.Thread(target=read_serial, args=(p,), daemon=True) for p in ports]
    if not args.no_ble:
        threads.append(threading.Thread(target=ble_thread, daemon=True))
    threads.append(threading.Thread(target=writer, args=(path, args.minutes), daemon=True))
    for t in threads:
        t.start()

    print(f"\n기록 시작: {path}")
    print("처음 20초는 아무것도 켜지 마세요 (원래 있던 기기 등록).")
    print("Enter = 버튼 눌렀음 / L,C,R + Enter = 위치 / q + Enter = 끝\n")
    try:
        while not stop.is_set():
            cmd = input().strip().upper()
            if stop.is_set():
                break
            if cmd == "Q":
                break
            note = f"MARK {cmd}" if cmd in ("L", "C", "R") else "MARK"
            rows.put([now(), "MARK", "", 0, 0, 0, note])
            print(f"  {now():6.1f}초  {note}")
    except (KeyboardInterrupt, EOFError):
        pass
    stop.set()
    time.sleep(1.5)
    print(f"저장됨: {path}")


if __name__ == "__main__":
    main()
