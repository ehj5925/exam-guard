"""👂 귀 기준값 정하기와 채점.

사용법:  python3 analyze_ear.py
입력:   data/ear/s1_*.csv (평소), s2_*.csv (에어팟), s3_*.csv (몰래카메라), s4_*.csv (위치)
결과:   화면 요약 + data/ear/summary.txt + models/ear_threshold.json + data/ear/plot_<이름>.png

판단 방법 (딥러닝이 아니라 '기준값'을 배우는 것):
  1) 처음 20초 동안 보인 기기 = 원래 있던 기기 → 제외 (시험 시작 때 등록하는 것과 같다)
  2) 평소(s1, s2) 기록에서 '새 기기'가 1초에 보낸 신호 수의 평균 + 3×표준편차 = 기준값
  3) 새 기기가 기준값보다 많이 보내면 → "BURST (신호 폭발)"
  4) 왼쪽(L)·오른쪽(R) 보드 중 어디서 더 세게 들렸는지로 위치를 정한다
"""
import argparse
import csv
import glob
import json
import os
from collections import defaultdict

import numpy as np

LEARN_SEC = 20


def load(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def per_second(rows):
    """Wi-Fi: {초: {기기: {"n": 신호 수(L,R 중 큰 값), "L": dBm, "R": dBm}}}, 원래 있던 기기 목록"""
    known = {r["dev"] for r in rows if r["src"] in ("L", "R") and r["dev"] and float(r["t"]) < LEARN_SEC}
    sec = defaultdict(lambda: defaultdict(lambda: {"n": 0, "L": None, "R": None}))
    for r in rows:
        if r["src"] not in ("L", "R") or not r["dev"] or r["dev"] in known:
            continue
        s = int(float(r["t"]))
        if s < LEARN_SEC:
            continue
        d = sec[s][r["dev"]]
        d["n"] = max(d["n"], int(r["count"]))
        d[r["src"]] = int(r["rssi"])
    return sec, known


def series(sec, t_end):
    xs = list(range(LEARN_SEC, int(t_end) + 1))
    return xs, [max((d["n"] for d in sec.get(s, {}).values()), default=0) for s in xs]


def events(sec, thr, t_end, merge=3):
    """기준값을 넘은 순간들을 하나의 사건으로 묶는다. → [(시작, 끝, 기기, 평균L, 평균R)]"""
    hits = []
    for s in range(LEARN_SEC, int(t_end) + 1):
        for dev, d in sec.get(s, {}).items():
            if d["n"] > thr:
                hits.append((s, dev, d))
    out = []
    for s, dev, d in sorted(hits, key=lambda x: x[0]):
        if out and s - out[-1]["end"] <= merge:
            e = out[-1]
            e["end"] = s
        else:
            e = {"start": s, "end": s, "devs": set(), "L": [], "R": []}
            out.append(e)
        e["devs"].add(dev)
        if d["L"] is not None:
            e["L"].append(d["L"])
        if d["R"] is not None:
            e["R"].append(d["R"])
    return out


def side_of(e, margin=4):
    if not e["L"] and not e["R"]:
        return "?"
    l = np.mean(e["L"]) if e["L"] else -100
    r = np.mean(e["R"]) if e["R"] else -100
    if l - r > margin:
        return "L"
    if r - l > margin:
        return "R"
    return "C"


def marks(rows):
    out = []
    for r in rows:
        if r["src"] == "MARK":
            parts = r["note"].split()
            out.append((float(r["t"]), parts[1] if len(parts) > 1 else ""))
    return out


def ble_new(rows, min_ads=3, min_rssi=-75):
    known = {r["dev"] for r in rows if r["src"] == "BLE" and float(r["t"]) < LEARN_SEC}
    agg = defaultdict(lambda: {"n": 0, "rssi": [], "first": None, "tag": ""})
    for r in rows:
        if r["src"] != "BLE" or r["dev"] in known or float(r["t"]) < LEARN_SEC:
            continue
        a = agg[r["dev"]]
        a["n"] += int(r["count"])
        a["rssi"].append(int(r["rssi"]))
        a["first"] = a["first"] if a["first"] is not None else float(r["t"])
        a["tag"] = a["tag"] or r["note"]
    return {d: a for d, a in agg.items() if a["n"] >= min_ads and np.mean(a["rssi"]) >= min_rssi}


def plot(name, xs, ys, thr, ms, evs):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    plt.figure(figsize=(10, 3.2))
    plt.plot(xs, ys, lw=1.2, label="new-device packets per sec")
    plt.axhline(thr, color="red", ls="--", lw=1, label=f"threshold {thr:.0f}")
    for t, lab in ms:
        plt.axvline(t, color="green", lw=1, alpha=0.6)
    for e in evs:
        plt.axvspan(e["start"], e["end"] + 1, color="orange", alpha=0.25)
    plt.title(name)
    plt.xlabel("sec")
    plt.legend(loc="upper right", fontsize=8)
    plt.tight_layout()
    plt.savefig(f"data/ear/plot_{name}.png", dpi=110)
    plt.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=float, default=3.0, help="기준값 = 평균 + k × 표준편차")
    ap.add_argument("--floor", type=float, default=5.0, help="기준값의 최솟값")
    args = ap.parse_args()

    files = sorted(glob.glob("data/ear/s*_*.csv"))
    if not files:
        raise SystemExit("data/ear/ 에 기록이 없어요. 먼저 ear_logger.py로 기록하세요.")
    data = {os.path.splitext(os.path.basename(p))[0]: load(p) for p in files}

    # 1) 기준값: 평소(s1)와 에어팟(s2) 기록의 Wi-Fi
    base = []
    for name, rows in data.items():
        if name.startswith(("s1", "s2")) and rows:
            sec, _ = per_second(rows)
            base += series(sec, float(rows[-1]["t"]))[1]
    if not base:
        raise SystemExit("평소 기록(s1_...)이 없어서 기준값을 못 정해요.")
    thr = max(args.floor, float(np.mean(base) + args.k * np.std(base)))
    lines = [f"기준값: 새 기기가 1초에 {thr:.1f}개 넘게 보내면 BURST  (평소 평균 {np.mean(base):.2f}, 표준편차 {np.std(base):.2f})"]

    caught = total_marks = 0
    fa_events = fa_minutes = 0
    side_ok = side_total = 0
    for name, rows in data.items():
        if not rows:
            continue
        t_end = float(rows[-1]["t"])
        sec, known = per_second(rows)
        evs = events(sec, thr, t_end)
        ms = marks(rows)
        xs, ys = series(sec, t_end)
        plot(name, xs, ys, thr, ms, evs)
        lines.append(f"\n[{name}] {t_end:.0f}초, 원래 있던 Wi-Fi 기기 {len(known)}개, BURST {len(evs)}번")

        if name.startswith(("s1", "s2")):
            fa_events += len(evs)
            fa_minutes += max(t_end - LEARN_SEC, 0) / 60
        if name.startswith(("s3", "s4")):
            for t, lab in ms:
                hit = next((e for e in evs if t - 1 <= e["start"] <= t + 12), None)
                total_marks += 1
                caught += hit is not None
                msg = f"  {t:6.1f}초 버튼 → " + (f"{hit['start'] - t:+.0f}초에 잡음" if hit else "못 잡음")
                if name.startswith("s4") and lab in ("L", "C", "R"):
                    side_total += 1
                    got = side_of(hit) if hit else "?"
                    side_ok += got == lab
                    msg += f"  위치 정답 {lab} / 판단 {got}"
                lines.append(msg)
        if name.startswith("s2"):
            nb = ble_new(rows)
            if nb:
                for d, a in nb.items():
                    lines.append(f"  새 블루투스 기기 {d}: {a['first']:.0f}초에 처음, 신호 {a['n']}번, "
                                 f"평균 {np.mean(a['rssi']):.0f}dBm {a['tag']}")
            else:
                lines.append("  새 블루투스 기기를 못 찾음 (에어팟 케이스를 열거나 귀에 꽂았는지, Jetson 블루투스가 켜졌는지 확인)")

    lines.append("\n===== 채점 =====")
    if total_marks:
        lines.append(f"몰래카메라 탐지율: {caught}/{total_marks} = {caught / total_marks * 100:.0f}%")
    if fa_minutes:
        lines.append(f"평소인데 잘못 울림: {fa_events}번 / {fa_minutes:.1f}분 = 10분당 {fa_events / fa_minutes * 10:.1f}번")
    if side_total:
        lines.append(f"위치(왼·가운데·오른) 맞힘: {side_ok}/{side_total} = {side_ok / side_total * 100:.0f}%")

    text = "\n".join(lines)
    print(text)
    os.makedirs("models", exist_ok=True)
    open("data/ear/summary.txt", "w", encoding="utf-8").write(text + "\n")
    json.dump({"burst_threshold": thr, "learn_sec": LEARN_SEC, "side_margin_db": 4}, open("models/ear_threshold.json", "w"), indent=1)
    print("\n저장: data/ear/summary.txt, models/ear_threshold.json, data/ear/plot_*.png")


if __name__ == "__main__":
    main()
