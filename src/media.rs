use crate::paths;
use eframe::egui::{ScrollArea, Ui};
use serde::{Deserialize, Serialize};
use std::{fs, io, process::Command, sync::mpsc, thread};

#[derive(Clone, Deserialize, Serialize)]
struct Input {
    id: String,
    name: String,
}

#[derive(Clone, Default, Deserialize, Serialize)]
#[serde(default)]
struct Preferences {
    camera: Option<Input>,
    microphone: Option<Input>,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    Camera,
    Microphone,
}

type DeviceList = Result<Vec<Input>, &'static str>;

#[derive(Default)]
struct Discovery {
    pending: Option<mpsc::Receiver<DeviceList>>,
    devices: Option<DeviceList>,
}

impl Discovery {
    fn refresh(&mut self, list: fn() -> DeviceList) {
        if self.pending.is_none() {
            self.devices = None;
            let (sender, receiver) = mpsc::channel();
            thread::spawn(move || {
                let _ = sender.send(list());
            });
            self.pending = Some(receiver);
        }
    }

    fn menu(&mut self, ui: &mut Ui, saved: Option<&Input>) -> Option<Option<Input>> {
        if let Some(receiver) = &self.pending {
            match receiver.try_recv() {
                Ok(devices) => {
                    self.devices = Some(devices);
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.devices = Some(Err("Device list unavailable"));
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        ui.indent("media-inputs", |ui| {
            if ui
                .selectable_label(saved.is_none(), "System default")
                .clicked()
            {
                return Some(None);
            }
            let devices = match &self.devices {
                Some(Ok(devices)) => devices,
                Some(Err(message)) => {
                    ui.label(*message);
                    return None;
                }
                None => {
                    ui.label("Finding devices…");
                    return None;
                }
            };
            ScrollArea::vertical()
                .max_height(136.)
                .show(ui, |ui| {
                    if let Some(input) =
                        saved.filter(|input| !devices.iter().any(|d| d.id == input.id))
                    {
                        ui.label(format!("Unavailable: {}", input.name));
                    }
                    if devices.is_empty() {
                        ui.label("No devices found");
                    }
                    for input in devices {
                        let selected = saved.is_some_and(|saved| saved.id == input.id);
                        if ui
                            .add(
                                eframe::egui::Button::new(&input.name)
                                    .selected(selected)
                                    .truncate(),
                            )
                            .on_hover_text(&input.name)
                            .clicked()
                        {
                            return Some(Some(input.clone()));
                        }
                    }
                    None
                })
                .inner
        })
        .inner
    }
}

pub struct Inputs {
    saved: Preferences,
    cameras: Discovery,
    microphones: Discovery,
    expanded: Option<Kind>,
}

impl Inputs {
    pub fn load() -> Self {
        let saved = paths::media_settings()
            .map(|path| read_preferences(&path))
            .unwrap_or_default();
        Self {
            saved,
            cameras: Discovery::default(),
            microphones: Discovery::default(),
            expanded: None,
        }
    }

    pub fn refresh(&mut self) {
        self.expanded = None;
        self.cameras.refresh(cameras);
        self.microphones.refresh(microphones);
    }

    pub fn menu(&mut self, ui: &mut Ui) -> Result<Option<Kind>, &'static str> {
        let mut selection = None;
        for (kind, label, discovery, saved) in [
            (
                Kind::Camera,
                "Camera",
                &mut self.cameras,
                self.saved.camera.as_ref(),
            ),
            (
                Kind::Microphone,
                "Microphone",
                &mut self.microphones,
                self.saved.microphone.as_ref(),
            ),
        ] {
            let open = self.expanded == Some(kind);
            if ui.selectable_label(open, label).clicked() {
                self.expanded = if open { None } else { Some(kind) };
            }
            if self.expanded != Some(kind) {
                continue;
            }
            ui.set_min_width(228.);
            if let Some(requested) = discovery.menu(ui, saved) {
                ui.close_menu();
                if saved.map(|input| &input.id) != requested.as_ref().map(|input| &input.id) {
                    selection = Some((kind, requested));
                }
                break;
            }
        }
        let Some((kind, requested)) = selection else {
            return Ok(None);
        };
        let path = paths::media_settings().ok_or("Could not save media preferences.")?;
        let mut next = read_preferences(&path);
        match kind {
            Kind::Camera => next.camera = requested,
            Kind::Microphone => next.microphone = requested,
        }
        write_preferences(&path, &next).map_err(|_| "Could not save media preferences.")?;
        self.saved = next;
        Ok(Some(kind))
    }
}

fn read_preferences(path: &std::path::Path) -> Preferences {
    fs::read(path)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default()
}

fn write_preferences(path: &std::path::Path, settings: &Preferences) -> io::Result<()> {
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(".".as_ref());
    fs::create_dir_all(parent)?;
    let mut file = tempfile::NamedTempFile::new_in(parent)?;
    serde_json::to_writer(&mut file, settings)?;
    file.persist(path)?;
    Ok(())
}

fn microphones() -> DeviceList {
    discover("microphone", "Microphone list unavailable")
}

fn cameras() -> DeviceList {
    discover("camera", "Camera list unavailable. Check Setup.")
}

fn discover(kind: &str, error: &'static str) -> DeviceList {
    let root = paths::root().ok_or(error)?;
    let python = paths::python(&root).ok_or(error)?;
    let output = crate::link::hidden(&mut Command::new(python))
        .args(["-I", "-B"])
        .arg(root.join("engine/media_input.py"))
        .arg(kind)
        .output()
        .map_err(|_| error)?;
    if !output.status.success() {
        return Err(error);
    }
    serde_json::from_slice(&output.stdout).map_err(|_| error)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reloads_both_preferences_and_clears_only_the_selected_input() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("media-inputs.json");
        let mut settings = Preferences {
            camera: Some(Input {
                id: "camera-uid".into(),
                name: "USB camera".into(),
            }),
            microphone: Some(Input {
                id: "mic-uid".into(),
                name: "USB microphone".into(),
            }),
        };
        write_preferences(&path, &settings).unwrap();
        settings = read_preferences(&path);
        assert_eq!(settings.camera.as_ref().unwrap().id, "camera-uid");
        assert_eq!(settings.microphone.as_ref().unwrap().id, "mic-uid");
        settings.microphone = None;
        write_preferences(&path, &settings).unwrap();
        let saved = read_preferences(&path);
        assert_eq!(saved.camera.unwrap().id, "camera-uid");
        assert!(saved.microphone.is_none());
    }
}
