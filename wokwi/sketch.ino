/*
 * sketch.ino — Simulator Node Ultrasonik ESP32 + HC-SR04 (SIMULASI SK3104)
 * ============================================================================
 * Memenuhi Aturan Keras README:
 * 1. Alarm lokal (LED Waspada/Siaga/Awas + Buzzer) dievaluasi langsung di ESP32
 *    dan TIDAK bergantung pada WiFi/MQTT/Cloud (non-blocking loop).
 * 2. Antrean buffer berprioritas di RAM (Alarm > Terbaru > Riwayat): jika penuh,
 *    riwayat non-alarm tertua dibuang lebih dulu; alarm belum terkirim TIDAK
 *    PERNAH dibuang.
 * 3. Publish MQTT memakai QoS 1 (via library 256dpi/MQTT) + msg_id UUID v4 +
 *    retry exponential backoff, menghapus buffer hanya setelah PUBACK sukses.
 * 4. Seluruh payload wajib membawa `"is_simulated": true, "label": "SIMULASI"`.
 * ============================================================================
 */

#include <WiFi.h>
#include <MQTT.h>
#include <time.h>

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #include "secrets.h.example"
#endif

// Pin Perangkat Keras (sesuai diagram.json)
const int PIN_TRIG = 5;
const int PIN_ECHO = 18;
const int PIN_LED_NORMAL = 14;
const int PIN_LED_WASPADA = 25;
const int PIN_LED_SIAGA = 26;
const int PIN_LED_AWAS = 27;
const int PIN_BUZZER = 19;

// Kalibrasi ketinggian sensor di atas dasar sungai (SIMULASI Kab. Sintang)
const float SENSOR_MOUNT_HEIGHT_CM = 600.0f;
const float THRESH_WASPADA_CM = 380.0f;
const float THRESH_SIAGA_CM   = 420.0f;
const float THRESH_AWAS_CM    = 480.0f;

// Interval sampling & kapasitas buffer
const unsigned long SAMPLE_INTERVAL_MS = 5000;
const int MAX_QUEUE_SIZE = 80;

struct QueuedMessage {
  char msgId[37];
  char recordedAtUtc[25];
  float distanceCm;
  float waterLevelCm;
  char status[10];
  int priority; // 1 = Alarm, 2 = Terbaru, 3 = Riwayat
  bool isAlarm;
};

QueuedMessage queueBuf[MAX_QUEUE_SIZE];
int queueCount = 0;

WiFiClient net;
MQTTClient mqttClient(512);

unsigned long lastSampleMs = 0;
unsigned long lastReconnectAttemptMs = 0;
unsigned long backoffMs = 2000;
bool ntpSynced = false;

void generateUuidV4(char* out37) {
  uint32_t r1 = esp_random();
  uint32_t r2 = esp_random();
  uint32_t r3 = esp_random();
  uint32_t r4 = esp_random();
  uint16_t timeHi = (uint16_t)((r2 & 0x0FFF) | 0x4000);
  uint16_t clkSeq = (uint16_t)((r3 & 0x3FFF) | 0x8000);
  snprintf(
    out37, 37,
    "%08lx-%04x-%04x-%04x-%04x%08lx",
    (unsigned long)r1,
    (unsigned int)((r2 >> 16) & 0xFFFF),
    (unsigned int)timeHi,
    (unsigned int)clkSeq,
    (unsigned int)((r3 >> 16) & 0xFFFF),
    (unsigned long)r4
  );
}

void getUtcIso8601(char* out25) {
  struct tm timeinfo;
  if (getLocalTime(&timeinfo, 10)) {
    strftime(out25, 25, "%Y-%m-%dT%H:%M:%SZ", &timeinfo);
    return;
  }
  // Fallback sementara sebelum NTP tersinkron saat WiFi baru nyala
  unsigned long sec = millis() / 1000;
  snprintf(out25, 25, "1970-01-01T%02lu:%02lu:%02luZ", (sec / 3600) % 24, (sec / 60) % 60, sec % 60);
}

float measureDistanceCm() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);

  long durationUs = pulseIn(PIN_ECHO, HIGH, 30000);
  if (durationUs <= 0) {
    return 250.0f;
  }
  return (durationUs * 0.0343f) / 2.0f;
}

const char* evaluateLocalAlarm(float waterCm, bool* outIsAlarm) {
  digitalWrite(PIN_LED_NORMAL, LOW);
  digitalWrite(PIN_LED_WASPADA, LOW);
  digitalWrite(PIN_LED_SIAGA, LOW);
  digitalWrite(PIN_LED_AWAS, LOW);

  if (waterCm >= THRESH_AWAS_CM) {
    digitalWrite(PIN_LED_AWAS, HIGH);
    tone(PIN_BUZZER, 2200, 350);
    *outIsAlarm = true;
    return "AWAS";
  }
  if (waterCm >= THRESH_SIAGA_CM) {
    digitalWrite(PIN_LED_SIAGA, HIGH);
    tone(PIN_BUZZER, 1500, 200);
    *outIsAlarm = true;
    return "SIAGA";
  }
  if (waterCm >= THRESH_WASPADA_CM) {
    digitalWrite(PIN_LED_WASPADA, HIGH);
    tone(PIN_BUZZER, 950, 90);
    *outIsAlarm = true;
    return "WASPADA";
  }

  digitalWrite(PIN_LED_NORMAL, HIGH);
  noTone(PIN_BUZZER);
  *outIsAlarm = false;
  return "NORMAL";
}

// Menurunkan prioritas pesan non-alarm lama (2 -> 3) saat ada data baru masuk
void demoteOlderNonAlarms() {
  for (int i = 0; i < queueCount; i++) {
    if (!queueBuf[i].isAlarm && queueBuf[i].priority == 2) {
      queueBuf[i].priority = 3;
    }
  }
}

void enqueueReading(float distanceCm, float waterCm, const char* status, bool isAlarm) {
  demoteOlderNonAlarms();

  if (queueCount >= MAX_QUEUE_SIZE) {
    // Aturan buffer penuh: buang riwayat non-alarm tertua (priority 3 dulu, lalu 2)
    // JANGAN PERNAH membuang alarm yang belum terkirim!
    int evictIdx = -1;
    for (int prio = 3; prio >= 2 && evictIdx == -1; prio--) {
      for (int i = 0; i < queueCount; i++) {
        if (!queueBuf[i].isAlarm && queueBuf[i].priority == prio) {
          evictIdx = i;
          break;
        }
      }
    }
    if (evictIdx == -1) {
      Serial.println("[BUFFER] Penuh seluruhnya oleh ALARM! Menahan penambahan telemetri baru.");
      return;
    }
    for (int i = evictIdx; i < queueCount - 1; i++) {
      queueBuf[i] = queueBuf[i + 1];
    }
    queueCount--;
    Serial.println("[BUFFER] Penuh: membuang 1 riwayat non-alarm tertua (alarm aman).");
  }

  QueuedMessage& item = queueBuf[queueCount++];
  generateUuidV4(item.msgId);
  getUtcIso8601(item.recordedAtUtc);
  item.distanceCm = distanceCm;
  item.waterLevelCm = waterCm;
  strncpy(item.status, status, sizeof(item.status) - 1);
  item.status[sizeof(item.status) - 1] = '\0';
  item.isAlarm = isAlarm;
  item.priority = isAlarm ? 1 : 2;

  Serial.printf(
    "[LOKAL-SIMULASI] air=%.1f cm | status=%s | prio=%d | antrean=%d/%d\n",
    waterCm, status, item.priority, queueCount, MAX_QUEUE_SIZE
  );
}

int pickHighestPriorityIndex() {
  int bestIdx = -1;
  int bestPrio = 99;
  for (int i = 0; i < queueCount; i++) {
    if (queueBuf[i].priority < bestPrio) {
      bestPrio = queueBuf[i].priority;
      bestIdx = i;
    }
  }
  return bestIdx;
}

void removeQueueAt(int idx) {
  for (int i = idx; i < queueCount - 1; i++) {
    queueBuf[i] = queueBuf[i + 1];
  }
  queueCount--;
}

void tryMaintainNetworkAndPublish() {
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  if (!ntpSynced) {
    configTime(0, 0, "pool.ntp.org", "time.google.com");
    ntpSynced = true;
  }

  if (!mqttClient.connected()) {
    unsigned long now = millis();
    if (now - lastReconnectAttemptMs >= backoffMs) {
      lastReconnectAttemptMs = now;
      Serial.printf("[MQTT] Menghubungkan ke %s:%d (backoff=%lums)...\n", MQTT_BROKER_HOST, MQTT_BROKER_PORT, backoffMs);
      bool ok = false;
      if (strlen(MQTT_USERNAME) > 0) {
        ok = mqttClient.connect(NODE_ID, MQTT_USERNAME, MQTT_PASSWORD);
      } else {
        ok = mqttClient.connect(NODE_ID);
      }

      if (ok) {
        Serial.println("[MQTT] Terhubung ke broker VPS!");
        backoffMs = 2000;
      } else {
        backoffMs = min(backoffMs * 2, 60000UL);
        Serial.printf("[MQTT] Broker putus/gagal, coba ulang dalam %lums (alarm lokal tetap aktif)\n", backoffMs);
      }
    }
    return;
  }

  // Kirim 1 pesan prioritas tertinggi per siklus loop agar tidak memblokir sensor
  if (queueCount > 0) {
    int idx = pickHighestPriorityIndex();
    if (idx >= 0) {
      QueuedMessage& m = queueBuf[idx];
      char payload[360];
      snprintf(
        payload, sizeof(payload),
        "{\"msg_id\":\"%s\",\"node_id\":\"%s\",\"recorded_at_utc\":\"%s\","
        "\"distance_cm\":%.2f,\"water_level_cm\":%.2f,\"local_status\":\"%s\","
        "\"priority\":%d,\"is_alarm\":%s,\"is_simulated\":true,"
        "\"label\":\"SIMULASI\",\"source_device\":\"wokwi-esp32\"}",
        m.msgId, NODE_ID, m.recordedAtUtc, m.distanceCm, m.waterLevelCm,
        m.status, m.priority, m.isAlarm ? "true" : "false"
      );
      const char* topic = m.isAlarm ? MQTT_TOPIC_ALARM : MQTT_TOPIC_TELEMETRY;
      // QoS 1: hapus dari buffer HANYA jika publish() menerima PUBACK (true)
      if (mqttClient.publish(topic, payload, false, 1)) {
        Serial.printf("[MQTT ACK] Terkirim (prio=%d, msg_id=%s) | sisa antrean=%d\n", m.priority, m.msgId, queueCount - 1);
        removeQueueAt(idx);
      } else {
        Serial.println("[MQTT WARN] Publish QoS 1 gagal ACK — pesan tetap disimpan di buffer.");
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_LED_NORMAL, OUTPUT);
  pinMode(PIN_LED_WASPADA, OUTPUT);
  pinMode(PIN_LED_SIAGA, OUTPUT);
  pinMode(PIN_LED_AWAS, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);

  Serial.println("=== EWS Banjir DAS Kapuas (Sintang) — ESP32 Wokwi [SIMULASI] ===");
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  mqttClient.begin(MQTT_BROKER_HOST, MQTT_BROKER_PORT, net);
}

void loop() {
  mqttClient.loop();

  unsigned long now = millis();
  if (now - lastSampleMs >= SAMPLE_INTERVAL_MS) {
    lastSampleMs = now;
    float distCm = measureDistanceCm();
    float waterCm = max(0.0f, SENSOR_MOUNT_HEIGHT_CM - distCm);
    bool isAlarm = false;
    const char* status = evaluateLocalAlarm(waterCm, &isAlarm);
    enqueueReading(distCm, waterCm, status, isAlarm);
  }

  tryMaintainNetworkAndPublish();
  delay(20);
}

