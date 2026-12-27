//! In-memory transcript for the current Live Debug session.
use crate::protocol::Event;
use eframe::egui::*;
use std::{
    collections::{HashSet, VecDeque},
    time::{Duration, Instant},
};
use sysinfo::{Pid, ProcessRefreshKind, ProcessesToUpdate, System};

const BG: Color32 = Color32::from_rgb(10, 14, 19);
const PANEL: Color32 = Color32::from_rgb(18, 25, 34);
const MINT: Color32 = Color32::from_rgb(112, 241, 201);
const BLUE: Color32 = Color32::from_rgb(110, 194, 255);
const GRAY: Color32 = Color32::from_rgb(140, 158, 182);
const FG: Color32 = Color32::from_rgb(224, 233, 244);
const MAX_LINES: usize = 300;

struct Line {
    at: Duration,
    id: u64,
    speaker: Option<String>,
    value: String,
}

#[derive(Default)]
struct Resources {
    system: System,
    sampled: Option<Instant>,
    summary: String,
}

impl Resources {
    fn sample(&mut self) {
        let now = Instant::now();
        if self
            .sampled
            .is_some_and(|at| now - at < Duration::from_secs(1))
        {
            return;
        }
        self.system.refresh_processes_specifics(
            ProcessesToUpdate::All,
            true,
            ProcessRefreshKind::nothing().with_cpu().with_memory(),
        );
        let root = Pid::from_u32(std::process::id());
        let mut members = HashSet::from([root]);
        let processes = self.system.processes();
        loop {
            let previous = members.len();
            for (&pid, child) in processes {
                if child
                    .parent()
                    .is_some_and(|parent| members.contains(&parent))
                {
                    members.insert(pid);
                }
            }
            if members.len() == previous {
                break;
            }
        }

        let (cpu, memory) = members
            .iter()
            .filter_map(|pid| processes.get(pid))
            .fold((0., 0), |(cpu, memory), process| {
                (cpu + process.cpu_usage(), memory + process.memory())
            });
        self.summary = if !processes.contains_key(&root) {
            "MyMe CPU and RAM unavailable".into()
        } else if self.sampled.is_none() {
            format!("MyMe  ·  {:.0} MiB RAM", memory as f64 / 1_048_576.)
        } else {
            format!(
                "MyMe  ·  {cpu:.0}% CPU  ·  {:.0} MiB RAM",
                memory as f64 / 1_048_576.
            )
        };
        self.sampled = Some(now);
    }
}

#[derive(Default)]
pub struct Console {
    opened: Option<Instant>,
    lines: VecDeque<Line>,
    follow: bool,
    level: u8,
    route: Option<(u64, String)>,
    timing: String,
    resources: Resources,
}

fn mono(text: impl Into<String>, color: Color32, size: f32) -> RichText {
    RichText::new(text).monospace().size(size).color(color)
}

impl Console {
    pub fn visible(&self) -> bool {
        self.opened.is_some()
    }

    pub fn open(&mut self) {
        *self = Self {
            opened: Some(Instant::now()),
            follow: true,
            ..Default::default()
        };
    }

    pub fn command(&mut self, op: &str) {
        if !self.visible() {
            return;
        }
        self.level = 0;
        if matches!(
            op,
            "listen" | "live" | "live-page" | "ask-page" | "mic-test"
        ) {
            self.timing.clear();
        }
    }

    pub fn event(&mut self, e: &Event) {
        let Some(start) = self.opened else { return };
        let speaker = match e.event.as_str() {
            "debug-heard" if !e.text.trim().is_empty() => None,
            "delta" if !e.text.is_empty() => {
                if let Some(last) = self
                    .lines
                    .back_mut()
                    .filter(|line| line.id == e.id && line.speaker.is_some())
                {
                    append_text(&mut last.value, &e.text);
                    return;
                }
                if e.text.trim().is_empty() {
                    return;
                }
                let route = self.route.as_ref().filter(|(id, _)| *id == e.id);
                Some(route.map_or_else(|| "Reply".into(), |(_, name)| name.clone()))
            }
            "debug-route" => {
                let name = e.text.split(" · ").next().unwrap_or_default();
                self.route = Some((e.id, name.to_owned()));
                return;
            }
            "level" => {
                self.level = e.text.parse().unwrap_or_default();
                return;
            }
            "debug-capture" | "done" | "error" | "offline" | "mic-result" => {
                self.level = 0;
                return;
            }
            "debug-latency" => {
                self.timing.clone_from(&e.text);
                return;
            }
            _ => return,
        };
        let mut value = String::new();
        append_text(&mut value, &e.text);
        if self.lines.len() >= MAX_LINES {
            self.lines.pop_front();
        }
        self.lines.push_back(Line {
            at: start.elapsed(),
            id: e.id,
            speaker,
            value,
        });
    }

    // True when the owner should turn off tracing in the private process.
    pub fn show(&mut self, ctx: &Context, status: &str, voice: &str) -> bool {
        if !self.visible() {
            return false;
        }
        self.resources.sample();
        let mut close = false;
        ctx.show_viewport_immediate(
            ViewportId::from_hash_of("myme-live-debug"),
            ViewportBuilder::default()
                .with_title("MyMe  ·  Live Debug")
                .with_inner_size([820., 510.])
                .with_min_inner_size([525., 320.]),
            |ctx, _| {
                close = ctx.input(|i| i.viewport().close_requested() || i.key_pressed(Key::Escape));
                TopBottomPanel::top("log_header")
                    .frame(Frame::NONE.fill(PANEL).inner_margin(14))
                    .show(ctx, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(mono(&self.resources.summary, MINT, 14.));
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                close |= ui.button("Close").clicked();
                                if ui.button("Clear").clicked() {
                                    self.lines.clear();
                                }
                                ui.toggle_value(&mut self.follow, "Follow");
                            });
                        });
                        ui.horizontal_wrapped(|ui| {
                            ui.label(mono(status, FG, 12.));
                            if !voice.is_empty() {
                                ui.label(mono(format!("·  Kokoro · {voice}"), GRAY, 12.));
                            }
                        });
                        ui.horizontal_wrapped(|ui| {
                            ui.label(mono("MIC", GRAY, 12.));
                            ui.add(
                                ProgressBar::new(self.level as f32 / 100.)
                                    .desired_width(80.)
                                    .desired_height(5.)
                                    .fill(MINT),
                            );
                            if !self.timing.is_empty() {
                                ui.label(mono(&self.timing, GRAY, 12.));
                            }
                        });
                    });
                CentralPanel::default()
                    .frame(Frame::NONE.fill(BG).inner_margin(12))
                    .show(ctx, |ui| {
                        ScrollArea::vertical()
                            .stick_to_bottom(self.follow)
                            .auto_shrink([false, false])
                            .show(ui, |ui| {
                                ui.spacing_mut().item_spacing = vec2(8., 8.);
                                for line in &self.lines {
                                    ui.horizontal_top(|ui| {
                                        ui.label(mono(
                                            format!("{:07.3}", line.at.as_secs_f64()),
                                            GRAY,
                                            12.,
                                        ))
                                        .on_hover_text("Seconds since Live Debug opened");
                                        ui.vertical(|ui| {
                                            let (speaker, color) = match line.speaker.as_deref() {
                                                Some(name) => (name, MINT),
                                                None => ("ASR", BLUE),
                                            };
                                            ui.label(mono(speaker, color, 12.));
                                            ui.add(Label::new(mono(&line.value, FG, 13.)).wrap());
                                        });
                                    });
                                }
                            });
                    });
            },
        );
        if close {
            *self = Self::default();
        }
        close
    }
}

fn append_text(value: &mut String, text: &str) {
    let limit = 8192usize.saturating_sub(value.len());
    let mut end = text.len().min(limit);
    while !text.is_char_boundary(end) {
        end -= 1;
    }
    value.extend(
        text[..end]
            .chars()
            .map(|c| if c.is_control() { ' ' } else { c }),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    fn event(id: u64, event: &str, text: &str) -> Event {
        Event {
            id,
            event: event.into(),
            text: text.into(),
        }
    }

    #[test]
    fn only_current_session_is_buffered() {
        let mut c = Console::default();
        c.event(&event(1, "debug-heard", "sensitive"));
        assert!(c.lines.is_empty());
        c.open();
        for i in 0..310 {
            c.event(&event(i, "debug-heard", "test"));
        }
        assert_eq!(c.lines.len(), MAX_LINES);
        c.event(&event(311, "mic-result", "sensitive"));
        assert!(!c.lines.iter().any(|line| line.value.contains("sensitive")));
        c.open();
        assert!(c.lines.is_empty());
    }

    #[test]
    fn transcript_uses_raw_asr_and_names_the_reply_model() {
        let mut c = Console::default();
        c.open();
        c.event(&event(1, "debug-heard", "hello my me"));
        c.event(&event(1, "debug-input", "hello MyMe"));
        c.event(&event(
            1,
            "debug-route",
            "myme · 3 context messages selected",
        ));
        c.event(&event(1, "delta", "Hello"));
        c.event(&event(1, "debug-latency", "ASR 10 ms"));
        c.event(&event(1, "delta", " there!"));
        assert_eq!(c.lines.len(), 2);
        assert_eq!(c.lines[0].value, "hello my me");
        assert!(c.lines[0].speaker.is_none());
        assert_eq!(c.lines[1].value, "Hello there!");
        assert_eq!(c.lines[1].speaker.as_deref(), Some("myme"));
        assert!(c.lines[1].at >= c.lines[0].at);
        assert_eq!(c.timing, "ASR 10 ms");
    }
}
