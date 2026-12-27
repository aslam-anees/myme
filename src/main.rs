#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]
mod browser;
mod console;
mod display;
mod link;
mod media;
mod options;
mod paths;
mod protocol;
mod reaction;
mod shell;
fn main() {
    if std::env::args().any(|v| v == "--pi-sim") {
        std::env::set_var("MYME_PI_SIM", "1");
        std::env::set_var("MYME_STAGED", "1");
    }
    display::launch().unwrap();
}
