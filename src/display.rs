#[path = "particle_scene.rs"]
mod particle_scene;
#[path = "answer_card.rs"]
mod answer_card;
#[path = "dream.rs"]
mod dream;
use crate::reaction::Face;
use crate::shell::{self, Shell};
use crate::{
    link::{browse, lookup, Hit, Link, Results},
    protocol::Event,
};
use eframe::egui::*;
use std::{sync::mpsc, time::Duration};

const ICE: Color32 = Color32::from_rgb(213, 187, 255);
const DIM: Color32 = Color32::from_rgb(156, 172, 184);
const RED: Color32 = Color32::from_rgb(201, 142, 255);
const WHITE: Color32 = Color32::from_rgb(245, 249, 248);
const WIFI: [&str; 3] = ["Studio", "Home 5G", "Guest"];
const MENU: [&str; 11] = [
    "Talk",
    "Wi-Fi demo",
    "Voice",
    "Ambient memory",
    "Timer",
    "Voice interrupt",
    "Refresh BBC news",
    "Search",
    "Region",
    "Voice detection",
    "Controls",
];
const VOICES: [&str; 4] = ["Priya", "Serena", "Grace", "Danny"];

#[derive(Default)]
struct Button {
    since: Option<f64>,
    pending: Option<f64>,
    double: bool,
    held: bool,
}
#[derive(Debug, PartialEq)]
enum Action {
    Press,
    Double,
    Triple,
    Hold,
}
impl Button {
    fn sample(&mut self, now: f64, down: bool) -> Option<Action> {
        if down {
            let start = *self.since.get_or_insert(now);
            if start == now && self.pending.is_some_and(|at| now - at > 0.30) {
                self.pending = None;
                return Some(if std::mem::take(&mut self.double) {
                    Action::Double
                } else {
                    Action::Press
                });
            }
            if !self.held && now - start >= 0.45 {
                self.held = true;
                self.pending = None;
                self.double = false;
                return Some(Action::Hold);
            }
        } else if let Some(start) = self.since.take() {
            if std::mem::take(&mut self.held) {
                return None;
            }
            if now - start >= 0.45 {
                self.pending = None;
                self.double = false;
                return Some(Action::Hold);
            }
            if self.pending.is_some() {
                if self.double {
                    self.double = false;
                    self.pending = None;
                    return Some(Action::Triple);
                }
                self.double = true;
            }
            self.pending = Some(now);
        } else if self.pending.is_some_and(|at| now - at > 0.30) {
            self.pending = None;
            return Some(if std::mem::take(&mut self.double) {
                Action::Double
            } else {
                Action::Press
            });
        }
        None
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Control {
    Home,
    Roller,
    Action,
}

#[derive(Clone, Copy, PartialEq)]
enum Screen {
    Home,
    Menu,
    SearchInput,
    Browser,
    Prepare,
    Listen,
    Think,
    Speech,
    Reply,
    Wifi,
    Notice,
    Usb,
    History,
    MicResult,
    Voices,
    Timer,
    Confirm,
    Loading,
    Results,
    Article,
}
struct Device {
    console: crate::console::Console,
    link: Option<Link>,
    status: String,
    id: u64,
    screen: Screen,
    button: Button,
    index: usize,
    text: String,
    offset: f32,
    limit: f32,
    ticks: f32,
    usb_until: f64,
    menu_open: bool,
    media: crate::media::Inputs,
    pointer_control: Option<Control>,
    network: Option<usize>,
    internet: bool,
    public_search: bool,
    search_query: String,
    search_capture: bool,
    search_focus: bool,
    search_message: &'static str,
    browser: crate::browser::Browser,
    browser_from_search: bool,
    touch_display: bool,
    ambient: bool,
    camera: bool,
    frame: Option<ColorImage>,
    preview: Option<TextureHandle>,
    options: crate::options::Options,
    online: (mpsc::Sender<Results>, mpsc::Receiver<Results>),
    visuals: (mpsc::Sender<Results>, mpsc::Receiver<Results>),
    visual_id: u64,
    vision: String,
    illustration: String,
    pending_result: Option<(f64, Results)>,
    dream: dream::Dream,
    hits: Vec<Hit>,
    source_list: Option<Screen>,
    target: String,
    checking: String,
    lead: bool,
    auto: bool,
    live: bool,
    resume_at: Option<f64>,
    repeat_until: f64,
    deadline: Option<f64>,
    alert: Option<crate::protocol::Alert>,
    alert_offset: f32,
    clock: f64,
    article: String,
    selected: usize,
    origin: String,
    shell: Option<Shell>,
    mood: Face,
    mood_at: f64,
    mic_level: f32,
    voice: String,
    auditioning: bool,
    activity: f64,
    answer_at: f64,
    scene: Option<(particle_scene::Scene, f64)>,
}
impl Device {
    fn new() -> Self {
        Self::from_link(Link::start())
    }
    fn from_link(link: Option<Link>) -> Self {
        let status = if link.is_some() {
            "Warming up"
        } else {
            "Runtime unavailable"
        };
        Self {
            link,
            console: Default::default(),
            status: status.into(),
            id: 0,
            screen: Screen::Home,
            button: Button::default(),
            index: 0,
            text: String::new(),
            offset: 0.,
            limit: 0.,
            ticks: 0.,
            usb_until: 0.,
            menu_open: false,
            media: crate::media::Inputs::load(),
            pointer_control: None,
            network: None,
            internet: false,
            public_search: std::env::var("MYME_WEB").as_deref() == Ok("1"),
            search_query: String::new(),
            search_capture: false,
            search_focus: false,
            search_message: "",
            browser: Default::default(),
            browser_from_search: false,
            touch_display: false,
            camera: false,
            frame: None,
            preview: None,
            ambient: std::env::var("MYME_AMBIENT").as_deref() != Ok("0"),
            options: Default::default(),
            online: mpsc::channel(),
            visuals: mpsc::channel(),
            visual_id: 0,
            vision: String::new(),
            illustration: String::new(),
            pending_result: None,
            dream: dream::Dream::default(),
            hits: vec![],
            source_list: None,
            target: String::new(),
            checking: String::new(),
            lead: false,
            auto: false,
            live: false,
            resume_at: None,
            repeat_until: 0.,
            deadline: None,
            alert: None,
            alert_offset: 0.,
            clock: 0.,
            article: String::new(),
            selected: 0,
            origin: String::new(),
            shell: None,
            mood: Face::Neutral,
            mood_at: 0.,
            mic_level: 0.,
            voice: String::new(),
            auditioning: false,
            activity: 0.,
            answer_at: 0.,
            scene: None,
        }
    }
    fn react(&mut self, face: Face) {
        if self.mood != face {
            self.mood = face;
            self.mood_at = self.clock;
        }
    }
    fn toggle_ambient(&mut self) {
        self.ambient = !self.ambient;
        if let Some(link) = &mut self.link {
            link.with_text(0, "ambient-policy", if self.ambient { "on" } else { "off" });
        }
    }
    fn open_options(&mut self, tab: usize) {
        self.reset();
        let request = self.options.start(tab);
        self.option_request(request);
    }
    fn option_request(&mut self, request: serde_json::Value) {
        if request["action"] == "cancel" {
            self.command("cancel");
        } else if let Some(link) = &mut self.link {
            link.with_text(0, "options", &request.to_string());
        } else {
            self.options
                .receive(r#"{"error":"Local runtime unavailable"}"#);
        }
    }
    fn toggle_search(&mut self) {
        if std::env::var("MYME_WEB").as_deref() == Ok("0") {
            self.notice("Network disabled at launch.");
            return;
        }
        self.public_search = !self.public_search;
        if let Some(link) = &mut self.link {
            link.with_text(
                0,
                "web-policy",
                if self.public_search { "on" } else { "off" },
            );
        }
    }
    fn refresh_feed(&mut self) {
        if !self.public_search {
            self.notice("Public search is off.");
            return;
        }
        if let Some(link) = &mut self.link {
            link.send(0, "refresh-feed");
        }
        self.notice("Refreshing public headlines…");
    }
    #[cfg(test)]
    fn expression(&self, now: f64) -> Face {
        use Screen::*;
        let idle = now - self.activity;
        match self.screen {
            Home if self.status == "Runtime unavailable" => Face::Dismay,
            Home if now < 3.6 => Face::Wave,
            Home if idle > 60. => Face::Sleep,
            Home => Face::Neutral,
            Listen | Prepare => Face::Huh,
            Loading => Face::Nerd,
            Results if idle < 2.5 && self.index == 0 => Face::Stars,
            Results | Wifi => Face::Nerd,
            Voices if self.auditioning => Face::Silly,
            Voices => Face::Neutral,
            Timer if self.deadline.is_some_and(|d| now >= d) => Face::Party,
            Timer if self.deadline.is_some() && idle < 3.2 => Face::Yes,
            Timer => Face::Neutral,
            Reply if idle > 6. => Face::Neutral,
            Notice if idle > 5. => Face::Neutral,
            Speech | Reply | Notice
                if now - self.mood_at > 3.6
                    && matches!(
                        self.mood,
                        Face::Yes | Face::No | Face::Wave | Face::Flex | Face::Clap
                    ) =>
            {
                Face::Neutral
            }
            _ => self.mood,
        }
    }
    fn command(&mut self, op: &str) {
        self.react(Face::Neutral);
        self.id += 1;
        self.console.command(op);
        self.auditioning = op.starts_with("voice/");
        if let Some(l) = self.link.as_mut() {
            l.send(self.id, op)
        }
    }
    fn go(&mut self, screen: Screen) {
        if self.screen == Screen::Browser && screen != Screen::Browser {
            self.browser.action(crate::browser::Action::Close);
        }
        if self.screen == Screen::SearchInput
            && screen != Screen::SearchInput
            && (self.search_capture || self.search_message == "Searching…")
        {
            self.search_capture = false;
            self.command("cancel");
        }
        if self.screen == Screen::Loading
            && !matches!(
                screen,
                Screen::Loading | Screen::Think | Screen::Results | Screen::Article
            )
        {
            crate::link::cancel_lookup();
        }
        self.index = 0;
        self.offset = 0.;
        self.limit = 0.;
        self.ticks = 0.;
        if !matches!(screen, Screen::Reply | Screen::Speech | Screen::Prepare | Screen::Listen) {
            self.scene = None;
        }
        self.screen = screen;
        if !matches!(
            screen,
            Screen::Usb | Screen::History | Screen::MicResult | Screen::Listen | Screen::Prepare
        ) {
            self.usb_until = 0.
        }
    }
    fn stop_live(&mut self) {
        self.resume_at = None;
        self.repeat_until = 0.;
        if self.live {
            self.live = false;
            self.auto = false;
            self.lead = false;
            self.command("lead-off");
        }
    }
    fn hold(&mut self) {
        if self.live {
            self.reset();
        } else if self.usb_until > 0. || self.status == "Runtime unavailable" {
            self.listen();
        } else {
            self.live = true;
            self.listen();
        }
    }
    fn set_camera(&mut self, on: bool) {
        self.camera = on;
        self.preview = None;
        self.frame = None;
        if let Some(link) = &mut self.link {
            link.take_frame();
            link.send(0, if on { "camera-on" } else { "camera-off" });
        }
    }
    fn home_gesture(&mut self, action: Action) {
        self.activity = self.clock;
        if let Some(alert) = &self.alert {
            if let Some(link) = &mut self.link {
                let op = if matches!(action, Action::Double) {
                    "alert-snooze"
                } else {
                    "alert-dismiss"
                };
                link.with_text(0, op, &alert.id.to_string());
            }
            return;
        }
        match action {
            Action::Press if self.camera && !self.live => self.reset(),
            Action::Press if matches!(self.screen, Screen::Listen | Screen::Prepare) => {
                self.reset();
            }
            Action::Press => self.select(),
            Action::Triple => {
                let enable = !self.camera;
                if !self.live && self.screen != Screen::Home {
                    self.reset();
                }
                self.set_camera(enable);
            }
            Action::Double => self.back(),
            Action::Hold => self.hold(),
        }
    }
    fn back(&mut self) {
        use Screen::*;
        match self.screen {
            Browser if self.browser_from_search => {
                self.search_focus = true;
                self.go(SearchInput);
            }
            SearchInput | Wifi | Voices | Timer if !self.live => {
                if self.auditioning {
                    self.command("cancel");
                }
                self.go(Menu);
            }
            Confirm if !self.live && matches!(self.target.as_str(), "lead" | "auto") => {
                self.go(Menu);
            }
            History | MicResult if self.usb_until > 0. => self.go(Usb),
            Article if !self.live && !self.hits.is_empty() => self.select(),
            _ => self.reset(),
        }
    }
    fn reset(&mut self) {
        if self.camera {
            self.set_camera(false);
        }
        self.reset_voice();
    }
    fn reset_voice(&mut self) {
        self.search_capture = false;
        if self.usb_until > 0. {
            if let Some(link) = self.link.as_mut() {
                link.send(self.id, "type-c-off");
            }
            self.usb_until = 0.;
        }
        if self.live {
            self.stop_live();
        } else {
            self.command("cancel");
        }
        crate::link::cancel_lookup();
        self.visual_id = 0;
        self.pending_result = None;
        self.dream.begin(self.id);
        self.illustration.clear();
        self.go(Screen::Home);
        self.text = String::new();
        self.hits.clear();
        self.article.clear();
        self.source_list = None;
    }
    fn notice(&mut self, msg: &str) {
        self.activity = self.clock;
        if self.live {
            self.resume_at = Some(self.clock + 2.);
        }
        self.go(Screen::Notice);
        self.react(
            if msg.starts_with("No results")
                || msg.starts_with("No instant")
                || msg.starts_with("No matching")
            {
                Face::Huh
            } else if msg.starts_with("Opened")
                || msg.starts_with("Demo connected")
                || msg.starts_with("Timer cancelled")
            {
                Face::Yes
            } else {
                Face::cue(msg).unwrap_or(Face::Pensive)
            },
        );
        self.text = msg.into()
    }
    fn listen(&mut self) {
        self.resume_at = None;
        // Duplicate listen requests must not discard the first words.
        if matches!(self.screen, Screen::Prepare | Screen::Listen) {
            return;
        }
        self.dream.begin(self.id);
        self.illustration.clear();
        self.visual_id = 0;
        if self.usb_until > 0. {
            self.text.clear();
            self.go(Screen::Prepare);
            self.command("mic-test");
            return;
        }
        self.text = String::new();
        if !self.article.is_empty() {
            self.go(Screen::Prepare);
            self.read_command(if self.live { "live-page" } else { "ask-page" });
            return;
        }
        self.source_list = match self.screen {
            Screen::Results | Screen::Wifi => Some(self.screen),
            Screen::Article if self.target == "search" => Some(Screen::Results),
            _ => None,
        };
        if self.source_list != Some(Screen::Results) {
            self.hits.clear();
        }
        self.go(Screen::Prepare);
        if self.status == "Runtime unavailable" {
            self.notice("Run Setup and restart Myme.");
            return;
        }
        self.command(if self.live { "live" } else { "listen" });
    }
    fn read_command(&mut self, op: &str) {
        self.react(Face::Nerd);
        self.id += 1;
        self.console.command(op);
        if let Some(link) = self.link.as_mut() {
            link.with_text(self.id, op, &self.article);
        }
    }
    fn read_result(&mut self, body: String, source: &str) {
        self.read_result_with_fact(body, source, None);
    }
    fn read_result_with_fact(&mut self, body: String, source: &str, fact: Option<String>) {
        self.article = body;
        self.origin = source.chars().take(22).collect();
        self.text.clear();
        if !self.live || self.link.is_none() || self.status == "Runtime unavailable" {
            self.text.clone_from(&self.article);
            self.go(Screen::Article);
        } else {
            self.go(Screen::Think);
            if let Some(payload) = fact {
                self.react(Face::Nerd);
                self.id += 1;
                self.console.command("read-fact");
                if let Some(link) = self.link.as_mut() {
                    link.with_text(self.id, "read-fact", &payload);
                }
            } else {
                self.read_command("read");
            }
            if matches!(
                self.target.as_str(),
                "weather" | "forecast" | "movie" | "fact" | "research" | "headlines"
            ) {
                // The next live question is a device turn, not a page search.
                self.article.clear();
            }
        }
    }
    fn snippet(&mut self) {
        let hit = &self.hits[self.selected];
        let summary = if hit.body.is_empty() {
            hit.title.clone()
        } else {
            hit.body.clone()
        };
        let mut snippet = Hit {
            title: hit.title.clone(),
            page: 0,
            source: hit.source.clone(),
            body: summary.clone(),
            detail: String::new(),
            measure: None,
            url: String::new(),
        };
        if snippet.source.is_empty() {
            snippet.source = "Search snippet".into();
        }
        let payload = snippet.evidence(&self.target, &self.checking, &self.vision);
        self.read_result_with_fact(summary, "Search snippet", Some(payload));
    }
    fn provider(&self) -> &'static str {
        match self.target.as_str() {
            "fact" => "WIKIMEDIA",
            "images" => "DDG IMAGES",
            "news" => "BING NEWS",
            "instant" => "DDG ANSWER",
            "forecast" => "OPEN-METEO",
            "web" => "BING WEB",
            "maps" => "GOOGLE MAPS",
            "youtube" => "YOUTUBE",
            "weather" => "OPEN-METEO",
            "lead" => "AMBIENT MEMORY",
            "auto" => "VOICE INTERRUPT",
            _ => "WIKIPEDIA",
        }
    }
    fn timer_text(&self) -> String {
        match self.deadline {
            None => "No active timer".into(),
            Some(end) if end <= self.clock => "Time’s up!".into(),
            Some(end) => {
                let n = (end - self.clock).ceil() as u64;
                format!("{:02}:{:02}:{:02}", n / 3600, n / 60 % 60, n % 60)
            }
        }
    }
    fn poll(&mut self, now: f64) {
        self.clock = now;
        if self.live && self.resume_at.is_some_and(|at| now >= at) {
            self.resume_at = None;
            self.listen();
        }
        while let Some(e) = self.link.as_ref().and_then(|l| l.rx.try_recv().ok()) {
            self.apply(e, now);
        }
        if let Some(frame) = self.link.as_ref().and_then(Link::take_frame) {
            self.apply(frame, now);
        }
        while let Ok((id, hits)) = self.visuals.1.try_recv() {
            if self.internet && id == self.visual_id {
                if let Some(hit) = hits.first() {
                    self.dream.receive(&hit.body);
                    self.illustration = hit.title.chars().take(21).collect();
                    self.vision = format!("{} {}", hit.title, hit.detail);
                }
                self.visual_id = 0;
            }
        }
        // Give concurrent vision a short head start, but keep slow images off
        // the speech critical path. Late photos still animate into the reply.
        let ready = self
            .pending_result
            .as_ref()
            .is_some_and(|(until, (id, _))| {
                now >= *until || *id != self.visual_id || *id != self.id
            });
        let mut deferred = if ready {
            self.pending_result.take()
        } else {
            None
        };
        loop {
            let (id, hits) = if let Some((_, result)) = deferred.take() {
                result
            } else if let Ok((id, hits)) = self.online.1.try_recv() {
                if id == self.id
                    && self.internet
                    && self.screen == Screen::Loading
                    && id == self.visual_id
                    && hits.first().is_some_and(|hit| hit.page == 0)
                {
                    self.pending_result = Some((now + 0.35, (id, hits)));
                    continue;
                }
                (id, hits)
            } else {
                break;
            };
            if !self.internet || id != self.id || self.screen != Screen::Loading {
                continue;
            }
            if hits.is_empty()
                && matches!(self.target.as_str(), "web" | "news")
                && !self.hits.is_empty()
            {
                self.snippet();
                continue;
            }
            if hits.is_empty() {
                if self.live
                    && matches!(
                        self.target.as_str(),
                        "fact" | "movie" | "weather" | "forecast" | "research" | "headlines"
                    )
                {
                    self.read_result(
                        "I couldn’t find a reliable result for that lookup.".into(),
                        "Lookup failed",
                    );
                    continue;
                }
                if self.target == "instant" {
                    self.notice("No instant answer. Try Search the web for…");
                } else {
                    self.notice("No results. Check your connection.");
                }
                continue;
            }
            if hits[0].page == 0 {
                let hit = &hits[0];
                if !hit.body.is_empty() {
                    // A conditional film match can be a different work from the
                    // ASR title. Do not pair its answer with the first image.
                    if self.target == "movie" && hit.body.starts_with("If you meant ") {
                        self.dream.begin(id);
                        self.illustration.clear();
                        self.vision.clear();
                        self.visual_id = id + 1;
                        lookup(
                            self.visuals.0.clone(),
                            self.visual_id,
                            hit.title.clone(),
                            0,
                            "artwork".into(),
                        );
                    }
                    let payload = hit.evidence(&self.target, &self.checking, &self.vision);
                    self.read_result_with_fact(hit.body.clone(), &hit.source, Some(payload));
                } else if self.target == "instant" {
                    self.read_result(hit.title.clone(), "DuckDuckGo");
                } else {
                    self.go(Screen::Article);
                    self.text.clone_from(&hit.title);
                }
            } else {
                self.activity = now;
                self.hits = hits;
                self.go(Screen::Results)
            }
        }
    }
    fn apply(&mut self, e: Event, now: f64) {
        if e.id == 0 && e.event == "feed" {
            if !self.live && self.screen == Screen::Notice {
                self.notice(&e.text);
            }
            return;
        }
        if e.id == 0 && e.event == "camera-error" {
            if self.camera {
                self.set_camera(false);
                self.notice(&e.text);
            }
            return;
        }
        if e.id == 0 && e.event == "camera-frame" {
            if self.camera && e.text.len() == 144 * 108 * 6 && e.text.is_ascii() {
                let bytes: Result<Vec<_>, _> = e
                    .text
                    .as_bytes()
                    .chunks_exact(2)
                    .map(|pair| u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16))
                    .collect();
                if let Ok(rgb) = bytes {
                    self.frame = Some(ColorImage::from_rgb([144, 108], &rgb));
                }
            }
            return;
        }
        if e.id == 0 && e.event == "options" {
            self.options.receive(&e.text);
            return;
        }
        if e.id == 0 && e.event == "ambient" {
            self.ambient = e.text == "on";
            return;
        }
        if e.id == 0 && e.event == "alert" {
            if let Ok(alert) = serde_json::from_str(&e.text) {
                self.alert = alert;
                self.alert_offset = 0.;
                self.activity = now;
            }
            return;
        }
        if e.event == "public-picture" {
            if self.public_search
                && self.id == e.id
                && matches!(self.screen, Screen::Think | Screen::Speech)
            {
                self.dream.receive_public(&e.text);
            }
            return;
        }
        if e.id == 0 || e.id == self.id {
            self.console.event(&e);
        }
        if e.id == 0 && e.event == "unsaved" {
            self.status = "Ambient memory · session only".into();
            return;
        }
        if e.id == 0 && e.event == "lead" {
            self.auto = e.text == "auto";
            self.lead = self.auto || e.text == "on";
            if e.text == "failed" {
                self.stop_live();
                self.notice("Ambient listening unavailable. Check microphone access.");
            }
            return;
        }
        if e.event == "voice" && e.id == 0 {
            self.voice = e.text;
            return;
        }
        if e.event == "history" {
            if self.screen == Screen::History && e.id == self.id {
                self.text = if e.text.is_empty() {
                    "No readable messages.".into()
                } else {
                    e.text
                };
            }
            return;
        }
        if e.event == "ready" {
            self.status = e.text;
            return;
        }
        if e.event == "offline" {
            self.set_camera(false);
            self.live = false;
            self.resume_at = None;
            self.auto = false;
            self.lead = false;
            self.options
                .receive(r#"{"error":"Local runtime unavailable"}"#);
            self.status = "Runtime unavailable".into();
            self.notice("Voice offline. Run Setup, then restart.");
            return;
        }
        if e.id != self.id {
            return;
        }
        if !self.internet
            && matches!(
                e.event.as_str(),
                "search"
                    | "instant"
                    | "forecast"
                    | "news"
                    | "images"
                    | "youtube"
                    | "web"
                    | "maps"
                    | "weather"
                    | "movie"
                    | "fact"
                    | "fact-confirm"
            )
        {
            self.notice("Internet is off.");
            return;
        }
        if e.event == "youtube-play"
            && matches!(
                self.screen,
                Screen::SearchInput | Screen::Listen | Screen::Think
            )
        {
            let from_search = self.screen == Screen::SearchInput;
            if self.public_search {
                self.stop_live();
                if crate::browser::youtube_target(&e.text)
                    .is_some_and(|target| self.browser.open(target))
                {
                    self.browser_from_search = from_search;
                    self.go(Screen::Browser);
                    return;
                }
            }
            self.notice("Playback is unavailable.");
            return;
        }
        if self.screen == Screen::SearchInput && e.event == "public-search-display" {
            self.search_message = "";
            self.notice(&e.text);
            return;
        }
        if self.screen == Screen::SearchInput && self.search_capture {
            match e.event.as_str() {
                "listening" => self.search_message = "Speak your query…",
                "mic-result" => {
                    self.search_query = e.text.chars().take(160).collect();
                    self.search_capture = false;
                    self.search_focus = true;
                    self.search_message = "";
                }
                "error" => {
                    self.search_capture = false;
                    self.search_message = "Try again or type your query.";
                }
                _ => {}
            }
            return;
        }
        self.activity = now;
        use Screen::*;
        if self.live && e.event == "error" {
            self.stop_live();
        }
        if matches!(
            e.event.as_str(),
            "fact-confirm"
                | "weather"
                | "forecast"
                | "timer"
                | "wifi"
                | "maps"
                | "web"
                | "news"
                | "images"
                | "youtube"
                | "instant"
                | "search"
        ) {
            self.article.clear();
            self.hits.clear();
        }
        match e.event.as_str() {
            "retry" if self.live => {
                if !e.text.is_empty() {
                    self.repeat_until = now + 2.;
                }
                self.go(Reply);
                self.listen();
            }
            "done" if self.live => {
                self.screen = if self.article.is_empty() {
                    Reply
                } else {
                    Article
                };
                self.listen();
            }
            "interrupt"
                if (self.auto || self.live) && matches!(self.screen, Think | Speech | Loading) =>
            {
                if self.screen == Loading {
                    self.command("cancel");
                    self.go(Reply);
                }
                self.listen()
            }
            "listening" => {
                self.mic_level = 0.;
                self.go(Listen)
            }
            "level" if self.screen == Listen => {
                let next = e.text.parse::<u8>().unwrap_or_default().min(100) as f32 / 100.;
                self.mic_level = next.max(self.mic_level * 0.6);
            }
            "mic-result" if self.usb_until > now && self.screen == Listen => {
                self.text = e.text;
                self.go(MicResult);
            }
            "selected" => {
                self.auditioning = false;
                self.voice = e.text;
            }
            "thinking" => {
                if self.visual_id != 0 {
                    crate::link::cancel_lookup();
                }
                self.pending_result = None;
                self.illustration.clear();
                self.dream.begin(self.id);
                self.visual_id = 0;
                self.vision.clear();
                self.react(Face::parse(&e.text).unwrap_or(Face::Nerd));
                self.go(Think)
            }
            "scene" if self.screen == Think => {
                self.scene = particle_scene::Scene::parse(&e.text).map(|scene| (scene, now));
            }
            "delta" => {
                if self.text.is_empty() {
                    self.answer_at = now;
                }
                self.text.push_str(&e.text);
            }
            "speaking" => {
                self.react(self.mood.reply(Face::parse(&e.text)));
                self.screen = Speech;
            }
            "done" if !self.article.is_empty() => self.screen = Article,
            "done" => self.screen = Reply,
            "wifi" => self.go(Wifi),
            "highlight" => {
                let choice = e.text.parse::<usize>().ok().and_then(|v| v.checked_sub(1));
                match (self.source_list.take(), choice) {
                    (Some(Results), Some(i)) if i < self.hits.len() => {
                        self.go(Results);
                        self.index = i;
                    }
                    (Some(Wifi), Some(i)) if i < WIFI.len() => {
                        self.go(Wifi);
                        self.index = i;
                    }
                    _ => self.notice("No matching option. Open a list first."),
                }
            }
            "timer" => {
                if self.live {
                    self.resume_at = Some(now + 1.5);
                }
                match e.text.as_str() {
                    "cancel" => {
                        self.deadline = None;
                        self.notice("Timer cancelled.");
                    }
                    "status" => self.go(Timer),
                    _ => {
                        if let Ok(seconds @ 1..=86400) = e.text.parse::<u32>() {
                            if self.deadline.is_some_and(|end| end > now) {
                                self.notice("Timer already running. Cancel it first.");
                            } else {
                                self.deadline = Some(now + seconds as f64);
                                self.go(Timer);
                            }
                        }
                    }
                }
            }
            "web" | "news" | "weather" | "forecast" if self.live => {
                self.hits.clear();
                self.article.clear();
                self.target = match e.event.as_str() {
                    "web" => "research".into(),
                    "news" => "headlines".into(),
                    _ => e.event,
                };
                self.text = e.text;
                self.search(0);
            }
            "movie" | "fact" | "research" => {
                self.hits.clear();
                self.article.clear();
                self.target = e.event;
                self.text = e.text;
                self.search(0);
            }
            "fact-confirm" => {
                self.article.clear();
                self.hits.clear();
                self.target = "fact".into();
                self.text = e.text;
                self.go(Confirm);
            }
            "search" | "instant" | "forecast" | "news" | "images" | "youtube" | "web" | "maps"
            | "weather" => {
                self.hits.clear();
                self.target = e.event;
                self.text = e.text;
                self.go(Confirm);
            }
            "error" if self.usb_until > now && matches!(self.screen, Listen | Prepare) => {
                self.text = e.text;
                self.go(MicResult);
            }
            "error" if !self.article.is_empty() => {
                self.go(Article);
                if self.text.is_empty() {
                    self.text = format!("{}\n{}", e.text, self.article);
                }
            }
            "error" => {
                self.notice(&e.text);
                self.react(if e.text.contains("hear") || e.text.contains("speech") {
                    Face::Huh
                } else {
                    Face::Dismay
                });
            }
            "unsaved" => self.status = "Session only".into(),
            _ => {}
        }
    }
    fn history(&mut self) {
        self.go(Screen::History);
        if !self.status.contains("Encrypted") {
            self.text = "Encrypted history unavailable.".into();
            return;
        }
        self.text = "Loading history…".into();
        if let Some(link) = self.link.as_mut() {
            link.send(self.id, "history");
        }
    }
    fn sources(&mut self) {
        self.go(Screen::History);
        if !self.status.contains("Encrypted") {
            self.text = "Encrypted sources unavailable.".into();
            return;
        }
        self.text = "Loading sources…".into();
        if let Some(link) = self.link.as_mut() {
            link.with_text(self.id, "history", "sources");
        }
    }

    fn select(&mut self) {
        use Screen::*;
        if !self.internet
            && self.screen == Confirm
            && !matches!(self.target.as_str(), "lead" | "auto")
        {
            self.notice("Internet is off.");
            return;
        }
        if self.screen == Results && self.hits.is_empty() {
            self.reset();
            return;
        }
        if !self.internet && self.screen == Results {
            self.notice("Internet is off.");
            return;
        }
        if self.live && matches!(self.screen, Listen | Prepare) {
            return;
        }
        if !self.article.is_empty() {
            self.command("cancel");
            self.article.clear();
            if self.hits.is_empty() {
                self.go(Home);
                if self.live {
                    self.resume_at = Some(self.clock + 0.2);
                }
            } else {
                self.go(Results);
                self.index = self.selected;
            }
            self.text.clear();
            return;
        }
        match self.screen {
            Home => self.go(Menu),
            Menu => match self.index {
                0 => self.listen(),
                1 => self.go(Wifi),
                2 if self.voice.is_empty()=>self.notice("Kokoro unavailable. Run desktop Setup."),
                2 => {
                    self.go(Voices);
                    self.index=VOICES.iter().position(|&v|v==self.voice).unwrap_or(0);
                },
                3 if self.ambient=>{self.toggle_ambient();self.go(Home);},
                3=>{self.target="lead".into();self.text="Resume listening? Nearby speech is transcribed locally for voice context.".into();self.go(Confirm);},
                4=>self.go(Timer),
                6 => self.refresh_feed(),
                7 => self.open_search(),
                8..=9 => self.open_options(self.index - 7),
                5 if self.auto=>{self.command("lead-off");self.go(Home);},
                5=>{self.target="auto".into();self.text="Resume ambient memory and allow speech during Talk replies to start another voice turn?".into();self.go(Confirm);},
                _ => self.notice(
                    "Press Home to select, twice to go back, three times for camera. Hold for voice. Action toggles ambient listening. Turn the roller to browse."
                ),
            },
            SearchInput => self.submit_search(),
            Browser => self.back(),
            Wifi => {
                self.network=Some(self.index);
                self.notice(&format!(
                    "Demo connected to {}. Your computer's Wi-Fi is unchanged.", WIFI[self.index]
                ))
            }
            Voices=>self.command(&format!("voice/{}",VOICES[self.index])),
            Usb if self.index==0 => self.reset(),
            Usb if self.index==1 =>{
                self.text.clear();
                self.go(Prepare);
                self.command("mic-test");
            }
            Usb if self.index == 2 => self.history(),
            Usb => self.sources(),
            History | MicResult => {
                self.text=String::new();
                self.go(Usb)
            }
            Confirm if self.index==0 && self.live => self.listen(),
            Confirm if self.index==0 => self.reset(),
            Timer=>{self.deadline=None;self.reset();},
            Confirm if self.target=="auto"=>{self.command("lead-auto");self.go(Home);},
            Confirm if self.target=="lead"=>{self.command("lead-on");self.go(Home);},
            Confirm if matches!(self.target.as_str(),"maps"|"youtube"|"images")=>{
                let ok=browse(&self.target,&self.text);
                self.notice(if ok{"Opened in your browser."}else{"Cannot open this search."});
            }
            Confirm => self.search(0),
            Results => {
                if self.index >= self.hits.len() {
                    self.reset();
                    return;
                }
                self.selected=self.index;
                let hit=&self.hits[self.index];
                if self.target=="search" {self.search(hit.page)}
                else if hit.url.is_empty(){self.snippet()}
                else {
                    self.text.clone_from(&hit.url);
                    self.search(0);
                }
            },
            Article if self.target!="search"=>self.reset(),
            Article => self.go(Results),
            _ => self.reset(),
        }
    }
    fn open_search(&mut self) {
        self.reset();
        self.search_query.clear();
        self.search_message = "";
        self.search_focus = true;
        self.go(Screen::SearchInput);
    }

    fn submit_search(&mut self) {
        if self.search_capture || self.search_query.trim().is_empty() {
            return;
        }
        if !self.public_search {
            self.search_message = "Public web search is off.";
        } else if let Some(link) = self.link.as_mut() {
            self.id += 1;
            self.search_message = "Searching…";
            link.with_text(self.id, "search-public", &self.search_query);
        } else {
            self.search_message = "Local search service unavailable.";
        }
    }

    fn browser_controls(&mut self, ui: &mut Ui, center: Pos2) {
        use crate::browser::Action;
        ui.painter().text(
            center - vec2(0., 96.),
            Align2::CENTER_CENTER,
            "YouTube",
            FontId::proportional(14.),
            WHITE,
        );
        for (x, label, action) in [
            (-46., "‹", Some(Action::Back)),
            (0., "↻", Some(Action::Reload)),
            (46., "Done", None),
        ] {
            if ui
                .put(
                    Rect::from_center_size(center + vec2(x, 102.), vec2(42., 22.)),
                    eframe::egui::Button::new(label),
                )
                .clicked()
            {
                if let Some(action) = action {
                    self.browser.action(action);
                } else {
                    self.back();
                }
            }
        }
    }

    fn search_bar(&mut self, ui: &mut Ui, center: Pos2) {
        ui.painter().text(
            center - vec2(0., 54.),
            Align2::CENTER_CENTER,
            "Search",
            FontId::proportional(19.),
            WHITE,
        );
        let input = TextEdit::singleline(&mut self.search_query)
            .hint_text("Type or dictate a query")
            .char_limit(160);
        let field = ui.put(
            Rect::from_center_size(center - vec2(0., 13.), vec2(190., 27.)),
            input.interactive(!self.search_capture),
        );
        if std::mem::take(&mut self.search_focus) {
            field.request_focus();
        }
        let mic = if self.search_capture { "Stop" } else { "Voice" };
        if ui
            .put(
                Rect::from_center_size(center + vec2(-48., 25.), vec2(88., 27.)),
                eframe::egui::Button::new(mic),
            )
            .clicked()
        {
            if self.search_capture {
                self.search_capture = false;
                self.command("cancel");
                self.search_message = "";
                self.search_focus = true;
            } else if self.link.is_some() {
                self.search_capture = true;
                self.search_message = "Opening mic…";
                self.command("mic-test");
            } else {
                self.search_message = "Voice unavailable.";
            }
        }
        let enter =
            (field.has_focus() || field.lost_focus()) && ui.input(|i| i.key_pressed(Key::Enter));
        if ui
            .put(
                Rect::from_center_size(center + vec2(48., 25.), vec2(88., 27.)),
                eframe::egui::Button::new("Go"),
            )
            .clicked()
            || enter
        {
            self.submit_search();
        }
        ui.painter().text(
            center + vec2(0., 59.),
            Align2::CENTER_CENTER,
            self.search_message,
            FontId::proportional(12.),
            DIM,
        );
    }

    fn search(&mut self, page: u64) {
        if !self.internet {
            self.notice("Internet is off.");
            return;
        }
        let article = !self.hits.is_empty() && matches!(self.target.as_str(), "web" | "news");
        if page == 0 && !article {
            self.checking.clone_from(&self.text);
        }
        self.go(Screen::Loading);
        self.id += 1;
        if page == 0
            && self.live
            && matches!(
                self.target.as_str(),
                "fact" | "movie" | "weather" | "forecast" | "research" | "headlines"
            )
        {
            if let Some(link) = self.link.as_mut() {
                link.send(self.id, "wait-source");
            }
        }
        if page == 0 && !article && !self.text.is_empty() {
            self.visual_id = self.id;
            self.vision.clear();
            let topic = self.text.split(" movie ").next().unwrap_or(&self.text);
            lookup(
                self.visuals.0.clone(),
                self.id,
                topic.to_owned(),
                0,
                "artwork".into(),
            );
        }
        lookup(
            self.online.0.clone(),
            self.id,
            if page == 0 {
                std::mem::take(&mut self.text)
            } else {
                String::new()
            },
            page,
            if article {
                "article".into()
            } else {
                self.target.clone()
            },
        );
    }
    fn turn(&mut self, step: i32) {
        if self.alert.is_some() {
            self.alert_offset = (self.alert_offset + step as f32 * 32.).max(0.);
            return;
        }
        use Screen::*;
        let count = match self.screen {
            Home => {
                self.go(Menu);
                self.index = if step > 0 { 0 } else { MENU.len() - 1 };
                return;
            }
            Wifi => WIFI.len(),
            Menu => MENU.len(),
            Usb => 4,
            Voices => VOICES.len(),
            Confirm => 2,
            Results => self.hits.len(),
            _ => {
                self.offset = (self.offset + step as f32 * 36.).clamp(0., self.limit);
                return;
            }
        };
        if count == 0 {
            self.go(Screen::Home);
            return;
        }
        self.activity = self.clock;
        self.index = (self.index as i32 + step).rem_euclid(count as i32) as usize;
    }
    fn paint(&mut self, p: &Painter, c: Pos2, now: f64, hover: Option<Pos2>) {
        use Screen::*;
        let label = |dy: f32, s: &str, size: f32, color: Color32| {
            p.text(
                c + vec2(0., dy),
                Align2::CENTER_CENTER,
                s,
                FontId::proportional(size),
                color,
            );
        };
        let provider = self.provider();
        let timer = self.timer_text();
        if self.touch_display {
            p.circle_filled(c, 139., Color32::from_rgb(5, 8, 13));
        } else {
            let shell = self.shell.get_or_insert_with(|| Shell::new(p.ctx()));
            shell.draw(
                p,
                c,
                hover,
                self.live
                    || self.lead
                    || self.options.recording
                    || self.search_capture
                    || self.screen == Listen,
                self.pointer_control == Some(Control::Roller),
                self.pointer_control == Some(Control::Action)
                    && p.ctx().input(|i| i.pointer.primary_down()),
            );
        }
        if let Some(alert) = &self.alert {
            let accent = if alert.alarm {
                Color32::from_rgb(255, 189, 102)
            } else {
                ICE
            };
            p.circle_filled(c, 119., Color32::from_rgb(17, 13, 27));
            p.circle_stroke(c, 116., Stroke::new(1.8 + (now as f32 * 3.).sin(), accent));
            label(
                -81.,
                if alert.alarm { "ALARM" } else { "REMINDER" },
                14.,
                accent,
            );
            let mut job = text::LayoutJob::simple(
                alert.label.clone(),
                FontId::proportional(if alert.label.chars().count() < 35 {
                    22.
                } else {
                    16.
                }),
                WHITE,
                180.,
            );
            job.halign = Align::Center;
            let g = p.layout_job(job);
            let center = c - vec2(0., 10.);
            let bounds = Rect::from_center_size(center, vec2(186., 104.));
            self.alert_offset = self.alert_offset.min((g.size().y - 104.).max(0.));
            let pos = center - vec2(0., g.size().y.min(104.) / 2. + self.alert_offset);
            p.with_clip_rect(bounds).galley(pos, g, WHITE);
            label(61., "Press to dismiss", 14., WHITE);
            label(81., "Double · snooze 5 min", 12., accent);
            return;
        }
        if matches!(self.screen, SearchInput | Browser) {
            p.circle_filled(c, 139., Color32::from_rgb(9, 13, 22));
            return;
        }
        let reading = !matches!(self.screen, Home | Prepare | Listen | Loading)
            && (self.screen != Think || !self.text.is_empty());
        let level = if self.screen == Listen {
            self.mic_level
        } else {
            0.
        };
        if self.camera {
            if let Some(frame) = self.frame.take() {
                if let Some(view) = &mut self.preview {
                    view.set(frame, TextureOptions::LINEAR);
                } else {
                    self.preview = Some(p.ctx().load_texture(
                        "Local camera",
                        frame,
                        TextureOptions::LINEAR,
                    ));
                }
            }
            p.circle_filled(c, 119., Color32::from_rgb(13, 15, 25));
            label(-80., "●  LOCAL CAMERA", 13., Color32::LIGHT_GREEN);
            if let Some(view) = &self.preview {
                p.image(
                    view.id(),
                    Rect::from_center_size(c, vec2(168., 126.)),
                    Rect::from_min_max(Pos2::ZERO, pos2(1., 1.)),
                    Color32::WHITE,
                );
            } else {
                label(0., "Opening…", 16., WHITE);
            }
            label(
                81.,
                if !self.live {
                    "Hold to ask"
                } else {
                    match self.screen {
                        Listen => "Listening",
                        Speech => "Speaking",
                        _ => "Working…",
                    }
                },
                14.,
                ICE,
            );
            return;
        }
        if let Some((scene, start)) = &self.scene {
            let listening = matches!(self.screen, Prepare | Listen);
            if matches!(self.screen, Speech | Reply | Think)
                || (listening && self.live && now - start < 7. && self.repeat_until <= now)
            {
                scene.draw(p, c, (now - start) as f32, listening);
                return;
            }
        }
        if matches!(self.screen, Speech | Reply | Think) && self.illustration.is_empty() {
            if let Some(card) = answer_card::parse(&self.text) {
                self.limit = 0.;
                self.offset = 0.;
                answer_card::draw(p, c, card, (now - self.answer_at) as f32);
                return;
            }
        }
        let loading = self.visual_id != 0 || self.screen == Loading;
        self.dream.draw(p, c, now, reading, level, loading);
        match self.screen {
            Home | Prepare | Listen | Loading | Think
                if self.text.is_empty() || self.screen == Loading =>
            {
                let hint = match self.screen {
                    Loading => "Searching",
                    Think => "Thinking",
                    Listen if self.usb_until > 0. => "Mic check",
                    Listen if self.live && now < self.repeat_until => "Please repeat",
                    Listen => "Listening",
                    Prepare => "Opening mic",
                    _ if self.deadline.is_some() => &timer,
                    _ if self.status == "Warming up" => "Warming up",
                    _ if self.status == "Runtime unavailable" => "Voice offline",
                    _ if self.auto => "Voice interrupt on",
                    _ if self.lead => "Microphone on",
                    _ if self.status.contains("Session only") => "Session only",
                    _ if !self.public_search => "Offline",
                    _ => "Myme",
                };
                if self.screen == Listen {
                    label(77., hint, 18., WHITE);
                    listening_waveform(p, c + vec2(0., 103.), now, level);
                } else {
                    let y = if self.screen == Loading { 75. } else { 91. };
                    label(y, hint, 15., WHITE);
                }
                if self.screen == Loading {
                    let query: String = self.checking.chars().take(23).collect();
                    label(95., &query, 12., ICE);
                }
            }
            Menu | Wifi | Usb | Results | Voices => {
                let items: Vec<&str> = match self.screen {
                    Wifi => WIFI.to_vec(),
                    Usb => vec!["Disconnect", "Mic check", "Local history", "Sources"],
                    Voices => VOICES.to_vec(),
                    Results => self.hits.iter().map(|h| h.title.as_str()).collect(),
                    Menu if self.ambient => {
                        let mut m = MENU.to_vec();
                        m[3] = "Pause listening";
                        if self.auto {
                            m[5] = "Turn off interrupt";
                        }
                        m
                    }
                    _ => MENU.to_vec(),
                };
                let title = match self.screen {
                    Wifi => "WI-FI  /  DEMO",
                    Usb => "TYPE-C  /  LOCAL",
                    Voices => {
                        if self.auditioning {
                            "PLAYING"
                        } else {
                            "VOICE"
                        }
                    }
                    Results => provider,
                    _ => "MYME",
                };
                label(-88., title, 12., ICE);
                if self.screen == Usb {
                    label(-62., &self.status, 12., DIM);
                    label(-43., "Local AI  ·  Kitten TTS", 12., DIM);
                }
                if self.screen == Results {
                    let hit = &self.hits[self.index];
                    let source: String = hit.source.chars().take(25).collect();
                    label(-62., &source, 12., DIM);
                    let g = p.layout(hit.title.clone(), FontId::proportional(16.), WHITE, 182.);
                    let bounds = Rect::from_center_size(c, vec2(186., 100.));
                    let overflow = (g.size().y - 100.).max(0.);
                    let scroll =
                        (((now - self.activity).max(0.) as f32 - 1.5) * 14.).clamp(0., overflow);
                    p.with_clip_rect(bounds).galley(
                        c - vec2(g.size().x / 2., g.size().y.min(100.) / 2. + scroll),
                        g,
                        WHITE,
                    );
                    for i in 0..items.len() {
                        p.circle_filled(
                            c + vec2((i as f32 - (items.len() - 1) as f32 / 2.) * 12., 62.),
                            if i == self.index { 3.5 } else { 2. },
                            if i == self.index { ICE } else { DIM },
                        );
                    }
                    label(
                        88.,
                        if self.target == "search" {
                            "Press to read"
                        } else {
                            "Press to visit & read"
                        },
                        12.,
                        DIM,
                    );
                    return;
                }
                for (i, item) in items.iter().copied().enumerate() {
                    let delta = i as i32 - self.index as i32;
                    if delta.abs() > 1 {
                        continue;
                    }
                    let dy = if self.screen == Usb {
                        21. + delta as f32 * 39.
                    } else {
                        delta as f32 * 46.
                    };
                    let focus = delta == 0;
                    if focus {
                        p.rect_filled(
                            Rect::from_center_size(c + vec2(0., dy), vec2(194., 42.)),
                            21,
                            Color32::from_rgb(47, 35, 68),
                        );
                    }
                    let mut name = item.to_owned();
                    if (self.screen == Wifi && self.network == Some(i))
                        || (self.screen == Voices && item == self.voice)
                    {
                        name.push_str("  •")
                    }
                    if name.chars().count() > 23 {
                        name = format!("{}…", name.chars().take(22).collect::<String>())
                    }
                    label(
                        dy,
                        &name,
                        if name.chars().count() > 16 {
                            14.
                        } else if focus {
                            18.
                        } else {
                            15.
                        },
                        if focus { ICE } else { DIM },
                    );
                }
                if self.screen == Voices {
                    label(87., "Press to hear & use", 12., DIM);
                } else if matches!(self.screen, Results | Wifi) {
                    label(
                        87.,
                        &format!("{} / {}   ·   Press to select", self.index + 1, items.len()),
                        12.,
                        DIM,
                    );
                } else if self.screen != Usb {
                    label(
                        88.,
                        &format!("{}  /  {}", self.index + 1, items.len()),
                        12.,
                        DIM,
                    )
                }
            }
            Timer => {
                label(-55., "Timer", 16., WHITE);
                label(6., &timer, 25., WHITE);
                label(
                    60.,
                    if self.deadline.is_some_and(|end| end > now) {
                        "Press to cancel"
                    } else if self.deadline.is_some() {
                        "Press to dismiss"
                    } else {
                        "Say “Timer for 5 minutes”"
                    },
                    14.,
                    DIM,
                );
            }
            Confirm => {
                label(-83., self.provider(), 12., ICE);
                let g = p.layout(self.text.clone(), FontId::proportional(14.), WHITE, 186.);
                if g.size().y > 94. {
                    self.notice("Shorten your search to preview it.");
                    return;
                }
                p.galley(c - vec2(g.size().x / 2., 60.), g, WHITE);
                label(
                    56.,
                    if self.index == 0 {
                        "‹  Cancel  ›"
                    } else {
                        if matches!(self.target.as_str(), "lead" | "auto") {
                            "‹  Enable mic  ›"
                        } else {
                            "‹  Send query  ›"
                        }
                    },
                    17.,
                    if self.index == 0 { WHITE } else { RED },
                );
                label(85., "Turn to choose", 12., DIM);
            }
            _ => {
                let title = match self.screen {
                    History => "LOCAL HISTORY",
                    MicResult => "HEARD  /  UNSAVED",
                    Article if !self.article.is_empty() => &self.origin,
                    Article => provider,
                    Speech => "SPEAKING",
                    Reply => "MYME",
                    Think => "THINKING",
                    _ => "MYME",
                };
                let illustrated = !self.illustration.is_empty()
                    && matches!(self.screen, Speech | Think | Reply | Article);
                let metadata = matches!(self.screen, History | MicResult | Article);
                if illustrated {
                    label(-84., &self.illustration, 11., ICE);
                } else if metadata {
                    label(-84., title, 12., ICE);
                }
                let height = if illustrated || metadata { 124. } else { 144. };
                let center = c + vec2(0., if illustrated || metadata { 6. } else { 0. });
                let mut job = text::LayoutJob::simple(
                    self.text.clone(),
                    FontId::proportional(if self.text.chars().count() < 44 {
                        20.
                    } else {
                        17.
                    }),
                    WHITE,
                    193.,
                );
                job.halign = Align::Center;
                let g = p.layout_job(job);
                self.limit = (g.size().y - height).max(0.);
                self.offset = self.offset.min(self.limit);
                let bounds = Rect::from_center_size(center, vec2(202., height));
                let pos = center - vec2(0., g.size().y.min(height) / 2. + self.offset);
                p.with_clip_rect(bounds).galley(pos, g, WHITE);
                if self.limit > 0. {
                    label(88., "Turn to scroll", 12., ICE);
                }
            }
        }
    }
}

fn listening_waveform(p: &Painter, center: Pos2, now: f64, level: f32) {
    let phase = (now % 10.) as f32 * std::f32::consts::TAU;
    let level = level.clamp(0., 1.).sqrt();
    for (i, height) in [4., 7., 12., 19., 12., 7., 4.].into_iter().enumerate() {
        let x = i as f32 - 3.;
        let motion = 0.5 + 0.5 * (phase + x * 0.85).sin();
        let height = height * (0.90 + 0.10 * motion + 0.46 * level * motion);
        p.rect_filled(
            Rect::from_center_size(center + vec2(x * 5.7, 0.), vec2(2.2, height)),
            1.1,
            WHITE.gamma_multiply(1. - 0.09 * x.abs()),
        );
    }
}

impl eframe::App for Device {
    fn clear_color(&self, _: &Visuals) -> [f32; 4] {
        [0.; 4]
    }
    fn update(&mut self, ctx: &Context, _: &mut eframe::Frame) {
        let idle = self.screen == Screen::Home
            && self.button.since.is_none()
            && self.button.pending.is_none();
        ctx.request_repaint_after(Duration::from_millis(if idle { 33 } else { 16 }));
        let now = ctx.input(|i| i.time);
        let expired = self
            .deadline
            .is_some_and(|end| self.clock < end && end <= now);
        let previous = self.alert.as_ref().map(|a| a.id);
        self.poll(now);
        if self.alert.is_some() && previous != self.alert.as_ref().map(|a| a.id) {
            ctx.send_viewport_cmd(ViewportCommand::RequestUserAttention(
                UserAttentionType::Critical,
            ));
        } else if previous.is_some() && self.alert.is_none() {
            ctx.send_viewport_cmd(ViewportCommand::RequestUserAttention(
                UserAttentionType::Reset,
            ));
        }
        if expired {
            ctx.send_viewport_cmd(ViewportCommand::RequestUserAttention(
                UserAttentionType::Informational,
            ));
            if matches!(
                self.screen,
                Screen::Home | Screen::Menu | Screen::Reply | Screen::Notice
            ) {
                self.go(Screen::Timer);
            }
        }
        if self.usb_until > 0. && (now >= self.usb_until || !ctx.input(|i| i.focused)) {
            self.reset()
        }
        if matches!(self.screen, Screen::Reply | Screen::Notice) && now - self.activity > 55. {
            self.reset()
        }
        CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
            let bounds = ui.max_rect();
            let c = if self.touch_display { bounds.center() } else { bounds.min + shell::CENTER };
            let hover = ctx.pointer_hover_pos();
            let over = hover.is_some_and(|h| shell::on_roller(h - c));
            let home = hover.is_some_and(|h| shell::on_home(h - c));
            let action = hover.is_some_and(|h| shell::on_action(h - c));
            let response = ui.allocate_rect(bounds, Sense::click_and_drag());
            if response.drag_started_by(PointerButton::Primary)
                && self.pointer_control.is_none()
                && !(matches!(self.screen, Screen::SearchInput | Screen::Browser) && hover.is_some_and(|point| point.distance(c) < 139.))
                && !home
                && !over
                && !action
            {
                ctx.send_viewport_cmd(ViewportCommand::StartDrag)
            }
            let was_open = self.menu_open;
            if response.secondary_clicked() && !was_open {
                self.media.refresh();
            }
            self.menu_open = response
                .context_menu(|ui| {
                    ui.set_min_width(136.);
                    if ui.button(if self.public_search {"Public web search  ·  On"} else {"Public web search  ·  Off"})
                        .on_hover_text("Send screened terms to public search providers in voice mode. Click to toggle.")
                        .clicked(){
                        self.toggle_search();
                        ui.close_menu();
                    }
                    if ui.button("Options…").clicked() {
                        self.open_options(0);
                        ui.close_menu();
                    }
                    match self.media.menu(ui) {
                        Ok(Some(crate::media::Kind::Microphone)) => self.reset_voice(),
                        Ok(Some(crate::media::Kind::Camera)) if self.camera => {
                            self.set_camera(false);
                            self.notice("Camera saved. Triple-click Home to reopen.");
                        }
                        Err(error) => self.notice(error),
                        _ => {}
                    }
                    if ui.button("Connect Type-C").clicked() {
                        self.reset();
                        self.command("lead-off");
                        self.go(Screen::Usb);
                        self.usb_until = now + 60.;
                        if let Some(link) = self.link.as_mut() {
                            link.send(self.id, "type-c-on");
                        }
                        ui.close_menu();
                    }
                    if ui.button("Live Debug").clicked() {
                        if self.console.visible() {
                            ctx.send_viewport_cmd_to(
                                ViewportId::from_hash_of("myme-live-debug"),
                                ViewportCommand::Focus,
                            );
                        } else {
                            self.console.open();
                            if let Some(link) = &mut self.link {
                                link.send(self.id, "debug-on");
                            }
                        }
                        ui.close_menu();
                    }
                    if ui.button("Restart").clicked() {
                        self.link.take();
                        *self = Self::new();
                        ui.close_menu();
                    }
                    if ui.button("Close").clicked() {
                        ctx.send_viewport_cmd(ViewportCommand::Close)
                    }
                })
                .is_some();
            if self.options.open || self.menu_open || was_open || !ctx.input(|i| i.focused) {
                self.pointer_control = None;
                self.button = Button::default();
            } else {
                if over || home || action {
                    ctx.set_cursor_icon(CursorIcon::PointingHand)
                }
                let (pressed, down, space, back, enter, up, dn, wheel) = ctx.input(|i| {
                    (
                        i.pointer.primary_pressed(),
                        i.pointer.primary_down(),
                        i.key_down(Key::Space),
                        i.key_pressed(Key::Escape),
                        i.key_pressed(Key::Enter),
                        i.key_pressed(Key::ArrowUp),
                        i.key_pressed(Key::ArrowDown),
                        i.raw_scroll_delta.y,
                    )
                });
                if pressed {
                    self.pointer_control = if home {
                        Some(Control::Home)
                    } else if over {
                        Some(Control::Roller)
                    } else if action {
                        Some(Control::Action)
                    } else {
                        None
                    };
                }
                if self.pointer_control == Some(Control::Roller)
                    && down
                    && response.dragged_by(PointerButton::Primary)
                {
                    let delta = ctx.input(|i| i.pointer.delta());
                    self.ticks += delta.y - delta.x;
                }
                if !down && self.pointer_control.take() == Some(Control::Action) && action {
                    self.activity = now;
                    self.toggle_ambient();
                }
                let home_down = self.pointer_control == Some(Control::Home)
                    || (space && self.screen != Screen::SearchInput);
                if let Some(gesture) = self.button.sample(now, home_down) {
                    self.home_gesture(gesture);
                }
                if back {
                    self.home_gesture(Action::Double);
                }
                if enter && self.screen != Screen::SearchInput {
                    self.activity = now;
                    if self.alert.is_some() || self.camera {
                        self.home_gesture(Action::Press);
                    } else {
                        self.select()
                    }
                }
                if wheel != 0. && hover.is_some() {
                    self.ticks -= wheel
                }
                if up || dn || self.ticks.abs() >= 18. {
                    let step = if up {
                        -1
                    } else if dn {
                        1
                    } else {
                        self.ticks.signum() as i32
                    };
                    self.activity = now;
                    self.ticks = 0.;
                    self.turn(step)
                }
            }
            self.paint(ui.painter(), c, now, hover);
            if self.touch_display && self.alert.is_none() && self.screen == Screen::Home {
                if ui.put(Rect::from_center_size(c + vec2(-44., 50.), vec2(78., 32.)),
                    eframe::egui::Button::new("Search")).clicked() {
                    self.open_search();
                }
                if ui.put(Rect::from_center_size(c + vec2(44., 50.), vec2(78., 32.)),
                    eframe::egui::Button::new("Talk")).clicked() {
                    self.listen();
                }
            }
            if self.touch_display && !matches!(self.screen, Screen::Home | Screen::Browser)
                && ui.put(Rect::from_center_size(c + vec2(0., 118.), vec2(60., 24.)),
                    eframe::egui::Button::new("Back")).clicked() {
                self.home_gesture(Action::Double);
            }

            if self.screen == Screen::SearchInput && self.alert.is_none() {
                self.search_bar(ui, c);
            }
            if self.screen == Screen::Browser {
                if self.alert.is_some() || self.options.open || self.menu_open {
                    self.browser.action(crate::browser::Action::Hide);
                } else {
                    self.browser.action(crate::browser::Action::Show);
                    self.browser_controls(ui, c);
                }
            }
        });
        if let Some(request) = self.options.show(ctx) {
            self.option_request(request);
        }
        if self.console.show(ctx, &self.status, &self.voice) {
            if let Some(link) = &mut self.link {
                link.send(self.id, "debug-off");
            }
        }
    }
}
pub fn launch() -> eframe::Result {
    let touch_display = std::env::args().any(|arg| arg == "--round-touch");
    let options = eframe::NativeOptions {
        viewport: ViewportBuilder::default()
            .with_fullscreen(touch_display)
            .with_inner_size(shell::SIZE)
            .with_decorations(false)
            .with_transparent(true)
            .with_resizable(false),
        ..Default::default()
    };
    eframe::run_native(
        "Myme",
        options,
        Box::new(move |_creation| {
            let mut device = Device::new();
            #[cfg(target_os = "macos")]
            {
                disable_window_shadow(_creation);
                device.browser.attach(_creation);
            }
            device.touch_display = touch_display;
            Ok(Box::new(device))
        }),
    )
}

#[cfg(target_os = "macos")]
fn disable_window_shadow(creation: &eframe::CreationContext<'_>) {
    use objc2::{msg_send, runtime::AnyObject};
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};

    let Ok(handle) = creation.window_handle() else {
        return;
    };
    if let RawWindowHandle::AppKit(appkit) = handle.as_raw() {
        // eframe creates the app on the AppKit main thread with an attached NSView.
        unsafe {
            let view = appkit.ns_view.cast::<AnyObject>().as_ptr();
            let window: *mut AnyObject = msg_send![view, window];
            let _: () = msg_send![window, setHasShadow: false];
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn alert_overlay_is_independent_of_voice_turn_and_timer() {
        let mut d = Device::from_link(None);
        d.id = 5;
        d.deadline = Some(123.);
        d.go(Screen::Menu);
        d.apply(
            Event {
                id: 0,
                event: "alert".into(),
                text: r#"{"id":1,"alarm":false,"due":123,"label":"call Sam"}"#.into(),
            },
            3.,
        );
        assert_eq!(d.alert.as_ref().unwrap().label, "call Sam");
        d.home_gesture(Action::Press);
        assert!(d.screen == Screen::Menu);
        d.apply(
            Event {
                id: 0,
                event: "alert".into(),
                text: "null".into(),
            },
            4.,
        );
        assert!(d.alert.is_none());
        assert_eq!(d.id, 5);
        assert_eq!(d.deadline, Some(123.));
    }
    #[test]
    fn empty_results_are_safe_to_navigate() {
        let mut d = Device::from_link(None);
        d.go(Screen::Results);
        d.turn(1);
        assert!(d.screen == Screen::Home);
        d.go(Screen::Results);
        d.select();
        assert!(d.screen == Screen::Home);
    }
    #[test]
    fn offline_blocks_web_actions_and_discards_results() {
        let mut d = Device::from_link(None);
        assert!(!d.internet);
        for event in [
            "search", "web", "movie", "weather", "maps", "youtube", "images",
        ] {
            d.apply(Event::new(d.id, event), 1.);
            assert!(d.screen == Screen::Notice);
        }
        d.target = "maps".into();
        d.go(Screen::Confirm);
        d.index = 1;
        d.select();
        assert!(d.screen == Screen::Notice);
        d.go(Screen::Loading);
        d.online
            .0
            .send((
                d.id,
                vec![Hit {
                    title: "Private result".into(),
                    page: 1,
                    body: String::new(),
                    source: String::new(),
                    detail: String::new(),
                    measure: None,
                    url: String::new(),
                }],
            ))
            .unwrap();
        d.poll(2.);
        assert!(d.hits.is_empty());
        assert!(d.screen == Screen::Loading);
    }
    #[test]
    fn live_chat_rearms_and_stop_invalidates_pending_turns() {
        let mut d = Device::from_link(None);
        d.status = "Ready".into();
        d.hold();
        assert!(d.live && d.screen == Screen::Prepare);
        for _ in 0..3 {
            let id = d.id;
            for op in ["listening", "thinking", "speaking", "done"] {
                d.apply(Event::new(id, op), 1.);
            }
            assert!(d.live && d.screen == Screen::Prepare && d.id == id + 1);
        }
        d.apply(Event::new(d.id, "listening"), 2.);
        d.apply(Event::new(d.id, "retry"), 3.);
        assert!(d.live && d.screen == Screen::Prepare);
        let old = d.id;
        d.hold();
        d.apply(Event::new(old, "done"), 4.);
        assert!(!d.live && d.screen == Screen::Home && d.id > old);
        d.hold();
        d.apply(Event::new(d.id, "timer"), 5.);
        d.hold();
        d.poll(10.);
        assert!(!d.live && d.screen == Screen::Home && d.resume_at.is_none());
        d.hold();
        d.apply(Event::new(d.id, "error"), 11.);
        assert!(!d.live && d.screen == Screen::Notice);
    }

    #[test]
    fn scene_survives_live_rearm_but_never_a_new_answer() {
        let mut d = Device::from_link(None);
        d.id = 3;
        d.status = "Ready".into();
        d.live = true;
        let scene = |id| Event {
            id,
            event: "scene".into(),
            text: r#"{"title":"Fox","caption":"orange","points":[[0,0,255,80,0]]}"#.into(),
        };
        d.apply(Event::new(3, "thinking"), 1.);
        d.apply(scene(2), 1.1);
        assert!(d.scene.is_none());
        d.apply(scene(3), 1.2);
        d.apply(Event::new(3, "speaking"), 1.3);
        d.apply(Event::new(3, "done"), 2.);
        assert!(d.scene.is_some());
        d.apply(Event::new(d.id, "listening"), 2.1);
        assert!(d.scene.is_some());
        d.apply(Event::new(d.id, "thinking"), 3.);
        assert!(d.scene.is_none());
    }

    #[test]
    fn reactions_follow_playback_and_stop_with_the_turn() {
        let mut d = Device::from_link(None);
        d.status = "Ready".into();
        d.id = 1;
        let event = |event: &str, text: &str| Event {
            id: 1,
            event: event.into(),
            text: text.into(),
        };
        d.apply(event("thinking", "23"), 1.);
        d.apply(event("delta", "Wow!"), 1.1);
        assert_eq!(d.expression(1.1), Face::Silly);
        d.apply(event("speaking", "26"), 2.);
        assert_eq!(d.expression(2.), Face::Stars);
        d.apply(event("speaking", "34"), 3.);
        assert_eq!(d.expression(3.), Face::Cold);
        d.apply(event("error", "Something failed"), 4.);
        assert_eq!(d.expression(4.), Face::Dismay);
        d.reset();
        d.apply(event("speaking", "18"), 5.);
        assert_eq!(d.expression(5.), Face::Neutral);
        d.go(Screen::Timer);
        d.deadline = Some(6.);
        assert_eq!(d.expression(6.), Face::Party);
        d.go(Screen::Loading);
        assert_eq!(d.expression(7.), Face::Nerd);
    }

    #[test]
    fn navigation_resets_private_views_and_defaults_to_cancel() {
        let mut d = Device::from_link(None);
        d.select();
        d.turn(1);
        d.select();
        assert!(d.screen == Screen::Wifi);
        d.turn(1);
        d.select();
        assert_eq!(d.network, Some(1));
        d.reset();
        d.go(Screen::History);
        d.text = "secret".into();
        d.usb_until = 61.;
        d.reset();
        assert_eq!(d.usb_until, 0.);
        assert!(d.text.is_empty());
        d.apply(
            Event {
                id: d.id,
                event: "search".into(),
                text: "solar energy".into(),
            },
            1.,
        );
        d.select();
        assert!(d.screen == Screen::Home);
        d.apply(Event::new(d.id - 1, "wifi"), 2.);
        assert!(d.screen == Screen::Home);
    }
    #[test]
    fn voice_interrupt_requires_opt_in_and_drops_late_reply() {
        let mut d = Device::from_link(None);
        d.status = "Ready".into();
        d.go(Screen::Menu);
        d.index = 5;
        d.select();
        assert!(d.screen == Screen::Confirm && d.index == 0 && !d.auto);
        d.select();
        d.go(Screen::Speech);
        d.apply(Event::new(d.id, "interrupt"), 0.);
        assert!(d.screen == Screen::Speech);
        d.apply(
            Event {
                id: 0,
                event: "lead".into(),
                text: "auto".into(),
            },
            0.,
        );
        let old = d.id;
        d.apply(Event::new(old, "interrupt"), 1.);
        d.apply(Event::new(old, "done"), 2.);
        assert!(d.screen == Screen::Prepare && d.id > old);
    }
    #[test]
    fn mic_test_expires_and_late_words_are_ignored() {
        let mut d = Device::from_link(None);
        d.go(Screen::Usb);
        d.usb_until = 60.;
        d.turn(1);
        d.select();
        d.apply(Event::new(d.id, "listening"), 1.);
        let id = d.id;
        d.apply(
            Event {
                id,
                event: "mic-result".into(),
                text: "hello".into(),
            },
            3.,
        );
        assert!(d.screen == Screen::MicResult);
        assert_eq!(d.text, "hello");
        d.reset();
        d.apply(
            Event {
                id,
                event: "mic-result".into(),
                text: "late".into(),
            },
            4.,
        );
        assert!(d.text.is_empty());
    }
    #[test]
    fn actions_require_selection_and_preserve_timer() {
        let mut d = Device::from_link(None);
        d.status = "Ready".into();
        for target in [
            "images", "news", "instant", "forecast", "maps", "web", "weather", "youtube", "search",
        ] {
            d.apply(
                Event {
                    id: d.id,
                    event: target.into(),
                    text: "London".into(),
                },
                0.,
            );
            assert!(d.screen == Screen::Notice);
            d.reset();
            assert!(d.screen == Screen::Home);
        }
        d.go(Screen::Wifi);
        d.listen();
        d.apply(
            Event {
                id: d.id,
                event: "highlight".into(),
                text: "2".into(),
            },
            1.,
        );
        assert!(d.screen == Screen::Wifi && d.index == 1 && d.network.is_none());
        d.apply(
            Event {
                id: d.id,
                event: "timer".into(),
                text: "30".into(),
            },
            1.,
        );
        d.reset();
        d.poll(11.);
        assert_eq!(d.timer_text(), "00:00:20");
        d.apply(
            Event {
                id: d.id,
                event: "timer".into(),
                text: "cancel".into(),
            },
            12.,
        );
        assert!(d.deadline.is_none());
        d.go(Screen::Menu);
        d.ambient = false;
        d.index = 3;
        d.select();
        assert!(d.screen == Screen::Confirm && !d.lead && d.index == 0);
    }
    #[test]
    fn selected_page_and_followup_preserve_list() {
        let mut d = Device::from_link(None);
        d.internet = true; // Exercise legacy presentation with a local fixture.
        d.target = "web".into();
        d.go(Screen::Loading);
        let hits = (1..=2)
            .map(|page| Hit {
                title: format!("Story {page}"),
                body: format!("Summary {page}"),
                source: "example.org".into(),
                detail: String::new(),
                measure: None,
                page,
                url: String::new(),
            })
            .collect();
        d.online.0.send((d.id, hits)).unwrap();
        d.poll(1.);
        d.turn(1);
        d.select();
        assert!(d.screen == Screen::Article && d.text == "Summary 2");
        d.listen();
        assert!(d.screen == Screen::Prepare && d.article == "Summary 2");
        d.apply(Event::new(d.id, "done"), 2.);
        d.select();
        assert!(d.screen == Screen::Results && d.index == 1 && d.article.is_empty());
        d.reset();
        assert!(d.hits.is_empty());
    }
    #[test]
    fn repeated_hold_preserves_capture() {
        let mut d = Device::from_link(None);
        d.status = "Ready".into();
        d.listen();
        let id = d.id;
        d.listen();
        d.apply(Event::new(id, "listening"), 1.);
        d.listen();
        assert_eq!(d.id, id);
        assert!(d.screen == Screen::Listen);
    }
    #[test]
    fn listening_switch_is_independent_of_voice_and_network() {
        let mut d = Device::from_link(None);
        d.ambient = true;
        d.live = true;
        d.toggle_ambient();
        assert!(!d.ambient && d.live && !d.internet);
        d.toggle_ambient();
        assert!(d.ambient && d.live && !d.internet);
        d.apply(
            Event {
                id: 0,
                event: "lead".into(),
                text: "off".into(),
            },
            0.,
        );
        assert!(d.ambient);
    }

    #[test]
    fn internet_menu_keeps_private_queries_local() {
        let mut d = Device::from_link(None);
        d.select();
        d.index = 6;
        d.select();
        assert!(!d.internet);
        assert!(!browse("maps", "private"));
    }

    #[test]
    fn home_gestures_select_back_and_toggle_voice() {
        let mut d = Device::from_link(None);
        d.status = "Ready".into();
        d.home_gesture(Action::Press);
        assert!(d.screen == Screen::Menu);
        d.index = 1;
        d.home_gesture(Action::Press);
        assert!(d.screen == Screen::Wifi);
        d.home_gesture(Action::Double);
        assert!(d.screen == Screen::Menu);
        d.home_gesture(Action::Double);
        assert!(d.screen == Screen::Home);

        d.home_gesture(Action::Hold);
        assert!(d.live && d.screen == Screen::Prepare);
        d.home_gesture(Action::Hold);
        assert!(!d.live && d.screen == Screen::Home);
    }

    #[test]
    fn camera_is_silent_and_explicit() {
        let mut d = Device::from_link(None);
        d.home_gesture(Action::Triple);
        assert!(d.camera && !d.live);
        d.home_gesture(Action::Double);
        assert!(!d.camera && !d.live);
        d.apply(
            Event {
                id: 0,
                event: "camera-frame".into(),
                text: "00".repeat(144 * 108 * 3),
            },
            1.,
        );
        assert!(d.frame.is_none());
    }
    #[test]
    fn distinct_gestures() {
        let mut b = Button::default();
        assert_eq!(b.sample(0., true), None);
        assert_eq!(b.sample(0.1, false), None);
        assert_eq!(b.sample(0.42, false), Some(Action::Press));
        b.sample(1., true);
        b.sample(1.1, false);
        b.sample(1.2, true);
        assert_eq!(b.sample(1.3, false), None);
        assert_eq!(b.sample(1.61, false), Some(Action::Double));
        b.sample(2., true);
        assert_eq!(b.sample(2.5, true), Some(Action::Hold));
        assert_eq!(b.sample(2.6, false), None);
        assert_eq!(b.sample(3., false), None);
        b.sample(4., true);
        b.sample(4.1, false);
        b.sample(4.35, true);
        assert_eq!(b.sample(4.49, false), None);
        b.sample(4.6, true);
        assert_eq!(b.sample(4.7, false), Some(Action::Triple));
        b.sample(5., true);
        b.sample(5.1, false);
        assert_eq!(b.sample(5.42, true), Some(Action::Press));
        assert_eq!(b.sample(5.95, false), Some(Action::Hold));
    }

    #[test]
    fn measurement_survives_source_transport() {
        let hit: Hit = serde_json::from_value(serde_json::json!({
            "title":"France", "page":0, "source":"Wikidata", "body":"France",
            "measure":{"property":"population","value":123,"unit":"people","year":2024}
        }))
        .unwrap();
        let data: serde_json::Value =
            serde_json::from_str(&hit.evidence("fact", "population of France", "Paris")).unwrap();
        assert_eq!(data["measure"]["value"], 123);
        assert_eq!(data["query"], "population of France");
        assert_eq!(data["vision"], "Paris");
    }

    #[test]
    fn photo_deadline_never_blocks_or_replays_a_reply() {
        let mut d = Device::from_link(None);
        d.internet = true; // Exercise legacy presentation with a local fixture.
        d.id = 41;
        d.visual_id = 41;
        d.target = "movie".into();
        d.go(Screen::Loading);
        let hit = serde_json::from_value(serde_json::json!({
            "title":"Film", "page":0, "body":"A verified answer."
        }))
        .unwrap();
        d.online.0.send((41, vec![hit])).unwrap();
        d.poll(1.);
        assert!(d.pending_result.is_some());
        d.poll(1.36);
        assert!(d.pending_result.is_none());
        assert_eq!(d.text, "A verified answer.");
        d.poll(2.);
        assert!(d.pending_result.is_none());
    }
}
