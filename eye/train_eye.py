"""👀 판단기 만들기: 숫자 특징 → 행동 이름. 세 가지를 만들어 비교한다.

  1) 규칙 (결정 트리)    : 사람이 읽을 수 있는 규칙. 발표 때 "왜 의심했는지" 설명하기 좋다.
  2) 작은 신경망 (MLP)   : 수업에서 배운 신경망. 크기가 작아 Jetson에서 바로 돈다.
  3) 랜덤 포레스트 (RF)  : 결정 트리 여러 개의 다수결. 데이터가 적을 때 보통 가장 안정적이다.

채점은 '한 사람 빼고 학습 → 뺀 사람으로 시험'을 사람마다 돌려 평균한다 (처음 보는 사람에게도 되는지).
최종 모델은 모든 데이터로 다시 학습해 저장한다.

사람마다 앉는 자리·체격·카메라 각도가 달라서, 각자 '그냥 시험 보기(N)' 구간의 모습을 기준으로 뺀 특징(d_…)도 쓴다.
실제 시험에서는 시작 후 30초를 그 사람의 기준으로 쓴다.

사용법:  python3 train_eye.py              # 4가지로 묶어서 (정상 / 머리 쪽 손 / 책상 아래 / 옆 보기)
         python3 train_eye.py --classes 6  # 6가지 그대로
결과:   models/eye_rf.joblib (추천), eye_mlp.joblib, eye_tree.joblib, eye_rules.txt, eye_report.txt
"""
import argparse
import os

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, export_text

from codes import CLASS_KO, CLASSES, CLASSES4, GROUP4
from features import ALL_FEATURES, add_calibration

MODELS = {
    "tree": ("1) 규칙 (결정 트리)", lambda: DecisionTreeClassifier(max_depth=5, min_samples_leaf=4, random_state=0)),
    "mlp": ("2) 작은 신경망 (MLP)", lambda: make_pipeline(StandardScaler(), MLPClassifier(
        hidden_layer_sizes=(32, 16), alpha=1e-2, max_iter=3000, random_state=0))),
    "rf": ("3) 랜덤 포레스트 (RF)", lambda: RandomForestClassifier(
        n_estimators=300, min_samples_leaf=2, class_weight="balanced", random_state=0)),
}


def scores(y, p):
    y, p = np.asarray(y), np.asarray(p)
    sus = y != "normal"
    ps = p != "normal"
    return {"acc": float(np.mean(y == p)),
            "caught": float(ps[sus].mean()) if sus.any() else float("nan"),       # 의심 행동을 의심으로 잡은 비율
            "false": float(ps[~sus].mean()) if (~sus).any() else float("nan")}    # 정상인데 의심한 비율


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/dataset.csv")
    ap.add_argument("--classes", type=int, default=4, choices=[4, 6])
    args = ap.parse_args()

    df = pd.read_csv(args.data)
    df["who"] = df["who"].fillna("").astype(str)
    df = add_calibration(df, df["code"].astype(str) == "N")
    df["y"] = df["label"].map(GROUP4) if args.classes == 4 else df["label"]
    labels = CLASSES4 if args.classes == 4 else CLASSES
    whos = sorted(w for w in df["who"].unique() if w)
    if len(whos) < 2:
        raise SystemExit("사람(who)이 2명 이상이어야 '처음 보는 사람' 시험을 할 수 있어요. make_dataset의 --who를 확인하세요.")

    X = df[ALL_FEATURES].fillna(0).values
    y = df["y"].values
    os.makedirs("models", exist_ok=True)
    out = open("models/eye_report.txt", "w", encoding="utf-8")

    def say(t=""):
        print(t)
        out.write(t + "\n")

    say(f"조각 {len(df)}개, 사람 {len(whos)}명 ({', '.join(whos)}), {args.classes}가지 분류")
    say("행동별 조각 수: " + ", ".join(f"{CLASS_KO.get(c, c)} {int((y == c).sum())}" for c in labels))
    say("채점: 한 사람씩 빼고 학습 → 뺀 사람으로 시험, 평균\n")

    summary = {}
    for key, (name, make) in MODELS.items():
        preds = np.empty(len(df), dtype=object)
        per = []
        for w in whos:
            te = (df["who"] == w).values
            m = make().fit(X[~te], y[~te])
            preds[te] = m.predict(X[te])
            per.append(scores(y[te], preds[te])["acc"])
        sc = scores(y, preds)
        summary[key] = sc
        say(f"===== {name} =====")
        say(f"정확도 {sc['acc'] * 100:.1f}%   의심 행동 잡은 비율 {sc['caught'] * 100:.1f}%   "
            f"정상인데 의심한 비율 {sc['false'] * 100:.1f}%   (사람별 정확도 "
            + ", ".join(f"{w} {a * 100:.0f}%" for w, a in zip(whos, per)) + ")")
        cm = confusion_matrix(y, preds, labels=labels)
        say("헷갈림표 (줄 = 정답, 칸 = 예측)")
        say("            " + " ".join(f"{l[:7]:>8s}" for l in labels))
        for l, row in zip(labels, cm):
            say(f"{l[:10]:>10s}  " + " ".join(f"{v:8d}" for v in row))
        say()

    # 최종 모델: 모든 데이터로 학습해 저장
    for key, (name, make) in MODELS.items():
        m = make().fit(X, y)
        joblib.dump({"model": m, "features": ALL_FEATURES, "classes": args.classes}, f"models/eye_{key}.joblib")
        if key == "tree":
            open("models/eye_rules.txt", "w", encoding="utf-8").write(
                export_text(m, feature_names=ALL_FEATURES, decimals=2))

    say("===== 요약 (보고서 표) =====")
    say(f"{'모델':<20s}{'정확도':>8s}{'잡은 비율':>10s}{'잘못 의심':>10s}")
    for key, (name, _) in MODELS.items():
        s = summary[key]
        say(f"{name:<20s}{s['acc'] * 100:7.1f}%{s['caught'] * 100:9.1f}%{s['false'] * 100:9.1f}%")
    best = max(summary, key=lambda k: summary[k]["acc"] - summary[k]["false"] * 0.5)
    say(f"\n추천: {MODELS[best][0]} → models/eye_{best}.joblib")
    out.close()
    print("저장: models/ (eye_tree·eye_mlp·eye_rf .joblib, eye_rules.txt, eye_report.txt)")


if __name__ == "__main__":
    main()
