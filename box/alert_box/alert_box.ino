/*
  🔔 시험 지킴이 — 알림 상자 (Arduino Uno R3 / R4 둘 다 됨)

  감독관 책상에만 조용히 보여 준다. 소리 내는 부품은 없다.
    - 좌석 LED 8개 : 1~8번 좌석. 켜짐 = 확인 필요(check), 깜빡임 = 빨리 확인(urgent)
    - RGB LED 1개  : 파랑 = 준비/보정 중, 초록 = 감시 중 이상 없음, 노랑 = check 있음,
                     빨강 = urgent 있음, 보라 깜빡임 = Jetson 연결 끊김
    - LCD 1602     : 윗줄 "SEAT 3 GLASSES?" / 아랫줄 "URGENT  [1/2]" (알림이 여러 개면 2.5초마다 차례로)
    - 확인 버튼    : 지금 LCD에 보이는 좌석을 "확인함"으로 끄고 Jetson에 ACK,<좌석> 을 보낸다.

  배선 (자세한 그림은 box/wiring.html, 배선도 v2)
    좌석 LED 1~8 : D3 D5 D7 D12 D2 D4 D6 D8 → LED 긴 다리(+), 짧은 다리(-) → 220Ω 저항 → GND
                   (뚜껑 감독관 쪽 줄 1~4번 = D3 D5 D7 D12, 그다음 줄 5~8번 = D2 D4 D6 D8)
    RGB 모듈     : R=D9  G=D10  B=D11  -(공통)=GND   ("+" 공통인 모듈이면 아래 RGB_COMMON_ANODE를 true로)
    확인 버튼    : A0 ↔ 버튼 ↔ GND (대각선 다리 두 개 사용, 저항 필요 없음)
    LCD I2C      : GND-GND, VCC-5V, SDA-A4, SCL-A5   (주소 0x27/0x3F 자동으로 찾음)

  Jetson ↔ 상자 (USB 시리얼 115200, 한 줄 = 명령 하나)
    Jetson → 상자 : HELLO | PING | STATE,WAIT|CAL|ON|END | START,<좌석수> | ALERT,<좌석>,<종류>,<C|U>
                    CLEAR,<좌석> | CLEARALL | SHOW | END | MSG,<글자> | TEST
                    종류 = GLASSES EARPHONE PHONE LOOKING HIDDENCAM
    상자 → Jetson : READY,ALERTBOX,1 | PONG | OK,<명령> | ERR,<이유> | ACK,<좌석> | LIST,<3U 5C ...>

  필요한 라이브러리: Arduino IDE → 라이브러리 매니저 → "LiquidCrystal I2C" (Frank de Brabander) 설치
*/
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ---------------- 바꿀 수 있는 설정 ----------------
const uint8_t SEAT_PINS[8] = {3, 5, 7, 12, 2, 4, 6, 8};   // 뚜껑 자리 1~8번 (배선도 v2)
const uint8_t PIN_R = 9, PIN_G = 10, PIN_B = 11;
const uint8_t PIN_BTN = A0;
const bool RGB_COMMON_ANODE = false;   // RGB 모듈 공통 핀에 "+"라고 써 있으면 true
const uint8_t RGB_BRIGHT = 50;         // RGB 밝기 0~255 (조용히 보이게 낮게)
const unsigned long LINK_TIMEOUT = 10000;  // Jetson 소식이 10초 없으면 "연결 끊김"
const unsigned long CYCLE_MS = 2500;       // 알림이 여러 개일 때 LCD 넘기는 간격

// ---------------- 상태 ----------------
const uint8_t MAX_SEAT = 40;
uint8_t level[MAX_SEAT + 1];   // 0 없음, 1 check, 2 urgent
uint8_t kind[MAX_SEAT + 1];    // KIND_TXT 번호
const char* KIND_CODE[] = {"?", "GLASSES", "EARPHONE", "PHONE", "LOOKING", "HIDDENCAM"};
const uint8_t N_KIND = 6;

enum State { ST_WAIT, ST_CAL, ST_ON, ST_END };
State state = ST_WAIT;
uint8_t seats = 0;

LiquidCrystal_I2C* lcd = nullptr;
char shown1[17] = "", shown2[17] = "";
char msgText[17] = "";
unsigned long msgUntil = 0;

unsigned long lastRx = 0;
bool linked = false;          // Jetson이 한 번이라도 말을 걸었나
uint8_t cycleIdx = 0;
unsigned long lastCycle = 0;
uint8_t currentSeat = 0;      // 지금 LCD에 보이는 좌석 (버튼이 끄는 좌석)

char rxBuf[48];
uint8_t rxLen = 0;

// ---------------- 작은 도우미 ----------------
void rgb(uint8_t r, uint8_t g, uint8_t b) {
  if (RGB_COMMON_ANODE) { r = 255 - r; g = 255 - g; b = 255 - b; }
  analogWrite(PIN_R, r);
  analogWrite(PIN_G, g);
  analogWrite(PIN_B, b);
}

void lcdLines(const char* a, const char* b) {
  if (!lcd) return;
  char l1[17], l2[17];
  snprintf(l1, sizeof(l1), "%-16s", a);   // 16칸을 공백으로 채워서 이전 글자를 지운다
  snprintf(l2, sizeof(l2), "%-16s", b);
  if (strcmp(l1, shown1) != 0) { lcd->setCursor(0, 0); lcd->print(l1); strcpy(shown1, l1); }
  if (strcmp(l2, shown2) != 0) { lcd->setCursor(0, 1); lcd->print(l2); strcpy(shown2, l2); }
}

bool i2cHere(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

uint8_t kindFromText(const char* t) {
  for (uint8_t i = 1; i < N_KIND; i++) if (strcmp(t, KIND_CODE[i]) == 0) return i;
  return 0;
}

uint8_t countAlerts(uint8_t lv) {
  uint8_t n = 0;
  for (uint8_t s = 1; s <= MAX_SEAT; s++) if (lv ? level[s] == lv : level[s] > 0) n++;
  return n;
}

// k번째 알림 좌석 (urgent 먼저, 그다음 check, 좌석 번호 순)
uint8_t nthAlertSeat(uint8_t k) {
  for (uint8_t lv = 2; lv >= 1; lv--) {
    for (uint8_t s = 1; s <= MAX_SEAT; s++) {
      if (level[s] == lv) { if (k == 0) return s; k--; }
    }
  }
  return 0;
}

void clearAll() {
  for (uint8_t s = 0; s <= MAX_SEAT; s++) { level[s] = 0; kind[s] = 0; }
  cycleIdx = 0;
  currentSeat = 0;
}

void showMsg(const char* t, unsigned long ms) {
  strncpy(msgText, t, 16);
  msgText[16] = 0;
  msgUntil = millis() + ms;
}

void sendList() {
  Serial.print("LIST");
  bool any = false;
  for (uint8_t s = 1; s <= MAX_SEAT; s++) {
    if (level[s]) {
      Serial.print(any ? " " : ",");
      Serial.print(s);
      Serial.print(level[s] == 2 ? "U" : "C");
      any = true;
    }
  }
  if (!any) Serial.print(",NONE");
  Serial.println();
}

void selfTest() {
  for (uint8_t i = 0; i < 8; i++) { digitalWrite(SEAT_PINS[i], HIGH); delay(120); digitalWrite(SEAT_PINS[i], LOW); }
  rgb(RGB_BRIGHT, 0, 0); delay(250);
  rgb(0, RGB_BRIGHT, 0); delay(250);
  rgb(0, 0, RGB_BRIGHT); delay(250);
  rgb(0, 0, 0);
}

// ---------------- 명령 처리 ----------------
void handle(char* line) {
  lastRx = millis();
  linked = true;
  char* cmd = strtok(line, ",");
  if (!cmd) return;
  char* a = strtok(nullptr, ",");
  char* b = strtok(nullptr, ",");
  char* c = strtok(nullptr, ",");

  if (!strcmp(cmd, "HELLO")) { Serial.println("READY,ALERTBOX,1"); return; }
  if (!strcmp(cmd, "PING")) { Serial.println("PONG"); return; }
  if (!strcmp(cmd, "STATE") && a) {
    if (!strcmp(a, "WAIT")) state = ST_WAIT;
    else if (!strcmp(a, "CAL")) state = ST_CAL;
    else if (!strcmp(a, "ON")) state = ST_ON;
    else if (!strcmp(a, "END")) state = ST_END;
    Serial.println("OK,STATE");
    return;
  }
  if (!strcmp(cmd, "START")) {
    clearAll();
    seats = a ? (uint8_t)constrain(atoi(a), 0, MAX_SEAT) : 0;
    state = ST_CAL;
    Serial.println("OK,START");
    return;
  }
  if (!strcmp(cmd, "ALERT")) {
    int s = a ? atoi(a) : 0;
    uint8_t k = b ? kindFromText(b) : 0;
    if (s < 1 || s > MAX_SEAT || k == 0 || !c) { Serial.println("ERR,ALERT"); return; }
    uint8_t lv = (c[0] == 'U') ? 2 : 1;
    if (lv > level[s]) level[s] = lv;    // 단계는 내려가지 않는다 (CLEAR로만 끔)
    kind[s] = k;
    if (state != ST_ON) state = ST_ON;
    Serial.print("OK,ALERT,"); Serial.println(s);
    return;
  }
  if (!strcmp(cmd, "CLEAR")) {
    int s = a ? atoi(a) : 0;
    if (s < 1 || s > MAX_SEAT) { Serial.println("ERR,CLEAR"); return; }
    level[s] = 0; kind[s] = 0;
    Serial.println("OK,CLEAR");
    return;
  }
  if (!strcmp(cmd, "CLEARALL")) { clearAll(); Serial.println("OK,CLEARALL"); return; }
  if (!strcmp(cmd, "SHOW")) { cycleIdx = 0; lastCycle = 0; sendList(); return; }
  if (!strcmp(cmd, "END")) { clearAll(); state = ST_END; Serial.println("OK,END"); return; }
  if (!strcmp(cmd, "MSG")) { showMsg(a ? a : "", 4000); Serial.println("OK,MSG"); return; }
  if (!strcmp(cmd, "TEST")) { selfTest(); Serial.println("OK,TEST"); return; }
  Serial.println("ERR,UNKNOWN");
}

void readSerial() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      rxBuf[rxLen] = 0;
      if (rxLen) handle(rxBuf);
      rxLen = 0;
    } else if (rxLen < sizeof(rxBuf) - 1) {
      rxBuf[rxLen++] = ch;
    }
  }
}

// ---------------- 버튼 (흔들림 방지) ----------------
void readButton() {
  static bool lastRaw = HIGH, stable = HIGH;
  static unsigned long changed = 0;
  bool raw = digitalRead(PIN_BTN);
  if (raw != lastRaw) { lastRaw = raw; changed = millis(); }
  if (millis() - changed > 30 && raw != stable) {
    stable = raw;
    if (stable == LOW) {               // 눌렀다
      if (currentSeat && level[currentSeat]) {
        Serial.print("ACK,"); Serial.println(currentSeat);
        char t[17];
        snprintf(t, sizeof(t), "SEAT %d CHECKED", currentSeat);
        level[currentSeat] = 0; kind[currentSeat] = 0;
        showMsg(t, 1500);
        lastCycle = 0;
      } else {
        showMsg("NO ALERTS", 1200);
      }
    }
  }
}

// ---------------- 화면·불빛 ----------------
void updateOutputs() {
  unsigned long now = millis();
  bool blinkFast = (now / 250) % 2;      // urgent 좌석 깜빡임 (2Hz)
  bool blinkSlow = (now / 600) % 2;      // 연결 끊김 표시

  for (uint8_t i = 0; i < 8; i++) {
    uint8_t s = i + 1;
    bool on = level[s] == 1 || (level[s] == 2 && blinkFast);
    digitalWrite(SEAT_PINS[i], on ? HIGH : LOW);
  }

  bool lost = linked && (now - lastRx > LINK_TIMEOUT);
  uint8_t nU = countAlerts(2), nAll = countAlerts(0);

  // RGB 상태 불빛
  if (lost) rgb(blinkSlow ? RGB_BRIGHT : 0, 0, blinkSlow ? RGB_BRIGHT : 0);
  else if (nU) rgb(RGB_BRIGHT, 0, 0);
  else if (nAll) rgb(RGB_BRIGHT, RGB_BRIGHT * 2 / 3, 0);
  else if (state == ST_ON) rgb(0, RGB_BRIGHT, 0);
  else if (state == ST_END) rgb(0, 0, 0);
  else rgb(0, 0, RGB_BRIGHT);

  // LCD 아랫줄 메시지가 있으면 잠깐 보여 준다
  const char* msg = (now < msgUntil) ? msgText : nullptr;

  if (lost) { lcdLines("JETSON LINK?", msg ? msg : "CHECK USB CABLE"); currentSeat = 0; return; }

  if (nAll) {
    if (lastCycle == 0 || now - lastCycle > CYCLE_MS) {
      if (lastCycle != 0) cycleIdx++;
      lastCycle = now;
      if (cycleIdx >= nAll) cycleIdx = 0;
    }
    if (cycleIdx >= nAll) cycleIdx = 0;
    currentSeat = nthAlertSeat(cycleIdx);
    char l1[24], l2[24];
    snprintf(l1, sizeof(l1), "SEAT %d %s?", currentSeat, KIND_CODE[kind[currentSeat]]);
    if (strlen(l1) > 16) snprintf(l1, sizeof(l1), "S%d %s?", currentSeat, KIND_CODE[kind[currentSeat]]);
    snprintf(l2, sizeof(l2), "%s  [%d/%d]", level[currentSeat] == 2 ? "URGENT" : "CHECK ", cycleIdx + 1, nAll);
    lcdLines(l1, msg ? msg : l2);
    return;
  }

  currentSeat = 0;
  cycleIdx = 0;
  if (state == ST_WAIT) lcdLines("EXAM GUARD", msg ? msg : (linked ? "READY" : "WAIT JETSON..."));
  else if (state == ST_CAL) lcdLines("CALIBRATING...", msg ? msg : "SIT NORMALLY");
  else if (state == ST_ON) {
    char l1[17];
    if (seats) snprintf(l1, sizeof(l1), "WATCH %d SEATS", seats);
    else snprintf(l1, sizeof(l1), "WATCHING");
    lcdLines(l1, msg ? msg : "ALL QUIET");
  } else lcdLines("EXAM ENDED", msg ? msg : "");
}

void setup() {
  Serial.begin(115200);
  for (uint8_t i = 0; i < 8; i++) pinMode(SEAT_PINS[i], OUTPUT);
  pinMode(PIN_R, OUTPUT); pinMode(PIN_G, OUTPUT); pinMode(PIN_B, OUTPUT);
  pinMode(PIN_BTN, INPUT_PULLUP);
  clearAll();

  Wire.begin();
  uint8_t addr = 0;
  if (i2cHere(0x27)) addr = 0x27;
  else if (i2cHere(0x3F)) addr = 0x3F;
  else for (uint8_t a = 0x20; a < 0x40 && !addr; a++) if (i2cHere(a)) addr = a;
  if (addr) {
    lcd = new LiquidCrystal_I2C(addr, 16, 2);
    lcd->init();
    lcd->backlight();
  }
  selfTest();
  updateOutputs();
  Serial.print("READY,ALERTBOX,1,LCD=");
  if (addr) Serial.println(addr, HEX); else Serial.println("NONE");
}

void loop() {
  readSerial();
  readButton();
  static unsigned long lastDraw = 0;
  if (millis() - lastDraw >= 50) { lastDraw = millis(); updateOutputs(); }
}
