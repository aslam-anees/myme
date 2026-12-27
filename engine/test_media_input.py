import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from media_input import camera_device, input_device, microphones


class MediaInputTests(unittest.TestCase):
    def test_resolves_saved_microphone_after_input_indices_change(self):
        sd = Mock()
        sd.query_hostapis.return_value = [{"name": "Test audio"}]
        mic = {"name": "USB headset", "hostapi": 0, "max_input_channels": 1}
        speaker = {"name": "Speakers", "hostapi": 0, "max_input_channels": 0}
        sd.query_devices.return_value = [mic]
        _, saved = next(microphones(sd))
        with tempfile.TemporaryDirectory() as temp:
            settings = Path(temp) / "media-inputs.json"
            settings.write_text(json.dumps({"microphone": saved}), encoding="utf-8")
            with patch.dict("os.environ", {"MYME_MEDIA_SETTINGS": str(settings)}):
                sd.query_devices.return_value = [speaker, mic]
                self.assertEqual(input_device(sd), 1)
                sd.query_devices.return_value = [speaker]
                with self.assertRaisesRegex(
                    OSError, "Selected microphone is unavailable"
                ):
                    input_device(sd)
                settings.write_text('{"microphone": null}', encoding="utf-8")
                self.assertIsNone(input_device(sd))

    def test_resolves_saved_camera_when_its_capture_index_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Path(temp) / "media-inputs.json"
            settings.write_text('{"camera": {"id": "usb-camera"}}', encoding="utf-8")
            with (
                patch.dict("os.environ", {"MYME_MEDIA_SETTINGS": str(settings)}),
                patch(
                    "media_input.cameras",
                    return_value=[
                        (0, {"id": "built-in"}),
                        (2, {"id": "usb-camera"}),
                    ],
                ) as devices,
            ):
                self.assertEqual(camera_device(1200), 2)
                devices.assert_called_once_with(1200)
                devices.return_value = [(0, {"id": "built-in"})]
                with self.assertRaisesRegex(
                    ValueError, "Selected camera is unavailable"
                ):
                    camera_device(1200)
