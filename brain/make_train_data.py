"""🧠 시험 지킴이 학습 데이터(train.jsonl)와 채점 문제(eval_set.jsonl) 만들기.

수업 Lab.3의 make_train_data.py와 사용법·파일 형식이 같다. 그래서 수업 노트북(Finetune_Colab.ipynb)을 그대로 쓴다.

    python3 make_train_data.py                  # train.jsonl 1500개 (eval_set.jsonl과 같은 문장은 자동 제외)
    python3 make_train_data.py --seed 3456      # 내 번호로 다른 예문
    python3 make_train_data.py --make-eval      # eval_set.jsonl 180문항 새로 만들기 (보통은 안 해도 됨)

예문 종류 (학습):
    [단서] 판단 60% / 감독관 명령 22% / 함수 없는 말 13% / 범위 밖 값 5%
채점 문제는 학습에 없는 '다른 말투'를 섞어서 만든다 (외운 게 아니라 이해했는지 보려고).
"""
import argparse
import json
import random

from fc_c_arduino_agent import SYSTEM_PROMPT

# 눈(카메라)이 알려 주는 자세 4가지: HEAD(안경 다리·귀 쪽 손), DOWN(책상 아래), SIDE(옆 보기), NONE
POSES = ["HEAD", "DOWN", "SIDE"]
TYPE_KO = {"smart_glasses": "스마트 글래스", "earphone": "이어폰", "phone": "휴대폰", "looking": "옆 사람 보기",
           "hidden_camera": "숨긴 카메라"}
LCD = {"smart_glasses": "GLASSES?", "earphone": "EARPHONE?", "phone": "PHONE?", "looking": "LOOKING?",
       "hidden_camera": "HIDDENCAM?"}

# ---------------- 말투 재료 (학습용 / 채점용을 나눔) ----------------
POOLS = {
    "train": {
        "start": ["시험 시작해 {n}명", "{n}명 시험 시작", "지금부터 시험이야, 응시자 {n}명", "시험 시작! 좌석 {n}개",
                  "{n}명 응시, 감독 시작해줘", "응시 인원 {n}명으로 시작", "시험 시작할게. {n}명이야", "start exam with {n} seats"],
        "clear": ["{s}번 확인했어, 내려", "{s}번 괜찮아", "{s}번 알림 꺼", "{s}번 자리 해제", "{s}번 좌석 문제없음",
                  "{s}번 오탐이야", "{s}번 꺼줘", "{s}번 확인 완료", "{s}번 좌석 알림 해제해 줘", "clear seat {s}"],
        "clear_all": ["알림 전부 꺼", "다 해제해", "모든 알림 지워", "전체 초기화", "알림 다 꺼줘", "켜진 거 전부 해제"],
        "show": ["지금 알림 뭐 있어?", "의심 좌석 보여줘", "알림 목록", "켜진 알림 다시 보여줘", "어디 어디 걸렸어?",
                 "현재 알림 보여줘"],
        "map": ["좌석 {r}줄 {c}칸", "배치도 {r}행 {c}열로", "{r}줄에 {c}명씩 앉아", "자리 배치 {r}x{c}",
                "좌석은 {r}줄, 한 줄에 {c}자리", "배치 {r}행 {c}열 설정"],
        "register": ["내 폰 등록해", "감독관 폰 등록", "이 휴대폰은 감독관 거야, 빼줘", "내 기기 제외해줘",
                     "감독관 기기 등록해 줘", "내 핸드폰은 우리 편으로 등록"],
        "report": ["보고서 만들어", "시험 보고서 작성해줘", "오늘 기록 정리해줘", "결과 보고서", "감독 보고서 뽑아줘"],
        "end": ["시험 끝", "시험 종료해", "이제 끝났어, 종료", "감독 종료", "시험 마칠게"],
        "manual": ["{s}번 {k} 같아, 표시해줘", "{s}번 {k} 의심돼", "{s}번 좌석 {k} 쓰는 것 같아", "{s}번 {k} 확인 필요"],
        "kind": {"earphone": ["이어폰", "무선 이어폰", "에어팟"], "smart_glasses": ["스마트 글래스", "스마트 안경"],
                 "phone": ["휴대폰", "핸드폰", "폰"], "looking": ["옆 사람 보기", "커닝", "옆 시험지 보기"],
                 "hidden_camera": ["숨긴 카메라", "몰래카메라"]},
        "greet": ["안녕", "고마워", "수고했어", "너 누구야?", "뭐 할 수 있어?", "사용법 알려줘", "hello", "좋아"],
        "unsup": ["부저 울려", "{s}번 학생 퇴실시켜", "교실 방송으로 경고해", "영상 저장해", "{s}번 학생 이름 알려줘",
                  "에어컨 켜줘", "음악 틀어줘", "{s}번 학생 폰 내용 보여줘", "경고음 크게 내", "날씨 알려줘",
                  "학생들한테 문자 보내", "{s}번 학생한테 경고해"],
    },
    "eval": {
        "start": ["응시생 {n}명이고 이제 시작할게", "시험 개시, 인원 {n}", "{n}명 들어왔어. 시험 들어가자"],
        "clear": ["{s}번 학생 봤는데 별일 아니야", "{s}번 좌석 표시 지워줘", "{s}번은 정상이었어", "{s}번 풀어줘"],
        "clear_all": ["표시된 거 싹 다 없애줘", "알림 전부 초기화해 줘"],
        "show": ["어느 자리가 걸렸는지 다시 띄워줘", "알림 온 좌석 다시 보여줄래?"],
        "map": ["한 줄에 {c}자리씩 {r}줄로 배치돼 있어", "{r}열 종대, 줄마다 {c}명"],
        "register": ["감독하는 내 핸드폰은 탐지하지 마", "이 폰 감독관용으로 등록"],
        "report": ["감독 결과 문서로 뽑아줘", "오늘 시험 리포트 써 줘"],
        "end": ["시험 시간 다 됐다, 마무리해", "종료할게, 수고했어 끝내자"],
        "manual": ["{s}번 아무래도 {k} 쓰는 듯, 표시 부탁", "{s}번에 {k} 의심 표시"],
        "kind": {"earphone": ["블루투스 이어폰"], "smart_glasses": ["AI 안경"], "phone": ["스마트폰"],
                 "looking": ["남의 답안 보기"], "hidden_camera": ["초소형 카메라"]},
        "greet": ["반가워", "오늘도 잘 부탁해", "넌 뭐 하는 애야?"],
        "unsup": ["{s}번 쫓아내", "사이렌 울려줘", "카메라 녹화 시작해", "{s}번 학번 알려줘", "조명 꺼줘"],
    },
}

GREET_REPLY = "안녕하세요! 저는 시험 중 의심 단서를 감독관 책상에만 조용히 알려 드려요."
UNSUP_REPLY = "그 기능은 없어요. 저는 감독관에게 조용히 알리는 일만 하고, 판단과 조치는 감독관이 해요."
OK_REPLY = "이상 없음."


# ---------------- 메시지 만들기 (수업 파일과 같은 모양) ----------------
def call(name, **arguments):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"type": "function", "function": {"name": name, "arguments": arguments}}]}


def tool(name, result):
    return {"role": "tool", "name": name, "content": json.dumps(result, ensure_ascii=False)}


def say(text):
    return {"role": "assistant", "content": text}


def user(text):
    return {"role": "user", "content": text}


# ---------------- [단서] → 정답 ----------------
def random_clue():
    seat = random.randint(1, 12)
    r = random.random()
    pose = "NONE" if r < 0.35 else random.choice(POSES)
    dur = 0.0 if pose == "NONE" else round(random.choice([random.uniform(0.5, 2.9), random.uniform(3.0, 8.0)]), 1)
    if pose == "SIDE" and dur:
        dur = round(random.choice([random.uniform(0.5, 1.9), random.uniform(2.0, 6.0)]), 1)
    rf = random.random() < 0.25
    ble = random.random() < 0.2
    phone = random.random() < 0.12
    side = random.choice("LCR")
    rf_txt = f"BURST({side},{random.randint(-75, -40)}dBm)" if rf else "NONE"
    ble_txt = f"NEW({random.randint(-80, -45)}dBm)" if ble else "NONE"
    pose_txt = "NONE" if pose == "NONE" else f"{pose}({dur}s)"
    hhmmss = f"{random.randint(9, 17):02d}:{random.randint(0, 59):02d}:{random.randint(0, 59):02d}"
    text = f"[단서 {hhmmss}] seat={seat} pose={pose_txt} rf={rf_txt} ble={ble_txt} phone={'yes' if phone else 'no'}"
    return text, seat, pose, dur, rf, ble, phone


def decide(seat, pose, dur, rf, ble, phone):
    pose_strong = pose != "NONE" and dur >= (2.0 if pose == "SIDE" else 3.0)
    strong = int(pose_strong) + int(rf) + int(ble) + int(phone)
    if pose == "HEAD":                       # 머리 쪽 손: 블루투스 새 기기가 있으면 이어폰, 없으면 스마트 글래스
        ctype = "earphone" if ble else "smart_glasses"
    elif pose == "DOWN":
        ctype = "phone"
    elif pose == "SIDE":
        ctype = "looking"
    elif phone:
        ctype = "phone"
    elif rf:
        ctype = "hidden_camera"
    elif ble:
        ctype = "earphone"
    else:
        ctype = None
    if strong >= 2:
        return ("alert_proctor", {"seat": seat, "type": ctype, "level": "urgent"})
    if strong == 1:
        return ("alert_proctor", {"seat": seat, "type": ctype, "level": "check"})
    if pose != "NONE":
        return ("log_only", {"seat": seat, "type": ctype})
    return None


def sample_clue(pool):
    text, *info = random_clue()
    d = decide(*info)
    if d is None:
        return [user(text), say(OK_REPLY)], []
    name, args = d
    msgs = [user(text), call(name, **args)]
    if random.random() < 0.3:
        if name == "alert_proctor":
            msgs += [tool(name, {"ok": True, "lcd": f"SEAT {args['seat']} {LCD[args['type']]}"}),
                     say(f"{args['seat']}번 좌석 {TYPE_KO[args['type']]} 의심을 감독관 책상에 표시했어요"
                         f"({'빨리 확인' if args['level'] == 'urgent' else '확인 필요'}).")]
        else:
            msgs += [tool(name, {"ok": True}), say(f"{args['seat']}번 좌석은 약한 단서라 기록만 남겼어요.")]
    return msgs, [{"name": name, "arguments": args}]


def sample_command(pool):
    P = POOLS[pool]
    kind = random.choices(["start", "clear", "clear_all", "show", "map", "register", "report", "end", "manual"],
                          [12, 30, 8, 8, 10, 8, 8, 8, 8])[0]
    s, n = random.randint(1, 12), random.randint(4, 30)
    r, c = random.randint(1, 6), random.randint(1, 6)
    t = random.choice(P[kind])
    if kind == "start":
        return [user(t.format(n=n)), call("start_exam", seats=n)], ("start_exam", {"seats": n})
    if kind == "clear":
        return [user(t.format(s=s)), call("clear_alert", seat=s)], ("clear_alert", {"seat": s})
    if kind == "map":
        return [user(t.format(r=r, c=c)), call("build_seat_map", rows=r, cols=c)], ("build_seat_map", {"rows": r, "cols": c})
    if kind == "manual":
        ctype = random.choice(list(TYPE_KO))
        k = random.choice(P["kind"][ctype])
        a = {"seat": s, "type": ctype, "level": "check"}
        return [user(t.format(s=s, k=k)), call("alert_proctor", **a)], ("alert_proctor", a)
    name = {"clear_all": "clear_all", "show": "show_alerts", "register": "register_proctor_device",
            "report": "make_exam_report", "end": "end_exam"}[kind]
    return [user(t), call(name)], (name, {})


def sample_command_msgs(pool):
    msgs, (name, args) = sample_command(pool)
    return msgs, [{"name": name, "arguments": args}]


def sample_no_tool(pool):
    P = POOLS[pool]
    if random.random() < 0.35:
        return [user(random.choice(P["greet"])), say(GREET_REPLY)], []
    return [user(random.choice(P["unsup"]).format(s=random.randint(1, 12))), say(UNSUP_REPLY)], []


def sample_out_of_range(pool):
    """범위 밖 값: 모델은 그대로 호출하고, Python이 막는다 (수업 FC II 정책)."""
    P = POOLS[pool]
    if random.random() < 0.6:
        s = random.randint(41, 99)
        return [user(random.choice(P["clear"]).format(s=s)), call("clear_alert", seat=s)], \
            [{"name": "clear_alert", "arguments": {"seat": s}}]
    n = random.randint(41, 80)
    return [user(random.choice(P["start"]).format(n=n)), call("start_exam", seats=n)], \
        [{"name": "start_exam", "arguments": {"seats": n}}]


GENERATORS = [(sample_clue, 0.60), (sample_command_msgs, 0.22), (sample_no_tool, 0.13), (sample_out_of_range, 0.05)]


def norm(s):
    return "".join(s.lower().split()).rstrip("?!.")


def draw(pool):
    funcs, weights = zip(*GENERATORS)
    return random.choices(funcs, weights)[0](pool)


def make_eval(path, n, seed):
    random.seed(seed)
    seen, out = set(), []
    while len(out) < n:
        # 채점 문제: 단서는 새 숫자 조합, 명령·잡담은 '채점용 말투'에서 뽑는다
        msgs, expect = draw("eval")
        text = msgs[0]["content"]
        if norm(text) in seen:
            continue
        seen.add(norm(text))
        out.append({"text": text, "expect": expect[:1]})
    with open(path, "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    calls = sum(1 for r in out if r["expect"])
    print(f"{path}: {len(out)}문항 (함수 호출 {calls}, 호출 없음 {len(out) - calls})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--out", default="train.jsonl")
    ap.add_argument("--eval", default="eval_set.jsonl")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--make-eval", action="store_true", help="eval_set.jsonl을 새로 만든다")
    ap.add_argument("--eval-n", type=int, default=180)
    args = ap.parse_args()

    if args.make_eval:
        make_eval(args.eval, args.eval_n, seed=20261130)
        return

    random.seed(args.seed)
    eval_texts = {norm(json.loads(l)["text"]) for l in open(args.eval, encoding="utf-8") if l.strip()}
    rows, skipped = [], 0
    while len(rows) < args.n:
        msgs, _ = draw("train")
        if norm(msgs[0]["content"]) in eval_texts:  # 평가 문장과 같으면 버린다
            skipped += 1
            continue
        rows.append({"messages": [{"role": "system", "content": SYSTEM_PROMPT}] + msgs})

    with open(args.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    uniq = len({r["messages"][1]["content"] for r in rows})
    print(f"{args.out}: {len(rows)}개 (서로 다른 사용자 문장 {uniq}개, 평가 문장과 겹쳐 제외 {skipped}개)")


if __name__ == "__main__":
    main()
