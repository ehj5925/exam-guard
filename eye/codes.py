"""촬영 기록지에 적는 행동 코드 → 학습할 이름(클래스).

기록지에는 짧은 코드만 적는다. 예: G1, E2, N, n4
"""

CODES = {
    # 잡아야 하는 행동 (의심)
    "G1": ("glasses", "안경 다리 톡톡 치기"),
    "G2": ("glasses", "안경 다리 쓸어 넘기기"),
    "G3": ("glasses", "안경 다리 누른 채 시험지 응시"),
    "E1": ("ear", "귀 톡톡 치기"),
    "E2": ("ear", "귀를 손으로 덮고 있기"),
    "P1": ("down", "책상 아래 보기"),
    "P2": ("down", "무릎 위에서 손 꼼지락"),
    "S1": ("side", "고개 돌려 옆 시험지 보기"),
    "S2": ("side", "몸 기울여 보기"),
    "C1": ("object", "필통·지우개를 시험지 쪽으로 세우기"),
    # 헷갈리지만 정상인 행동
    "N": ("normal", "그냥 시험 보기"),
    "n1": ("normal", "안경 콧대 밀어 올리기"),
    "n2": ("normal", "안경 벗었다 다시 쓰기"),
    "n3": ("normal", "머리카락을 귀 뒤로 넘기기"),
    "n4": ("normal", "귀 한 번 긁기"),
    "n5": ("normal", "턱 괴기, 볼 괴기"),
    "n6": ("normal", "떨어진 펜 줍기"),
    "n7": ("normal", "필통에서 펜 꺼내기"),
    "n8": ("normal", "기지개 켜기, 목 돌리기"),
    "n9": ("normal", "앞쪽 시계나 감독관 쪽 보기"),
    "n10": ("normal", "지우개로 지우기"),
    "n11": ("normal", "물 마시기, 코 만지기, 하품"),
}

CLASSES = ["normal", "glasses", "ear", "down", "side", "object"]

# 눈(카메라)만으로 확실히 가를 수 있는 4가지로 묶는다.
#   안경 다리 터치와 귀 만지기는 손 위치가 거의 같아서 카메라로는 헷갈린다 → "head"로 묶고,
#   이어폰인지 스마트 글래스인지는 블루투스(귀) 단서와 합쳐 LLM이 정한다.
#   물건 세우기는 손이 책상 쪽으로 내려가는 모습이라 "down"에 넣고, 숨긴 카메라는 전파(BURST)로 잡는다.
GROUP4 = {"normal": "normal", "glasses": "head", "ear": "head", "down": "down", "object": "down", "side": "side"}
CLASSES4 = ["normal", "head", "down", "side"]
CLASS_KO = {"normal": "정상", "glasses": "안경 다리 터치", "ear": "귀 만지기",
            "down": "책상 아래", "side": "옆 보기", "object": "물건 세우기",
            "head": "머리 쪽 손(안경 다리·귀)"}


def to_class(code):
    code = str(code).strip()
    if code in CODES:
        return CODES[code][0]
    if code.upper() in CODES:
        return CODES[code.upper()][0]
    return None


if __name__ == "__main__":
    for k, (c, ko) in CODES.items():
        print(f"{k:4s} {c:8s} {ko}")
