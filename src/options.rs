//! Local controls. Keep transcript text in this window only while open.
use eframe::egui::*;
use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Default, Deserialize)]
struct Row {
    who: String,
    when: String,
    text: String,
    source: String,
}
#[derive(Default, Deserialize)]
struct Person {
    key: String,
    name: String,
    inferred: bool,
}
#[derive(Default, Deserialize)]
#[serde(default)]
struct Settings {
    clock: String,
    region: String,
    regions: Vec<String>,
    speakers: Vec<Person>,
    corrections: Vec<(String, String)>,
    enrolled: bool,
    persistent: bool,
}
#[derive(Default)]
pub struct Options {
    pub open: bool,
    pub recording: bool,
    busy: bool,
    tab: usize,
    query: String,
    filter: String,
    heard: String,
    spelling: String,
    source: usize,
    offset: usize,
    more: bool,
    rows: Vec<Row>,
    settings: Settings,
    status: String,
    confirm: bool,
    focus: bool,
}
const SOURCES: [&str; 3] = ["All", "Chat", "Nearby"];
const LILAC: Color32 = Color32::from_rgb(206, 181, 255);
const SOFT: Color32 = Color32::from_rgb(163, 176, 201);
const INK: Color32 = Color32::from_rgb(20, 21, 30);

impl Options {
    pub fn start(&mut self, tab: usize) -> Value {
        *self = Self {
            open: true,
            busy: true,
            tab,
            focus: true,
            ..Default::default()
        };
        if tab == 0 {
            self.search()
        } else {
            json!({"action":"show"})
        }
    }
    fn search(&self) -> Value {
        json!({"action":"search","query":self.query,"source":SOURCES[self.source],"offset":self.offset})
    }
    pub fn receive(&mut self, text: &str) {
        if !self.open {
            return;
        }
        let data: Value = serde_json::from_str(text).unwrap_or_default();
        if let Some(message) = data["progress"].as_str() {
            self.status = message.into();
            return;
        }
        self.busy = false;
        self.recording = false;
        self.status = data["error"]
            .as_str()
            .or(data["message"].as_str())
            .unwrap_or_default()
            .into();
        if data["rows"].is_array() {
            self.more = data["more"] == true;
            self.rows = serde_json::from_value(data["rows"].clone()).unwrap_or_default();
        } else if data["regions"].is_array() {
            self.settings = serde_json::from_value(data).unwrap_or_default();
        }
    }

    fn history(&mut self, ui: &mut Ui) -> Option<Value> {
        let mut run = false;
        let mut action = None;
        ui.horizontal(|ui| {
            let field = ui.add_sized(
                [ui.available_width() - 92., 34.],
                TextEdit::singleline(&mut self.query)
                    .hint_text("Words, speaker, YYYY-MM-DD or HH:MM")
                    .char_limit(160),
            );
            if self.focus {
                field.request_focus();
                self.focus = false;
            }
            run = field.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
            run |= ui.add_sized([84., 34.], Button::new("Search")).clicked();
        });
        ui.horizontal(|ui| {
            for (i, label) in SOURCES.iter().enumerate() {
                run |= ui.selectable_value(&mut self.source, i, *label).clicked();
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui.add_enabled(self.more, Button::new("Next")).clicked() {
                    self.offset += 40;
                    action = Some(self.search());
                }
                if ui
                    .add_enabled(self.offset > 0, Button::new("Previous"))
                    .clicked()
                {
                    self.offset = self.offset.saturating_sub(40);
                    action = Some(self.search());
                }
                if !self.rows.is_empty() {
                    ui.weak(format!(
                        "{}–{}",
                        self.offset + 1,
                        self.offset + self.rows.len()
                    ));
                }
            });
        });
        if run {
            self.offset = 0;
            action = Some(self.search());
        }
        ui.add_space(6.);
        if self.rows.is_empty() && !self.busy {
            ui.label("No matching transcripts. Try a different word or date.");
        }
        ScrollArea::vertical()
            .id_salt(("matches", self.offset))
            .show(ui, |ui| {
                for row in &self.rows {
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new(&row.who).strong().color(LILAC));
                        ui.label(RichText::new(&row.source).small().color(SOFT));
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            ui.label(RichText::new(&row.when).monospace().size(12.).color(SOFT));
                        });
                    });
                    ui.add(
                        Label::new(RichText::new(&row.text).size(16.))
                            .wrap()
                            .selectable(true),
                    );
                    ui.add_space(4.);
                    ui.separator();
                }
            });
        action
    }

    fn zones(&mut self, ui: &mut Ui) -> Option<Value> {
        let mut action = None;
        ui.heading(&self.settings.region);
        ui.label("Device time when loaded");
        ui.label(RichText::new(&self.settings.clock).monospace().color(LILAC));
        ui.label("Local time, dates, history and new alarms use this zone. Existing alarms keep their original instant.");
        ui.add_space(6.);
        let field = ui.add(
            TextEdit::singleline(&mut self.filter)
                .hint_text("Filter by city or region")
                .desired_width(f32::INFINITY),
        );
        if self.focus {
            field.request_focus();
            self.focus = false;
        }
        let query = self.filter.to_lowercase();
        ScrollArea::vertical().id_salt("zones").show(ui, |ui| {
            for zone in &self.settings.regions {
                let label = zone.replace('_', " ");
                if label.to_lowercase().contains(&query)
                    && ui
                        .selectable_label(zone == &self.settings.region, label)
                        .clicked()
                {
                    action = Some(json!({"action":"region","zone":zone}));
                }
            }
        });
        action
    }
    fn words(&mut self, ui: &mut Ui) -> Option<Value> {
        ui.heading("Learn a pronunciation");
        ui.label("Enter what MyMe heard and the spelling you intended. Corrections apply to future transcripts on this device.");
        ui.add_space(8.);
        ui.columns(2, |col| {
            col[0].label("Heard");
            col[0].add(TextEdit::singleline(&mut self.heard).char_limit(64));
            col[1].label("Correct spelling");
            col[1].add(TextEdit::singleline(&mut self.spelling).char_limit(64));
        });
        if ui.button("Save correction").clicked() {
            return Some(json!({"action":"correct","heard":self.heard,"spelling":self.spelling}));
        }
        ui.separator();
        let mut action = None;
        ScrollArea::vertical().show(ui, |ui| {
            for (heard, spelling) in &self.settings.corrections {
                ui.push_id(heard, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        if ui.small_button("Remove").clicked() {
                            action = Some(json!({"action":"remove","heard":heard}));
                        }
                        ui.label(heard);
                        ui.colored_label(LILAC, format!("→ {spelling}"));
                    });
                });
            }
        });
        action
    }

    fn people(&mut self, ui: &mut Ui) -> Option<Value> {
        let mut action = None;
        ui.heading(if self.settings.enrolled {
            "Me  ·  Enrolled"
        } else {
            "Set up my voice"
        });
        ui.label("Speak alone for eight seconds in your usual voice. Read a few sentences. MyMe saves local voice profiles for you and nearby speakers. Get their permission first. Enrollment audio is discarded.");
        ui.add_space(6.);
        ui.horizontal(|ui| {
            if ui
                .button(if self.settings.enrolled {
                    "Record again"
                } else {
                    "Record my voice"
                })
                .clicked()
            {
                self.recording = true;
                self.confirm = false;
                action = Some(json!({"action":"enroll"}));
            }
            if self.settings.enrolled {
                if self.confirm {
                    if ui.button("Delete all profiles").clicked() {
                        self.confirm = false;
                        action = Some(json!({"action":"forget"}));
                    }
                    if ui.button("Cancel").clicked() {
                        self.confirm = false;
                    }
                } else if ui.button("Forget voices…").clicked() {
                    self.confirm = true;
                }
            }
        });
        ui.add_space(12.);
        ui.separator();
        ui.heading("Other speakers");
        ui.label("Direct greetings can suggest a name for the next speaker. Check suggested names before relying on them. Saving a suggestion also teaches its spelling in Words. Names update across history.");
        if self.settings.speakers.is_empty() {
            ui.weak("New speakers appear here after enrollment.");
        }
        ScrollArea::vertical().show(ui, |ui| {
            for person in &mut self.settings.speakers {
                ui.push_id(&person.key, |ui| {
                    ui.horizontal(|ui| {
                        ui.label(format!("Voice {}", person.key));
                        ui.add(
                            TextEdit::singleline(&mut person.name)
                                .char_limit(48)
                                .desired_width(200.),
                        );
                        if ui.button("Save").clicked() {
                            action = Some(
                                json!({"action":"rename","key":person.key,"name":person.name}),
                            );
                        }
                        if person.inferred {
                            ui.colored_label(LILAC, "Suggested");
                        }
                    });
                });
            }
        });
        action
    }
    pub fn show(&mut self, ctx: &Context) -> Option<Value> {
        if !self.open {
            return None;
        }
        let mut close = false;
        let mut action = None;
        ctx.show_viewport_immediate(
            ViewportId::from_hash_of("myme-options"),
            ViewportBuilder::default()
                .with_title("MyMe  ·  Options")
                .with_inner_size([700., 550.])
                .with_min_inner_size([580., 380.]),
            |ctx, _| {
                close = ctx.input(|i| i.viewport().close_requested() || i.key_pressed(Key::Escape));
                CentralPanel::default()
                    .frame(Frame::NONE.fill(INK).inner_margin(22))
                    .show(ctx, |ui| {
                        ui.visuals_mut().override_text_color =
                            Some(Color32::from_rgb(237, 239, 250));
                        ui.visuals_mut().selection.bg_fill = Color32::from_rgb(77, 53, 125);
                        ui.spacing_mut().item_spacing = vec2(10., 9.);
                        ui.spacing_mut().button_padding = vec2(12., 7.);
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("Options").size(23.).strong());
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                if ui.button("Close").clicked() {
                                    close = true;
                                }
                                ui.colored_label(SOFT, "On this device");
                            });
                        });
                        ui.add_enabled_ui(!self.busy, |ui| {
                            ui.horizontal(|ui| {
                                for (i, name) in ["Search", "Region", "Voice detection", "Words"]
                                    .iter()
                                    .enumerate()
                                {
                                    if ui.selectable_label(self.tab == i, *name).clicked() {
                                        self.tab = i;
                                        self.status.clear();
                                        self.confirm = false;
                                        self.focus = true;
                                        self.rows.clear();
                                        action = Some(if i == 0 {
                                            self.search()
                                        } else {
                                            json!({"action":"show"})
                                        });
                                    }
                                }
                            });
                        });
                        ui.separator();
                        if self.busy {
                            ui.horizontal(|ui| {
                                ui.spinner();
                                ui.colored_label(
                                    LILAC,
                                    if self.status.is_empty() {
                                        "Loading…"
                                    } else {
                                        &self.status
                                    },
                                );
                            });
                        } else if !self.status.is_empty() {
                            ui.colored_label(LILAC, &self.status);
                        }
                        if self.tab != 0
                            && !self.settings.persistent
                            && !self.settings.regions.is_empty()
                        {
                            ui.colored_label(
                                Color32::LIGHT_YELLOW,
                                "Session only · changes disappear on exit",
                            );
                        }
                        if action.is_none() {
                            ui.add_enabled_ui(!self.busy, |ui| {
                                action = match self.tab {
                                    0 => self.history(ui),
                                    1 => self.zones(ui),
                                    2 => self.people(ui),
                                    _ => self.words(ui),
                                };
                            });
                        }
                    });
            },
        );
        if close {
            let cancel = self.recording;
            *self = Self::default();
            return cancel.then(|| json!({"action":"cancel"}));
        }
        if action.is_some() {
            self.busy = true;
            self.status.clear();
        }
        action
    }
}
