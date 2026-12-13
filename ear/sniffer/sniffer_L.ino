/*
  👂 귀: ESP32 Wi-Fi 신호 듣기 (엿듣기 모드)

  - 내용은 보지 않는다. 누가(기기 이름표를 해시로 바꾼 값) 얼마나 자주, 얼마나 세게 보냈는지만 센다.
  - 1초마다 기기별로 한 줄씩 USB(Serial 115200)로 Jetson에 보낸다:
        S,<보드>,<초>,<기기해시>,<신호 수>,<평균 신호세기 dBm>,<바이트>
  - 켜질 때 TARGET_SSID(시연용 폰 핫스팟)를 찾아 그 채널에 고정한다.

  올리기 전에 고칠 곳 두 군데:
    BOARD_ID    : 왼쪽 보드는 "L", 오른쪽 보드는 "R"
    TARGET_SSID : 시연용 폰 핫스팟 이름
  Arduino IDE → 보드: "ESP32 Dev Module" → 포트 선택 → 업로드
*/
#include <WiFi.h>
#include "esp_wifi.h"

#define BOARD_ID "L"                  // ★ 오른쪽 보드는 "R"
const char* TARGET_SSID = "netWeeN eric"; // ★ 시연용 폰 핫스팟 이름
int channel = 6;                      // 핫스팟을 못 찾으면 이 채널을 쓴다

struct Entry { uint32_t h; uint16_t n; int32_t rssiSum; uint32_t bytes; };
const int MAX_DEV = 48;
Entry table[MAX_DEV];
int nDev = 0;
uint32_t dropped = 0;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

// 기기 이름표(MAC)를 그대로 저장하지 않고 해시로 바꾼다 (개인정보 보호)
uint32_t hashMac(const uint8_t* m) {
  uint32_t h = 2166136261u;
  const char* salt = "exam-guard";
  for (const char* p = salt; *p; p++) { h ^= (uint8_t)*p; h *= 16777619u; }
  for (int i = 0; i < 6; i++) { h ^= m[i]; h *= 16777619u; }
  return h;
}

void onPacket(void* buf, wifi_promiscuous_pkt_type_t type) {
  const wifi_promiscuous_pkt_t* p = (const wifi_promiscuous_pkt_t*)buf;
  if (p->rx_ctrl.sig_len < 24) return;
  const uint8_t* sender = p->payload + 10;   // 보낸 기기 주소 (802.11 헤더의 두 번째 주소)
  uint32_t h = hashMac(sender);
  int rssi = p->rx_ctrl.rssi;
  int len = p->rx_ctrl.sig_len;

  portENTER_CRITICAL(&mux);
  int i = 0;
  for (; i < nDev; i++) if (table[i].h == h) break;
  if (i == nDev) {
    if (nDev < MAX_DEV) { table[nDev] = {h, 0, 0, 0}; nDev++; }
    else { dropped++; portEXIT_CRITICAL(&mux); return; }
  }
  table[i].n++;
  table[i].rssiSum += rssi;
  table[i].bytes += len;
  portEXIT_CRITICAL(&mux);
}

void setup() {
  Serial.begin(115200);
  delay(500);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(100);

  // 시연용 핫스팟의 채널 찾기
  int n = WiFi.scanNetworks();
  bool found = false;
  for (int i = 0; i < n; i++) {
    if (WiFi.SSID(i) == TARGET_SSID) { channel = WiFi.channel(i); found = true; break; }
  }
  WiFi.scanDelete();
  Serial.printf("INFO,%s,target=%s,found=%d,channel=%d\n", BOARD_ID, TARGET_SSID, found, channel);

  esp_wifi_set_promiscuous(false);
  wifi_promiscuous_filter_t filt;
  filt.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT | WIFI_PROMIS_FILTER_MASK_DATA;
  esp_wifi_set_promiscuous_filter(&filt);
  esp_wifi_set_promiscuous_rx_cb(&onPacket);
  esp_wifi_set_promiscuous(true);
  esp_wifi_set_channel(channel, WIFI_SECOND_CHAN_NONE);
  Serial.printf("READY,%s\n", BOARD_ID);
}

void loop() {
  static uint32_t last = 0;
  static uint32_t sec = 0;
  if (millis() - last < 1000) { delay(5); return; }
  last += 1000;
  sec++;

  Entry snap[MAX_DEV];
  int count;
  uint32_t drop;
  portENTER_CRITICAL(&mux);
  count = nDev;
  memcpy(snap, table, sizeof(Entry) * count);
  nDev = 0;
  drop = dropped;
  dropped = 0;
  portEXIT_CRITICAL(&mux);

  for (int i = 0; i < count; i++) {
    if (snap[i].n == 0) continue;
    Serial.printf("S,%s,%lu,%08lx,%u,%ld,%lu\n", BOARD_ID, (unsigned long)sec, (unsigned long)snap[i].h,
                  snap[i].n, (long)(snap[i].rssiSum / (int32_t)snap[i].n), (unsigned long)snap[i].bytes);
  }
  if (drop) Serial.printf("INFO,%s,dropped=%lu\n", BOARD_ID, (unsigned long)drop);
}
