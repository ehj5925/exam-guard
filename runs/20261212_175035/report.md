# 시험 지킴이 시험 보고서

- 시작: 2026-12-12 17:50:55  / 보고서 만든 때: 17:53:19
- 좌석 수: 2

> 이 보고서는 '의심 단서' 기록입니다. 부정행위 여부의 판단과 조치는 감독관이 합니다.

## 요약

| 항목 | 값 |
|---|---|
| 처리한 단서 | 5개 |
| 켜진 알림 | 2개 (빨리 확인 2, 확인 필요 0) |
| 기록만 한 약한 단서 | 0개 |
| 안전장치가 막은 것 | 3개 |
| LLM이 판단 | 5개 (평균 0.88초, 가장 느림 0.99초) |
| 규칙이 대신 판단 (LLM 없음) | 0개 |
| LLM 답 거부 → 규칙 사용 | 0개 |
| LLM과 규칙이 같은 답 | 5/5 = 100% |
| 확인 안 된 채 끝난 알림 | 2개 |

## 알림

| 시각 | 좌석 | 종류 | 단계 | 누가 판단 | 확인 |
|---|---|---|---|---|---|
| 17:51:43 | 1 | 휴대폰 | 빨리 확인 | LLM | - |
| 17:52:31 | 1 | 스마트 글래스 | 빨리 확인 | LLM | - |

## 기록만 한 약한 단서

| 시각 | 좌석 | 종류 |
|---|---|---|

## 안전장치가 막은 것

| 시각 | 이유 | 내용 |
|---|---|---|
| 17:52:09 | 더 급한 알림(휴대폰, 빨리 확인)이 이미 켜져 있음 | alert_proctor {'seat': 1, 'type': 'looking', 'level': 'check'} |
| 17:52:18 | 더 급한 알림(휴대폰, 빨리 확인)이 이미 켜져 있음 | alert_proctor {'seat': 1, 'type': 'smart_glasses', 'level': 'check'} |
| 17:52:47 | 더 급한 알림(스마트 글래스, 빨리 확인)이 이미 켜져 있음 | alert_proctor {'seat': 1, 'type': 'hidden_camera', 'level': 'check'} |

## 단서 전체

| 시각 | 단서 | 판단 | 누가 |
|---|---|---|---|
| 17:51:43 | `[단서 17:51:42] seat=1 pose=DOWN(5.3s) rf=BURST(L,-33dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=phone, level=urgent) | LLM |
| 17:52:09 | `[단서 17:52:08] seat=1 pose=SIDE(3.1s) rf=NONE ble=NONE phone=no` | alert_proctor(seat=1, type=looking, level=check) | LLM |
| 17:52:18 | `[단서 17:52:17] seat=1 pose=HEAD(5.3s) rf=NONE ble=NONE phone=no` | alert_proctor(seat=1, type=smart_glasses, level=check) | LLM |
| 17:52:31 | `[단서 17:52:30] seat=1 pose=HEAD(19.2s) rf=BURST(L,-50dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=smart_glasses, level=urgent) | LLM |
| 17:52:47 | `[단서 17:52:46] seat=1 pose=NONE rf=BURST(L,-49dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=hidden_camera, level=check) | LLM |
