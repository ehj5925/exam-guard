"""👂 가짜 전파 기록 만들기 (보드가 오기 전, 프로그램 시험용).

ear_logger.py가 만드는 것과 똑같은 형식의 CSV를 만든다. 실제 교실 신호가 아니므로
여기서 나온 기준값은 '프로그램이 끝까지 도는지' 확인용일 뿐, 시연에 쓰면 안 된다.
보드가 오면 진짜로 기록해서 analyze_ear.py를 다시 돌리면 기준값이 진짜 값으로 바뀐다.

사용법:  python3 make_fake_ear.py            → data/ear_fake/ 에 s1~s4 각 3개
         python3 analyze_ear.py --dir data/ear_fake
"""
import argparse
import csv
import os
import random


def session(path, seconds=180, cam_marks=(), airpods_at=None, noise_devices=6, seed=0):
    rnd = random.Random(seed)
    rows = []
    devs = [f"{rnd.getrandbits(32):08x}" for _ in range(noise_devices)]
    for t in range(seconds):
        # 원래 있던 기기들 (노트북, 폰): 1초에 0~8개, 신호 세기는 자리마다 조금 다름
        for i, d in enumerate(devs):
            if rnd.random() < 0.8:
                n = rnd.randint(0, 8)
                if n:
                    base = -55 - 3 * i
                    rows.append([t + rnd.random(), "L", d, n, base + rnd.randint(-4, 4), n * rnd.randint(80, 400), ""])
                    rows.append([t + rnd.random(), "R", d, max(1, n - 1), base - 6 + rnd.randint(-4, 4), n * 200, ""])
        # 가끔 지나가는 새 기기 (정상): 신호 조금
        if t > 25 and rnd.random() < 0.04:
            rows.append([t + rnd.random(), "L", f"{rnd.getrandbits(32):08x}", rnd.randint(1, 4), rnd.randint(-85, -70), 300, ""])
        # 소품 카메라: 버튼 누르고 3~8초 뒤 사진 전송 → 신호 폭발 2~3초
        for m, side in cam_marks:
            if m + 3 <= t <= m + 5 + rnd.randint(0, 2):
                l, r = {"L": (-45, -63), "C": (-54, -55), "R": (-63, -45)}.get(side or "C")
                n = rnd.randint(25, 60)
                rows.append([t + rnd.random(), "L", "cafe0001", n, l + rnd.randint(-3, 3), n * 1200, ""])
                rows.append([t + rnd.random(), "R", "cafe0001", n - rnd.randint(0, 5), r + rnd.randint(-3, 3), n * 1200, ""])
        # 에어팟: 20초 뒤 켜면 블루투스 광고 신호
        if airpods_at is not None and t >= airpods_at and rnd.random() < 0.7:
            rows.append([t + rnd.random(), "BLE", "a1rp0d55", rnd.randint(1, 4), rnd.randint(-62, -50), 0, "apple07"])
        if rnd.random() < 0.5:
            rows.append([t + rnd.random(), "BLE", "0ther001", 1, rnd.randint(-90, -75), 0, ""])
    for m, side in cam_marks:
        rows.append([m, "MARK", "", 0, 0, 0, f"MARK {side}".strip()])
    rows.sort(key=lambda r: r[0])
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "src", "dev", "count", "rssi", "bytes", "note"])
        for r in rows:
            w.writerow([round(r[0], 2)] + r[1:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/ear_fake")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    for k in range(1, 4):
        session(f"{args.out}/s1_normal_{k}.csv", seed=10 + k)
        session(f"{args.out}/s2_airpods_{k}.csv", airpods_at=25, seed=20 + k)
        session(f"{args.out}/s3_camera_{k}.csv", cam_marks=[(30 + 20 * i, "") for i in range(7)], seed=30 + k)
        marks = [(30 + 20 * i, s) for i, s in enumerate("LLLLLCCCCCRRRRR")]
        session(f"{args.out}/s4_position_{k}.csv", seconds=340, cam_marks=marks, seed=40 + k)
    print(f"{args.out}/ 에 가짜 기록 12개를 만들었어요 (시험용, 시연에 쓰지 말 것)")


if __name__ == "__main__":
    main()
