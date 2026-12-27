#include <Arduino.h>
#include <Adafruit_GC9A01A.h>
#include <ArduinoJson.h>
#include "secure_link.h"

// Prototype wiring for an ESP32-S3 DevKitC and 240x240 GC9A01A.
constexpr int ACTION=4, A_PIN=5, B_PIN=6;
Adafruit_GC9A01A lcd(10, 9, 8);
HardwareSerial uart(1);
SecureLink secure(uart);
enum Mode { Home, Wait, Listen, Think, Speak };
Mode mode = Home;
uint32_t generation = 0, pressed = 0, released = 0;
uint8_t clicks=0;
bool camera=false;
bool mic=false, ambient=true, held=false, down=false, live=false;
bool dirty=true;
void change(Mode next){mode=next;dirty=true;}
void request(const char* event){
  if(!secure.linked()) return;
  char msg[96];
  snprintf(msg,sizeof(msg),"{\"id\":%lu,\"event\":\"%s\"}",(unsigned long)++generation,event);
  secure.send(msg);
}
void toggleCamera(){
  if(!secure.linked()) return;
  camera=!camera;
  secure.send(camera ? "{\"id\":0,\"event\":\"camera-on\"}" : "{\"id\":0,\"event\":\"camera-off\"}");
  dirty=true;
}
void endChat(){
  if(camera)toggleCamera();
  request(live ? "lead-off" : "cancel");
  live=false;
  change(Home);
}
void nextTurn(){
  if(!secure.linked()) return;
  live=true;
  request("live");
  change(Wait);
}
void receive(){
  static bool wasLinked=false;
  String payload=secure.poll();
  bool linked=secure.linked();
  if(linked!=wasLinked){
    wasLinked=linked; dirty=true;
    if(!linked){live=false; mic=false; camera=false; change(Home);}
  }
  if(payload.isEmpty()) return;
  StaticJsonDocument<512> doc;
  if(deserializeJson(doc,payload)) return;
  const char *event=doc["event"]|"";
  if(!strcmp(event,"camera-error")){camera=false;dirty=true;return;}
  if(!strcmp(event,"lead")){
    const char *state=doc["text"]|"";
    mic=!strcmp(state,"on") || !strcmp(state,"auto");dirty=true;return;
  }
  if(!strcmp(event,"ambient")){
    ambient=!strcmp(doc["text"]|"","on");dirty=true;return;
  }
#ifdef MYME_MIRROR
  if(!strcmp(event,"done") || !strcmp(event,"retry") || !strcmp(event,"interrupt") || !strcmp(event,"error")){
    change(Home);
    return;
  }
#else
  if(doc["id"].as<uint32_t>()!=generation)return;
#endif
  if(!strcmp(event,"listening"))change(Listen);
  else if(!strcmp(event,"thinking"))change(Think);
  else if(!strcmp(event,"speaking"))change(Speak);
  else if(live && (!strcmp(event,"done")||!strcmp(event,"retry")||!strcmp(event,"interrupt")))nextTurn();
  else if(!strcmp(event,"done")||!strcmp(event,"error"))endChat();
}
void controls(uint32_t now){
  if(!secure.linked()) return;
  static bool raw=false;
  static uint32_t edge=0;
  bool key=!digitalRead(ACTION);
  if(key!=raw){edge=now;raw=key;}
  if(now-edge>=20 && down!=key){
    down=key;
    if(down){pressed=now;held=false;}
    else if(!held){
      ++clicks;
      released=now;
      if(clicks==3){clicks=0;released=0;toggleCamera();}
    }
  }
  if(down && !held && now-pressed>=450){
    clicks=0;released=0; held=true; if(live)endChat(); else nextTurn();
  }
  if(released && !down && now-released>300){
    released=0;
    auto countClicks=clicks;clicks=0;
    if(countClicks==2){endChat();return;}
    if(mode==Home){
      secure.send(ambient ? "{\"id\":0,\"event\":\"ambient-policy\",\"text\":\"off\"}" : "{\"id\":0,\"event\":\"ambient-policy\",\"text\":\"on\"}");
    }
    else if(live && (mode==Speak || mode==Think))nextTurn();
    else if(!live)endChat();
  }
}
void draw(uint32_t now){
  if(dirty){
    lcd.fillScreen(0);
    lcd.drawCircle(120,120,118,0xF966);
    if(camera){lcd.setTextSize(1);lcd.setTextColor(0x07E0);lcd.setCursor(108,38);lcd.print("CAM");}
    lcd.fillCircle(65,201,7,ambient?0x9A7E:0x339A);
    if(live || mic)lcd.fillCircle(120,26,4,0xFD20);
    lcd.setTextSize(2); lcd.setTextColor(0xFFFF);lcd.setCursor(66,178);
    if(!secure.linked()) lcd.print("Link offline");
    else lcd.print(mode==Listen?"Listening":mode==Wait?"Starting":mode==Think?"Thinking":mode==Speak?"Speaking":"");
    dirty=false;
  }
  static int lastX=-1,lastH=-1;
  int x=mode==Think?int(16*sin(now*0.005f)):0;
  int h=(now%4300<125)?4:mode==Listen?64:mode==Speak?44+int(10*sin(now*.025f)):48;
  for(int pos:{85,155}){
    if(lastX!=-1 && (lastX!=x||lastH!=h))lcd.fillRoundRect(pos+lastX-13,112-lastH/2,26,lastH,min(13,lastH/2),0);
    lcd.fillRoundRect(pos+x-13,112-h/2,26,h,min(13,h/2),0xAFFF);
  }
  lastX=x;lastH=h;
}
void setup(){
  for(int pin:{ACTION,A_PIN,B_PIN})pinMode(pin,INPUT_PULLUP);
  uart.begin(115200,SERIAL_8N1,17,18);
  secure.begin(!digitalRead(ACTION));
  SPI.begin(12,-1,11,10);lcd.begin(40000000);
}
void loop(){
  uint32_t now=millis();receive();
#ifndef MYME_MIRROR
  controls(now);
#endif
  static uint32_t frame=0;
  if(now-frame>=33){frame=now;draw(now);}
  delay(1);
}
