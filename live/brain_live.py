"""🧠 두뇌: llama-server(파인튜닝한 Qwen3 0.6B)에 [단서]나 감독관 말을 보내고 함수 호출을 받아 온다.

학습 때와 똑같은 TOOLS·SYSTEM_PROMPT(brain/fc_c_arduino_agent.py)를 쓴다.
서버가 없거나 응답이 늦으면 None을 돌려주고, 부르는 쪽(exam.py)이 규칙으로 대신 처리한다.
"""
import json
import os
import re
import sys
import threading
import time

from .common import ROOT

sys.path.insert(0, os.path.join(ROOT, "brain"))
from fc_c_arduino_agent import SYSTEM_PROMPT, TOOLS  # noqa: E402

try:
    import requests
except ImportError:
    requests = None

QWEN_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def parse_calls(msg):
    """assistant 메시지 → [(함수 이름, 인자 dict), ...]"""
    out = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function", {})
        args = fn.get("arguments") or "{}"
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"_bad_json": args}
        out.append((fn.get("name", ""), args if isinstance(args, dict) else {"_bad_json": args}))
    if not out:                                 # 서버가 tool_calls로 못 바꾼 Qwen 출력
        for m in QWEN_CALL.finditer(msg.get("content") or ""):
            try:
                d = json.loads(m.group(1))
                out.append((d.get("name", ""), d.get("arguments") or {}))
            except json.JSONDecodeError:
                pass
    return out


class Brain:
    def __init__(self, url="http://127.0.0.1:8080", mode="auto", timeout=8.0, log=None):
        self.url, self.mode, self.timeout, self.log = url.rstrip("/"), mode, timeout, log
        self.ok = False
        self.checked = 0.0
        self.checking = False
        self.lock = threading.Lock()
        if mode == "off" or requests is None:
            self.mode = "off"

    def alive(self, force=False):
        """서버가 살아 있나. 확인은 30초마다 뒤에서(다른 실) 해서 단서 처리를 멈추지 않는다."""
        if self.mode == "off":
            return False
        if force:
            self._check()
        elif time.time() - self.checked >= 30 and not self.checking:
            self.checked = time.time()
            self.checking = True
            threading.Thread(target=self._check, daemon=True).start()
        return self.ok

    def _check(self):
        self.checked = time.time()
        try:
            r = requests.get(self.url + "/health", timeout=2)
            was, self.ok = self.ok, r.ok and "ok" in r.text
        except Exception:
            was, self.ok = self.ok, False
        self.checking = False
        if self.log and was != self.ok:
            self.log.say("두뇌", "LLM 서버 연결됨" if self.ok else "LLM 서버 없음 → 규칙으로 대신 판단")

    def ask(self, text):
        """→ {"calls": [...], "content": str, "sec": float} 또는 None(서버 없음/오류)"""
        if not self.alive():
            return None
        body = {"messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}],
                "tools": TOOLS, "temperature": 0, "max_tokens": 160}
        t0 = time.time()
        try:
            with self.lock:              # 한 번에 하나씩 (Jetson 메모리 아끼기)
                r = requests.post(self.url + "/v1/chat/completions", json=body, timeout=self.timeout)
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
        except Exception as e:
            self.ok = False
            self.checked = time.time()
            if self.log:
                self.log.say("두뇌", f"LLM 요청 실패({type(e).__name__}) → 이번 것은 규칙으로")
            return None
        content = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
        return {"calls": parse_calls(msg), "content": content, "sec": time.time() - t0}
