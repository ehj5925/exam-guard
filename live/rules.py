"""📏 [단서] 한 줄 만들기·읽기, 그리고 LLM이 없을 때 쓰는 판단 규칙.

규칙은 LLM을 학습시킬 때 정답을 만든 규칙(brain/make_train_data.py의 decide)과 똑같다.
그래서 LLM 서버가 꺼져 있어도 같은 판단을 낼 수 있고, LLM 답을 '검산'하는 데도 쓴다.
"""
import re

CHEAT_TYPES = ["earphone", "smart_glasses", "phone", "looking", "hidden_camera"]
# 알림 상자에 보내는 종류 이름 (LCD에 그대로 나온다)
BOX_KIND = {"smart_glasses": "GLASSES", "earphone": "EARPHONE", "phone": "PHONE",
            "looking": "LOOKING", "hidden_camera": "HIDDENCAM"}
LCD_TEXT = {k: v + "?" for k, v in BOX_KIND.items()}          # 학습 때 쓴 문구: GLASSES?, EARPHONE? ...
TYPE_KO = {"smart_glasses": "스마트 글래스", "earphone": "이어폰", "phone": "휴대폰",
           "looking": "옆 사람 보기", "hidden_camera": "숨긴 카메라"}
LEVEL_KO = {"check": "확인 필요", "urgent": "빨리 확인"}

CLUE_RE = re.compile(
    r"\[단서\s+(?P<time>\d{1,2}:\d{2}:\d{2})\]\s*"
    r"seat=(?P<seat>\d+)\s+"
    r"pose=(?P<pose>HEAD|DOWN|SIDE|NONE)(?:\((?P<dur>[\d.]+)s\))?\s+"
    r"rf=(?:BURST\((?P<side>[LCR]),(?P<rf_rssi>-?\d+)dBm\)|NONE)\s+"
    r"ble=(?:NEW\((?P<ble_rssi>-?\d+)dBm\)|NONE)\s+"
    r"phone=(?P<phone>yes|no)")


def format_clue(hms, seat, pose="NONE", dur=0.0, rf=None, ble=None, phone=False):
    """rf=(side, rssi) 또는 None, ble=rssi 또는 None."""
    pose_txt = "NONE" if pose == "NONE" else f"{pose}({dur:.1f}s)"
    rf_txt = f"BURST({rf[0]},{int(rf[1])}dBm)" if rf else "NONE"
    ble_txt = f"NEW({int(ble)}dBm)" if ble is not None else "NONE"
    return (f"[단서 {hms}] seat={seat} pose={pose_txt} rf={rf_txt} ble={ble_txt} "
            f"phone={'yes' if phone else 'no'}")


def parse_clue(text):
    m = CLUE_RE.search(text or "")
    if not m:
        return None
    pose = m["pose"]
    return {"seat": int(m["seat"]), "pose": pose,
            "dur": float(m["dur"]) if (m["dur"] and pose != "NONE") else 0.0,
            "rf": m["side"] is not None, "side": m["side"],
            "ble": m["ble_rssi"] is not None, "phone": m["phone"] == "yes"}


def decide(seat, pose, dur, rf, ble, phone):
    """make_train_data.decide 와 같은 규칙. → (함수 이름, 인자) 또는 None(이상 없음)."""
    pose_strong = pose != "NONE" and dur >= (2.0 if pose == "SIDE" else 3.0)
    strong = int(pose_strong) + int(rf) + int(ble) + int(phone)
    if pose == "HEAD":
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


def decide_line(text):
    c = parse_clue(text)
    if c is None:
        raise ValueError("단서 형식이 아님: " + str(text))
    return decide(c["seat"], c["pose"], c["dur"], c["rf"], c["ble"], c["phone"])
