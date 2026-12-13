# 전체 루프 응답 시간 (센서 → 전문가 모델 → LLM → 알림 상자)

- 대상: runs/ 아래 기록 11개

## 자세 단서

| 기록 | 단서 | 자세 시작→단서 (s) | 단서→알림 (s) | 합계 (s) |
|---|---|---|---|---|
| 20261212_161350 | `[단서 16:14:31] seat=1 pose=HEAD(1.0s) rf=BURST(L,-45dBm) ble=NONE phone=no` | 1.0 | 0.00 | 1.0 |
| 20261212_161350 | `[단서 16:14:36] seat=1 pose=HEAD(5.0s) rf=BURST(L,-45dBm) ble=NEW(-56dBm) phone=no` | 5.0 | 0.00 | 5.0 |
| 20261212_173016 | `[단서 17:31:58] seat=1 pose=HEAD(5.3s) rf=NONE ble=NONE phone=no` | 5.3 | 0.02 | 5.3 |
| 20261212_173016 | `[단서 17:32:25] seat=2 pose=DOWN(4.2s) rf=NONE ble=NONE phone=no` | 4.2 | 0.03 | 4.2 |
| 20261212_175035 | `[단서 17:51:42] seat=1 pose=DOWN(5.3s) rf=BURST(L,-33dBm) ble=NONE phone=no` | 5.3 | 0.00 | 5.3 |
| 20261212_175035 | `[단서 17:52:30] seat=1 pose=HEAD(19.2s) rf=BURST(L,-50dBm) ble=NONE phone=no` | 19.2 | 0.02 | 19.2 |
| 20261213_162622 | `[단서 16:28:05] seat=1 pose=HEAD(6.3s) rf=NONE ble=NONE phone=no` | 6.3 | 0.00 | 6.3 |
| 20261213_162622 | `[단서 16:28:31] seat=2 pose=DOWN(5.2s) rf=NONE ble=NONE phone=no` | 5.2 | 0.00 | 5.2 |

평균: 자세 시작→단서 6.4s, 단서→알림 0.01s (8건)

## 전파(Wi-Fi 폭발) 단서

| 기록 | 단서 | 폭발 감지→알림 (s) |
|---|---|---|
| 20261212_161350 | `[단서 16:14:31] seat=1 pose=HEAD(1.0s) rf=BURST(L,-45dBm) ble=NONE phone=no` | 3.00 |
| 20261212_161350 | `[단서 16:14:36] seat=1 pose=HEAD(5.0s) rf=BURST(L,-45dBm) ble=NEW(-56dBm) phone=no` | 7.50 |
| 20261212_161350 | `[단서 16:14:49] seat=3 pose=NONE rf=BURST(R,-63dBm) ble=NONE phone=no` | 3.00 |
| 20261212_175035 | `[단서 17:51:42] seat=1 pose=DOWN(5.3s) rf=BURST(L,-33dBm) ble=NONE phone=no` | 3.73 |
| 20261212_175035 | `[단서 17:52:30] seat=1 pose=HEAD(19.2s) rf=BURST(L,-50dBm) ble=NONE phone=no` | 4.05 |
| 20261213_162622 | `[단서 16:28:38] seat=1 pose=NONE rf=BURST(L,-48dBm) ble=NONE phone=no` | 4.02 |

평균: 4.22s (6건)

LLM 판단 시간(단서 1개): 평균 1.00s, 최대 1.22s (14건)

- 자세는 3초(옆 보기 2초) 이상 이어져야 단서가 되고, 같은 좌석의 다른 단서를 3초 더 모은 뒤 LLM에 보내요 (오검출을 줄이려는 설계).
