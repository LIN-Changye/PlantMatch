#include <Wire.h>

// Nano now responds only to ESP requests. C15 analog output goes to Nano A0.
volatile uint16_t latest = 0;
volatile uint8_t tick = 0;
void sendSoil() {
  uint16_t s = latest;
  uint8_t packet[4] = {0xA5, tick, (uint8_t)(s >> 8), (uint8_t)s};
  Wire.write(packet, sizeof packet);
}

void setup() {
  Serial.begin(115200);
  latest = analogRead(A0);
  Wire.begin(0x66);
  // Do not add AVR internal pull-ups to the shared bus.
  digitalWrite(SDA, LOW);
  digitalWrite(SCL, LOW);
  Wire.onRequest(sendSoil);
  Serial.println("Nano ready: soil target 0x66");
}
void loop() {
  uint16_t sample = analogRead(A0);
  noInterrupts();
  latest = sample;
  ++tick;
  interrupts();
  Serial.print("Nano A0="); Serial.println(sample);
  delay(500);
}
