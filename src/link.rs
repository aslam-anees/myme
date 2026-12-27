//! The display can request a new turn or cancel it. No remote history command.
use crate::{paths, protocol::Event};
use std::{
    io::{BufRead, BufReader, Write},
    process::{Child, ChildStdin, Command, Stdio},
    sync::mpsc::{self, Receiver, Sender},
    sync::{Arc, Mutex},
    thread,
};

pub fn cancel_lookup() {}

pub struct Link {
    child: Child,
    input: Option<ChildStdin>,
    pub rx: Receiver<Event>,
    preview: Arc<Mutex<Option<Event>>>,
}
pub(crate) fn hidden(cmd: &mut Command) -> &mut Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    cmd
}
impl Link {
    pub fn start() -> Option<Self> {
        let mut command = Command::new(std::env::current_exe().ok()?.with_file_name(
            if cfg!(windows) {
                "myme-engine.exe"
            } else {
                "myme-engine"
            },
        ));
        if let Some(settings) = paths::media_settings() {
            command.env("MYME_MEDIA_SETTINGS", settings);
        }
        let mut child = hidden(&mut command)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .ok()?;
        let input = child.stdin.take();
        let output = child.stdout.take()?;
        let (tx, rx) = mpsc::channel();
        // A suspended UI must not build an unbounded queue of camera frames.
        let preview = Arc::new(Mutex::new(None));
        let latest = Arc::clone(&preview);
        thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Ok(event) = serde_json::from_str::<Event>(&line) {
                    if event.event == "camera-frame" {
                        *latest.lock().unwrap() = Some(event);
                        continue;
                    }
                    if tx.send(event).is_err() {
                        return;
                    }
                }
            }
            let _ = tx.send(Event::new(0, "offline"));
        });
        Some(Self {
            child,
            input,
            rx,
            preview,
        })
    }
    pub fn take_frame(&self) -> Option<Event> {
        self.preview.lock().unwrap().take()
    }
    pub fn send(&mut self, id: u64, event: &str) {
        self.with_text(id, event, "")
    }
    pub fn with_text(&mut self, id: u64, event: &str, text: &str) {
        if let Some(input) = &mut self.input {
            let _ = writeln!(
                input,
                "{}",
                serde_json::json!({"id":id,"event":event,"text":text})
            );
        }
    }
}
impl Drop for Link {
    fn drop(&mut self) {
        self.input.take();
        for _ in 0..25 {
            if matches!(self.child.try_wait(), Ok(Some(_))) {
                return;
            }
            thread::sleep(std::time::Duration::from_millis(10));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Clone, serde::Deserialize)]
pub struct Hit {
    pub title: String,
    pub page: u64,
    #[serde(default)]
    pub body: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub detail: String,
    #[serde(default)]
    pub measure: Option<serde_json::Value>,
    #[serde(default)]
    pub url: String,
}
impl Hit {
    pub fn evidence(&self, action: &str, query: &str, vision: &str) -> String {
        serde_json::json!({
            "title": self.title, "body": self.body.chars().take(5500).collect::<String>(),
            "action": action, "query": query, "vision": vision,
            "source": self.source, "detail": self.detail, "measure": self.measure
        })
        .to_string()
    }
}

pub type Results = (u64, Vec<Hit>);

// No transport for arbitrary query strings or browser actions.
pub fn lookup(tx: Sender<Results>, id: u64, _: String, _: u64, _: String) {
    let _ = tx.send((id, vec![]));
}
pub fn browse(_: &str, _: &str) -> bool {
    false
}
