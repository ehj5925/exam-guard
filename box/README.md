# 🔔 알림 상자 만들기 (Arduino Uno)

감독관 책상에만 조용히 보여 주는 상자예요. **소리 나는 부품은 하나도 안 써요.**

| 부품 | 몇 개 | 하는 일 |
|---|---|---|
| Arduino Uno | 1 | 상자의 두뇌. Jetson과 USB 선으로 연결 |
| LED (빨강 또는 노랑 추천) | 8 | 좌석 1~8번. 켜짐 = 한번 봐 주세요, 깜빡임 = 빨리 확인 |
| 220Ω 저항 | 8 | LED 하나에 하나씩 (LED가 타지 않게) |
| RGB LED 모듈 | 1 | 상태 불빛 (아래 표) |
| LCD 1602 I2C | 1 | "SEAT 3 GLASSES?" 같은 글자 |
| 택트 스위치 (캡 끼우기) | 1 | 감독관 "확인했어요" 버튼 |
| 점퍼선, 브레드보드 | 적당히 | |

74HC595는 안 써요.

---

## 1. 내 Uno가 R3인지 R4인지 보기 (10초)

| 이렇게 생겼으면 | 종류 | Arduino IDE에서 고를 보드 |
|---|---|---|
| USB 구멍이 **네모나고 큼(USB-B)**, 가운데 긴 검은 칩 | **Uno R3** (또는 R3 호환) | Arduino AVR Boards → **Arduino Uno** |
| USB 구멍이 **USB-C**, 판에 "UNO R4 Minima" | **Uno R4 Minima** | Arduino UNO R4 Boards → **Arduino UNO R4 Minima** |
| USB-C이고 판 위에 **작은 빨간 LED 격자**가 있음 | **Uno R4 WiFi** | Arduino UNO R4 Boards → **Arduino UNO R4 WiFi** |

- R4 보드 목록이 안 보이면: 보드 매니저에서 `UNO R4` 검색 → 설치.
- 키트에 든 **호환 보드(CH340 칩)**는 R3와 똑같이 **Arduino Uno**를 고르면 돼요.
  이런 보드는 Jetson에서 `/dev/ttyUSB…`로 보여요 (ESP32와 이름이 비슷하지만 `main.py`가 알아서 구분해요).
- 코드는 R3·R4 **둘 다 그대로** 돼요. 고칠 것 없어요.

---

## 2. 선 연결 (전원 뺀 상태에서!)

> 🖼️ **그림 배선도:** `box/wiring.html` (브라우저로 열기, 조립 순서 1~13 체크리스트) 또는 `box/wiring.svg`
> LCD SDA/SCL은 그림처럼 Uno 위쪽 왼쪽 끝 **SDA·SCL 핀**에 꽂아도 되고 A4·A5에 꽂아도 돼요 (같은 신호).

```
             Arduino Uno
           ┌─────────────┐
 좌석1 LED ─┤ D3          │
 좌석2 LED ─┤ D5          │
 좌석3 LED ─┤ D7          │
 좌석4 LED ─┤ D12         │
 좌석5 LED ─┤ D2          │
 좌석6 LED ─┤ D4          │
 좌석7 LED ─┤ D6          │
 좌석8 LED ─┤ D8          │
   RGB  R ─┤ D9          │
   RGB  G ─┤ D10         │
   RGB  B ─┤ D11         │
 확인 버튼 ─┤ A0          │
  LCD SDA ─┤ A4 (SDA)    │
  LCD SCL ─┤ A5 (SCL)    │
  LCD VCC ─┤ 5V          │
   모든 - ─┤ GND         │
           └─────────────┘
```

**좌석 LED 하나 (8번 똑같이)**
`D3 → LED 긴 다리(+)` , `LED 짧은 다리(-) → 220Ω 저항 → GND 칸` (배선도 v2: 저항은 뚜껑의 미니 브레드보드에)

**RGB 모듈**: `R→D9, G→D10, B→D11, -(또는 GND)→GND`
- 모듈 공통 핀에 **`+`** 라고 써 있으면: `alert_box.ino` 위쪽 `RGB_COMMON_ANODE`를 `true`로 바꾸고 그 핀은 5V에 꽂기.
- 모듈에 저항이 없는 맨 RGB LED라면 R·G·B 선마다 220Ω 저항을 하나씩 넣기.

**확인 버튼**: 버튼의 **대각선** 다리 두 개 사용 → 하나는 `A0`, 하나는 `GND`. 저항 필요 없어요.

**LCD**: `GND→GND, VCC→5V, SDA→A4, SCL→A5` (R4·R3 모두 A4/A5 또는 보드 위쪽 SDA/SCL 핀)

> ⚠️ 릴레이·220V는 절대 연결하지 않아요. 이 상자는 USB 5V만 써요.

---

## 3. 코드 올리기

1. Arduino IDE → **라이브러리 매니저** → `LiquidCrystal I2C` (만든 사람 **Frank de Brabander**) 설치
   - R4에서 "호환되지 않을 수 있음" 경고가 떠도 괜찮아요.
2. `box/alert_box/alert_box.ino` 열기
3. 보드 고르기 (위 1번 표) → 포트 고르기 → **업로드 (→ 버튼)**
4. 올라가면 **스스로 점검**: 좌석 LED가 1→8 차례로 한 번씩 켜지고, RGB가 빨강→초록→파랑
5. LCD에 `EXAM GUARD / WAIT JETSON...` 이 보이면 성공

**LCD 글자가 안 보이면**: LCD 뒤 파란 네모(가변저항)를 작은 드라이버로 천천히 돌려요. 그래도 안 되면 시리얼 모니터(115200)에서 `LCD=NONE` 인지 보고 SDA/SCL 선을 확인해요.

### 혼자 시험해 보기 (Jetson 없이)
시리얼 모니터(115200, **줄 끝: 새 줄**)에서 한 줄씩 보내 보세요.
```
HELLO
START,3
ALERT,3,GLASSES,C
ALERT,1,EARPHONE,U
MSG,HELLO TEAM
CLEAR,3
END
```
버튼을 누르면 `ACK,<좌석>` 이 찍혀요. 10초 동안 아무것도 안 보내면 보라색 깜빡임 + `JETSON LINK?` (정상이에요 — Jetson이 2초마다 PING을 보내 줘요).

---

## 4. 불빛 뜻

| RGB 색 | 뜻 |
|---|---|
| 🔵 파랑 | 준비 중 / 시험 시작 후 30초 '평소 모습 익히기' |
| 🟢 초록 | 감시 중, 이상 없음 |
| 🟡 노랑 | "한번 봐 주세요"(check) 알림 있음 |
| 🔴 빨강 | "빨리 확인"(urgent) 알림 있음 |
| 🟣 보라 깜빡임 | Jetson과 연결 끊김 (USB 선 확인) |

| LCD 예 | 뜻 |
|---|---|
| `SEAT 3 GLASSES?` / `URGENT  [1/2]` | 3번 좌석 스마트 글래스 의심, 빨리 확인, 알림 2개 중 1번째 |
| `SEAT 1 EARPHONE?` / `CHECK   [2/2]` | 1번 좌석 이어폰 의심, 한번 봐 주세요 |
| `SEAT 3 CHECKED` | 버튼을 눌러 3번을 확인 처리함 |
| `NEW BT DEVICE` | 새 블루투스 기기가 있는데 어느 좌석인지는 모름 |

알림이 여러 개면 2.5초마다 다음 알림으로 넘어가요. **버튼은 지금 LCD에 보이는 좌석**을 꺼요.

---

## 5. Jetson ↔ 상자 말 (참고)

USB 시리얼 115200, 한 줄 = 명령 하나.

| Jetson → 상자 | 뜻 |
|---|---|
| `HELLO` | 너 상자 맞니? → `READY,ALERTBOX,1` |
| `PING` | 살아 있니? (2초마다) → `PONG` |
| `START,3` | 시험 시작, 좌석 3개 (알림 모두 지움, 파랑) |
| `STATE,CAL` / `STATE,ON` / `STATE,END` | 상태 바꾸기 |
| `ALERT,3,GLASSES,C` | 3번 좌석, 종류 GLASSES/EARPHONE/PHONE/LOOKING/HIDDENCAM, C=check U=urgent |
| `CLEAR,3` / `CLEARALL` | 알림 끄기 |
| `SHOW` | 알림 처음부터 보여 주기 → `LIST,1U 3C` |
| `MSG,TEXT` | LCD 아랫줄에 4초 동안 글자 |
| `END` | 시험 끝 |

| 상자 → Jetson | 뜻 |
|---|---|
| `ACK,3` | 감독관이 버튼으로 3번을 확인함 |
