"""🧠 LLM(llama-server) 응답 속도: 토큰/초, 첫 응답까지 시간, 함수 호출 1번 걸리는 시간

젯슨에서 LLM 서버를 켠 뒤:
    cd ~/exam_guard
    python3 bench/bench_llm.py            # 단서 문항 40개 + 말 명령 20개
결과: bench/llm_results.md
"""
import argparse
import json
import os
import random
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "brain"))
from fc_c_arduino_agent import SYSTEM_PROMPT, TOOLS  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--clues", type=int, default=40)
    ap.add_argument("--talk", type=int, default=20)
    a = ap.parse_args()

    items = [json.loads(l) for l in open(os.path.join(ROOT, "brain", "eval_set.jsonl"), encoding="utf-8") if l.strip()]
    random.seed(0)
    clues = [i["text"] for i in items if i["text"].startswith("[단서")]
    talk = [i["text"] for i in items if not i["text"].startswith("[단서")]
    tests = [("단서", t) for t in random.sample(clues, min(a.clues, len(clues)))] + \
            [("말 명령", t) for t in random.sample(talk, min(a.talk, len(talk)))]

    rows = []
    for i, (kind, text) in enumerate(tests, 1):
        body = {"messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}],
                "tools": TOOLS, "temperature": 0, "max_tokens": 256}
        t0 = time.time()
        d = requests.post(f"{a.url}/v1/chat/completions", json=body, timeout=120).json()
        sec = time.time() - t0
        tm = d.get("timings", {})
        u = d.get("usage", {})
        rows.append({"kind": kind, "sec": sec, "pp_n": tm.get("prompt_n", u.get("prompt_tokens", 0)),
                     "pp_ms": tm.get("prompt_ms", 0), "pp_tps": tm.get("prompt_per_second", 0),
                     "tg_n": tm.get("predicted_n", u.get("completion_tokens", 0)),
                     "tg_ms": tm.get("predicted_ms", 0), "tg_tps": tm.get("predicted_per_second", 0)})
        r = rows[-1]
        print(f"[{i:2d}/{len(tests)}] {kind:4s} {sec:.2f}s  입력 {r['pp_n']}토큰 {r['pp_tps']:.0f}t/s  출력 {r['tg_n']}토큰 {r['tg_tps']:.1f}t/s")

    def stat(sel, key):
        v = [r[key] for r in rows if sel(r) and r[key]]
        return (sum(v) / len(v)) if v else 0

    lines = ["# LLM 응답 속도 (exam-guard Qwen3 0.6B LoRA, GGUF Q8_0, llama-server, Jetson Orin Nano)", "",
             f"- 측정: {time.strftime('%Y-%m-%d %H:%M')}, 요청 {len(rows)}개 (temperature 0, 함수 10개 포함한 프롬프트)", "",
             "| 구분 | 요청 수 | 응답 시간 평균 (s) | 입력 토큰 | 입력 처리 (토큰/초) | 출력 토큰 | 출력 생성 (토큰/초) |",
             "|---|---|---|---|---|---|---|"]
    for name, sel in (("단서 한 줄", lambda r: r["kind"] == "단서"), ("말 명령", lambda r: r["kind"] == "말 명령"),
                      ("전체", lambda r: True)):
        n = sum(1 for r in rows if sel(r))
        lines.append(f"| {name} | {n} | {stat(sel, 'sec'):.2f} | {stat(sel, 'pp_n'):.0f} | {stat(sel, 'pp_tps'):.0f} | "
                     f"{stat(sel, 'tg_n'):.0f} | {stat(sel, 'tg_tps'):.1f} |")
    lines.append("")
    lines.append("- 입력 처리(prompt processing)는 함수 설명이 들어간 긴 프롬프트를 읽는 속도, 출력 생성은 함수 호출 JSON을 만드는 속도예요.")
    out = os.path.join(HERE, "llm_results.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
