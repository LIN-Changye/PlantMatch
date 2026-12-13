#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <Wire.h>
#include <math.h>
#include <time.h>

const char* WIFI_NAME = "LINCHANGYE 0201";
const char* WIFI_PASSWORD = "08&aG319";
const char* SERVER_URL = "http://192.168.137.1:5000/api/v1/readings";
const bool SOIL_ON_ESP = false; // true ONLY if soil is physically wired to ESP A0.

const uint8_t AHT_ADDR = 0x38, LIGHT_ADDR = 0x23, NANO_ADDR = 0x66;
String runId;
unsigned long sequenceId = 0;
bool calibrated = false;
uint8_t lastPayload[5];
uint8_t repeats = 0;

bool sendCommand(uint8_t addr, const uint8_t* bytes, size_t n) {
  Wire.beginTransmission(addr);
  Wire.write(bytes, n);
  int rc = Wire.endTransmission();
  if (rc) Serial.printf(" addr=%02X cmd=%02X err=%d", (unsigned)addr, (unsigned)bytes[0], rc);
  return rc == 0;
}
bool fetchBytes(uint8_t addr, uint8_t *out, uint8_t n) {
  int got = Wire.requestFrom((int)addr, (int)n);
  if (got != n) {
    Serial.printf(" addr=%02X got=%d/%d", (unsigned)addr, got, (int)n);
    return false;
  }
  for (uint8_t i=0; i<n; ++i) out[i] = Wire.read();
  return true;
}

void readAir(float &temp, float &rh) {
  temp = rh = NAN;
  if (!calibrated) {
    uint8_t status;
    if (!fetchBytes(AHT_ADDR, &status, 1)) return;
    if (status & 0x80) { Serial.print(" busy"); return; }
    if (!(status & 8)) {
      const uint8_t init[] = {0xE1,0x08,0};
      if (!sendCommand(AHT_ADDR,init,3)) return;
      delay(500);
    }
    calibrated = true;
  }
  const uint8_t start[] = {0xAC,0x33,0};
  if (!sendCommand(AHT_ADDR,start,3)) return;
  delay(110);
  uint8_t b[6];
  if (!fetchBytes(AHT_ADDR,b,6)) return;
  Serial.print(" raw=");
  for (int j=0; j<6; ++j) Serial.printf("%02X",(unsigned)b[j]);
  if ((b[0]&0x80) || !(b[0]&8)) {
    calibrated=false;
    Serial.print(" status-error");
    return;
  }
  if (!repeats || memcmp(lastPayload,b+1,5)!=0) {
    memcpy(lastPayload,b+1,5);
    repeats=1;
  } else if (repeats<255) ++repeats;
  const uint32_t h = (uint32_t(b[1])<<12) | (uint32_t(b[2])<<4) | (b[3]>>4);
  const uint32_t t = (uint32_t(b[3]&15)<<16) | (uint32_t(b[4])<<8) | b[5];
  if (h==0 || t==0) { Serial.print(" ZERO"); return; }
  if (repeats>=3) { Serial.print(" STALE?"); return; }
  temp = t * (200.0f/1048576.0f) - 50;
  rh = h * (100.0f/1048576.0f);
}

float lightLux() {
  const uint8_t cmd[] = {0x20}; // one high-resolution measurement
  uint8_t b[2];
  if (!sendCommand(LIGHT_ADDR,cmd,1)) return NAN;
  delay(200);
  if (!fetchBytes(LIGHT_ADDR,b,2)) return NAN;
  return ((uint16_t(b[0])<<8) | b[1]) / 1.2f;
}
float soilRaw() {
  if (SOIL_ON_ESP) { Serial.print(" ESP-A0"); return analogRead(A0); }
  uint8_t b[4];
  if (!fetchBytes(NANO_ADDR,b,4)) return NAN;
  if (b[0]!=0xA5 || b[2]>3) { Serial.print(" bad-Nano-packet"); return NAN; }
  Serial.printf(" NanoTick=%u",(unsigned)b[1]);
  return (uint16_t(b[2])<<8) | b[3];
}
String numberOrNull(float value, int decimals) {
    if (!isfinite(value)) return "null";
    return String(value, (unsigned char)decimals);
}

// Volatile FIFO. No flash writes. Keep the newest eight hours at one sample/minute.
const unsigned long PERIOD = 60000UL;
const uint16_t CAPACITY = 480;
struct RoomSample {
  uint32_t ms;
  float values[4];
};
RoomSample samples[CAPACITY];
uint16_t first = 0, pending = 0;
uint32_t sampleDue = 0, sendDue = 0;
uint32_t dropped = 0, reconnectDue = 30000UL;
uint8_t startupSamples = 0;

void takeRoomSample() {
  RoomSample r;
  r.ms=millis();
  readAir(r.values[0],r.values[1]);
  r.values[2]=lightLux();
  r.values[3]=soilRaw();
  Serial.print(" T=");Serial.print(r.values[0]);Serial.print(" H=");Serial.print(r.values[1]);
  Serial.print(" Lux=");Serial.print(r.values[2]);Serial.print(" Soil=");Serial.println(r.values[3]);
  if (pending==CAPACITY) {
    first=(first+1)%CAPACITY; --pending; ++sequenceId; ++dropped;
    Serial.println("RAM full: discarded oldest sample");
  }
  samples[(first+pending)%CAPACITY]=r;
  ++pending;
  Serial.printf("RAM pending=%u\n",(unsigned)pending);
}

bool postOldest() {
  const RoomSample &r=samples[first];
  const float* data=r.values;
  int valid=0;
  for (int i=0;i<4;++i) if (isfinite(data[i])) ++valid;
  String body;
  body.reserve(420);
  body="{\"schema_version\":\"1.0\",\"source\":\"real\",\"device_id\":\"node_01\",\"location_id\":\"demo_01\",";
  body+="\"run_id\":\""+runId+"\",\"sequence_id\":"+String(sequenceId+1)+",";
  body+="\"captured_at\":null,";
  body+="\"temperature_c\":"+numberOrNull(data[0],2)+",";
  body+="\"humidity_pct\":"+numberOrNull(data[1],2)+",";
  body+="\"light_lux\":"+numberOrNull(data[2],2)+",";
  body+="\"soil_raw\":"+numberOrNull(data[3],0)+",";
  body+="\"soil_relative_pct\":null,\"lamp_status\":null,\"quality_flag\":\"";
  body+=(valid ? "partial" : "invalid");
  body+="\"}";
  WiFiClient client;
  HTTPClient http;
  http.begin(client,SERVER_URL);
  http.setTimeout(3000);
  http.addHeader("Content-Type","application/json");
  // Old Receiver ignores these headers. RoomFix estimates UTC on arrival.
  http.addHeader("X-PM-Age-Ms",String((unsigned long)(uint32_t)(millis()-r.ms)));
  http.addHeader("X-PM-Behind",String((unsigned long)(pending-1)));
  http.addHeader("X-PM-Dropped",String((unsigned long)dropped));
  int code=http.POST(body);
  http.end();
  Serial.printf("HTTP=%d\n",code);
  if (code!=201 && code!=200) return false;
  ++sequenceId; first=(first+1)%CAPACITY; --pending;
  Serial.printf("RAM pending=%u\n",(unsigned)pending);
  return true;
}

void setup() {
  Serial.begin(115200);
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_NAME,WIFI_PASSWORD);
  runId = String("room2_")+String(ESP.getChipId(),HEX)+"_"+String((unsigned long)random(1L,2147483647L))+"_"+String(micros());
  Serial.println("Room mode. Connect SW66 now. First reading in 15 s.");
  delay(15000);
  Wire.begin(2,0);
  Wire.setClock(50000UL);
  delay(150);
  sampleDue=millis();
}
void loop() {
  if (int32_t(millis()-sampleDue)>=0) {
    // First 3 samples are 10 seconds apart for a quick battery check.
    sampleDue=millis()+(startupSamples<2 ? 10000UL : PERIOD);
    if (startupSamples<2) ++startupSamples;
    takeRoomSample();
  }
  if (pending && WiFi.status()==WL_CONNECTED && int32_t(millis()-sendDue)>=0) {
    bool ok=postOldest();
    sendDue=millis()+(ok?250UL:10000UL);
  }
  if (WiFi.status()!=WL_CONNECTED && int32_t(millis()-reconnectDue)>=0) {
    Serial.printf("WiFi status=%d; retrying, queue retained\n",(int)WiFi.status());
    WiFi.begin(WIFI_NAME,WIFI_PASSWORD);
    reconnectDue=millis()+30000UL;
  }
  delay(25);
}
