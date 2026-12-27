//! Authenticated local storage. The key is held by the operating system.
use crate::paths::data_dir;
use aes_gcm::{
    aead::{Aead, KeyInit},
    Aes256Gcm, Nonce,
};
use rand::{rngs::OsRng, RngCore};
use serde::{Deserialize, Serialize};
use std::{fs, io::Write, path::PathBuf};
use zeroize::Zeroizing;

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct Message {
    #[serde(default)]
    pub stamp: u64,
    #[serde(default)]
    pub speaker: String,
    pub role: String,
    pub text: String,
    #[serde(default)]
    pub session: u64,
    #[serde(default)]
    pub turn: u64,
    #[serde(default)]
    pub interrupted: bool,
}
#[derive(Clone, Default, Serialize, Deserialize)]
pub struct Organizer {
    pub tasks: Vec<String>,
    pub shopping: Vec<String>,
    pub notes: Vec<String>,
}

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct MemoryRecord {
    pub id: u64,
    pub text: String,
    pub created: u64,
    pub source_turn: u64,
    #[serde(default)]
    pub source_session: u64,
    #[serde(default)]
    pub supersedes: Option<u64>,
}

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct SourceRecord {
    pub title: String,
    pub source: String,
    pub url: String,
    pub stamp: u64,
    pub session: u64,
    pub turn: u64,
}

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct Data {
    pub chat: Vec<Message>,
    #[serde(default)]
    pub readings: Vec<Message>,
    #[serde(default)]
    pub ambient_key: Option<[u8; 32]>,
    #[serde(default)]
    pub memories: Vec<String>,
    #[serde(default)]
    pub memory_records: Vec<MemoryRecord>,
    #[serde(default)]
    pub sources: Vec<SourceRecord>,
    #[serde(default)]
    pub organizer: Organizer,
    #[serde(default)]
    pub alerts: Vec<crate::protocol::Alert>,
}

pub struct Vault {
    key: Zeroizing<Vec<u8>>,
    path: PathBuf,
}
impl Vault {
    pub fn open() -> Result<(Self, Data), String> {
        let dir = data_dir()
            .ok_or("No application data directory")?
            .join("private");
        fs::create_dir_all(&dir).map_err(|_| "Cannot create private data directory")?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&dir, fs::Permissions::from_mode(0o700))
                .map_err(|_| "Cannot protect data directory")?;
        }
        let path = dir.join("vault.v1");
        #[cfg(target_os = "linux")]
        let key = {
            use std::os::unix::fs::MetadataExt;
            let path = std::env::var_os("MYME_KEY_FILE").ok_or("No provisioned key")?;
            let info = fs::symlink_metadata(&path).map_err(|_| "Missing key")?;
            if !info.is_file() || info.mode() & 0o077 != 0 || info.len() != 32 {
                return Err("Invalid key permissions".into());
            }
            fs::read(path).map_err(|_| "Unreadable key")?
        };
        #[cfg(not(target_os = "linux"))]
        let key = {
            let entry = keyring::Entry::new("MyMe Private", "vault-v1")
                .map_err(|_| "OS key store unavailable")?;
            match entry.get_secret() {
                Ok(k) if k.len() == 32 => k,
                Ok(_) => return Err("Invalid key in OS key store".into()),
                Err(keyring::Error::NoEntry) if !path.exists() => {
                    let mut key = vec![0u8; 32];
                    OsRng.fill_bytes(&mut key);
                    entry
                        .set_secret(&key)
                        .map_err(|_| "Cannot save key in OS key store")?;
                    key
                }
                Err(_) => return Err("OS key store unavailable or key missing".into()),
            }
        };
        let vault = Self {
            key: Zeroizing::new(key),
            path,
        };
        let data = if vault.path.exists() {
            let bytes = fs::read(&vault.path).map_err(|_| "Cannot read encrypted vault")?;
            vault.decrypt(&bytes)?
        } else {
            Data::default()
        };
        Ok((vault, data))
    }
    fn decrypt(&self, bytes: &[u8]) -> Result<Data, String> {
        if bytes.len() < 12 {
            return Err("Invalid encrypted vault".into());
        }
        let cipher = Aes256Gcm::new_from_slice(&self.key).map_err(|_| "Invalid vault key")?;
        let plain = Zeroizing::new(
            cipher
                .decrypt(Nonce::from_slice(&bytes[..12]), &bytes[12..])
                .map_err(|_| "Cannot authenticate encrypted vault")?,
        );
        serde_json::from_slice(&plain).map_err(|_| "Invalid vault contents".into())
    }
    pub fn save(&self, data: &Data) -> Result<(), String> {
        let plain = Zeroizing::new(serde_json::to_vec(data).map_err(|_| "Cannot encode vault")?);
        let cipher = Aes256Gcm::new_from_slice(&self.key).map_err(|_| "Invalid vault key")?;
        let mut nonce = [0u8; 12];
        OsRng.fill_bytes(&mut nonce);
        let encrypted = cipher
            .encrypt(Nonce::from_slice(&nonce), plain.as_slice())
            .map_err(|_| "Cannot encrypt vault")?;
        let mut file =
            tempfile::NamedTempFile::new_in(self.path.parent().ok_or("Invalid vault path")?)
                .map_err(|_| "Cannot create vault")?;
        file.write_all(&nonce)
            .and_then(|_| file.write_all(&encrypted))
            .and_then(|_| file.as_file().sync_all())
            .map_err(|_| "Cannot write vault")?;
        file.persist(&self.path)
            .map_err(|_| "Cannot replace vault")?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn encrypted_roundtrip_and_tamper_detection() {
        let dir = tempfile::tempdir().unwrap();
        let v = Vault {
            key: Zeroizing::new(vec![42; 32]),
            path: dir.path().join("test"),
        };
        let mut d = Data::default();
        d.chat.push(Message {
            role: "user".into(),
            text: "private note".into(),
            ..Default::default()
        });
        d.memories.push("favorite movie".into());
        d.ambient_key = Some([77; 32]);
        d.organizer.tasks.push("call Sam".into());
        d.alerts.push(crate::protocol::Alert {
            id: 1,
            due: 42,
            alarm: false,
            label: "call Sam".into(),
        });
        v.save(&d).unwrap();
        let mut bytes = fs::read(&v.path).unwrap();
        assert_eq!(v.decrypt(&bytes).unwrap().alerts, d.alerts);
        assert_eq!(v.decrypt(&bytes).unwrap().ambient_key, d.ambient_key);
        assert!(!bytes.windows(32).any(|w| w == [77; 32]));
        assert!(serde_json::from_str::<Data>(r#"{"chat":[]}"#)
            .unwrap()
            .alerts
            .is_empty());
        assert!(!bytes.windows(14).any(|w| w == b"favorite movie"));
        assert_eq!(v.decrypt(&bytes).unwrap().organizer.tasks, ["call Sam"]);
        assert!(serde_json::from_str::<Data>(r#"{"chat":[]}"#)
            .unwrap()
            .organizer
            .tasks
            .is_empty());
        assert_eq!(v.decrypt(&bytes).unwrap().memories, ["favorite movie"]);
        assert!(serde_json::from_str::<Data>(r#"{"chat":[]}"#)
            .unwrap()
            .memories
            .is_empty());
        assert!(!bytes.windows(12).any(|w| w == b"private note"));
        assert_eq!(v.decrypt(&bytes).unwrap().chat[0].text, "private note");
        *bytes.last_mut().unwrap() ^= 1;
        assert!(v.decrypt(&bytes).is_err());
    }
}
