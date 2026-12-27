//! Authenticated, replay-resistant framing for the private processor's UART.
//! Only device controls and non-sensitive display state cross this link.
use hmac::{Hmac, Mac};
use rand::{rngs::OsRng, RngCore};
use sha2::Sha256;
use zeroize::Zeroizing;

type HmacSha256 = Hmac<Sha256>;
pub const MAX_LINE: usize = 1200;

pub fn hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(DIGITS[(b >> 4) as usize] as char);
        out.push(DIGITS[(b & 15) as usize] as char);
    }
    out
}
pub fn unhex(s: &str) -> Option<Vec<u8>> {
    if s.len() % 2 != 0 || !s.is_ascii() {
        return None;
    }
    s.as_bytes()
        .chunks_exact(2)
        .map(|p| {
            fn digit(c: u8) -> Option<u8> {
                match c {
                    b'0'..=b'9' => Some(c - b'0'),
                    b'a'..=b'f' => Some(c - b'a' + 10),
                    _ => None,
                }
            }
            Some(digit(p[0])? * 16 + digit(p[1])?)
        })
        .collect()
}
fn mac(key: &[u8], data: &str) -> HmacSha256 {
    let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts any key length");
    mac.update(data.as_bytes());
    mac
}
fn sign(key: &[u8], data: &str) -> String {
    hex(&mac(key, data).finalize().into_bytes())
}
fn verify(key: &[u8], data: &str, tag: &str) -> bool {
    unhex(tag).is_some_and(|tag| mac(key, data).verify_slice(&tag).is_ok())
}
fn nonce() -> String {
    let mut bytes = [0u8; 16];
    OsRng.fill_bytes(&mut bytes);
    hex(&bytes)
}

pub enum Received {
    Authenticated,
    Payload(Vec<u8>),
}

pub struct Host {
    key: Zeroizing<Vec<u8>>,
    challenge: String,
    session: Option<String>,
    sent: u64,
    received: u64,
}
impl Host {
    pub fn new(key: Vec<u8>) -> Self {
        Self {
            key: Zeroizing::new(key),
            challenge: nonce(),
            session: None,
            sent: 0,
            received: 0,
        }
    }
    pub fn reset(&mut self) {
        self.challenge = nonce();
        self.session = None;
        self.sent = 0;
        self.received = 0;
    }
    pub fn connected(&self) -> bool {
        self.session.is_some()
    }
    pub fn hello(&self) -> String {
        format!(
            "H {} {}\n",
            self.challenge,
            sign(&self.key, &format!("H|{}", self.challenge))
        )
    }
    pub fn receive(&mut self, line: &str) -> Option<Received> {
        if line.len() > MAX_LINE {
            return None;
        }
        let parts: Vec<_> = line.split_ascii_whitespace().collect();
        match parts.as_slice() {
            ["A", peer, tag]
                if self.session.is_none() && peer.len() == 32 && unhex(peer).is_some() =>
            {
                let data = format!("A|{}|{}", self.challenge, peer);
                if !verify(&self.key, &data, tag) {
                    return None;
                }
                self.session = Some(sign(&self.key, &format!("S|{}|{}", self.challenge, peer)));
                Some(Received::Authenticated)
            }
            ["D", seq, payload, tag] => {
                let session = self.session.as_ref()?;
                let seq: u64 = seq.parse().ok()?;
                if seq != self.received.checked_add(1)? {
                    return None;
                }
                if !verify(&self.key, &format!("D|{session}|D|{seq}|{payload}"), tag) {
                    return None;
                }
                let payload = unhex(payload)?;
                self.received = seq;
                Some(Received::Payload(payload))
            }
            _ => None,
        }
    }
    pub fn seal(&mut self, payload: &[u8]) -> Option<String> {
        let session = self.session.as_ref()?;
        if payload.len() > 480 {
            return None;
        }
        self.sent = self.sent.checked_add(1)?;
        let payload = hex(payload);
        let tag = sign(&self.key, &format!("D|{session}|H|{}|{payload}", self.sent));
        Some(format!("D {} {payload} {tag}\n", self.sent))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn authenticates_and_rejects_replay_and_tampering() {
        let key = vec![7; 32];
        let mut host = Host::new(key.clone());
        let peer = "00112233445566778899aabbccddeeff";
        let tag = sign(&key, &format!("A|{}|{peer}", host.challenge));
        assert!(host
            .receive(&format!("A {peer} {}", "00".repeat(32)))
            .is_none());
        assert!(matches!(
            host.receive(&format!("A {peer} {tag}")),
            Some(Received::Authenticated)
        ));
        let session = host.session.clone().unwrap();
        let payload = hex(b"hello");
        let tag = sign(&key, &format!("D|{session}|D|1|{payload}"));
        let frame = format!("D 1 {payload} {tag}");
        assert!(host
            .receive(&frame.replace("68656c6c6f", "68656c6c60"))
            .is_none());
        assert!(matches!(host.receive(&frame), Some(Received::Payload(p)) if p == b"hello"));
        assert!(host.receive(&frame).is_none());
        assert!(host.seal(b"hello").unwrap().starts_with("D 1 "));
        host.reset();
        assert!(host.receive(&frame).is_none());
        assert!(host.receive(&format!("A {peer} {tag}")).is_none());
    }
    #[test]
    fn rejects_malformed_hex() {
        assert!(unhex("a").is_none());
        assert!(unhex("é").is_none());
        assert!(unhex("GG").is_none());
        assert_eq!(unhex(&hex(b"test")).unwrap(), b"test");
    }
}
