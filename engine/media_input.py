"""Resolve saved simulator inputs against current capture devices."""

import json
import os
import sys
from collections import Counter
from pathlib import Path


def microphones(sd):
    hosts = sd.query_hostapis()
    occurrences = Counter()
    for index, device in enumerate(sd.query_devices()):
        if not device["max_input_channels"]:
            continue
        name = device["name"]
        host = hosts[device["hostapi"]]["name"]
        key = (host, name)
        occurrences[key] += 1
        suffix = f" #{occurrences[key]}" if occurrences[key] > 1 else ""
        yield (
            index,
            {
                "id": json.dumps([host, name, occurrences[key]], ensure_ascii=False),
                "name": f"{name} ({host}){suffix}",
            },
        )


def selected_input(kind):
    path = os.getenv("MYME_MEDIA_SETTINGS")
    if not path:
        return None
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        return (saved.get(kind) or {}).get("id")
    except (OSError, ValueError, AttributeError):
        return None


def input_device(sd):
    selected = selected_input("microphone")
    if selected is None:
        return None
    for index, device in microphones(sd):
        if device["id"] == selected:
            return index
    raise OSError("Selected microphone is unavailable")


def camera_backend(cv2):
    if sys.platform == "darwin":
        return cv2.CAP_AVFOUNDATION
    if sys.platform == "linux":
        return cv2.CAP_V4L2
    return cv2.CAP_MSMF


def cameras(backend):
    from cv2_enumerate_cameras import enumerate_cameras

    aliases = {}
    if sys.platform == "linux":
        for folder in ("/dev/v4l/by-id", "/dev/v4l/by-path"):
            for alias in sorted(Path(folder).glob("*")):
                aliases.setdefault(str(alias.resolve()), str(alias))
    names = Counter()
    for camera in enumerate_cameras(backend):
        path = str(camera.path or "")
        if not path:
            continue
        names[camera.name] += 1
        count = names[camera.name]
        label = f"{camera.name} #{count}" if count > 1 else camera.name
        yield camera.index, {"id": aliases.get(path, path), "name": label}


def camera_device(backend):
    selected = selected_input("camera")
    if selected is None:
        return 0
    for index, device in cameras(backend):
        if device["id"] == selected:
            return index
    raise ValueError(
        "Selected camera is unavailable. Choose a camera from the right-click menu."
    )


if __name__ == "__main__":
    if sys.argv[1] == "camera":
        import cv2

        devices = cameras(camera_backend(cv2))
    else:
        import sounddevice as sd

        devices = microphones(sd)
    print(json.dumps([device for _, device in devices]))
