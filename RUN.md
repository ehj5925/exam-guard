# 🛡️ 시험 지킴이 — 전체 실행 가이드 (`main.py`)

```
👀 카메라 → 자세 → RF ┐
👂 ESP32 L/R + 블루투스 ├→ 🧩 [단서] 한 줄 → 🧠 LLM 함수 호출 → 🛡️ 안전장치 → 🔔 알림 상자
📱 (선택) 휴대폰 찾기  ┘                    (LLM이 없으면 같은 규칙으로 대신)
```

---

## 1. 노트북에서 미리 해 보기 (카메라·보드·LLM 없어도 됨, 5분)

PowerShell (윈도우)에서 한 줄씩:
```
cd $HOME\Downloads\exam_guard
pip install numpy requests pyserial
python main.py --demo --speed 3
```
- 가짜 눈(정해 둔 각본) + 가짜 전파 기록(왼·가운데·오른 몰래카메라, 에어팟)이 흘러가요.
- 처음 30초(빠르게 하면 10초)는 **파란불 = 평소 모습 익히는 중**이라 조용해요.
- 그다음 `🔔 1번 이어폰 — 빨리 확인` 같은 줄이 나오면 성공!
- 상자가 없으면 상자에 보낼 명령이 `[상자(화면)] ALERT,1,EARPHONE,U` 처럼 화면에 나와요.
- **알림 상자(Uno)를 노트북에 꽂고** 돌리면 진짜 상자에 불이 들어와요 (포트는 자동으로 찾아요).
- 끝내기: `q` + Enter → `runs/<날짜_시각>/report.md` 보고서가 생겨요.

실행 중에 써 볼 것 (Enter로 보냄):
```
/status            지금 상태
/pose 2 down 4     2번 좌석이 4초 동안 책상 아래 보는 척
/burst R           오른쪽에서 Wi-Fi 폭발이 난 척
/ack 1             상자 버튼 누른 척 (1번 확인)
/help              전체 목록
```

---

## 2. Jetson에서 진짜로 (금요일)

### 2-1. 한 번만 준비
```
sudo apt remove -y brltty
sudo usermod -aG dialout $USER
```
→ **로그아웃했다가 다시 로그인** (안 하면 USB 포트를 못 열어요)
```
source ~/venvs/jetson/bin/activate
pip install pyserial bleak requests
```

### 2-2. 파일이 제자리에 있는지 확인
| 파일 | 어디서 | 없으면 |
|---|---|---|
| `~/models/exam-guard-Q8_0.gguf` | Colab에서 받은 LLM | LLM 없이 규칙으로 돌아가요 |
| `~/exam_guard/eye/models/eye_rf.joblib` | Colab 눈 학습 결과 | **눈이 꺼져요** — 꼭 넣기 |
| `~/exam_guard/eye/seats.json` | 아래 2-3에서 새로 그림 | 화면을 세로로 N등분해서 씀 |
| `~/exam_guard/ear/models/ear_threshold.json` | 귀 녹음 후 `analyze_ear.py` | 가짜 기준값으로 돌아가요 (경고 나옴) |

### 2-3. 좌석 칸 다시 그리기 (카메라를 시연 자리에 놓은 뒤, 2분)
```
cd ~/exam_guard/eye
bash record.sh seatcheck
```
팀원들이 자리에 앉은 채 5초 뒤 `q`
```
python3 draw_seats.py data/videos/round_seatcheck.mp4
rm data/videos/round_seatcheck.mp4
```
- **화면 왼쪽 사람이 1번**, 그다음 2번, 3번 순서로 드래그 → Enter, 다 했으면 Esc.
- 👂 **L 보드는 카메라 화면에서 1번 좌석 쪽 끝**, **R 보드는 마지막 좌석 쪽 끝**에 둬요.
  (그래야 "왼쪽에서 Wi-Fi 폭발" = 1번 좌석 쪽이 맞아요.)

### 2-4. 켜기 (터미널 2개)
터미널 1 — LLM 서버:
```
cd ~/exam_guard/brain
bash start_server.sh ft-exam
```
`준비 완료`가 나오면 터미널 2:
```
source ~/venvs/jetson/bin/activate
cd ~/exam_guard
python3 main.py --seats 3 --device 0
```
- 시작하면 USB 장치를 알아서 찾아요: `알림 상자`, `귀 ESP32 L`, `귀 ESP32 R` 이 보여야 해요.
- 처음 30초 **파란불**: 모두 평소처럼 앉아 있고, 에어팟·소품은 켜지 않기.
- **초록불**이 되면 감시 시작. 이제 연기 시작!
- 카메라 화면도 보고 싶으면 `--show` (학생 쪽에서 안 보이게!). 휴대폰도 찾으려면 `--phone`.

### 2-5. 감독관이 말로 하기 (LLM이 켜져 있을 때)
그냥 한국어로 치고 Enter:
```
3번 확인했어
지금 알림 뭐 있어?
내 폰 등록해
보고서 만들어
부저 울려          ← "그 기능은 없어요"라고 거절해야 정상
```
`q` 로 끝내면 알림이 꺼지고 보고서가 저장돼요.

---

## 3. 일부만 진짜로 돌리기

| 상황 | 명령 |
|---|---|
| 보드가 아직 없음 (카메라만 진짜) | `python3 main.py --seats 3 --ear fake` |
| 카메라 없음 (보드만 진짜) | `python3 main.py --seats 3 --eye fake` |
| LLM 없이 규칙만 | `python3 main.py --seats 3 --llm off` |
| 상자 없이 화면으로 | `python3 main.py --seats 3 --box off` |
| 녹화 영상으로 눈 시험 | `python3 main.py --seats 3 --camera eye/data/videos/round_01.mp4` |
| 시험을 손으로 시작 | `python3 main.py --no-autostart` 후 `/start 3` 또는 "3명 시험 시작해" |

---

## 4. 판단은 이렇게 해요 (발표용 요약)

1. **눈**: 1초마다 좌석별로 최근 10초의 자세를 보고 RF가 normal/head/down/side 를 고름.
   시험 시작 30초는 그 사람의 **평소 모습**(기준)을 익히는 시간. 최근 3번 중 2번 같아야 인정.
2. **귀**: 시작 20초에 들린 기기는 '원래 있던 기기'. 새 기기가 1초에 기준값보다 많이 보내면 **BURST**,
   L·R 신호 세기 차이로 왼·가운데·오른쪽. 새 블루투스 기기는 **머리 쪽 손 자세가 나온 좌석**의 것으로 봄.
3. **합치기**: 무슨 일이 생기면 3초 더 기다려 같은 좌석의 단서를 모아 `[단서 …]` 한 줄로 만듦.
4. **두뇌**: LLM이 함수를 고름 (`alert_proctor` / `log_only` / 이상 없음).
5. **안전장치**
   - 함수 이름·값 범위·좌석 번호가 단서와 맞는지 확인 → 틀리면 LLM 답 대신 **규칙** 사용
   - 같은 알림이 켜져 있으면 다시 안 켬, 더 급한 알림이 있으면 약한 알림으로 덮지 않음
   - 감독관이 확인한 좌석은 60초 동안 같은 알림을 다시 안 켬 (`--cooldown`)
   - 1분에 알림 6개가 넘으면 나머지는 기록만
6. **보고서** `runs/…/report.md`: LLM 응답 시간, LLM과 규칙이 같은 답을 낸 비율, 감독관 확인까지 걸린 시간 → 인수인계서 결과표에 그대로 옮기면 돼요.

---

## 5. 잘 안 될 때

| 증상 | 해결 |
|---|---|
| `알림 상자를 못 찾아서 화면에…` | Uno USB 선이 데이터 선인지, `ls /dev/ttyACM* /dev/ttyUSB*`, dialout 그룹(재로그인) |
| 상자 LCD에 `JETSON LINK?` 보라 깜빡임 | `main.py`가 꺼졌거나 USB 선 빠짐 |
| `ESP32를 못 찾았어요` | 핫스팟 켰는지(2.4GHz), 보드에 `found=1` 나오는지(Arduino 시리얼 모니터), brltty 지웠는지 |
| `LLM 서버가 없어요` | 터미널 1에서 `bash start_server.sh ft-exam`이 `준비 완료`인지. 켜면 30초 안에 자동 연결 |
| `눈 모델이 없어요` | `eye/models/eye_rf.joblib` 위치 확인 |
| 알림이 너무 자주 | 30초 보정 때 모두 평소 자세였는지, `seats.json` 칸이 사람에 맞는지 `--show`로 확인 |
| 블루투스 `시작 실패` | `bluetoothctl power on`, `sudo systemctl start bluetooth` |
