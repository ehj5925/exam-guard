# 시험 지킴이 시험 보고서

- 시작: 2026-12-13 16:26:40  / 보고서 만든 때: 16:28:58
- 좌석 수: 2

> 이 보고서는 '의심 단서' 기록입니다. 부정행위 여부의 판단과 조치는 감독관이 합니다.

## 요약

| 항목 | 값 |
|---|---|
| 처리한 단서 | 5개 |
| 켜진 알림 | 3개 (빨리 확인 0, 확인 필요 3) |
| 기록만 한 약한 단서 | 1개 |
| 안전장치가 막은 것 | 1개 |
| LLM이 판단 | 5개 (평균 1.03초, 가장 느림 1.22초) |
| 규칙이 대신 판단 (LLM 없음) | 0개 |
| LLM 답 거부 → 규칙 사용 | 0개 |
| LLM과 규칙이 같은 답 | 5/5 = 100% |
| 확인 안 된 채 끝난 알림 | 3개 |

## 알림

| 시각 | 좌석 | 종류 | 단계 | 누가 판단 | 확인 |
|---|---|---|---|---|---|
| 16:28:06 | 1 | 스마트 글래스 | 확인 필요 | LLM | - |
| 16:28:32 | 2 | 휴대폰 | 확인 필요 | LLM | - |
| 16:28:39 | 1 | 숨긴 카메라 | 확인 필요 | LLM | - |

## 기록만 한 약한 단서

| 시각 | 좌석 | 종류 |
|---|---|---|
| 16:27:41 | 2 | 휴대폰 |

## 안전장치가 막은 것

| 시각 | 이유 | 내용 |
|---|---|---|
| 16:28:57 | 이미 같은 알림이 켜져 있음 | alert_proctor {'seat': 1, 'type': 'hidden_camera', 'level': 'check'} |

## 단서 전체

| 시각 | 단서 | 판단 | 누가 |
|---|---|---|---|
| 16:27:41 | `[단서 16:27:40] seat=2 pose=DOWN(1.0s) rf=NONE ble=NONE phone=no` | log_only(seat=2, type=phone) | LLM |
| 16:28:06 | `[단서 16:28:05] seat=1 pose=HEAD(6.3s) rf=NONE ble=NONE phone=no` | alert_proctor(seat=1, type=smart_glasses, level=check) | LLM |
| 16:28:32 | `[단서 16:28:31] seat=2 pose=DOWN(5.2s) rf=NONE ble=NONE phone=no` | alert_proctor(seat=2, type=phone, level=check) | LLM |
| 16:28:39 | `[단서 16:28:38] seat=1 pose=NONE rf=BURST(L,-48dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=hidden_camera, level=check) | LLM |
| 16:28:57 | `[단서 16:28:56] seat=1 pose=NONE rf=BURST(L,-48dBm) ble=NONE phone=no` | alert_proctor(seat=1, type=hidden_camera, level=check) | LLM |
