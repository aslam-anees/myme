#pragma once
#include <Arduino.h>
#include <Preferences.h>
#include <esp_system.h>
#include <mbedtls/md.h>

// HMAC-authenticated frames. No transcript or audio is sent to the display.
class SecureLink {
  uint8_t key[32] = {};
  String session, input, usbInput;
  uint64_t sent = 0, received = 0;
  uint32_t lastRx = 0, provisionStart = 0;
  bool paired = false, provisioning = false, overflow = false, online = false;
  HardwareSerial &wire;

  static String hex(const uint8_t *bytes, size_t n) {
    static const char digits[] = "0123456789abcdef";
    String out;
    out.reserve(n * 2);
    for (size_t i=0; i<n; ++i) {
      out += digits[bytes[i] >> 4]; out += digits[bytes[i] & 15];
    }
    return out;
  }
  static int digit(char c) {
    if (c >= '0' && c <= '9') return c-'0';
    if (c >= 'a' && c <= 'f') return c-'a'+10;
    return -1;
  }
  static bool decode(const String &s, uint8_t *out, size_t n) {
    if (s.length() != n*2) return false;
    for (size_t i=0; i<n; ++i) {
      int a=digit(s[2*i]), b=digit(s[2*i+1]);
      if (a<0 || b<0) return false;
      out[i] = (a<<4)|b;
    }
    return true;
  }
  String sign(const String &message) const {
    uint8_t tag[32];
    mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
        key, sizeof(key), (const unsigned char *)message.c_str(), message.length(), tag);
    return hex(tag, sizeof(tag));
  }
  bool verify(const String &message, const String &tag) const {
    String expected = sign(message);
    if (tag.length() != expected.length()) return false;
    uint8_t diff=0;
    for (size_t i=0; i<expected.length(); ++i) diff |= expected[i] ^ tag[i];
    return diff == 0;
  }
  static String number(uint64_t n) {
    char buf[24]; snprintf(buf, sizeof(buf), "%llu", (unsigned long long)n); return String(buf);
  }
  void frame(const String &payload) {
    if (session.isEmpty() || payload.length()>480 || sent == UINT64_MAX) return;
    String body=hex((const uint8_t *)payload.c_str(), payload.length());
    String seq=number(++sent);
    String tag=sign("D|"+session+"|D|"+seq+"|"+body);
    wire.print("D "); wire.print(seq); wire.print(" "); wire.print(body);
    wire.print(" "); wire.println(tag);
  }
  String process(const String &line) {
    int a=line.indexOf(' '), b=line.indexOf(' ',a+1);
    if (a<0 || b<0) return "";
    String kind=line.substring(0,a), first=line.substring(a+1,b);
    if (kind=="H") {
      uint8_t nonce[16];
      if (!decode(first,nonce,sizeof(nonce)) || !verify("H|"+first,line.substring(b+1))) return "";
      esp_fill_random(nonce,sizeof(nonce));
      String peer=hex(nonce,sizeof(nonce));
      session=sign("S|"+first+"|"+peer);
      sent=received=0; online=false; lastRx=millis();
      wire.print("A "); wire.print(peer); wire.print(" ");
      wire.println(sign("A|"+first+"|"+peer));
      return "";
    }
    if (kind!="D" || session.isEmpty()) return "";
    int c=line.indexOf(' ',b+1);
    if (c<0 || first.isEmpty() || first.length()>20) return "";
    uint64_t seq=0;
    for (size_t i=0;i<first.length();++i) {
      if (first[i]<'0' || first[i]>'9' || seq>(UINT64_MAX-9)/10) return "";
      seq=seq*10+(first[i]-'0');
    }
    if (seq != received+1) return "";
    String body=line.substring(b+1,c), tag=line.substring(c+1);
    if (body.length()>960 || body.length()%2 ||
        !verify("D|"+session+"|H|"+first+"|"+body,tag)) return "";
    uint8_t bytes[481];
    size_t n=body.length()/2;
    if (!decode(body,bytes,n)) return "";
    bytes[n]=0;
    received=seq; lastRx=millis(); online=true;
    String payload((const char *)bytes);
    if (payload=="{\"event\":\"ping\"}") { frame("{\"event\":\"pong\"}"); return ""; }
    return payload;
  }
public:
  explicit SecureLink(HardwareSerial &port): wire(port) {}
  void begin(bool physicalPair) {
    Preferences prefs;
    if (prefs.begin("myme-link",true)) {
      paired=prefs.getBytesLength("key")==sizeof(key) &&
             prefs.getBytes("key",key,sizeof(key))==sizeof(key);
      prefs.end();
    }
    provisioning=physicalPair;
    if (provisioning) {
      provisionStart=millis(); Serial.begin(115200); Serial.println("PAIRING");
    }
  }
  bool linked() const { return online; }
  void send(const String &payload) { if (online) frame(payload); }
  void pollProvision() {
    if (!provisioning) return;
    if (millis()-provisionStart>60000) { provisioning=false; return; }
    while (Serial.available()) {
      char c=Serial.read();
      if (c=='\n') {
        usbInput.trim();
        uint8_t candidate[32];
        if (usbInput.startsWith("PAIR ") && decode(usbInput.substring(5),candidate,sizeof(candidate))) {
          Preferences prefs;
          bool ok=prefs.begin("myme-link",false);
          if (ok) { ok=prefs.putBytes("key",candidate,sizeof(candidate))==sizeof(candidate); prefs.end(); }
          memset(candidate,0,sizeof(candidate)); usbInput="";
          Serial.println(ok?"PAIRED":"PAIR_FAILED");
          if (ok) provisioning=false;
        }
        usbInput="";
      } else if (usbInput.length()<80) usbInput+=c;
      else usbInput="";
    }
  }
  // Returns one authenticated display event, or an empty string.
  String poll() {
    if (provisioning) { pollProvision(); return ""; }
    if (!paired) return "";
    if (!session.isEmpty() && millis()-lastRx>15000) {
      session=""; online=false; sent=received=0;
    }
    while (wire.available()) {
      char c=wire.read();
      if (c=='\n') {
        String result=overflow?"":process(input);
        input=""; overflow=false;
        if (!result.isEmpty()) return result;
      } else if (!overflow) {
        if (input.length()<1200) input+=c;
        else { overflow=true; input=""; }
      }
    }
    return "";
  }
};
