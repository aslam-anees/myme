#!/usr/bin/env python3
"""Exercise the real UART gateway against a simulated ESP32 and core."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import pty
import tty
from types import SimpleNamespace
import select
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def sign(key, value):
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


class Wire:
    def __init__(self, process):
        self.process = process
        self.buffer = b""

    def send(self, line):
        self.process.stdin.write((line + "\n").encode())
        self.process.stdin.flush()

    def read(self, timeout=5):
        end = time.monotonic() + timeout
        while b"\n" not in self.buffer:
            remaining = end - time.monotonic()
            if remaining <= 0 or not select.select([self.process.stdout], [], [], remaining)[0]:
                raise TimeoutError("Gateway frame timed out")
            block = os.read(self.process.stdout.fileno(), 4096)
            if not block:
                raise EOFError("Gateway stopped")
            self.buffer += block
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode().strip()


class GatewayTest(unittest.TestCase):
    def test_authenticated_controls_and_private_output(self):
        binary = Path(os.environ.get("MYME_UART_TEST_BIN", ROOT / "target/debug/myme-uart"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            key = secrets.token_bytes(32)
            keyfile = tmp / "key"
            keyfile.write_bytes(key)
            keyfile.chmod(0o600)
            core = tmp / "core"
            log = tmp / "commands"
            core.write_text(f"""#!{sys.executable}
import json,sys
with open({str(log)!r}, 'a', buffering=1) as log:
 for line in sys.stdin:
  e=json.loads(line)
  print(json.dumps(e),file=log,flush=True)
  if e['event']=='live':
   for name in ('heard','speaking','delivered','done'):
    print(json.dumps(dict(id=e['id'],event=name,text='private secret')),flush=True)
""")
            core.chmod(0o700)
            env = dict(os.environ, MYME_PAIR_KEY_FILE=str(keyfile), MYME_CORE=str(core))
            master, slave = pty.openpty()
            tty.setraw(slave)
            self.addCleanup(os.close, slave)
            stream = os.fdopen(master, "r+b", buffering=0)
            self.addCleanup(stream.close)
            secondary = secrets.token_bytes(32)
            mirror_key = tmp / "mirror.key"
            mirror_key.write_bytes(secondary)
            mirror_key.chmod(0o600)
            env.update(MYME_MIRROR_UART=os.ttyname(slave), MYME_MIRROR_KEY_FILE=str(mirror_key))
            mirror = Wire(SimpleNamespace(stdin=stream, stdout=stream))
            proc = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
            try:
                kind, challenge, tag = mirror.read().split()
                self.assertEqual((kind, tag), ("H", sign(secondary, "H|" + challenge)))
                device = secrets.token_hex(16)
                mirror.send(f"A {device} {sign(secondary, f'A|{challenge}|{device}')}")
                link = sign(secondary, f"S|{challenge}|{device}")
                self.assertIn("ping", bytes.fromhex(mirror.read().split()[2]).decode())
                for seq, name in enumerate(("pong", "live"), 1):
                    body = json.dumps(dict(event=name, id=9)).encode().hex()
                    mac = sign(secondary, f"D|{link}|D|{seq}|{body}")
                    mirror.send(f"D {seq} {body} {mac}")
                wire = Wire(proc)
                kind, nonce, tag = wire.read().split()
                self.assertEqual(kind, "H")
                self.assertEqual(tag, sign(key, "H|" + nonce))
                peer = secrets.token_hex(16)
                wire.send(f"A {peer} {sign(key, f'A|{nonce}|{peer}')}")
                session = sign(key, f"S|{nonce}|{peer}")
                kind, seq, payload, tag = wire.read().split()
                self.assertEqual((kind, seq), ("D", "1"))
                self.assertEqual(tag, sign(key, f"D|{session}|H|1|{payload}"))
                self.assertEqual(json.loads(bytes.fromhex(payload))["event"], "ping")

                def frame(n, event):
                    body = json.dumps(event, separators=(",", ":")).encode().hex()
                    return f"D {n} {body} {sign(key, f'D|{session}|D|{n}|{body}')}"
                wire.send(frame(1, {"event": "pong"}))
                command = frame(2, {"id": 7, "event": "live"})
                wire.send(command[:-1] + ("0" if command[-1] != "0" else "1"))
                wire.send(command)
                wire.send(command)  # replay
                events = []
                while "done" not in events:
                    kind, seq, payload, tag = wire.read().split()
                    self.assertEqual(tag, sign(key, f"D|{session}|H|{seq}|{payload}"))
                    data = json.loads(bytes.fromhex(payload))
                    self.assertNotIn("private", json.dumps(data))
                    self.assertEqual(data["id"], 7)
                    events.append(data["event"])
                self.assertEqual(events, ["speaking", "done"])
                statuses = []
                while "done" not in statuses:
                    kind, seq, payload, tag = mirror.read().split()
                    self.assertEqual(tag, sign(secondary, f"D|{link}|H|{seq}|{payload}"))
                    event = json.loads(bytes.fromhex(payload))
                    self.assertNotIn("private", str(event))
                    if event["event"] != "ping":
                        statuses.append(event["event"])
                self.assertEqual(statuses, events)
                time.sleep(0.1)
                commands = [json.loads(s) for s in log.read_text().splitlines()]
                self.assertEqual(len(commands), 1)
                self.assertEqual(commands[0]["event"], "live")
            finally:
                proc.stdin.close()
                proc.wait(timeout=5)
                proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
