#!/usr/bin/env python3
"""Provision a MyMe ESP32 over its physically connected USB serial console."""
import argparse
import os
import secrets
import select
import stat
import sys
import termios
import time
import tty
from pathlib import Path


def load_key(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_bytes(32))
            f.flush()
            os.fsync(f.fileno())
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size != 32:
        raise ValueError("Pairing key must be a regular, owner-only 32-byte file.")
    return path.read_bytes()


def provision(port, key, timeout=70):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        print("Hold the action button and reset the ESP32. Waiting for pairing mode.", flush=True)
        deadline = time.monotonic() + timeout
        pending = bytearray()
        sent = False
        while time.monotonic() < deadline:
            if not select.select([fd], [], [], 0.5)[0]:
                continue
            pending.extend(os.read(fd, 512))
            if len(pending) > 4096:
                pending.clear()
            while b"\n" in pending:
                line, _, rest = pending.partition(b"\n")
                pending = bytearray(rest)
                if line.strip() == b"PAIRING" and not sent:
                    data = b"PAIR " + key.hex().encode() + b"\n"
                    while data:
                        select.select([], [fd], [], 2)
                        n = os.write(fd, data)
                        data = data[n:]
                    sent = True
                elif sent and line.strip() == b"PAIRED":
                    return
                elif sent and line.strip() == b"PAIR_FAILED":
                    raise RuntimeError("ESP32 could not save the pairing key.")
        raise TimeoutError("Pairing timed out. Reset while holding the action button and retry.")
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="ESP32 USB console device")
    parser.add_argument("--key-file", required=True, type=Path, help="Private processor pairing key")
    args = parser.parse_args()
    try:
        provision(args.port, load_key(args.key_file))
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(str(exc))
    print("Paired. Reset the ESP32 normally. Transfer the key securely to the private processor.")
