"""Private transcript archive. No assistant actions, playback or network access."""

import json
import hashlib
import hmac
import math
import os
import re
import sqlite3
import struct
import time
from collections import Counter

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from reader import terms


class Archive:
    def __init__(self, key, path):
        # Separate encryption and index keys. No plaintext terms in SQLite.
        secret = bytes(key) if key else os.urandom(32)
        self.cipher = AESGCM(hmac.digest(secret, b"transcripts", "sha256"))
        self.index = hmac.digest(secret, b"terms", "sha256")
        self.vector_key = hmac.digest(secret, b"vector-index", "sha256")
        self.persistent = bool(key)
        self.db = sqlite3.connect(path if key else ":memory:")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, data BLOB);
            CREATE TABLE IF NOT EXISTS speech(
                id INTEGER PRIMARY KEY, stamp INTEGER, data BLOB);
            CREATE INDEX IF NOT EXISTS by_time ON speech(stamp DESC, id DESC);
            CREATE TABLE IF NOT EXISTS terms(
                token BLOB, line INTEGER, PRIMARY KEY(token,line)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS vectors(
                token BLOB PRIMARY KEY, data BLOB NOT NULL) WITHOUT ROWID;
        """)

    def vector_token(self, text_hash, model):
        return hmac.digest(self.vector_key, (model + ":" + text_hash).encode(), "sha256")

    def get_vector(self, text_hash, model):
        token = self.vector_token(text_hash, model)
        row = self.db.execute("SELECT data FROM vectors WHERE token=?", (token,)).fetchone()
        if not row:
            return None
        blob = row[0]
        try:
            data = self.cipher.decrypt(blob[:12], blob[12:], token)
            if not data or len(data) % 4 or len(data) > 32768:
                return None
            return struct.unpack("<" + "f" * (len(data) // 4), data)
        except Exception:
            return None

    def put_vector(self, text_hash, model, vector):
        token = self.vector_token(text_hash, model)
        nonce = os.urandom(12)
        data = struct.pack("<" + "f" * len(vector), *vector)
        blob = nonce + self.cipher.encrypt(nonce, data, token)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO vectors VALUES (?,?)", (token, blob))
            self.db.execute("""DELETE FROM vectors WHERE token IN (
                SELECT token FROM vectors LIMIT MAX(0,(SELECT COUNT(*) FROM vectors)-4096)
            )""")

    def clear_vectors(self):
        with self.db:
            self.db.execute("DELETE FROM vectors")

    def terms(self, text):
        return {
            hmac.digest(self.index, word.encode(), hashlib.sha256)[:16]
            for word in terms(text)
        }

    def speaker_token(self, key):
        return hmac.digest(self.index, b"\0speaker:" + key.encode(), "sha256")[:16]

    def setting(self, name, default):
        row = self.db.execute(
            "SELECT data FROM settings WHERE name=?", (name,)
        ).fetchone()
        if not row:
            return default
        blob = row[0]
        return json.loads(self.cipher.decrypt(blob[:12], blob[12:], name.encode()))

    def set_setting(self, name, value):
        nonce = os.urandom(12)
        data = nonce + self.cipher.encrypt(
            nonce, json.dumps(value).encode(), name.encode()
        )
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO settings VALUES (?,?)", (name, data)
            )

    def unpack(self, stamp, blob):
        value = self.cipher.decrypt(blob[:12], blob[12:], str(stamp).encode()).decode()
        # Existing archives contain plain text inside each encrypted row.
        return json.loads(value[1:]) if value.startswith("\0") else ("", value)

    def add(self, text, speaker="", stamp=None):
        text = " ".join(text.split())[:2000]
        if not text:
            return
        stamp = int(time.time() if stamp is None else stamp)
        payload = "\0" + json.dumps([speaker, text], ensure_ascii=False)
        nonce = os.urandom(12)
        blob = nonce + self.cipher.encrypt(nonce, payload.encode(), str(stamp).encode())
        with self.db:
            line = self.db.execute(
                "INSERT INTO speech(stamp,data) VALUES (?,?)", (stamp, blob)
            ).lastrowid
            tokens = self.terms(text)
            if speaker:
                tokens.add(self.speaker_token(speaker))
            self.db.executemany(
                "INSERT INTO terms VALUES (?,?)",
                ((term, line) for term in tokens),
            )
            if not self.persistent and line % 256 == 0:
                self.db.execute("DELETE FROM terms WHERE line<=?", (line - 1024,))
                self.db.execute("DELETE FROM speech WHERE id<=?", (line - 1024,))

    def named_speakers(self, question):
        if not hasattr(self, "profiles"):
            return set()
        return {
            key
            for key, person in self.profiles.people.items()
            if key != "me"
            and re.search(r"\b" + re.escape(person["name"]) + r"\b", question, re.I)
        }

    def recall(self, question, speakers=None):
        # Sparse inverse-frequency ranking plus recent context for references.
        scores = Counter()
        tokens = self.terms(question)
        # Index stable IDs so correcting a name also fixes historical recall.
        speaker_lines = set()
        voice_tokens = {
            self.speaker_token(k) for k in (speakers or self.named_speakers(question))
        }
        tokens.update(voice_tokens)
        for term in tokens:
            rows = self.db.execute(
                "SELECT line FROM terms WHERE token=? ORDER BY line DESC LIMIT 128",
                (term,),
            ).fetchall()
            for (line,) in rows:
                if term in voice_tokens:
                    speaker_lines.add(line)
                scores[line] += 1 / math.sqrt(len(rows))
        # Keep relevant matches first so prompt truncation preserves them.
        if speakers:
            scores = Counter(
                {i: score for i, score in scores.items() if i in speaker_lines}
            )
        ids = [line for line, _ in scores.most_common(2)]
        ids.extend(
            line
            for (line,) in self.db.execute(
                "SELECT id FROM speech ORDER BY id DESC LIMIT 2"
            )
            if not speakers and line not in ids
        )
        result = []
        for line in ids:
            stamp, blob = self.db.execute(
                "SELECT stamp,data FROM speech WHERE id=?", (line,)
            ).fetchone()
            if line not in scores and stamp < time.time() - 900:
                continue
            speaker, text = self.unpack(stamp, blob)
            if speaker and hasattr(self, "profiles"):
                text = self.profiles.label(speaker) + " said " + text
            result.append(text[:180])
        return result

    def search(self, query, chat, source="All", offset=0):
        """Page through chat and nearby speech, newest first. No plaintext index."""
        import region
        import heapq

        query = query.casefold().split()
        offset = max(0, int(offset))

        def nearby():
            if source in ("All", "Nearby"):
                for stamp, blob in self.db.execute(
                    "SELECT stamp,data FROM speech ORDER BY stamp DESC,id DESC"
                ):
                    speaker, text = self.unpack(stamp, blob)
                    yield stamp, speaker, text, "Nearby"

        def messages():
            if source in ("All", "Chat"):
                for message in sorted(
                    reversed(chat), key=lambda m: m.get("stamp", 0), reverse=True
                ):
                    yield (
                        message.get("stamp", 0),
                        message.get("speaker") or message["role"],
                        message["text"],
                        "Chat",
                    )

        rows = []
        for stamp, speaker, text, kind in heapq.merge(
            nearby(), messages(), key=lambda row: row[0], reverse=True
        ):
            who = self.profiles.label(speaker)
            if query == ["me"] and who != "Me":
                continue
            combined = f"{who} {text}".casefold()
            if any(
                part not in combined and not any(c.isdigit() for c in part)
                for part in query
            ):
                continue
            when = region.display(stamp)
            if not all(part in combined or part in when.casefold() for part in query):
                continue
            if offset:
                offset -= 1
                continue
            if len(rows) == 40:
                return dict(rows=rows, more=True)
            rows.append(dict(when=when, who=who, text=text, source=kind))
        return dict(rows=rows, more=False)
