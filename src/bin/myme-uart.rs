//! Private UART gateway. Run with the serial port on stdin/stdout.
#[path = "../secure_link.rs"]
mod secure_link;
use secure_link::{Host, Received, MAX_LINE};
use serde::{Deserialize, Serialize};
use std::{
    fs,
    io::{self, BufRead, BufReader, Write},
    path::Path,
    process::{Child, ChildStdin, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

#[derive(Deserialize, Serialize)]
struct Event {
    #[serde(default)]
    id: u64,
    event: String,
    #[serde(default)]
    text: String,
}
enum Input {
    Wire(String),
    Core(Event),
    Closed,
}

struct Core {
    child: Child,
    input: ChildStdin,
}
impl Drop for Core {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
impl Core {
    fn send(&mut self, event: &Event) -> io::Result<()> {
        serde_json::to_writer(&mut self.input, event)?;
        writeln!(self.input)?;
        self.input.flush()
    }
    fn control(&mut self, id: u64, event: &str) -> io::Result<()> {
        self.send(&Event {
            id,
            event: event.into(),
            text: String::new(),
        })
    }
}

fn key(path: &Path) -> io::Result<Vec<u8>> {
    let meta = fs::symlink_metadata(path)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if meta.mode() & 0o077 != 0 {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                "Pairing key must be owner-only",
            ));
        }
    }
    if !meta.is_file() || meta.len() != 32 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "Invalid pairing key",
        ));
    }
    fs::read(path)
}

fn wire_reader(input: impl BufRead, tx: mpsc::SyncSender<Input>) {
    let mut line = Vec::new();
    let mut overflow = false;
    for byte in input.bytes() {
        let Ok(byte) = byte else { break };
        if byte == b'\n' {
            if !overflow {
                if let Ok(s) = String::from_utf8(std::mem::take(&mut line)) {
                    if tx.send(Input::Wire(s)).is_err() {
                        return;
                    }
                }
            }
            line.clear();
            overflow = false;
        } else if !overflow {
            if line.len() < MAX_LINE {
                line.push(byte);
            } else {
                overflow = true;
                line.clear();
            }
        }
    }
    let _ = tx.send(Input::Closed);
}

fn write_wire(frame: &str) -> io::Result<()> {
    let mut out = io::stdout().lock();
    out.write_all(frame.as_bytes())?;
    out.flush()
}

// The display receives only status. Never forward transcripts, model output,
// diagnostic text, private history, image frames, or tool arguments.
fn display_event(event: Event, current: Option<(u64, u64)>) -> Option<Event> {
    let text = match event.event.as_str() {
        "lead"
            if event.id == 0 && matches!(event.text.as_str(), "on" | "off" | "auto" | "failed") =>
        {
            event.text
        }
        "ambient" if event.id == 0 && matches!(event.text.as_str(), "on" | "off") => event.text,
        "camera-error" if event.id == 0 => String::new(),
        "listening" | "thinking" | "speaking" | "done" | "retry" | "interrupt" | "error" => {
            let (core_id, _) = current?;
            if event.id != core_id {
                return None;
            }
            String::new()
        }
        _ => return None,
    };
    let id = if event.id == 0 { 0 } else { current?.1 };
    Some(Event {
        id,
        event: event.event,
        text,
    })
}

fn command(event: &Event) -> bool {
    match event.event.as_str() {
        "live" | "lead-off" | "cancel" => event.id > 0 && event.text.is_empty(),
        "camera-on" | "camera-off" => event.id == 0 && event.text.is_empty(),
        "ambient-policy" => event.id == 0 && matches!(event.text.as_str(), "on" | "off"),
        _ => false,
    }
}

// A second, independently paired display can acknowledge heartbeats only.
// Its bounded queue and serial I/O never block the primary controls.
fn mirror(primary: &[u8]) -> io::Result<Option<mpsc::SyncSender<Input>>> {
    let Some(port) = std::env::var_os("MYME_MIRROR_UART") else {
        return Ok(None);
    };
    let path = std::env::var_os("MYME_MIRROR_KEY_FILE")
        .ok_or_else(|| io::Error::other("Set MYME_MIRROR_KEY_FILE"))?;
    let secret = key(Path::new(&path))?;
    if secret == primary {
        return Err(io::Error::other("Pair each display separately"));
    }
    let mut out = fs::OpenOptions::new().read(true).write(true).open(port)?;
    let reader = BufReader::new(out.try_clone()?);
    let (tx, rx) = mpsc::sync_channel(32);
    let wire = tx.clone();
    thread::spawn(move || wire_reader(reader, wire));
    thread::spawn(move || {
        let mut host = Host::new(secret);
        let mut last = Instant::now();
        let mut tick = last;
        let mut state: [Option<Vec<u8>>; 3] = [None, None, None];
        let mut ready = false;
        loop {
            let now = Instant::now();
            if now >= tick {
                if last.elapsed() > Duration::from_secs(15) {
                    host.reset();
                    ready = false;
                }
                let ping = if host.connected() {
                    host.seal(br#"{"event":"ping"}"#)
                } else {
                    Some(host.hello())
                };
                if let Some(frame) = ping {
                    if out.write_all(frame.as_bytes()).is_err() {
                        break;
                    }
                }
                tick = now + Duration::from_secs(2);
            }
            match rx.recv_timeout(Duration::from_millis(100)) {
                Ok(Input::Wire(line)) => match host.receive(&line) {
                    Some(Received::Authenticated) => {
                        last = now;
                        tick = now;
                        ready = false;
                    }
                    Some(Received::Payload(body))
                        if serde_json::from_slice::<Event>(&body)
                            .is_ok_and(|e| e.event == "pong") =>
                    {
                        last = now;
                        ready = true;
                        for data in state.iter().flatten() {
                            if let Some(frame) = host.seal(data) {
                                if out.write_all(frame.as_bytes()).is_err() {
                                    return;
                                }
                            }
                        }
                    }
                    _ => (),
                },
                Ok(Input::Core(event)) => {
                    let index = match event.event.as_str() {
                        "lead" => 0,
                        "ambient" => 1,
                        "camera-error" => continue,
                        _ => 2,
                    };
                    let Ok(data) = serde_json::to_vec(&event) else {
                        continue;
                    };
                    if ready {
                        if let Some(frame) = host.seal(&data) {
                            if out.write_all(frame.as_bytes()).is_err() {
                                break;
                            }
                        }
                    }
                    state[index] = Some(data);
                }
                Err(mpsc::RecvTimeoutError::Timeout) => (),
                _ => break,
            }
        }
    });
    Ok(Some(tx))
}

fn run() -> io::Result<()> {
    let path = std::env::var_os("MYME_PAIR_KEY_FILE")
        .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "Set MYME_PAIR_KEY_FILE"))?;
    let primary = key(Path::new(&path))?;
    let mirror = mirror(&primary)?;
    let mut host = Host::new(primary);
    let core_path = match std::env::var_os("MYME_CORE") {
        Some(p) => p.into(),
        None => std::env::current_exe()?.with_file_name("myme-engine"),
    };
    let mut child = Command::new(core_path)
        .env("MYME_AMBIENT", "0")
        .env("MYME_WEB", "0")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    let input = child
        .stdin
        .take()
        .ok_or_else(|| io::Error::other("Core input unavailable"))?;
    let output = child
        .stdout
        .take()
        .ok_or_else(|| io::Error::other("Core output unavailable"))?;
    let mut core = Core { child, input };
    let (tx, rx) = mpsc::sync_channel(64);
    let wire_tx = tx.clone();
    thread::spawn(move || wire_reader(io::stdin().lock(), wire_tx));
    thread::spawn(move || {
        for line in BufReader::new(output).lines().map_while(Result::ok) {
            if let Ok(event) = serde_json::from_str(&line) {
                if tx.send(Input::Core(event)).is_err() {
                    return;
                }
            }
        }
        let _ = tx.send(Input::Closed);
    });
    let mut last_rx = Instant::now();
    let mut last_tx = Instant::now() - Duration::from_secs(3);
    let mut ready = false;
    let mut serial = 0u64;
    let mut current = None;
    let mut status: [Option<Event>; 2] = [None, None];
    loop {
        let now = Instant::now();
        if host.connected() && now.duration_since(last_rx) > Duration::from_secs(15) {
            host.reset();
            ready = false;
            current = None;
            if let Some(m) = &mirror {
                let _ = m.try_send(Input::Core(Event {
                    id: 0,
                    event: "done".into(),
                    text: String::new(),
                }));
            }
            serial += 1;
            core.control(serial, "lead-off")?;
            serial += 1;
            core.control(serial, "ambient-off")?;
            core.control(0, "camera-off")?;
            last_tx = now - Duration::from_secs(3);
        }
        let interval = if host.connected() {
            Duration::from_secs(5)
        } else {
            Duration::from_secs(2)
        };
        if now.duration_since(last_tx) >= interval {
            let frame = if host.connected() {
                host.seal(b"{\"event\":\"ping\"}")
            } else {
                Some(host.hello())
            };
            if let Some(frame) = frame {
                write_wire(&frame)?;
            }
            last_tx = now;
        }
        match rx.recv_timeout(Duration::from_millis(100)) {
            Ok(Input::Closed) | Err(mpsc::RecvTimeoutError::Disconnected) => break,
            Err(mpsc::RecvTimeoutError::Timeout) => (),
            Ok(Input::Wire(line)) => match host.receive(&line) {
                Some(Received::Authenticated) => {
                    last_rx = now;
                    if let Some(frame) = host.seal(b"{\"event\":\"ping\"}") {
                        write_wire(&frame)?;
                    }
                    last_tx = now;
                }
                Some(Received::Payload(payload)) => {
                    last_rx = now;
                    if let Ok(mut event) = serde_json::from_slice::<Event>(&payload) {
                        if event.event == "pong" {
                            ready = true;
                            for saved in status.iter().flatten() {
                                let bytes = serde_json::to_vec(saved)?;
                                if let Some(frame) = host.seal(&bytes) {
                                    write_wire(&frame)?;
                                }
                            }
                            continue;
                        }
                        if !ready || !command(&event) {
                            continue;
                        }
                        if event.id > 0 {
                            serial = serial
                                .checked_add(1)
                                .ok_or_else(|| io::Error::other("Turn overflow"))?;
                            current = Some((serial, event.id));
                            event.id = serial;
                        }
                        core.send(&event)?;
                    }
                }
                None => (),
            },
            Ok(Input::Core(event)) => {
                if let Some(event) = display_event(event, current) {
                    if let Some(m) = &mirror {
                        let _ = m.try_send(Input::Core(Event {
                            id: 0,
                            event: event.event.clone(),
                            text: event.text.clone(),
                        }));
                    }
                    if event.id == 0 {
                        let slot = match event.event.as_str() {
                            "lead" => Some(0),
                            "ambient" => Some(1),
                            _ => None,
                        };
                        if let Some(slot) = slot {
                            status[slot] = Some(Event {
                                id: 0,
                                event: event.event.clone(),
                                text: event.text.clone(),
                            });
                        }
                    }
                    if ready {
                        let bytes = serde_json::to_vec(&event)?;
                        if let Some(frame) = host.seal(&bytes) {
                            write_wire(&frame)?;
                        }
                    }
                }
            }
        }
    }
    Ok(())
}
fn main() {
    if let Err(error) = run() {
        eprintln!("MyMe UART gateway: {error}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn private_content_never_crosses_display_link() {
        let event = |name: &str| Event {
            id: 5,
            event: name.into(),
            text: "private".into(),
        };
        for name in [
            "heard",
            "delivered",
            "delta",
            "transcript",
            "camera-frame",
            "prompt",
            "route",
        ] {
            assert!(display_event(event(name), Some((5, 9))).is_none());
        }
        let out = display_event(event("speaking"), Some((5, 9))).unwrap();
        assert_eq!(out.id, 9);
        assert!(out.text.is_empty());
        assert!(display_event(event("done"), Some((6, 9))).is_none());
    }
    #[test]
    fn rejects_unapproved_controls() {
        assert!(!command(&Event {
            id: 1,
            event: "history".into(),
            text: String::new()
        }));
        assert!(!command(&Event {
            id: 0,
            event: "ambient-policy".into(),
            text: "private".into()
        }));
    }
}
