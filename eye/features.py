"""👀 점 움직임 → 숫자 특징.

10초 동안의 점 위치를 받아서 "손목이 귀에 얼마나 가까웠나, 몇 번 다가갔나, 고개를 얼마나 돌렸나" 같은
숫자 20여 개로 바꾼다. 학습(make_dataset.py)과 실제 사용 때 똑같이 이 파일을 쓴다.

거리는 모두 '어깨 너비'로 나눈다. 그래서 카메라에서 가까운 사람과 먼 사람을 같은 기준으로 볼 수 있다.
"""
import numpy as np

NOSE, LEYE, REYE, LEAR, REAR, LSHO, RSHO = 0, 1, 2, 3, 4, 5, 6
LWRI, RWRI = 9, 10
C = 0.3  # 이 값보다 확신이 낮은 점은 '안 보임'으로 본다

FEATURES = [
    "ear_min", "ear_mean", "ear_frac", "ear_streak", "ear_visits",
    "eye_min", "eye_frac", "eye_visits",
    "nose_min", "nose_frac",
    "side_vs_center",
    "yaw_mean", "yaw_max", "yaw_frac",
    "down_mean", "down_max", "down_frac",
    "hands_hidden_frac",
    "tilt_max", "shift_max",
    "hands_close_frac", "wrist_height",
    "ys_mean", "ys_std", "ys_absmax", "ys_rng", "ye_absmean", "ye_absmax", "dn_mean", "dn_max", "dn_std",
    "present_frac",
]


def _pt(k, i):
    x, y, c = k[i * 3], k[i * 3 + 1], k[i * 3 + 2]
    return (x, y) if c >= C else None


def _d(a, b):
    if a is None or b is None:
        return np.nan
    return float(np.hypot(a[0] - b[0], a[1] - b[1]))


def frame_values(k):
    """한 장면의 51개 값(17점 × x,y,확신) → 장면 특징 dict."""
    ls, rs = _pt(k, LSHO), _pt(k, RSHO)
    le, re_ = _pt(k, LEAR), _pt(k, REAR)
    ley, rey = _pt(k, LEYE), _pt(k, REYE)
    nose = _pt(k, NOSE)
    lw, rw = _pt(k, LWRI), _pt(k, RWRI)

    scale = _d(ls, rs)
    if np.isnan(scale) or scale < 5:
        ed = _d(le, re_)
        scale = ed * 2 if not np.isnan(ed) and ed > 3 else np.nan
    v = {"scale": scale}
    wrists = [w for w in (lw, rw) if w is not None]

    def near(targets):
        ds = [_d(w, t) for w in wrists for t in targets if t is not None]
        return min(ds) / scale if ds and not np.isnan(scale) else np.nan

    v["ear"] = near([le, re_])
    v["eye"] = near([ley, rey])
    v["nose"] = near([nose])

    # 고개 돌림: 코가 두 귀 가운데에서 얼마나 벗어났나 (한쪽 귀만 보이면 많이 돌린 것)
    if nose is not None and le is not None and re_ is not None:
        mid = (le[0] + re_[0]) / 2
        width = max(abs(le[0] - re_[0]), 1.0)
        v["yaw"] = abs(nose[0] - mid) / width
    elif nose is not None and (le is None) != (re_ is None):
        v["yaw"] = 1.0
    else:
        v["yaw"] = np.nan

    # 고개 숙임: 코가 어깨선에 얼마나 가까이 내려왔나 (클수록 많이 숙임)
    if nose is not None and ls is not None and rs is not None and not np.isnan(scale):
        v["down"] = (nose[1] - (ls[1] + rs[1]) / 2) / scale + 1.0
    else:
        v["down"] = np.nan

    # 고개 방향 (귀가 머리카락에 가려도 되게): 코가 어깨 가운데·두 눈 가운데에서 얼마나 옆으로 갔나
    if nose is not None and ls is not None and rs is not None and not np.isnan(scale):
        v["ys"] = (nose[0] - (ls[0] + rs[0]) / 2) / scale
        v["dn"] = (nose[1] - (ls[1] + rs[1]) / 2) / scale
    else:
        v["ys"], v["dn"] = np.nan, np.nan
    if nose is not None and ley is not None and rey is not None:
        v["ye"] = (nose[0] - (ley[0] + rey[0]) / 2) / max(abs(ley[0] - rey[0]), 1.0)
    else:
        v["ye"] = np.nan
    v["hidden"] = 1.0 if not wrists else 0.0
    # 두 손이 가까이 모여 있나 (물건을 세우거나 들고 있을 때), 손목 높이 (어깨선 기준, 클수록 아래)
    v["hands"] = _d(lw, rw) / scale if not np.isnan(scale) else np.nan
    if wrists and ls is not None and rs is not None and not np.isnan(scale):
        v["wh"] = (min(w[1] for w in wrists) - (ls[1] + rs[1]) / 2) / scale
    else:
        v["wh"] = np.nan
    if ls is not None and rs is not None and not np.isnan(scale):
        v["tilt"] = abs(ls[1] - rs[1]) / scale
        v["cx"] = (ls[0] + rs[0]) / 2 / scale
    else:
        v["tilt"], v["cx"] = np.nan, np.nan
    return v


def _streak(mask, dt):
    best = cur = 0
    for m in mask:
        cur = cur + 1 if m else 0
        best = max(best, cur)
    return best * dt


def _visits(mask):
    m = np.asarray(mask, dtype=bool)
    return int(np.sum(m[1:] & ~m[:-1]) + (1 if len(m) and m[0] else 0))


def clip_features(rows, dt=0.1, expected=None):
    """rows: 장면마다 51개 값 리스트. dt: 장면 간격(초). → 특징 dict."""
    vals = [frame_values(np.asarray(r, dtype=float)) for r in rows]
    get = lambda key: np.array([v[key] for v in vals], dtype=float)
    ear, eye, nose = get("ear"), get("eye"), get("nose")
    yaw, down, hidden = get("yaw"), get("down"), get("hidden")
    tilt, cx = get("tilt"), get("cx")
    hands, wh = get("hands"), get("wh")
    ys, ye, dn = get("ys"), get("ye"), get("dn")

    def stat(a, f, default):
        a = a[~np.isnan(a)]
        return float(f(a)) if len(a) else default

    NEAR = 0.6
    ear_near = np.nan_to_num(ear, nan=9) < NEAR
    eye_near = np.nan_to_num(eye, nan=9) < NEAR
    nose_near = np.nan_to_num(nose, nan=9) < 0.45
    f = {
        "ear_min": stat(ear, np.min, 5.0),
        "ear_mean": stat(ear, np.mean, 5.0),
        "ear_frac": float(ear_near.mean()) if len(vals) else 0.0,
        "ear_streak": _streak(ear_near, dt),
        "ear_visits": _visits(ear_near),
        "eye_min": stat(eye, np.min, 5.0),
        "eye_frac": float(eye_near.mean()) if len(vals) else 0.0,
        "eye_visits": _visits(eye_near),
        "nose_min": stat(nose, np.min, 5.0),
        "nose_frac": float(nose_near.mean()) if len(vals) else 0.0,
        # 안경 다리(옆) vs 콧대(가운데): 손목이 귀·눈 옆쪽에 있던 비율 - 코 가운데에 있던 비율
        "side_vs_center": float((ear_near | eye_near).mean() - nose_near.mean()) if len(vals) else 0.0,
        "yaw_mean": stat(yaw, np.mean, 0.0),
        "yaw_max": stat(yaw, np.max, 0.0),
        "yaw_frac": float((np.nan_to_num(yaw) > 0.35).mean()) if len(vals) else 0.0,
        "down_mean": stat(down, np.mean, 0.0),
        "down_max": stat(down, np.max, 0.0),
        "down_frac": float((np.nan_to_num(down) > 0.75).mean()) if len(vals) else 0.0,
        "hands_hidden_frac": float(hidden.mean()) if len(vals) else 1.0,
        "tilt_max": stat(tilt, np.max, 0.0),
        "shift_max": float(np.nanmax(cx) - np.nanmin(cx)) if np.sum(~np.isnan(cx)) > 1 else 0.0,
        "hands_close_frac": float((np.nan_to_num(hands, nan=9) < 0.4).mean()) if len(vals) else 0.0,
        "wrist_height": stat(wh, np.median, 2.0),
        "ys_mean": stat(ys, np.mean, 0.0),
        "ys_std": stat(ys, np.std, 0.0),
        "ys_absmax": stat(np.abs(ys), np.max, 0.0),
        "ys_rng": stat(ys, lambda a: np.max(a) - np.min(a), 0.0),
        "ye_absmean": stat(np.abs(ye), np.mean, 0.0),
        "ye_absmax": stat(np.abs(ye), np.max, 0.0),
        "dn_mean": stat(dn, np.mean, 0.0),
        "dn_max": stat(dn, np.max, 0.0),
        "dn_std": stat(dn, np.std, 0.0),
        "present_frac": len(vals) / expected if expected else 1.0,
    }
    return f


def add_calibration(df, baseline_mask):
    """사람(좌석)마다 '평소 모습' 기준을 빼 준 특징(d_…)을 더한다.

    baseline_mask: 기준으로 쓸 줄 (학습: 'N 그냥 시험 보기' 구간, 실제 시험: 시작 후 30초).
    같은 고개 돌림이라도 사람마다·자리마다 카메라에 보이는 모습이 달라서, 자기 평소 모습과의 차이를 본다.
    """
    import pandas as pd
    key = df["video"].astype(str) + "#" + df["seat"].astype(str)
    base = df[baseline_mask].assign(_k=key[baseline_mask]).groupby("_k")[FEATURES].median()
    fallback = df[FEATURES].median()
    out = df.copy()
    for c in FEATURES:
        b = key.map(base[c]) if c in base else pd.Series(np.nan, index=df.index)
        out["d_" + c] = df[c] - b.fillna(fallback[c])
    return out


ALL_FEATURES = FEATURES + ["d_" + c for c in FEATURES]
