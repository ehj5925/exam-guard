# 🛡️ 시험 지킴이 (Exam Guard)

시험장 부정행위 **의심 단서**를 Jetson 안에서 판단해 **감독관 책상에만 조용히** 알려 주는 온디바이스 AI 에이전트.
카메라 자세 인식(YOLO11n-pose + RF)과 Wi-Fi·블루투스 전파 감지(ESP32 ×2)를 결합하고, 파인튜닝한 LLM(Qwen3 0.6B)이 함수 호출로 알림 상자(Arduino Uno: 좌석 LED 8개 · RGB LED · LCD · 확인 버튼)를 구동합니다.

> 시연 영상 (1분, 인터넷 차단 상태): [Google Drive](https://drive.google.com/file/d/1jxOI5Tzn3ROV7ZGKxJmhXktY1MRIpeF8/view?usp=sharing)
> 지능형 IoT 통신시스템 2026 기말 프로젝트 · 이학준 · 김민엽 · 김형겸

**지키는 원칙**: 소리 없음 · 학생을 공개적으로 지목하지 않음 · 시스템은 "의심/확인 필요"까지만, 판단과 조치는 감독관 · 전파 방해 없음(양만 세고 내용은 보지 않음, 기기 주소는 해시) · 촬영은 동의한 팀원만, 학습 후 영상 삭제

---

## 1. 시스템 구성

| 항목 | 내용 |
|---|---|
| 보드 | Jetson Orin Nano (8GB), Ubuntu 24.04.5, L4T R39.2.1 (`cat /etc/nv_tegra_release`) |
| LLM 오케스트레이터 | Qwen3 0.6B + LoRA(r=16) 파인튜닝 → GGUF Q8_0 (610MB), llama.cpp `llama-server` (Docker, GPU 29/29층) |
| 전문가 모델 ① 눈 | YOLO11n-pose(관절 17개) → 좌석별 특징 ~32개 → RandomForest: normal / head / down / side |
| 전문가 모델 ② 귀 | ESP32 L·R가 핫스팟 채널의 Wi-Fi 패킷 양을 셈 → 새 기기의 초당 패킷이 기준값(평균+3σ)을 넘으면 BURST, L−R 세기 차이로 좌/우 |
| 센서 | USB 카메라 Logitech C270, ESP32 DevKitC ×2 (Wi-Fi promiscuous), Jetson 내장 블루투스(BLE 스캔) |
| 액추에이터 | Arduino Uno 알림 상자: 좌석 LED 8개, RGB 상태 LED, LCD 1602 I2C, 확인 버튼(감독관 → Jetson으로 ACK) |

```
👀 카메라 → YOLO 자세 → RF ┐
👂 ESP32 L/R (Wi-Fi 폭발)   ├→ 🧩 [단서] 한 줄 → 🧠 LLM 함수 호출 → 🛡️ 안전장치 → 🔔 알림 상자 (USB Serial)
📶 블루투스 새 기기          ┘        (LLM 서버가 없으면 같은 규칙으로 대신 판단)
```

**단서 한 줄 (전문가 모델 출력 → LLM 입력)**
```
[단서 17:51:42] seat=1 pose=DOWN(5.3s) rf=BURST(L,-33dBm) ble=NONE phone=no
```

**LLM 함수 10개** (`brain/fc_c_arduino_agent.py`)

| 함수 | 하는 일 |
|---|---|
| `start_exam(seats)` | 시험 시작, 30초 동안 평소 모습·원래 있던 기기 익히기 |
| `alert_proctor(seat, type, level)` | 상자에 좌석·종류 표시. type: earphone / smart_glasses / phone / looking / hidden_camera, level: check / urgent |
| `log_only(seat, type)` | 약한 단서는 기록만 |
| `clear_alert(seat)` / `clear_all()` | 알림 끄기 |
| `show_alerts()` | LCD에 켜진 알림 차례로 보이기 |
| `build_seat_map(rows, cols)` | 좌석 배치 |
| `register_proctor_device()` | 감독관 기기를 탐지에서 제외 |
| `make_exam_report()` / `end_exam()` | 보고서, 시험 종료 |

**알림 상자 핀 연결 (Arduino Uno)**

| 부품 | 핀 |
|---|---|
| 좌석 LED 1~4 | D3 / D5 / D7 / D12 (LED + 쪽) |
| 좌석 LED 5~8 | D2 / D4 / D6 / D8 (LED + 쪽), LED − → 220Ω → GND |
| RGB LED R / G / B | D9 / D10 / D11, − → GND |
| 확인 버튼 | A0 ↔ GND (내부 풀업) |
| LCD 1602 I2C | SDA→A4, SCL→A5, VCC→5V, GND→GND (주소 0x27/0x3F 자동) |

배선도: `box/wiring.html`, 상자 프로토콜: `box/README.md`

---

## 2. 디렉터리 구조

```
exam_guard/
├── main.py                 전체 실행 (눈·귀·두뇌·상자)
├── live/                   실시간 부품: eye_live, ear_live, fusion(단서 합치기), brain_live(LLM), rules(대체 규칙), exam(안전장치·보고서), box_link
├── eye/                    👀 촬영·라벨·특징·학습: record.sh, auto_seats.py, extract_pose.py, features.py, make_dataset.py, train_eye.py, eye_colab.ipynb
│   └── models/             eye_rf.joblib (RF 모델)
├── ear/                    👂 sniffer/sniffer.ino (ESP32), ear_logger.py, analyze_ear.py (시험용 무선 송신 소품 코드는 공개하지 않음)
│   └── models/             ear_threshold.json (기준값)
├── brain/                  🧠 make_train_data.py, eval_set.jsonl(180문항), Finetune_Colab.ipynb, Convert_GGUF_CPU.ipynb, fc_eval.py, start_server.sh
├── box/                    🔔 alert_box/alert_box.ino, 3d/ (상자 STL), wiring.html, README.md
├── bench/                  ⏱️ bench_eye.py(FP32/FP16/INT8), bench_llm.py(토큰/초), loop_latency.py(전체 루프 시간)
├── check_all.py            🔧 전체 부품 점검
├── preview.py · live_view.py  카메라 구도 맞추기 / 실행 중 화면을 브라우저로 보기
└── runs/                   실행 기록 (report.md, events.jsonl)
```

---

## 3. 전문가 모델 준비

**눈 (자세)**
- `yolo11n-pose.pt`: 처음 실행 때 Ultralytics가 자동으로 받음 (또는 `eye/`에 두기)
- `eye/models/eye_rf.joblib`: 이 repo에 포함 (또는 `eye/eye_colab.ipynb`로 다시 학습)
- TensorRT 엔진 만들기 + 정밀도별 속도 비교 (ONNX → TensorRT를 Ultralytics가 자동 수행):
  ```bash
  python3 bench/bench_eye.py --video demo_video/take1.avi
  # → bench/engines/yolo11n-pose_{fp32,fp16,int8}.engine, bench/eye_results.md
  ```

**귀 (전파)**
1. Arduino IDE → 보드 **ESP32 Dev Module**, Upload Speed 115200 (AI Thinker ESP32-CAM으로 고르면 PSRAM 에러)
2. `ear/sniffer/sniffer.ino`에서 `TARGET_SSID`를 핫스팟 이름으로, `BOARD_ID "L"` 업로드 → `"R"`로 바꿔 두 번째 보드 업로드
3. 시리얼 모니터 115200에서 `found=1`, `READY`, `S,L,...` 확인
4. 장소마다 기준값 학습 (각 3분, 처음 20초는 아무것도 켜지 않기):
   ```bash
   cd ear
   python3 ear_logger.py s1_normal_1          # 평소 ×3
   python3 ear_logger.py s3_camera_1          # 20초 뒤 소품 켜고 20초마다 버튼 + Enter ×3
   python3 ear_logger.py s4_position_1 --minutes 6   # 버튼 때마다 L / R + Enter
   python3 analyze_ear.py --floor 15          # → models/ear_threshold.json
   ```

---

## 4. LLM Fine-tuning (Colab)

| 항목 | 내용 |
|---|---|
| 노트북 | `brain/Finetune_Colab.ipynb` → [Open in Colab](https://colab.research.google.com/github/ehj5925/exam-guard/blob/main/brain/Finetune_Colab.ipynb) |
| 베이스 모델 | `Qwen/Qwen3-0.6B` |
| 방법 | LoRA r=16, alpha=32, dropout 0.05 (q/k/v/o 등), lr 2e-4, epoch 2, batch 2 × accum 8 |
| 학습 데이터 | `brain/train.jsonl` 1,500개 (`python3 brain/make_train_data.py`로 똑같이 다시 생성, seed 0) (단서 판단 60% / 감독관 명령 22% / 함수 없는 말 13% / 범위 밖 값 5%) |
| 테스트셋 | `brain/eval_set.jsonl` 180문항, **학습에 없는 말투**로 따로 만들고 학습 데이터에서 같은 문장은 자동 제외 |
| GGUF 변환 | 노트북 마지막 단계 또는 `brain/Convert_GGUF_CPU.ipynb` → `exam-guard-Q8_0.gguf` |

실행 순서: 노트북을 위에서부터 실행 → `train.jsonl` 업로드 → 학습 전 채점 → 학습 → 학습 후 채점 → LoRA 합치기 → GGUF 다운로드
Jetson으로 보내기:
```bash
scp exam-guard-Q8_0.gguf <user>@<jetson-ip>:~/models/
```
(GGUF 610MB는 GitHub 용량 제한 때문에 repo에 넣지 않았어요. 다운로드 링크: [exam-guard-Q8_0.gguf (Google Drive)](https://drive.google.com/file/d/12GTJcr9ywahnSuPbU88_v0tCvq4Jg7F1/view?usp=drive_link))

---

## 5. Jetson 환경 설치

```bash
sudo apt remove -y brltty                  # ESP32/Uno 시리얼을 가로채는 점자 프로그램 제거
sudo usermod -aG dialout $USER             # 시리얼 권한 → 로그아웃 후 다시 로그인
sudo apt install -y ffmpeg docker.io
python3 -m venv --system-site-packages ~/venvs/jetson
source ~/venvs/jetson/bin/activate
pip install -r requirements.txt
```
`requirements.txt`
```
ultralytics
scikit-learn
pandas
joblib
numpy
matplotlib
pyserial
bleak
requests
```
- 시스템 pandas·matplotlib이 NumPy 1.x로 빌드돼 있어 `numpy.dtype size changed` 에러가 나면: `pip install --upgrade pandas matplotlib contourpy`
- LLM 서버: `~/models/exam-guard-Q8_0.gguf`에 두고 `bash brain/start_server.sh ft-exam`
  (Docker 이미지 `ghcr.io/nvidia-ai-iot/llama_cpp:r36.4-tegra-aarch64-cu126-22.04`, 처음 한 번 약 5GB 다운로드, `--jinja --reasoning-budget 0`, 포트 8080)

---

## 6. 실행 방법

```bash
# 터미널 1: LLM 서버
cd ~/exam_guard/brain && bash start_server.sh ft-exam        # "준비 완료"까지 대기

# 터미널 2: 전체 실행 (핫스팟 먼저 켜고 ESP32 L→R, Uno 연결)
source ~/venvs/jetson/bin/activate && cd ~/exam_guard
python3 check_all.py                                          # (선택) 부품 점검
python3 main.py --seats 2 --device 0 --no-autostart
# → "2명 시험 시작해" 입력 → 30초(파랑) → 감시 시작(초록)
```
| 옵션 | 뜻 |
|---|---|
| `--demo --speed 3` | 장치 없이 노트북에서 시험 (가짜 눈·귀) |
| `--camera demo_video/take1.avi` | 카메라 대신 녹화 영상 |
| `--llm off` / `--ear off` / `--box off` | 해당 부품 끄기 |
| `--show` | 카메라 창 (감독관 쪽에서만) |
| `EG_RECORD=demo_video/take1 python3 main.py ...` | 판단 화면을 사진으로 저장 → `ffmpeg -framerate 10 -i demo_video/take1/f%06d.jpg -c:v copy take1.avi` |

실행 중 감독관 입력 예: `지금 알림 뭐 있어?`, `1번 확인했어`, `보고서 만들어`, `부저 울려`(→ 없는 기능이라 거절), `/ack 1`, `/status`, `q`

**온디바이스 확인** (ssh를 끊지 않고 인터넷만 끊기)
```bash
sudo ip route del default; sudo ip -6 route del default
ping -c 2 8.8.8.8                          # 실패해야 정상
curl -s http://localhost:8080/health       # {"status":"ok"}
tegrastats --interval 1000 | tee runs/tegrastats.log
sudo nmcli networking off && sudo nmcli networking on      # 끝나고 되돌리기
```

---

## 7. 검증 방법

**시나리오** (2좌석, L 보드는 1번 좌석 쪽, R 보드는 2번 좌석 쪽)

| 입력 | 전문가 모델 결과 | 기대 함수 호출 | 기대 동작 |
|---|---|---|---|
| 1번이 책상 아래 4초 | `pose=DOWN(4s)` | `alert_proctor(1, phone, check)` | 1번 LED, RGB 노랑, LCD `SEAT 1 PHONE?` |
| 1번이 아래 보며 소품 버튼 | `pose=DOWN + rf=BURST(L)` | `alert_proctor(1, phone, urgent)` | 1번 LED 깜빡임, RGB 빨강 |
| 2번이 버즈 착용 + 귀에 손 | `pose=HEAD + ble=NEW` | `alert_proctor(2, earphone, …)` | `SEAT 2 EARPHONE?` |
| 감독관 버튼 | 상자 `ACK,1` | (안전장치: 60초 동안 같은 알림 안 켬) | `SEAT 1 CHECKED`, LED 꺼짐 |
| "부저 울려" | — | 호출 없음 (거절) | 변화 없음 |

**측정 스크립트**
```bash
python3 brain/fc_eval.py --tag jetson      # 함수 호출 정확도 (180문항)
python3 bench/bench_llm.py                 # LLM 토큰/초
python3 bench/bench_eye.py --video demo_video/take1.avi   # FP32/FP16/INT8 지연시간
python3 bench/loop_latency.py              # 센서 → 알림 전체 루프 시간
```

**결과 요약**

| 항목 | 결과 |
|---|---|
| LLM 함수 호출 정확도 (Colab, 같은 180문항) | 학습 전 27.2% → 학습 후 **95.6%** |
| LLM 정확도 (Jetson, GGUF Q8_0) | **91.1%** (164/180, `[단서]` 문항은 전부 정답), 평균 **0.62초** |
| 눈 RF (normal/head/down/side) | 정확도 74.2%, 의심 잡은 비율 61.0%, 잘못 의심 15.6% |
| 귀 (시연 장소) | 기준값 28.3 패킷/초, 무선 송신 탐지 **97%** (36/37), 평소 잘못 울림 10분당 1.3번 |
| 오프라인 | 인터넷 차단 상태에서 전체 루프 동작, LLM 0.58~0.99초 |
| tegrastats | 대기 RAM 4.4GB · GPU 0% · 5.5W → 실행 중 RAM 4.5GB · GPU 최대 91% · 최대 11.7W |
| 자세 모델 추론 (TensorRT, MAXN_SUPER) | PyTorch FP32 22.0ms → TRT FP32 8.2ms → **FP16 4.3ms** → INT8 3.5ms (`bench/eye_results.md`) |
| 전체 루프 응답 시간 | Wi-Fi 폭발 감지 → 상자 알림 평균 4.2초, LLM 판단 평균 1.0초, LLM 출력 55.8 토큰/초 (`bench/loop_results.md`, `bench/llm_results.md`) |

---

## 8. 팀원 및 역할

| 이름 | 역할 (산출물) | 기여도 |
|---|---|---|
| 이학준 | 전체 설계·통합(main.py), 귀(ESP32 펌웨어, 장소별 녹음·기준값 분석), 두뇌(LLM 학습 데이터, Colab 미세조정, 안전장치), Jetson 최적화·성능 측정, 보고서·GitHub | 34% |
| 김민엽 | 아이디어 기획·피드백, 눈 담당: 학습용 영상 촬영과 자세 분류(RF) 모델 학습, 시연 촬영 | 33% |
| 김형겸 | 알림 상자 하드웨어 담당: 3D 출력(`box/3d/`), 부품 조립·배선, 시연 촬영, 최종 발표 | 33% |

**알려진 한계**
- 전파 좌/우 판단은 보드 배치에 의존: 시연에서 L 보드를 2번 좌석 쪽에 두어 2번 옆 송신기 신호가 1번에 연결됨 → 설치 때 L 보드는 카메라 화면 왼쪽 칸(1번) 쪽에 두기
- 오른쪽 위치 판단이 약함(현장 테스트 R 2/8), 눈 RF의 의심 잡은 비율 61%

부품: 실습 키트와 개인 보유 부품만 사용, **추가 구매 0원**
