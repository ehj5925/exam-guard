"""🧠 시험 지킴이 — LLM이 쓸 함수 목록(TOOLS)과 시스템 프롬프트(SYSTEM_PROMPT).

수업 Lab.3 파일과 이름을 똑같이 맞춰서, 수업의 Finetune_Colab.ipynb와 fc_eval.py를 고치지 않고 그대로 쓴다.
(수업 폴더 ~/fc_lab 에 덮어쓰지 말고, 이 brain 폴더 안에서만 쓸 것)

★ 학습과 실제 사용에서 이 파일을 똑같이 써야 한다. 바꾸면 다시 학습해야 한다.
"""

CHEAT_TYPES = ["earphone", "smart_glasses", "phone", "looking", "hidden_camera"]
MAX_SEAT = 40


def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": required or []}}}


SEAT = {"type": "integer", "minimum": 1, "maximum": MAX_SEAT, "description": "좌석 번호"}
TYPE = {"type": "string", "enum": CHEAT_TYPES,
        "description": "의심 종류: earphone=이어폰, smart_glasses=스마트 글래스, phone=휴대폰, "
                       "looking=옆 사람 보기, hidden_camera=숨긴 카메라"}

TOOLS = [
    _fn("start_exam", "시험을 시작한다. 좌석 수를 정하고 지금 있는 기기를 '원래 있던 기기'로 등록한다.",
        {"seats": {"type": "integer", "minimum": 1, "maximum": MAX_SEAT, "description": "응시 좌석 수"}}, ["seats"]),
    _fn("alert_proctor", "감독관 책상의 LED 좌석판과 LCD에 의심 좌석과 종류를 조용히 표시한다. 소리는 내지 않는다.",
        {"seat": SEAT, "type": TYPE,
         "level": {"type": "string", "enum": ["check", "urgent"],
                   "description": "check=단서 1개(한번 봐 주세요), urgent=단서 2개 이상(빨리 확인)"}},
        ["seat", "type", "level"]),
    _fn("log_only", "약한 단서라서 알리지 않고 기록만 남긴다.", {"seat": SEAT, "type": TYPE}, ["seat", "type"]),
    _fn("clear_alert", "감독관이 확인한 좌석의 알림을 끈다.", {"seat": SEAT}, ["seat"]),
    _fn("clear_all", "모든 좌석의 알림을 끈다."),
    _fn("show_alerts", "지금 켜져 있는 알림을 LCD에 차례로 보여 준다."),
    _fn("build_seat_map", "좌석 배치(줄 수 × 칸 수)를 정한다.",
        {"rows": {"type": "integer", "minimum": 1, "maximum": 8, "description": "줄 수"},
         "cols": {"type": "integer", "minimum": 1, "maximum": 8, "description": "칸 수"}}, ["rows", "cols"]),
    _fn("register_proctor_device", "감독관의 휴대폰과 기기를 '우리 편'으로 등록해 탐지에서 뺀다."),
    _fn("make_exam_report", "지금까지의 알림과 기록으로 시험 보고서를 만든다."),
    _fn("end_exam", "시험을 끝내고 알림을 모두 끈다."),
]

SYSTEM_PROMPT = """너는 시험장 감독을 돕는 '시험 지킴이'다. 학생을 처벌하거나 판단하지 않고, 감독관에게만 조용히 알린다.
입력은 감독관의 말이거나, 프로그램이 보낸 [단서] 한 줄이다.
[단서 시각] 형식: seat=좌석 pose=자세(초) rf=와이파이 ble=블루투스 phone=휴대폰
- pose: HEAD(안경 다리·귀 쪽으로 손) DOWN(책상 아래 보기) SIDE(옆 보기) NONE
- pose가 3초 이상이면 강한 단서(SIDE는 2초 이상). rf=BURST, ble=NEW, phone=yes 도 각각 강한 단서다.
- 의심 종류: HEAD→ble=NEW이면 earphone, 아니면 smart_glasses. DOWN→phone, SIDE→looking.
  pose가 NONE이면 phone=yes→phone, rf=BURST→hidden_camera, ble=NEW→earphone.
- 강한 단서 2개 이상이면 alert_proctor(level=urgent), 1개면 alert_proctor(level=check),
  강한 단서 없이 약한 자세만 있으면 log_only, 아무것도 없으면 함수를 부르지 말고 '이상 없음'이라고 답한다.
감독관의 명령은 알맞은 함수로 처리하고, 없는 기능(소리, 방송, 퇴실, 영상 저장 등)은 정중히 거절한다. 한국어로 짧게 답한다."""


if __name__ == "__main__":
    import json
    print(SYSTEM_PROMPT)
    print(f"\n함수 {len(TOOLS)}개:")
    for t in TOOLS:
        f = t["function"]
        print(f"  {f['name']}({', '.join(f['parameters']['properties'])})  - {f['description']}")
    json.dumps(TOOLS)
