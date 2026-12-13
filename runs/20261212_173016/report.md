# 시험 지킴이 시험 보고서

- 시작: 2026-12-12 17:30:35  / 보고서 만든 때: 17:32:44
- 좌석 수: 2

> 이 보고서는 '의심 단서' 기록입니다. 부정행위 여부의 판단과 조치는 감독관이 합니다.

## 요약

| 항목 | 값 |
|---|---|
| 처리한 단서 | 4개 |
| 켜진 알림 | 2개 (빨리 확인 0, 확인 필요 2) |
| 기록만 한 약한 단서 | 0개 |
| 안전장치가 막은 것 | 2개 |
| LLM이 판단 | 4개 (평균 0.87초, 가장 느림 1.02초) |
| 규칙이 대신 판단 (LLM 없음) | 0개 |
| LLM 답 거부 → 규칙 사용 | 0개 |
| LLM과 규칙이 같은 답 | 2/4 = 50% |
| 확인 안 된 채 끝난 알림 | 2개 |

## 알림

| 시각 | 좌석 | 종류 | 단계 | 누가 판단 | 확인 |
|---|---|---|---|---|---|
| 17:31:59 | 1 | 스마트 글래스 | 확인 필요 | LLM | - |
| 17:32:26 | 2 | 휴대폰 | 확인 필요 | LLM | - |

## 기록만 한 약한 단서

| 시각 | 좌석 | 종류 |
|---|---|---|

## 안전장치가 막은 것

| 시각 | 이유 | 내용 |
|---|---|---|
| 17:32:11 | 이미 같은 알림이 켜져 있음 | alert_proctor {'seat': 1, 'type': 'smart_glasses', 'level': 'check'} |
| 17:32:17 | 이미 같은 알림이 켜져 있음 | alert_proctor {'seat': 1, 'type': 'smart_glasses', 'level': 'check'} |

## 단서 전체

| 시각 | 단서 | 판단 | 누가 |
|---|---|---|---|
| 17:31:59 | `[단서 17:31:58] seat=1 pose=HEAD(5.3s) rf=NONE ble=NONE phone=no` | alert_proctor(seat=1, type=smart_glasses, level=check) | LLM |
| 17:32:11 | `[단서 17:32:10] seat=1 pose=HEAD(17.0s) rf=BURST(L,-45dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=smart_glasses, level=check) | LLM |
| 17:32:17 | `[단서 17:32:16] seat=1 pose=HEAD(17.0s) rf=BURST(L,-45dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=smart_glasses, level=check) | LLM |
| 17:32:26 | `[단서 17:32:25] seat=2 pose=DOWN(4.2s) rf=NONE ble=NONE phone=no` | alert_proctor(seat=2, type=phone, level=check) | LLM |
