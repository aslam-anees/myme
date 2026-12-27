"""Offline streaming candidates. The caller supplies the private model root."""

import numpy as np


class Zipformer:
    def __init__(self, root, size):
        import sherpa_onnx

        suffix = {"20m": "20M-2023-02-17-mobile", "large": "2023-06-26"}[size]
        folder = root / ("sherpa-onnx-streaming-zipformer-en-" + suffix)
        stem = "-epoch-99-avg-1" + ("" if size == "20m" else "-chunk-16-left-128")
        self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(folder / "tokens.txt"),
            encoder=str(folder / ("encoder" + stem + ".int8.onnx")),
            decoder=str(folder / ("decoder" + stem + ".onnx")),
            joiner=str(folder / ("joiner" + stem + ".int8.onnx")),
            num_threads=2,
            decoding_method="greedy_search",
            enable_endpoint_detection=False,
        )

        self.stream = None

    def discard(self):
        self.stream = None

    def feed(self, samples):
        if self.stream is None:
            self.stream = self.recognizer.create_stream()
        self.stream.accept_waveform(16000, samples)
        self.drain()

    def drain(self):
        while self.recognizer.is_ready(self.stream):
            self.recognizer.decode_stream(self.stream)

    def transcribe(self, samples):
        # Supply one final partial chunk with right context.
        self.feed(np.zeros(5120, dtype="f"))
        self.stream.input_finished()
        self.drain()
        result = self.recognizer.get_result(self.stream).strip()
        self.discard()
        return result
