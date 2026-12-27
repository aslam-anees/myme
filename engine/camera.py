"""Explicit live view. Keep one frame in RAM. Only local voice turns can describe it."""

import os
import threading
import time
from functools import lru_cache

from media_input import camera_backend, camera_device


def label(value):
    if not isinstance(value, str):
        return ""
    return " ".join(
        "".join(c if c.isalnum() or c in " -" else " " for c in value[:64]).split()
    )


def describe(result):
    names, details = [], []
    for obj in (result.get("objects") or [])[:5]:
        if not isinstance(obj, dict) or not (name := label(obj.get("name"))):
            continue
        attrs = obj.get("description")
        color = label(attrs.get("color")) if isinstance(attrs, dict) else ""
        where = label(obj.get("position"))
        if color and color.casefold() not in name.casefold():
            name = color + " " + name
        if name.lower().endswith("s"):
            subject = name
        else:
            subject = ("an " if name[0].lower() in "aeiou" else "a ") + name
        names.append(subject)
        if where:
            details.append("I see " + subject + " near the " + where + ".")
        elif color:
            details.append("The color looks " + color + ".")
    if not names:
        return "I couldn't identify anything clearly. Try a closer view."
    summary = (
        names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    )
    return " ".join(["I see " + summary + ".", *details[:4]])


@lru_cache(maxsize=1)
def mirage():
    os.environ.update(HF_HUB_OFFLINE="1", CACTUS_TELEMETRY="0")
    from paths import cactus_cache

    cactus_cache()
    import cactus

    return cactus.Mirage(buffer_size=512 * 1024)


class Camera:
    def __init__(self, emit):
        self.emit = emit
        self.stop = threading.Event()
        self.frame = None
        self.thread = None
        self.enabled = False

    def close(self):
        self.stop.set()
        self.enabled = False
        self.frame = None

    def start(self, preview):
        if self.thread and self.thread.is_alive():
            if not self.enabled:
                self.emit(0, "camera-error", "Camera is closing. Try again.")
            return
        self.stop.clear()
        self.enabled = True
        self.thread = threading.Thread(
            target=self.capture, args=(preview,), daemon=True
        )
        self.thread.start()

    def capture(self, preview):
        device = None
        try:
            import cv2

            backend = camera_backend(cv2)
            try:
                index = camera_device(backend)
            except ValueError as error:
                if not self.stop.is_set():
                    self.emit(0, "camera-error", str(error))
                return
            device = cv2.VideoCapture(index, backend)
            if not device.isOpened():
                raise OSError
            device.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            device.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            device.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            last = 0.0
            while not self.stop.is_set():
                ok, image = device.read()
                if not ok:
                    raise OSError
                now = time.monotonic()
                if now - last < 0.12:
                    continue
                last = now
                h, w = image.shape[:2]
                rgb = cv2.cvtColor(
                    cv2.resize(
                        image,
                        (448, max(1, min(672, round(h * 448 / w)))),
                        interpolation=cv2.INTER_AREA,
                    ),
                    cv2.COLOR_BGR2RGB,
                )
                if self.stop.is_set():
                    break
                self.frame = (now, rgb)
                if preview:
                    self.emit(
                        0,
                        "camera-frame",
                        cv2.resize(rgb, (144, 108), interpolation=cv2.INTER_AREA)
                        .tobytes()
                        .hex(),
                    )
        except Exception:
            if not self.stop.is_set():
                self.emit(
                    0, "camera-error", "Check camera permission, connection and Setup."
                )
        finally:
            self.close()
            if device is not None:
                device.release()

    def observe(self):
        frame = self.frame
        if not frame or time.monotonic() - frame[0] > 1.5:
            return "I don't have a fresh camera frame yet."
        try:
            rgb = frame[1]
            h, w = rgb.shape[:2]
            result = mirage().describe(
                rgb.tobytes(),
                width=w,
                height=h,
                sections=["scene", "objects"],
                max_objects=5,
                max_tokens=192,
            )
            return describe(result) if self.enabled else ""
        except Exception:
            return "I couldn't analyze the view. Check the local Mirage installation."
