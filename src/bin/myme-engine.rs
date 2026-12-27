#![allow(dead_code)]
#[path = "../link.rs"]
mod link;
#[path = "../paths.rs"]
mod paths;
#[path = "../protocol.rs"]
mod protocol;
#[path = "../reaction.rs"]
mod reaction;
#[path = "../vault.rs"]
mod vault;
#[path = "../worker.rs"]
mod worker;
fn main() {
    let check = std::env::args().any(|v| v == "--check-voice" || v == "--check-runtime");
    if let Err(e) = worker::run(check) {
        eprintln!("{e}");
        std::process::exit(2);
    }
}
