use serde::{Deserialize, Serialize};
#[derive(Serialize, Deserialize, Debug)]
pub struct Event {
    pub id: u64,
    pub event: String,
    #[serde(default)]
    pub text: String,
}
impl Event {
    pub fn new(id: u64, event: &str) -> Self {
        Self {
            id,
            event: event.into(),
            text: String::new(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Alert {
    pub id: u64,
    pub due: u64,
    pub alarm: bool,
    pub label: String,
}
