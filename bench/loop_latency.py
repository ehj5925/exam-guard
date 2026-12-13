"""⏱️ 전체 루프 응답 시간: runs/*/events.jsonl에서 '단서 → 알림'과 'Wi-Fi 폭발 → 알림' 시간을 계산

    cd ~/exam_guard
    python3 bench/loop_latency.py            # runs/ 아래 전부
결과: bench/loop_results.md

- 자세 단서: 단서 줄의 자세 지속 시간(예: DOWN(5.3s)) = 행동을 시작한 뒤 단서가 만들어질 때까지
            + 단서 → 상자 알림까지(LLM 판단 + 명령 전송)
- 전파 단서: Wi-Fi 폭발을 들은 순간 → 상자 알림까지 (같은 좌석 단서를 3초 모으는 시간 포함)
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "runs", "*", "events.jsonl")))
    pose_rows, burst_rows, llm = [], [], []
    for f in files:
        ev = [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]
        if any(e.get("kind") == "start_exam" and "demo" in json.dumps(e) for e in ev):
            pass
        bursts = [e for e in ev if e.get("kind") == "burst"]
        clue_t = {}
        for e in ev:
            if e.get("kind") == "clue":
                clue_t[e["clue"]] = e["t"]
                if e.get("llm_sec"):
                    llm.append(e["llm_sec"])
        for e in ev:
            if e.get("kind") != "alert" or e.get("clue") not in clue_t:
                continue
            c = e["clue"]
            dt = e["t"] - clue_t[c]
            m = re.search(r"pose=(HEAD|DOWN|SIDE)\(([\d.]+)s\)", c)
            if m:
                pose_rows.append((os.path.basename(os.path.dirname(f)), c, float(m.group(2)), dt))
            if "rf=BURST" in c:
                before = [b for b in bursts if b["t"] <= clue_t[c]]
                if before:
                    burst_rows.append((os.path.basename(os.path.dirname(f)), c, e["t"] - before[-1]["t"]))

    avg = lambda v: sum(v) / len(v) if v else 0
    L = ["# 전체 루프 응답 시간 (센서 → 전문가 모델 → LLM → 알림 상자)", "",
         f"- 대상: runs/ 아래 기록 {len(files)}개", ""]
    L += ["## 자세 단서", "", "| 기록 | 단서 | 자세 시작→단서 (s) | 단서→알림 (s) | 합계 (s) |", "|---|---|---|---|---|"]
    for r in pose_rows:
        L.append(f"| {r[0]} | `{r[1]}` | {r[2]:.1f} | {r[3]:.2f} | {r[2] + r[3]:.1f} |")
    L += ["", f"평균: 자세 시작→단서 {avg([r[2] for r in pose_rows]):.1f}s, 단서→알림 {avg([r[3] for r in pose_rows]):.2f}s ({len(pose_rows)}건)", ""]
    L += ["## 전파(Wi-Fi 폭발) 단서", "", "| 기록 | 단서 | 폭발 감지→알림 (s) |", "|---|---|---|"]
    for r in burst_rows:
        L.append(f"| {r[0]} | `{r[1]}` | {r[2]:.2f} |")
    L += ["", f"평균: {avg([r[2] for r in burst_rows]):.2f}s ({len(burst_rows)}건)", "",
          f"LLM 판단 시간(단서 1개): 평균 {avg(llm):.2f}s, 최대 {max(llm) if llm else 0:.2f}s ({len(llm)}건)", "",
          "- 자세는 3초(옆 보기 2초) 이상 이어져야 단서가 되고, 같은 좌석의 다른 단서를 3초 더 모은 뒤 LLM에 보내요 (오검출을 줄이려는 설계)."]
    out = os.path.join(HERE, "loop_results.md")
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
