"""🛡️ 시험 지킴이 본체: LLM 함수 10개 실행 + 안전장치 + 규칙 대체 + 보고서.

[단서] 처리 순서
  1) 규칙으로 '정답 예상'을 먼저 낸다 (검산용, LLM이 없을 때는 이것을 그대로 씀)
  2) LLM에 [단서]를 보내 함수 호출을 받는다
  3) 안전장치: 함수 이름이 단서용(alert_proctor/log_only)인가, 값 범위가 맞나, 좌석 번호가 단서와 같나
     → 하나라도 틀리면 LLM 답을 버리고 규칙 답을 쓴다
  4) 같은 좌석 중복 알림 막기: 이미 같은(또는 더 높은) 알림이 켜져 있으면 다시 켜지 않음,
     감독관이 확인한 좌석은 cooldown초 동안 같은 종류로 다시 켜지 않음(더 높은 단계는 켬),
     1분에 max_per_min개가 넘으면 나머지는 기록만
"""
import json
import os
import queue
import threading
import time

from .brain_live import TOOLS
from .rules import BOX_KIND, LCD_TEXT, LEVEL_KO, TYPE_KO, decide, parse_clue

LV = {"check": 1, "urgent": 2}
CLUE_FUNCS = ("alert_proctor", "log_only")
SCHEMA = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}


class ExamGuard:
    def __init__(self, clock, log, box, brain, fusion, ear=None, eye=None, seats=3,
                 cooldown=60.0, max_per_min=6, run_dir="runs"):
        self.clock, self.log, self.box, self.brain, self.fusion = clock, log, box, brain, fusion
        self.ear, self.eye = ear, eye
        self.seats = seats
        self.cooldown, self.max_per_min = cooldown, max_per_min
        self.run_dir = run_dir
        self.lock = threading.RLock()
        self.q = queue.Queue()
        self.state = "WAIT"
        self.cal_end = 0.0
        self.box.on_ack = self.on_ack
        self.funcs = {
            "start_exam": self.start_exam, "alert_proctor": self.alert_proctor, "log_only": self.log_only,
            "clear_alert": self.clear_alert, "clear_all": self.clear_all, "show_alerts": self.show_alerts,
            "build_seat_map": self.build_seat_map, "register_proctor_device": self.register_proctor_device,
            "make_exam_report": self.make_exam_report, "end_exam": self.end_exam,
        }
        self.reset_stats()

    def reset_stats(self):
        self.active = {}        # seat -> {"type", "level", "t", "id"}
        self.acked = {}         # seat -> {"type", "level", "until"}
        self.alerts = []        # 켜진 알림 기록
        self.logs = []          # 기록만 한 것
        self.blocked = []       # 안전장치가 막은 것
        self.clues = []         # 처리한 단서
        self.llm_sec = []
        self.n_llm = self.n_rule = self.n_reject = self.n_agree = self.n_compare = 0
        self.seat_map = None
        self.started_at = None

    # ================= 일 받기 (다른 실에서 불러도 됨) =================
    def submit_clue(self, line):
        self.q.put(("clue", line))

    def submit_command(self, text):
        self.q.put(("cmd", text))

    def worker(self):
        while True:
            kind, text = self.q.get()
            try:
                if kind == "clue":
                    self.process_clue(text)
                elif kind == "cmd":
                    self.process_command(text)
                elif kind == "call":
                    name, args = text
                    r = self.run_call(name, args, source="키보드")
                    self.log.say("결과", json.dumps(r, ensure_ascii=False))
            except Exception as e:  # 한 건이 잘못돼도 전체가 멈추지 않게
                self.log.say("오류", f"{type(e).__name__}: {e}")

    def tick(self):
        with self.lock:
            if self.state == "CAL" and self.clock.now() >= self.cal_end:
                self.state = "ON"
                self.box.send("STATE,ON")
                self.log.say("시험", "평소 모습 익히기 끝 → 감시 시작 (상자 초록불)")
                self.log.event("state", state="ON")

    # ================= 안전장치: 값 확인 =================
    def validate(self, name, args):
        """→ (True, 깨끗한 인자) 또는 (False, 이유)"""
        if name not in SCHEMA:
            return False, f"없는 함수 '{name}'"
        if not isinstance(args, dict) or "_bad_json" in args:
            return False, "인자가 올바른 JSON이 아님"
        props = SCHEMA[name].get("properties", {})
        clean = {}
        for key in SCHEMA[name].get("required", []):
            if key not in args:
                return False, f"'{key}' 값이 빠짐"
        for key, spec in props.items():
            if key not in args:
                continue
            v = args[key]
            if spec["type"] == "integer":
                try:
                    if isinstance(v, bool) or float(v) != int(float(v)):
                        raise ValueError
                    v = int(float(v))
                except (TypeError, ValueError):
                    return False, f"{key}={args[key]!r} 는 정수가 아님"
                lo, hi = spec.get("minimum"), spec.get("maximum")
                if (lo is not None and v < lo) or (hi is not None and v > hi):
                    return False, f"{key}={v} 는 범위({lo}~{hi}) 밖"
            elif spec["type"] == "string":
                v = str(v).strip().lower()
                if "enum" in spec and v not in spec["enum"]:
                    return False, f"{key}='{v}' 는 허용 값이 아님"
            clean[key] = v
        if "seat" in clean and self.state in ("CAL", "ON") and clean["seat"] > self.seats:
            return False, f"seat={clean['seat']} 는 이번 시험 좌석 수({self.seats})보다 큼"
        return True, clean

    def run_call(self, name, args, source="LLM", clue=None):
        ok, clean = self.validate(name, args)
        if not ok:
            self.blocked.append({"time": self.clock.hms(), "why": clean, "call": name, "args": args, "source": source})
            self.log.say("안전장치", f"{name}({args}) 막음: {clean}")
            self.log.event("blocked", call=name, args=args, why=clean, source=source)
            return {"ok": False, "error": clean}
        clean["_source"] = source
        if clue:
            clean["_clue"] = clue
        return self.funcs[name](**clean)

    # ================= [단서] 처리 =================
    def process_clue(self, line):
        info = parse_clue(line)
        if info is None:
            self.log.say("단서", f"형식이 이상해서 버림: {line}")
            return
        with self.lock:
            if self.state != "ON":
                self.log.say("단서", f"감시 중이 아니라 건너뜀 ({self.state}): {line}")
                return
        rule = decide(info["seat"], info["pose"], info["dur"], info["rf"], info["ble"], info["phone"])
        self.log.say("단서", line)
        res = self.brain.ask(line)
        source, decision, note = "규칙", rule, ""
        if res is not None:
            self.n_llm += 1
            self.llm_sec.append(res["sec"])
            got = res["calls"][0] if res["calls"] else None
            problem = None
            if got is not None:
                name, args = got
                if name not in CLUE_FUNCS:
                    problem = f"단서에 '{name}' 함수는 맞지 않음"
                else:
                    ok, clean = self.validate(name, args)
                    if not ok:
                        problem = clean
                    elif clean["seat"] != info["seat"]:
                        problem = f"좌석 {clean['seat']} ≠ 단서 좌석 {info['seat']}"
                    else:
                        got = (name, clean)
            self.n_compare += 1
            same = _same(got, rule)
            self.n_agree += same
            if problem:
                self.n_reject += 1
                note = f"LLM 답 거부({problem}) → 규칙 사용"
                self.blocked.append({"time": self.clock.hms(), "why": problem, "call": got, "source": "LLM"})
                self.log.event("llm_rejected", clue=line, got=str(got), why=problem)
            else:
                source, decision = "LLM", got
                note = f"{res['sec']:.2f}초" + ("" if same else f", 규칙과 다름(규칙: {_fmt(rule)})")
            self.log.say("두뇌", f"LLM → {_fmt(got)}  ({note})")
        else:
            self.n_rule += 1
        self.clues.append({"time": self.clock.hms(), "clue": line, "decision": _fmt(decision), "source": source,
                           "rule": _fmt(rule)})
        self.log.event("clue", clue=line, decision=_fmt(decision), source=source, rule=_fmt(rule),
                       llm_sec=res["sec"] if res else None)
        if decision is None:
            self.log.say(source, f"{info['seat']}번: 이상 없음")
            return
        name, args = decision
        self.run_call(name, dict(args), source=source, clue=line)

    # ================= 감독관 말 =================
    def process_command(self, text):
        if text.lstrip().startswith("[단서"):
            self.process_clue(text.strip())
            return
        res = self.brain.ask(text)
        if res is None:
            self.log.say("두뇌", "LLM 서버가 없어 말로 하는 명령은 못 알아들어요. '/help' 의 짧은 명령을 쓰세요.")
            return
        self.llm_sec.append(res["sec"])
        if not res["calls"]:
            self.log.say("두뇌", f"{res['content'] or '(답 없음)'}  ({res['sec']:.2f}초)")
            return
        for name, args in res["calls"][:3]:
            self.log.say("두뇌", f"→ {name}({json.dumps(args, ensure_ascii=False)})  ({res['sec']:.2f}초)")
            r = self.run_call(name, args, source="감독관 말")
            self.log.say("결과", json.dumps(r, ensure_ascii=False))

    # ================= 함수 10개 =================
    def start_exam(self, seats, _source="", **_):
        with self.lock:
            self.reset_stats()
            self.seats = seats
            self.started_at = time.strftime("%Y-%m-%d ") + self.clock.hms()
            self.fusion.set_seats(seats)
            wait = 0.0
            if self.ear is not None:
                self.ear.restart_learning()
                wait = max(wait, self.ear.learn_sec)
            if self.eye is not None:
                self.eye.restart(seats)
                wait = max(wait, getattr(getattr(self.eye, "judge", None), "calib_sec", 30.0))
            self.cal_end = self.clock.now() + wait
            self.state = "CAL"
            self.box.send(f"START,{seats}")
            self.box.send("STATE,CAL")
            self.log.event("start_exam", seats=seats, source=_source)
            self.log.say("시험", f"{seats}명 시험 시작. {wait:.0f}초 동안 평소 모습·원래 있던 기기를 익혀요 (상자 파란불). "
                               "이때는 아무것도 켜지 말고 평소처럼 앉아 있기!")
            return {"ok": True, "seats": seats, "calibration_sec": wait}

    def alert_proctor(self, seat, type, level, _source="", _clue=None, **_):
        with self.lock:
            now = self.clock.now()
            lcd = f"SEAT {seat} {LCD_TEXT[type]}"
            rec = {"time": self.clock.hms(), "t": now, "seat": seat, "type": type, "level": level,
                   "source": _source, "clue": _clue, "ack": None}
            why = None
            a = self.active.get(seat)
            k = self.acked.get(seat)
            recent = [x for x in self.alerts if x["t"] >= now - 60]
            if a and type in a["types"] and LV[level] <= LV[a["types"][type]]:
                why = "이미 같은 알림이 켜져 있음"
            elif a and LV[level] < LV[a["level"]]:
                why = f"더 급한 알림({TYPE_KO[a['type']]}, {LEVEL_KO[a['level']]})이 이미 켜져 있음"
            elif k and now < k["until"] and k["type"] == type and LV[level] <= LV[k["level"]]:
                why = f"감독관이 방금 확인한 좌석 ({k['until'] - now:.0f}초 동안 같은 알림 안 켬)"
            elif len(recent) >= self.max_per_min:
                why = f"1분에 알림 {self.max_per_min}개 넘음"
            if why:
                rec["blocked"] = why
                self.blocked.append({"time": rec["time"], "why": why, "call": "alert_proctor",
                                     "args": {"seat": seat, "type": type, "level": level}, "source": _source})
                self.log.say("안전장치", f"{seat}번 {TYPE_KO[type]} 알림 다시 안 켬: {why}")
                self.log.event("alert_suppressed", seat=seat, type=type, level=level, why=why)
                return {"ok": True, "lcd": lcd, "note": why}
            types = dict(a["types"]) if a else {}
            types[type] = level
            self.active[seat] = {"type": type, "level": level, "types": types, "t": a["t"] if a else now,
                                 "rec": rec, "recs": (a["recs"] if a else []) + [rec]}
            self.alerts.append(rec)
            self.box.send(f"ALERT,{seat},{BOX_KIND[type]},{'U' if level == 'urgent' else 'C'}")
            led = "" if seat <= 8 else " (LED는 1~8번만, LCD로만 표시)"
            self.log.say("알림", f"🔔 {seat}번 {TYPE_KO[type]} — {LEVEL_KO[level]}  [{_source}]{led}")
            self.log.event("alert", seat=seat, type=type, level=level, source=_source, clue=_clue)
            return {"ok": True, "lcd": lcd}

    def log_only(self, seat, type, _source="", _clue=None, **_):
        with self.lock:
            self.logs.append({"time": self.clock.hms(), "seat": seat, "type": type, "source": _source, "clue": _clue})
            self.log.say("기록", f"{seat}번 {TYPE_KO[type]} 약한 단서 — 알리지 않고 기록만  [{_source}]")
            self.log.event("log_only", seat=seat, type=type, source=_source, clue=_clue)
            return {"ok": True}

    def _acknowledge(self, seat, how):
        a = self.active.pop(seat, None)
        if a:
            for r in a["recs"]:
                r["ack"] = self.clock.hms()
                r["ack_sec"] = round(self.clock.now() - r["t"], 1)
                r["ack_how"] = how
            self.acked[seat] = {"type": a["type"], "level": a["level"], "until": self.clock.now() + self.cooldown}
        return a

    def on_ack(self, seat):
        """알림 상자 버튼 (상자는 이미 그 좌석 불을 껐다)."""
        with self.lock:
            a = self._acknowledge(seat, "버튼")
            self.log.event("ack", seat=seat, how="button", had_alert=bool(a))
            if a:
                self.log.say("감독관", f"{seat}번 확인함 (버튼, 첫 알림 뒤 {a['recs'][0]['ack_sec']}초)")

    def clear_alert(self, seat, _source="", **_):
        with self.lock:
            a = self._acknowledge(seat, _source or "말")
            self.box.send(f"CLEAR,{seat}")
            self.log.event("clear_alert", seat=seat, source=_source)
            return {"ok": True, "seat": seat, "was_on": bool(a)}

    def clear_all(self, _source="", **_):
        with self.lock:
            for s in list(self.active):
                self._acknowledge(s, _source or "전체 해제")
            self.box.send("CLEARALL")
            self.log.event("clear_all", source=_source)
            return {"ok": True}

    def show_alerts(self, _source="", **_):
        with self.lock:
            self.box.send("SHOW")
            lst = [{"seat": s, "type": a["type"], "level": a["level"]} for s, a in sorted(self.active.items())]
            if lst:
                for x in lst:
                    self.log.say("알림 목록", f"{x['seat']}번 {TYPE_KO[x['type']]} ({LEVEL_KO[x['level']]})")
            else:
                self.log.say("알림 목록", "켜진 알림 없음")
            return {"ok": True, "alerts": lst}

    def build_seat_map(self, rows, cols, _source="", **_):
        with self.lock:
            self.seat_map = (rows, cols)
            n = 1
            self.log.say("좌석", f"{rows}줄 × {cols}칸 (앞에서 본 모습)")
            for r in range(rows):
                self.log.say("좌석", "  " + " ".join(f"[{n + c:2d}]" for c in range(cols)))
                n += cols
            self.log.event("build_seat_map", rows=rows, cols=cols)
            return {"ok": True, "rows": rows, "cols": cols, "seats": rows * cols}

    def register_proctor_device(self, _source="", **_):
        if self.ear is None:
            return {"ok": False, "error": "귀(전파 감지)가 꺼져 있음"}
        w, b = self.ear.register_recent(30)
        self.box.send("MSG,PROCTOR DEV OK")
        self.log.say("귀", f"최근 30초에 들린 기기를 감독관 편으로 등록: Wi-Fi {w}개, 블루투스 {b}개")
        self.log.event("register_proctor_device", wifi=w, ble=b)
        return {"ok": True, "wifi": w, "ble": b}

    def make_exam_report(self, _source="", **_):
        with self.lock:
            path = write_report(self)
            self.log.say("보고서", f"저장: {path}")
            return {"ok": True, "path": path}

    def end_exam(self, _source="", **_):
        with self.lock:
            self.state = "END"
            self.active.clear()                 # 확인 안 된 알림은 '확인' 칸이 '-'로 남는다
            self.box.send("END")
            self.log.event("end_exam")
            path = write_report(self)
            self.log.say("시험", f"시험 종료. 알림을 모두 껐어요. 보고서: {path}")
            return {"ok": True, "report": path}


def _fmt(d):
    if d is None:
        return "이상 없음"
    name, args = d
    args = {k: v for k, v in args.items() if not k.startswith("_")}
    return f"{name}({', '.join(f'{k}={v}' for k, v in args.items())})"


def _same(a, b):
    if a is None or b is None:
        return a is None and b is None
    if a[0] != b[0]:
        return False
    ka = {k: (str(v).lower() if isinstance(v, str) else v) for k, v in a[1].items() if not k.startswith("_")}
    kb = {k: (str(v).lower() if isinstance(v, str) else v) for k, v in b[1].items() if not k.startswith("_")}
    return ka == kb


def write_report(g):
    os.makedirs(g.run_dir, exist_ok=True)
    path = os.path.join(g.run_dir, "report.md")
    L = ["# 시험 지킴이 시험 보고서", "",
         f"- 시작: {g.started_at or '-'}  / 보고서 만든 때: {g.clock.hms()}",
         f"- 좌석 수: {g.seats}", "",
         "> 이 보고서는 '의심 단서' 기록입니다. 부정행위 여부의 판단과 조치는 감독관이 합니다.", "",
         "## 요약", "",
         "| 항목 | 값 |", "|---|---|",
         f"| 처리한 단서 | {len(g.clues)}개 |",
         f"| 켜진 알림 | {len(g.alerts)}개 (빨리 확인 {sum(a['level'] == 'urgent' for a in g.alerts)}, "
         f"확인 필요 {sum(a['level'] == 'check' for a in g.alerts)}) |",
         f"| 기록만 한 약한 단서 | {len(g.logs)}개 |",
         f"| 안전장치가 막은 것 | {len(g.blocked)}개 |",
         f"| LLM이 판단 | {g.n_llm}개 (평균 {_avg(g.llm_sec)}, 가장 느림 {max(g.llm_sec):.2f}초) |"
         if g.llm_sec else f"| LLM이 판단 | {g.n_llm}개 |",
         f"| 규칙이 대신 판단 (LLM 없음) | {g.n_rule}개 |",
         f"| LLM 답 거부 → 규칙 사용 | {g.n_reject}개 |",
         f"| LLM과 규칙이 같은 답 | {g.n_agree}/{g.n_compare}"
         + (f" = {g.n_agree / g.n_compare * 100:.0f}%" if g.n_compare else "") + " |"]
    acks = [a for a in g.alerts if a.get("ack_sec") is not None and a.get("ack_how") != "전체 해제"]
    if acks:
        L.append(f"| 감독관 확인까지 평균 | {sum(a['ack_sec'] for a in acks) / len(acks):.1f}초 ({len(acks)}건) |")
    L.append(f"| 확인 안 된 채 끝난 알림 | {sum(1 for a in g.alerts if not a.get('ack'))}개 |")
    L += ["", "## 알림", "", "| 시각 | 좌석 | 종류 | 단계 | 누가 판단 | 확인 |", "|---|---|---|---|---|---|"]
    for a in g.alerts:
        ack = f"{a['ack']} ({a.get('ack_how', '')}, {a.get('ack_sec')}초)" if a.get("ack") else "-"
        L.append(f"| {a['time']} | {a['seat']} | {TYPE_KO[a['type']]} | {LEVEL_KO[a['level']]} | {a['source']} | {ack} |")
    L += ["", "## 기록만 한 약한 단서", "", "| 시각 | 좌석 | 종류 |", "|---|---|---|"]
    L += [f"| {x['time']} | {x['seat']} | {TYPE_KO[x['type']]} |" for x in g.logs]
    L += ["", "## 안전장치가 막은 것", "", "| 시각 | 이유 | 내용 |", "|---|---|---|"]
    L += [f"| {x['time']} | {x['why']} | {x.get('call')} {x.get('args', '')} |" for x in g.blocked]
    L += ["", "## 단서 전체", "", "| 시각 | 단서 | 판단 | 누가 |", "|---|---|---|---|"]
    L += [f"| {c['time']} | `{c['clue']}` | {c['decision']} | {c['source']} |" for c in g.clues]
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return path


def _avg(xs):
    return f"{sum(xs) / len(xs):.2f}초" if xs else "-"
