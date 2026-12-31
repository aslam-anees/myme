//! The private processor owns inference and the vault. Only current-turn events leave.
use crate::protocol::Alert;
use crate::vault::{Data, Message, Vault};
use serde_json::json;
use std::{
    io::{self, BufRead, BufReader, Write},
    process::{Child, ChildStdin, ChildStdout, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

pub use crate::protocol::Event;
struct Worker {
    child: Child,
    input: ChildStdin,
    output: Option<BufReader<ChildStdout>>,
}
impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
pub use crate::paths::{python, root};
impl Worker {
    fn start() -> Result<Self, String> {
        let root =
            root().ok_or("Cannot find engine/worker.py. Set MYME_HOME to the MyMe folder.")?;
        let python = python(&root).ok_or(
            "Local runtime is not installed. Run the engine setup script or set MYME_PYTHON.",
        )?;
        #[cfg(target_os = "macos")]
        let mut command = {
            let mut c = Command::new("/usr/bin/sandbox-exec");
            c.args(["-p",r#"(version 1)(allow default)(deny network-outbound (remote ip "*:*"))(deny network-inbound (local ip "*:*"))"#]).arg(python);
            c
        };
        #[cfg(not(target_os = "macos"))]
        let mut command = Command::new(python);
        command
            .arg("-s")
            .arg("-u")
            .arg(root.join("engine/worker.py"))
            .current_dir(&root)
            .env_remove("PYTHONPATH")
            .env("HF_HUB_OFFLINE", "1")
            .env("HF_HUB_DISABLE_TELEMETRY", "1")
            .env("CACTUS_TELEMETRY", "0")
            .env("MYME_AUDIO_LOGS", "0")
            .env("PYTHONUTF8", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        #[cfg(all(target_os = "linux", not(feature = "desktop")))]
        command.env("MYME_STAGED", "1");
        let mut child = command.spawn().map_err(|_| "Cannot start local runtime")?;
        let input = child.stdin.take().ok_or("Cannot open runtime input")?;
        let output = BufReader::new(child.stdout.take().ok_or("Cannot open runtime output")?);
        Ok(Self {
            child,
            input,
            output: Some(output),
        })
    }
}
enum Input {
    Command(Event),
    Result(Event),
    Headlines(Vec<String>),
    Search(u64, serde_json::Value),
    Picture(u64, String),
    End,
}

fn lines(reader: impl BufRead + Send + 'static, tx: mpsc::Sender<Input>, wrap: fn(Event) -> Input) {
    thread::spawn(move || {
        for line in reader.lines().map_while(Result::ok) {
            if let Ok(e) = serde_json::from_str::<Event>(&line) {
                if tx.send(wrap(e)).is_err() {
                    return;
                }
            }
        }
        let _ = tx.send(Input::End);
    });
}

#[derive(Default)]
struct Journal {
    speaker: String,
    data: Data,
    generation: u64,
    active: bool,
    session: u64,
    live_session: bool,
}
impl Journal {
    fn begin(&mut self, op: &str) -> bool {
        let changed = self.active && self.interrupted();
        if op == "live" {
            if !self.live_session {
                self.session = rand::random();
            }
            self.live_session = true;
        } else if op == "listen" {
            self.session = rand::random();
            self.live_session = false;
        } else if matches!(op, "cancel" | "lead-off" | "ambient-off") {
            self.live_session = false;
        }
        changed
    }

    fn interrupted(&mut self) -> bool {
        let Some(last) = self.data.chat.last_mut() else {
            return false;
        };
        if last.turn == self.generation && !last.interrupted {
            last.interrupted = true;
            return true;
        }
        false
    }

    fn append(&mut self, e: &Event) -> bool {
        if !self.active || e.id != self.generation {
            return false;
        }
        match e.event.as_str() {
            "alert-add" => {
                let Ok(alert) = serde_json::from_str::<Alert>(&e.text) else {
                    return false;
                };
                if alert.due == 0
                    || alert.label.trim().is_empty()
                    || alert.label.chars().count() > 100
                    || self.data.alerts.len() >= 64
                    || self.data.alerts.iter().any(|a| a.id == alert.id)
                {
                    return false;
                }
                self.data.alerts.push(alert);
            }
            "alert-remove" => {
                let Ok(id) = e.text.parse::<u64>() else {
                    return false;
                };
                let Some(index) = self.data.alerts.iter().position(|a| a.id == id) else {
                    return false;
                };
                self.data.alerts.remove(index);
            }
            "organizer-update" => {
                let Ok(items) = serde_json::from_str::<crate::vault::Organizer>(&e.text) else {
                    return false;
                };
                for list in [&items.tasks, &items.shopping, &items.notes] {
                    if list.len() > 64
                        || list
                            .iter()
                            .any(|s| s.trim().is_empty() || s.chars().count() > 240)
                    {
                        return false;
                    }
                }
                self.data.organizer = items;
            }
            "memory-update" => {
                let Ok(items) = serde_json::from_str::<Vec<String>>(&e.text) else {
                    return false;
                };
                if items.len() > 64 || items.iter().any(|s| s.chars().count() > 240) {
                    return false;
                }
                // Older vaults contain only strings. Preserve those facts when
                // creating provenance records on the first edit.
                if self.data.memory_records.is_empty() {
                    self.data.memory_records = self
                        .data
                        .memories
                        .iter()
                        .map(|text| crate::vault::MemoryRecord {
                            id: rand::random(),
                            text: text.clone(),
                            ..Default::default()
                        })
                        .collect();
                }
                let removed: Vec<_> = self
                    .data
                    .memory_records
                    .iter()
                    .filter(|r| !items.contains(&r.text))
                    .map(|r| r.id)
                    .collect();
                self.data.memory_records.retain(|r| items.contains(&r.text));
                let added = items
                    .iter()
                    .filter(|s| !self.data.memory_records.iter().any(|r| &r.text == *s))
                    .count();
                for text in &items {
                    if !self.data.memory_records.iter().any(|r| r.text == *text) {
                        self.data.memory_records.push(crate::vault::MemoryRecord {
                            id: rand::random(),
                            text: text.clone(),
                            created: unix_now(),
                            source_turn: self.generation,
                            source_session: self.session,
                            supersedes: (removed.len() == 1 && added == 1).then(|| removed[0]),
                        });
                    }
                }
                self.data.memories = items;
            }
            "source-reference" => {
                let Ok(value) = serde_json::from_str::<serde_json::Value>(&e.text) else {
                    return false;
                };
                let (Some(title), Some(source)) =
                    (value["title"].as_str(), value["source"].as_str())
                else {
                    return false;
                };
                let url = value["url"].as_str().unwrap_or("");
                if title.is_empty()
                    || title.chars().count() > 100
                    || source.len() > 64
                    || url.len() > 512
                    || url.chars().any(char::is_control)
                    || (!url.is_empty()
                        && !url.starts_with("https://en.wikipedia.org/wiki/")
                        && !url.starts_with("https://www.wikidata.org/wiki/Q"))
                {
                    return false;
                }
                self.data.sources.push(crate::vault::SourceRecord {
                    title: title.into(),
                    source: source.into(),
                    url: url.into(),
                    stamp: unix_now(),
                    session: self.session,
                    turn: self.generation,
                });
                if self.data.sources.len() > 128 {
                    self.data.sources.remove(0);
                }
            }
            "speaker-id" => {
                self.speaker = e.text.clone();
                return false;
            }
            "heard" => self.data.chat.push(Message {
                stamp: unix_now(),
                speaker: std::mem::take(&mut self.speaker),
                role: "user".into(),
                text: e.text.clone(),
                session: self.session,
                turn: self.generation,
                interrupted: false,
            }),
            "delivered" => {
                if let Some(last) = self
                    .data
                    .chat
                    .last_mut()
                    .filter(|m| m.role == "assistant" && m.turn == self.generation)
                {
                    last.text.push(' ');
                    last.text.push_str(&e.text);
                } else {
                    self.data.chat.push(Message {
                        stamp: unix_now(),
                        speaker: "assistant".into(),
                        role: "assistant".into(),
                        text: e.text.clone(),
                        session: self.session,
                        turn: self.generation,
                        interrupted: false,
                    })
                }
            }
            _ => return false,
        }
        true
    }
}

// Return complete recent exchanges and a small set of older lexical matches.
// The private worker can rerank these locally without copying the whole vault.
fn context_history(chat: &[Message], question: &str) -> Vec<Message> {
    use std::collections::{BinaryHeap, HashSet};
    fn terms(text: &str) -> HashSet<String> {
        text.split(|c: char| !c.is_ascii_alphanumeric())
            .filter(|s| s.len() >= 4)
            .map(str::to_ascii_lowercase)
            .filter(|s| {
                !matches!(
                    s.as_str(),
                    "what"
                        | "that"
                        | "this"
                        | "with"
                        | "about"
                        | "have"
                        | "tell"
                        | "your"
                        | "would"
                        | "could"
                        | "please"
                )
            })
            .collect()
    }
    // The current utterance is journaled before this request.
    let chat = if chat
        .last()
        .is_some_and(|m| m.role == "user" && m.text == question)
    {
        &chat[..chat.len() - 1]
    } else {
        chat
    };
    let mut split = chat.len().saturating_sub(512);
    if split > 0 && chat[split].role == "assistant" && chat[split - 1].role == "user" {
        split += 1;
    }
    let query = terms(question);
    let mut matches = BinaryHeap::new();
    for (i, pair) in chat[..split].windows(2).enumerate() {
        if pair[0].role == "user" && pair[1].role == "assistant" {
            let score = terms(&format!("{} {}", pair[0].text, pair[1].text))
                .intersection(&query)
                .count();
            if score > 0 {
                matches.push(std::cmp::Reverse((score, i)));
                if matches.len() > 16 {
                    matches.pop();
                }
            }
        }
    }
    let mut indices: Vec<_> = matches
        .into_iter()
        .map(|std::cmp::Reverse((_, i))| i)
        .collect();
    indices.sort_unstable();
    let mut result = Vec::new();
    for i in indices {
        result.extend_from_slice(&chat[i..i + 2]);
    }
    result.extend_from_slice(&chat[split..]);
    for message in &mut result {
        message.text = message.text.chars().take(600).collect();
    }
    result
}

fn send(event: &Event) -> io::Result<()> {
    let mut out = io::stdout().lock();
    serde_json::to_writer(&mut out, event)?;
    writeln!(out)?;
    out.flush()
}

fn accepts(op: &str, check: bool) -> bool {
    if check {
        return op == "check";
    }
    matches!(
        op,
        "listen" | "live" | "lead-off" | "lead-on" | "ambient-off" | "cancel"
    ) || (cfg!(feature = "desktop")
        && matches!(
            op,
            "read"
                | "read-fact"
                | "wait-source"
                | "live-page"
                | "ask-page"
                | "lead-auto"
                | "mic-test"
                | "search-public"
                | "voice/Priya"
                | "voice/Serena"
                | "voice/Grace"
                | "voice/Danny"
        ))
}

// Desktop diagnostic events are opt-in and never enter the journal.
#[derive(Default)]
struct Trace {
    enabled: bool,
    start: Option<Instant>,
    captured: Option<Instant>,
    asr: Option<u128>,
    reply: Option<u128>,
    audio: Option<u128>,
}

impl Trace {
    fn command(&mut self, op: &str, check: bool) -> bool {
        if !cfg!(feature = "desktop") || check || !matches!(op, "debug-on" | "debug-off") {
            return false;
        }
        *self = Self {
            enabled: op == "debug-on",
            ..Self::default()
        };
        true
    }

    fn begin(&mut self) {
        *self = Self {
            enabled: self.enabled,
            start: Some(Instant::now()),
            ..Self::default()
        };
    }

    fn observe(&mut self, e: &Event) -> Option<Event> {
        if !self.enabled {
            return None;
        }
        let message = |event: &str, text: String| Event {
            id: e.id,
            event: event.into(),
            text,
        };
        let now = Instant::now();
        let elapsed = self
            .captured
            .map(|start| now.duration_since(start).as_millis());
        match e.event.as_str() {
            "capture" => {
                self.captured = Some(now);
                return Some(message("debug-capture", e.text.clone()));
            }
            "endpoint" => {
                let ms = e.text.parse::<u64>().ok()?.min(120_000);
                self.captured = now.checked_sub(Duration::from_millis(ms));
                return Some(message(
                    "debug-endpoint",
                    format!("Estimated speech end to capture complete {ms} ms"),
                ));
            }
            "transcript" => {
                self.asr = elapsed;
                return Some(message("debug-heard", e.text.clone()));
            }
            "heard" => return Some(message("debug-input", e.text.clone())),
            "route" | "synthesis" | "prompt" => {
                return Some(message(&format!("debug-{}", e.event), e.text.clone()))
            }
            "delivered" | "source-audio" => return Some(message("debug-played", e.text.clone())),
            "delta" if self.reply.is_none() && !e.text.is_empty() => self.reply = elapsed,
            "speaking" if self.audio.is_none() => self.audio = elapsed,
            "done" | "error" | "wifi" | "movie" | "fact" | "fact-confirm" | "search"
            | "instant" | "forecast" | "news" | "images" | "youtube" | "weather" | "maps"
            | "research" | "web" | "highlight" | "timer" => {}
            _ => return None,
        }
        let mut times = Vec::new();
        for (label, time) in [
            ("ASR", self.asr),
            ("Reply", self.reply),
            ("Audio", self.audio),
        ] {
            if let Some(ms) = time {
                times.push(format!("{label} {ms} ms"));
            }
        }
        if matches!(
            e.event.as_str(),
            "done"
                | "error"
                | "wifi"
                | "movie"
                | "fact"
                | "fact-confirm"
                | "search"
                | "instant"
                | "forecast"
                | "news"
                | "images"
                | "youtube"
                | "weather"
                | "maps"
                | "research"
                | "web"
                | "highlight"
                | "timer"
        ) {
            if let Some(start) = self.start {
                times.push(format!(
                    "Total {:.2} s",
                    now.duration_since(start).as_secs_f32()
                ));
            }
        }
        (!times.is_empty()).then(|| message("debug-latency", times.join("   ")))
    }
}

fn unix_now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

fn due_alert(alerts: &[Alert], now: u64) -> Option<&Alert> {
    alerts
        .iter()
        .filter(|a| a.due <= now)
        .max_by_key(|a| (a.due, a.alarm))
}

fn acknowledge(alerts: &mut Vec<Alert>, id: u64, now: u64, snooze: bool) -> bool {
    let Some(index) = alerts.iter().position(|a| a.id == id && a.due <= now) else {
        return false;
    };
    if snooze {
        alerts[index].due = now + 300;
    } else {
        alerts.remove(index);
    }
    true
}

// The voice worker cannot open IP sockets. Only its approved public search
// event is eligible here. Display commands and assistant text cannot call it.
#[derive(serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
struct PublicSearch {
    kind: String,
    query: String,
}
impl PublicSearch {
    fn parse(body: &str) -> Option<Self> {
        if body.len() > 256 {
            return None;
        }
        let value: Self = serde_json::from_str(body).ok()?;
        let q = &value.query;
        if !matches!(
            value.kind.as_str(),
            "research" | "fact" | "movie" | "news" | "weather" | "forecast" | "artwork"
        ) || (value.kind == "artwork" && (!cfg!(feature = "desktop") || q.len() > 60))
            || !(2..=108).contains(&q.len())
            || !q.as_bytes()[0].is_ascii_alphabetic()
            || !q
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b" '-".contains(&b))
            || q.split(|c: char| !c.is_ascii_digit()).any(|n| {
                n.len() > 2 && !(n.len() == 4 && (n.starts_with("19") || n.starts_with("20")))
            })
        {
            return None;
        }
        Some(value)
    }
}

fn search_web(plan: PublicSearch, cancel: mpsc::Receiver<()>) -> Option<serde_json::Value> {
    use std::io::Read;
    let folder = root()?;
    let picture = matches!(plan.kind.as_str(), "portrait" | "illustration" | "artwork");
    let limit = if picture { 194_406 } else { 12_288 };
    let mut child = Command::new(python(&folder)?)
        .env_clear()
        .arg(if picture { "-I" } else { "-IS" })
        .arg(folder.join("engine/search_web.py"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let output = child.stdout.take()?;
    let reader = thread::spawn(move || {
        let mut data = Vec::new();
        output.take(limit + 1).read_to_end(&mut data).ok()?;
        (data.len() as u64 <= limit).then_some(data)
    });
    let written = serde_json::to_writer(child.stdin.take()?, &plan).is_ok();
    let deadline = Instant::now() + Duration::from_secs(8);
    let success = loop {
        if !written
            || Instant::now() >= deadline
            || !matches!(cancel.try_recv(), Err(mpsc::TryRecvError::Empty))
        {
            let _ = child.kill();
            let _ = child.wait();
            break false;
        }
        match child.try_wait() {
            Ok(Some(status)) => break status.success(),
            Ok(None) => thread::sleep(Duration::from_millis(20)),
            Err(_) => {
                let _ = child.kill();
                let _ = child.wait();
                break false;
            }
        }
    };
    let data = reader.join().ok()??;
    if !success {
        return None;
    }
    let value: serde_json::Value = serde_json::from_slice(&data).ok()?;
    if picture {
        let hex = value.as_str()?;
        return (hex.len() == 194400 && hex.bytes().all(|c| c.is_ascii_hexdigit()))
            .then_some(value);
    }
    if plan.kind == "bbc-feed" {
        let items = value.as_array()?;
        return (items.len() <= 24
            && items.iter().all(|item| {
                item.as_str().is_some_and(|text| {
                    text.chars().count() <= 184 && !text.chars().any(char::is_control)
                })
            }))
        .then_some(value);
    }
    let hit = value.as_object()?;
    if !hit.keys().all(|k| {
        matches!(
            k.as_str(),
            "body" | "title" | "source" | "detail" | "measure" | "tag"
        )
    }) {
        return None;
    }
    for (key, max) in [("body", 600), ("source", 64), ("title", 100)] {
        let text = hit.get(key)?.as_str()?;
        if text.is_empty() || text.chars().count() > max || text.chars().any(char::is_control) {
            return None;
        }
    }
    Some(value)
}

pub fn run(check: bool) -> Result<(), String> {
    // Only an explicit local process invocation may read private history.
    // UART commands can never opt themselves into this mode.
    let local_options = std::env::args().any(|arg| arg == "--local-options");
    if local_options {
        std::env::set_var("MYME_AMBIENT", "0");
        std::env::set_var("MYME_STAGED", "1");
        std::env::set_var("MYME_NEEDLE", "0");
    }
    let mut worker = Worker::start()?;
    let mut journal = Journal::default();
    let internet = false; // Legacy display/browser actions always remain disabled.
    let permitted = !check && !local_options && std::env::var("MYME_WEB").as_deref() != Ok("0");
    let mut web = permitted && std::env::var("MYME_WEB").as_deref() == Ok("1");
    let mut eligible = false;
    let mut display_search = false;
    let mut pending: Option<mpsc::Sender<()>> = None;
    let mut picture: Option<PublicSearch> = None;
    let mut loading: Option<mpsc::Sender<()>> = None;
    let mut vault = if check || std::env::var_os("MYME_SESSION_ONLY").is_some() {
        None
    } else {
        Vault::open().ok().map(|(v, data)| {
            journal.data = data;
            v
        })
    };
    if !check {
        // Keep the transcript database key inside the vault and private pipe.
        if let Some(store) = vault
            .as_ref()
            .filter(|_| journal.data.ambient_key.is_none())
        {
            journal.data.ambient_key = Some(rand::random());
            if store.save(&journal.data).is_err() {
                journal.data.ambient_key = None;
                vault = None;
            }
        }
        writeln!(
            worker.input,
            "{}",
            json!({"op":"ambient-init","key":journal.data.ambient_key})
        )
        .and_then(|_| worker.input.flush())
        .map_err(|_| "Voice runtime stopped")?;
    }
    let (tx, rx) = mpsc::channel();
    lines(worker.output.take().unwrap(), tx.clone(), Input::Result);
    if !check {
        lines(BufReader::new(io::stdin()), tx.clone(), Input::Command)
    }
    let mut type_c_until: Option<Instant> = None;
    let mut trace = Trace::default();
    let mut mic_test = false;
    let mut reading = false;
    let mut feed = Vec::<String>::new();
    let mut fetching = false;
    let mut feed_cancel: Option<mpsc::Sender<()>> = None;
    let mut question = false;
    let mut answer = false;
    let start = Instant::now();
    let mut heard = start;
    let timeout = if check {
        Duration::from_secs(90)
    } else {
        Duration::from_secs(86400)
    };
    let mut ringing = None;
    loop {
        // Check between messages too, even during continuous microphone events.
        let mut wait = timeout;
        if !check && cfg!(feature = "desktop") {
            let now = unix_now();
            let due = due_alert(&journal.data.alerts, now);
            let changed = ringing != due.map(|a| a.id);
            if changed {
                ringing = due.map(|a| a.id);
                send(&Event {
                    id: 0,
                    event: "alert".into(),
                    text: json!(due).to_string(),
                })
                .map_err(|_| "Display disconnected")?;
            }
            if !journal.data.alerts.is_empty() {
                wait = Duration::from_millis(500);
            }
        }
        let input = match rx.recv_timeout(wait) {
            Ok(i) => i,
            Err(_) if !check => continue,
            Err(_) => return Err("Check timed out".into()),
        };
        match input {
            Input::End => {
                return if check {
                    Err("Voice runtime stopped".into())
                } else {
                    Ok(())
                }
            }
            Input::Command(cmd) => {
                if !check && matches!(cmd.event.as_str(), "alert-dismiss" | "alert-snooze") {
                    if let Ok(id) = cmd.text.parse::<u64>() {
                        if ringing == Some(id)
                            && acknowledge(
                                &mut journal.data.alerts,
                                id,
                                unix_now(),
                                cmd.event == "alert-snooze",
                            )
                            && vault
                                .as_ref()
                                .is_some_and(|v| v.save(&journal.data).is_err())
                        {
                            vault = None;
                            send(&Event::new(journal.generation, "unsaved"))
                                .map_err(|_| "Display disconnected")?;
                        }
                    }
                    continue;
                }
                if !check
                    && !local_options
                    && matches!(cmd.event.as_str(), "camera-on" | "camera-off")
                {
                    let data = json!({"op":cmd.event,"preview":cfg!(feature="desktop")});
                    writeln!(worker.input, "{data}")
                        .and_then(|_| worker.input.flush())
                        .map_err(|_| "Voice runtime stopped")?;
                    continue;
                }
                if cmd.event == "web-policy" && cfg!(feature = "desktop") {
                    web = permitted && cmd.text == "on";
                    if !web {
                        eligible = false;
                        picture = None;
                        loading.take();
                        feed_cancel.take();
                        if pending.take().is_some() {
                            let _ =
                                tx.send(Input::Search(journal.generation, serde_json::Value::Null));
                        }
                    }
                    continue;
                }
                if cmd.event == "refresh-feed"
                    && !check
                    && permitted
                    && web
                    && !fetching
                    && (cfg!(feature = "desktop") || local_options)
                {
                    fetching = true;
                    let out = tx.clone();
                    let (sender, receiver) = mpsc::channel();
                    feed_cancel = Some(sender);
                    thread::spawn(move || {
                        let plan = PublicSearch {
                            kind: "bbc-feed".into(),
                            query: String::new(),
                        };
                        let items = search_web(plan, receiver)
                            .and_then(|value| serde_json::from_value(value).ok())
                            .unwrap_or_default();
                        let _ = out.send(Input::Headlines(items));
                    });
                    continue;
                }
                if trace.command(&cmd.event, check) {
                    continue;
                }
                if !check && cfg!(feature = "desktop") {
                    match cmd.event.as_str() {
                        "type-c-on" => {
                            type_c_until = Some(Instant::now() + Duration::from_secs(60));
                            continue;
                        }
                        "type-c-off" => {
                            type_c_until = None;
                            continue;
                        }
                        _ => {}
                    }
                }
                if cmd.event == "ambient-policy"
                    && !check
                    && matches!(cmd.text.as_str(), "on" | "off")
                {
                    let data = json!({"op":"ambient-policy","enabled":cmd.text=="on"});
                    writeln!(worker.input, "{data}")
                        .and_then(|_| worker.input.flush())
                        .map_err(|_| "Voice runtime stopped")?;
                    continue;
                }
                if cmd.event == "options"
                    && !check
                    && (cfg!(feature = "desktop") || local_options)
                    && cmd.text.len() <= 2048
                {
                    if let Ok(mut body) = serde_json::from_str::<serde_json::Value>(&cmd.text) {
                        if body["action"] == "search" {
                            body["chat"] = json!(&journal.data.chat);
                            if let Some(chat) = body["chat"].as_array_mut() {
                                chat.extend(
                                    journal.data.readings.iter().map(|message| json!(message)),
                                );
                            }
                        }
                        let payload = json!({"op":"options","id":0,"body":body});
                        writeln!(worker.input, "{payload}")
                            .and_then(|_| worker.input.flush())
                            .map_err(|_| "Voice runtime stopped")?;
                    }
                    continue;
                }
                if cmd.event == "history" && !check && cfg!(feature = "desktop") {
                    let authorized =
                        vault.is_some() && type_c_until.is_some_and(|until| Instant::now() < until);
                    let text = if authorized && cmd.text == "sources" {
                        journal
                            .data
                            .sources
                            .iter()
                            .rev()
                            .take(12)
                            .map(|s| {
                                if s.url.is_empty() {
                                    format!("{} · {}", s.title, s.source)
                                } else {
                                    format!("{} · {}\n{}", s.title, s.source, s.url)
                                }
                            })
                            .collect::<Vec<_>>()
                            .join("\n\n")
                    } else if authorized {
                        journal
                            .data
                            .chat
                            .iter()
                            .rev()
                            .take(40)
                            .map(|m| {
                                let role = if m.role == "user" { "You" } else { "Myme" };
                                format!("{role}  {}", m.text)
                            })
                            .collect::<Vec<_>>()
                            .join("\n\n")
                    } else {
                        String::new()
                    };
                    send(&Event {
                        id: cmd.id,
                        event: "history".into(),
                        text,
                    })
                    .map_err(|_| "Display disconnected")?;
                    continue;
                }
                if cmd.id <= journal.generation || !accepts(&cmd.event, check) {
                    continue;
                }
                reading = matches!(
                    cmd.event.as_str(),
                    "read" | "read-fact" | "ask-page" | "live-page" | "wait-source"
                );
                display_search = cmd.event == "search-public";
                let body = if display_search {
                    // Overlong input is rejected whole. Truncation can remove private context.
                    if cmd.text.chars().count() <= 160 {
                        cmd.text
                    } else {
                        String::new()
                    }
                } else if reading && cmd.event != "wait-source" {
                    cmd.text
                        .chars()
                        .take(if cmd.event == "read-fact" {
                            16000
                        } else {
                            6000
                        })
                        .collect::<String>()
                } else {
                    String::new()
                };
                // A source read completes its original lookup, including network
                // time and any wait for the user to confirm the request.
                if !matches!(cmd.event.as_str(), "read" | "read-fact" | "wait-source")
                    || trace.captured.is_none()
                {
                    trace.begin();
                }
                picture = None;
                loading.take();
                pending.take(); // Dropping the sender cancels the old helper.
                eligible = web && matches!(cmd.event.as_str(), "live" | "listen" | "search-public");
                mic_test = cmd.event == "mic-test";
                journal.speaker.clear();
                if journal.begin(&cmd.event) {
                    if let Some(store) = vault.as_ref() {
                        if store.save(&journal.data).is_err() {
                            vault = None;
                            send(&Event::new(cmd.id, "unsaved"))
                                .map_err(|_| "Display disconnected")?;
                        }
                    }
                }
                journal.generation = cmd.id;
                journal.active = cmd.event != "cancel";
                let chat = &journal.data.chat;
                let history = if matches!(cmd.event.as_str(), "listen" | "live" | "read-fact") {
                    &chat[chat.len().saturating_sub(6)..]
                } else {
                    &[]
                };
                let memories: &[String] =
                    if matches!(cmd.event.as_str(), "listen" | "live" | "search-public") {
                        &journal.data.memories
                    } else {
                        &[]
                    };
                let organizer = matches!(cmd.event.as_str(), "listen" | "live")
                    .then_some(&journal.data.organizer);
                let alerts = organizer.map(|_| &journal.data.alerts);
                let records = matches!(cmd.event.as_str(), "listen" | "live")
                    .then_some(&journal.data.memory_records);
                let last_source = matches!(cmd.event.as_str(), "listen" | "live")
                    .then(|| {
                        journal
                            .data
                            .chat
                            .last()
                            .filter(|m| m.role == "assistant")
                            .and_then(|m| {
                                journal
                                    .data
                                    .sources
                                    .iter()
                                    .rev()
                                    .find(|s| s.session == m.session && s.turn == m.turn)
                            })
                    })
                    .flatten();
                let data = json!({"session":journal.session,"visual_display":cfg!(feature = "desktop"),"alerts":alerts,"organizer":organizer,"id":cmd.id,"op":cmd.event,"history":history,"body":body,
                    "internet":internet,"public_search":eligible,"headlines":feed,"memories":memories,
                    "memory_records":records,"last_source":last_source,"persistent":vault.is_some()});
                writeln!(worker.input, "{data}")
                    .and_then(|_| worker.input.flush())
                    .map_err(|_| "Voice runtime stopped")?;
            }
            Input::Picture(id, text) => {
                if web && journal.generation == id && journal.active && loading.take().is_some() {
                    send(&Event {
                        id,
                        event: "public-picture".into(),
                        text,
                    })
                    .map_err(|_| "Display disconnected")?;
                }
            }
            Input::Search(id, hit) => {
                if id != journal.generation || !journal.active {
                    continue;
                }
                let permitted_result = pending.take().is_some() && web;
                let hit = if permitted_result {
                    hit
                } else {
                    serde_json::Value::Null
                };
                if display_search {
                    journal.active = false;
                    let text = match (web, hit["body"].as_str(), hit["source"].as_str()) {
                        (false, _, _) => "Public web search is off.".into(),
                        (true, Some(body), Some(source)) => format!("{body}\n\nSource • {source}"),
                        _ => "No verified result. Try a more specific public topic.".into(),
                    };
                    send(&Event {
                        id,
                        event: "public-search-display".into(),
                        text,
                    })
                    .map_err(|_| "Display disconnected")?;
                    continue;
                }
                if cfg!(feature = "desktop") {
                    picture = serde_json::from_value::<PublicSearch>(hit["tag"].clone())
                        .ok()
                        .filter(|tag| {
                            matches!(tag.kind.as_str(), "portrait" | "illustration")
                                && tag.query.chars().count() <= 80
                        });
                }
                let payload = json!({"op":"search-result","id":id,"hit":hit});
                writeln!(worker.input, "{payload}")
                    .and_then(|_| worker.input.flush())
                    .map_err(|_| "Voice runtime stopped")?;
            }
            Input::Headlines(items) => {
                fetching = false;
                if feed_cancel.take().is_none() || !web {
                    continue;
                }
                feed = items;
                let text = if feed.is_empty() {
                    "No public headlines available.".into()
                } else {
                    format!("{} BBC headlines ready for local search.", feed.len())
                };
                send(&Event {
                    id: 0,
                    event: "feed".into(),
                    text,
                })
                .map_err(|_| "Display disconnected")?;
            }
            Input::Result(mut event) => {
                if matches!(
                    event.event.as_str(),
                    "voice"
                        | "lead"
                        | "unsaved"
                        | "options"
                        | "ambient"
                        | "camera-frame"
                        | "camera-error"
                ) && event.id == 0
                {
                    if !check
                        && (cfg!(feature = "desktop")
                            || (local_options && event.event == "options")
                            || matches!(event.event.as_str(), "lead" | "ambient" | "camera-error"))
                    {
                        send(&event).map_err(|_| "Display disconnected")?;
                    }
                    continue;
                }
                if event.event == "ready" {
                    if check {
                        tx.send(Input::Command(Event::new(1, "check"))).unwrap();
                        continue;
                    }
                    event.text.push_str(if vault.is_some() {
                        " · Encrypted"
                    } else {
                        " · Session only"
                    });
                } else if event.id != journal.generation || !journal.active {
                    continue;
                }
                if event.event == "context-search" {
                    let question: String = event.text.chars().take(320).collect();
                    let history = context_history(&journal.data.chat, &question);
                    writeln!(
                        worker.input,
                        "{}",
                        json!({
                            "op": "context-result", "id": event.id, "history": history
                        })
                    )
                    .and_then(|_| worker.input.flush())
                    .map_err(|_| "Voice runtime stopped")?;
                    continue;
                }
                if check {
                    match event.event.as_str() {
                        "heard" => {
                            question =
                                event.text.contains("capital") && event.text.contains("france");
                            heard = Instant::now()
                        }
                        "speaking" => eprintln!(
                            "First speech buffer {} ms after recognition",
                            heard.elapsed().as_millis()
                        ),
                        "delivered" => answer |= event.text.to_lowercase().contains("paris"),
                        "done" if question && answer => {
                            eprintln!(
                                "Synthetic voice check passed in {} ms",
                                start.elapsed().as_millis()
                            );
                            return Ok(());
                        }
                        "done" | "error" => return Err("Voice loop mismatch".into()),
                        _ => {}
                    }
                    continue;
                }
                if mic_test {
                    // One explicitly requested local recording, no history or journal access.
                    match event.event.as_str() {
                        "mic-result" | "error" => journal.active = false,
                        "level" | "listening" => {}
                        _ => continue,
                    }
                    send(&event).map_err(|_| "Display disconnected")?;
                    continue;
                }
                // The voice worker may request the current evidence image once.
                // Its event contains no title, destination or search parameters.
                if event.event == "public-image" {
                    if web && event.text.is_empty() {
                        if let Some(tag) = picture.take() {
                            let id = event.id;
                            let out = tx.clone();
                            let (sender, receiver) = mpsc::channel();
                            loading = Some(sender);
                            thread::spawn(move || {
                                if let Some(serde_json::Value::String(hex)) =
                                    search_web(tag, receiver)
                                {
                                    let _ = out.send(Input::Picture(id, hex));
                                }
                            });
                        }
                    }
                    continue;
                }
                if display_search && event.event == "public-search-display" {
                    journal.active = false;
                    send(&event).map_err(|_| "Display disconnected")?;
                    continue;
                }
                if event.event == "public-search" {
                    let id = event.id;
                    if web && eligible && pending.is_none() {
                        eligible = false;
                        if let Some(plan) = PublicSearch::parse(&event.text) {
                            let out = tx.clone();
                            let (sender, receiver) = mpsc::channel();
                            pending = Some(sender);
                            thread::spawn(move || {
                                let value = search_web(plan, receiver).unwrap_or_default();
                                let _ = out.send(Input::Search(id, value));
                            });
                            continue;
                        }
                    }
                    if pending.is_none() {
                        let _ = tx.send(Input::Search(id, serde_json::Value::Null));
                    }
                    continue;
                }
                if !internet
                    && matches!(
                        event.event.as_str(),
                        "movie"
                            | "fact"
                            | "fact-confirm"
                            | "instant"
                            | "forecast"
                            | "search"
                            | "images"
                            | "news"
                            | "weather"
                            | "research"
                            | "web"
                            | "maps"
                            | "youtube"
                    )
                {
                    event.event = "error".into();
                    event.text = "Internet is off.".into();
                }
                if !cfg!(feature = "desktop")
                    && matches!(
                        event.event.as_str(),
                        "instant"
                            | "movie"
                            | "fact"
                            | "fact-confirm"
                            | "forecast"
                            | "images"
                            | "news"
                            | "weather"
                            | "maps"
                            | "research"
                            | "web"
                            | "timer"
                            | "highlight"
                    )
                {
                    event.event = "error".into();
                    event.text = "This action needs the simulator display.".into();
                }
                if let Some(debug) = trace.observe(&event) {
                    send(&debug).map_err(|_| "Display disconnected")?;
                }
                let changed = if event.event == "source-audio" && !reading {
                    let delivered = Event {
                        id: event.id,
                        event: "delivered".into(),
                        text: event.text.clone(),
                    };
                    journal.append(&delivered)
                } else if event.event == "source-audio" || (reading && event.event == "delivered") {
                    // Delivered excerpts are searchable but never enter the
                    // conversation history used for future tool planning.
                    journal.data.readings.push(Message {
                        role: "assistant".into(),
                        speaker: "assistant".into(),
                        stamp: unix_now(),
                        text: event.text.clone(),
                        ..Default::default()
                    });
                    true
                } else {
                    if !reading && matches!(event.event.as_str(), "interrupt" | "error") {
                        journal.interrupted()
                    } else {
                        !reading && journal.append(&event)
                    }
                };
                if changed
                    && vault
                        .as_ref()
                        .is_some_and(|v| v.save(&journal.data).is_err())
                {
                    vault = None;
                    send(&Event::new(event.id, "unsaved")).map_err(|_| "Display disconnected")?;
                }
                match event.event.as_str() {
                    "delivered" | "partial" | "source-audio" | "source-reference" => continue,
                    "heard" => {
                        event.event = "thinking".into();
                        event.text = crate::reaction::Face::signal(&event.text);
                    }
                    "speaking" => event.text = crate::reaction::Face::signal(&event.text),
                    "error" | "done" | "wifi" | "movie" | "fact" | "fact-confirm" | "search"
                    | "instant" | "forecast" | "news" | "images" | "youtube" | "weather"
                    | "maps" | "research" | "web" | "highlight" | "timer" | "interrupt"
                    | "selected" | "retry" => journal.active = false,
                    "scene" if cfg!(feature = "desktop") && event.text.len() <= 180_000 => {}
                    "delta" if !cfg!(feature = "desktop") => continue,
                    "ready" | "delta" | "listening" | "level" => {}
                    _ => continue,
                }
                send(&event).map_err(|_| "Display disconnected")?;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn context_keeps_recent_and_relevant_older_complete_turns() {
        let mut chat = Vec::new();
        for i in 0..300 {
            chat.push(Message {
                role: "user".into(),
                text: if i == 0 {
                    "Saturn rings".into()
                } else {
                    format!("Topic {i}")
                },
                ..Default::default()
            });
            chat.push(Message {
                role: "assistant".into(),
                text: "An answer".into(),
                ..Default::default()
            });
        }
        chat.push(Message {
            role: "user".into(),
            text: "Saturn rings?".into(),
            ..Default::default()
        });
        let selected = context_history(&chat, "Saturn rings?");
        assert!(selected.iter().any(|m| m.text == "Saturn rings"));
        assert!(!selected.iter().any(|m| m.text == "Saturn rings?"));
        assert!(selected.len() <= 544);
        assert_eq!(selected.last().unwrap().role, "assistant");
    }

    #[test]
    fn live_sessions_mark_interrupted_output_and_preserve_ids() {
        let mut j = Journal::default();
        j.begin("live");
        let session = j.session;
        j.generation = 1;
        j.active = true;
        j.append(&Event::new(1, "heard"));
        j.append(&Event::new(1, "delivered"));
        assert!(j.begin("live"));
        assert_eq!(j.session, session);
        assert!(j.data.chat.last().unwrap().interrupted);
        j.begin("cancel");
        j.active = false;
        j.begin("live");
        assert_ne!(j.session, session);
    }

    #[test]
    fn source_records_reject_untrusted_urls() {
        let mut j = Journal {
            generation: 1,
            active: true,
            ..Default::default()
        };
        let event = |url: &str| Event {
            id: 1,
            event: "source-reference".into(),
            text: json!({"title":"Saturn","source":"Wikipedia","url":url}).to_string(),
        };
        assert!(!j.append(&event("https://example.com/private")));
        assert!(j.append(&event("https://en.wikipedia.org/wiki/Saturn")));
        assert_eq!(j.data.sources.len(), 1);
    }
    #[test]
    fn search_is_typed_and_only_accepted_from_runtime() {
        assert!(!accepts("public-search", false));
        assert!(!accepts("search-result", false));
        assert!(PublicSearch::parse(r#"{"kind":"fact","query":"gravity"}"#).is_some());
        for value in [
            r#"{"kind":"research","query":"https://example.org"}"#,
            r#"{"kind":"news","query":"nasa","history":"secret"}"#,
            r#"{"kind":"post","query":"gravity"}"#,
            r#"{"kind":"research","query":"address 12345"}"#,
        ] {
            assert!(PublicSearch::parse(value).is_none());
        }
    }
    #[test]
    fn scheduled_alerts_survive_turns_and_snooze_independently() {
        let mut j = Journal {
            generation: 3,
            active: true,
            ..Default::default()
        };
        for id in [1, 2] {
            let e = Event {
                id: 3,
                event: "alert-add".into(),
                text: json!({"id":id,"due":100+id,"alarm":id==2,"label":"call Sam"}).to_string(),
            };
            assert!(j.append(&e));
            assert!(!j.append(&e));
        }
        j.active = false;
        let alerts = &mut j.data.alerts;
        assert!(due_alert(alerts, 100).is_none());
        assert!(!acknowledge(alerts, 2, 101, false));
        assert_eq!(due_alert(alerts, 101).unwrap().id, 1);
        assert_eq!(due_alert(alerts, 110).unwrap().id, 2);
        assert!(acknowledge(alerts, 2, 110, true));
        assert_eq!(due_alert(alerts, 110).unwrap().id, 1);
        assert!(acknowledge(alerts, 1, 110, false));
        assert!(due_alert(alerts, 409).is_none());
        assert_eq!(due_alert(alerts, 410).unwrap().id, 2);
    }
    #[test]
    fn organizer_updates_are_private_atomic_and_current() {
        let mut j = Journal {
            generation: 4,
            active: true,
            ..Default::default()
        };
        let mut e = Event {
            id: 4,
            event: "organizer-update".into(),
            text: json!({"tasks":["call Sam"], "shopping":[], "notes":[]}).to_string(),
        };
        let mut trace = Trace {
            enabled: true,
            ..Default::default()
        };
        assert!(trace.observe(&e).is_none());
        assert!(j.append(&e));
        assert!(j.data.chat.is_empty());
        e.text = json!({"tasks":[], "shopping":[], "notes":vec!["note";65]}).to_string();
        assert!(!j.append(&e));
        e.id = 3;
        e.text = json!({"tasks":[], "shopping":[], "notes":[]}).to_string();
        assert!(!j.append(&e));
        assert_eq!(j.data.organizer.tasks, ["call Sam"]);
    }
    #[test]
    fn private_memories_are_bounded_and_not_debugged() {
        let mut j = Journal {
            generation: 4,
            active: true,
            ..Default::default()
        };
        let mut e = Event {
            id: 4,
            event: "memory-update".into(),
            text: r#"["private fact"]"#.into(),
        };
        let mut trace = Trace {
            enabled: true,
            ..Default::default()
        };
        assert!(trace.observe(&e).is_none());
        assert!(j.append(&e));
        assert!(j.data.chat.is_empty());
        e.id = 3;
        e.text = "[]".into();
        assert!(!j.append(&e));
        e.id = 4;
        e.text = serde_json::to_string(&vec!["fact"; 65]).unwrap();
        assert!(!j.append(&e));
        assert_eq!(j.data.memories, ["private fact"]);
    }
    #[test]
    fn debug_is_opt_in_and_excludes_history() {
        let mut trace = Trace::default();
        let raw = Event::new(5, "transcript");
        assert!(trace.observe(&raw).is_none());
        assert!(!trace.command("debug-on", true));
        assert_eq!(trace.command("debug-on", false), cfg!(feature = "desktop"));
        trace.begin();
        assert!(trace.observe(&Event::new(5, "history")).is_none());
        if cfg!(feature = "desktop") {
            trace.observe(&Event::new(5, "capture"));
            assert_eq!(trace.observe(&raw).unwrap().event, "debug-heard");
            let latency = trace.observe(&Event::new(5, "speaking")).unwrap();
            assert!(latency.text.contains("ASR") && latency.text.contains("Audio"));
            trace.command("debug-off", false);
        }
        assert!(trace.observe(&raw).is_none());
    }
    #[test]
    fn private_diagnostics_are_desktop_only() {
        assert!(!accepts("history", false));
        assert!(!accepts("voice/anything", false));
        assert!(!accepts("mic-test", true));
        assert_eq!(accepts("mic-test", false), cfg!(feature = "desktop"));
        assert_eq!(accepts("voice/Priya", false), cfg!(feature = "desktop"));
    }
    #[test]
    fn interruptions_drop_stale_text_and_unplayed_tokens() {
        let mut j = Journal {
            generation: 3,
            active: true,
            ..Default::default()
        };
        assert!(!j.append(&Event::new(2, "delivered")));
        assert!(!j.append(&Event::new(3, "delta")));
        assert!(j.append(&Event::new(3, "heard")));
        assert!(j.append(&Event::new(3, "delivered")));
        assert!(j.append(&Event::new(3, "delivered")));
        assert_eq!(j.data.chat.len(), 2);
    }
}
