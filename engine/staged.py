"""Pi 5 1 GB profile. Keep at most one active inference stage at a time."""

from contextlib import contextmanager
import audio_log
import multiprocessing
import os
import sys
import time
from types import SimpleNamespace
from pi_timing import profile as timing_profile, wait_until, TimedRecognizer

PI_BUDGET_MIB = 704


def peak_mib():
    if sys.platform == "win32":
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1048576 if sys.platform == "darwin" else 1024)


def send(pipe, task, event, result):
    if event == "result":
        audio_log.flush()
    simulated = os.getenv("MYME_PI_SIM") == "1" or task == "moon-retry"
    profile = bool(os.getenv("MYME_PROFILE"))
    peak = peak_mib() if simulated or profile else None
    if profile and peak is not None:
        print(task, round(peak, 1), "MiB", file=sys.stderr)
    if simulated and peak is not None and peak > PI_BUDGET_MIB:
        pipe.send(("over-budget", task))
        return False
    pipe.send((event, result))
    return True


def stage(pipe, task, value, started=None, log_path=None):
    with audio_log.recording(log_path):
        _stage(pipe, task, value, started)


def _stage(pipe, task, value, started):
    try:
        rates = timing_profile() if started is not None else None
        if task == "warm-asr":
            from speech import make_recognizer

            ears = make_recognizer(with_vad=False)
            if value and hasattr(ears, "set_title"):
                ears.set_title(*value)
            decoder = ears
            if rates:
                ears = TimedRecognizer(ears, rates, started)
            while True:
                try:
                    samples = pipe.recv()
                except EOFError:
                    return
                if isinstance(samples, tuple):
                    op, block = samples
                    if op == "vocabulary" and hasattr(decoder,"vocabulary"):
                        decoder.vocabulary(block)
                    elif op == "feed":
                        ears.feed(block)
                    elif op == "discard":
                        ears.discard()
                    continue
                if not send(pipe, "recognize", "result", ears.transcribe(samples)):
                    return
        elif task == "moon-retry":
            from moon_stream import MoonStream

            retry = MoonStream(with_vad=False, size=retry_size(), low_memory=True)
            result = retry.transcribe(value)
        elif task == "generate-stream":
            from voice import Brain
            from worker import phrases
            import threading

            brain = Brain()
            brain.stage_started = started
            tokens = brain.tokens(*value)
            # Pause at a phrase boundary and retain the llama.cpp context so
            # generation resumes with the same tokens and cache.
            parts = phrases(tokens, threading.Event(), lambda _: None)
            first = next(parts, "")
            if first and not send(pipe, "generate", "phrase", first):
                return
            if first:
                try:
                    pipe.recv()
                except EOFError:
                    return
            result = " ".join(parts)
            task = "generate"
        elif task == "audio-stream":
            from speech import Kitten

            voice = Kitten()
            if rates:
                wait_until(started + rates["tts_load"])
            before = time.monotonic()
            for chunk in voice.speak_chunks(*value):
                if rates:
                    wait_until(before + rates["tts_rtf"] * len(chunk) / 24000)
                if not send(pipe, "synthesize", "audio", chunk):
                    return
                before = time.monotonic()
            return send(pipe, "synthesize", "result", None)
        elif task == "recognize":
            from speech import make_recognizer

            ears = make_recognizer(with_vad=value is None)
            if rates:
                ears = TimedRecognizer(ears, rates, started)
            if value is not None:
                result = ears.transcribe(value)
            else:
                import threading
                from worker import listen

                result = listen(
                    SimpleNamespace(ears=ears),
                    0,
                    threading.Event(),
                    lambda _, event, text="": pipe.send((event, text)),
                )
        elif task == "generate":
            from voice import Brain

            brain = Brain()
            brain.stage_started = started
            result = "".join(brain.tokens(*value)).strip()
        elif task == "synthesize":
            from speech import Kitten

            voice = Kitten()
            if rates:
                wait_until(started + rates["tts_load"])
            before = time.monotonic()
            result = voice.speak(*value)
            if rates:
                wait_until(before + rates["tts_rtf"] * len(result) / 24000)
        else:
            raise ValueError("unknown stage")
        send(pipe, task, "result", result)
    finally:
        pipe.close()


@contextmanager
def child(task, value):
    ctx = multiprocessing.get_context("spawn")
    read, write = ctx.Pipe()
    process = ctx.Process(
        target=stage,
        args=(write, task, value, time.monotonic(), audio_log.child_path(task)),
        daemon=True,
    )
    process.start()
    write.close()
    try:
        yield read
    finally:
        read.close()
        if process.is_alive():
            process.terminate()
        process.join()


def receive(read, stop, on_listen=None):
    deadline = time.monotonic() + 180
    while not stop.is_set():
        if time.monotonic() >= deadline:
            raise TimeoutError("Inference stage stopped responding")
        if not read.poll(0.025):
            continue
        event, result = read.recv()
        if event in ("listening", "level", "capture", "endpoint"):
            on_listen(event, result)
        elif event == "over-budget":
            raise MemoryError(result)
        elif event == "result":
            if result is not None and not (isinstance(result, str) and not result):
                yield result
            return
        elif event in ("phrase", "audio"):
            yield result
            if event == "phrase" and not stop.is_set():
                read.send("resume")
        deadline = time.monotonic() + 180
    raise InterruptedError()


def run(task, value, stop, on_listen=None):
    with child(task, value) as pipe:
        return next(receive(pipe, stop, on_listen), "")


def retry_size():
    return "medium" if os.getenv("MYME_MOON_RETRY") == "medium" else "small"


def should_retry(text, samples):
    # Limit reruns to bounded speech. A VAD failure is not a blank transcript.
    eligible = (
        isinstance(text, str)
        and samples is not None
        and 0 < len(samples) <= 8 * 16000
        and (not text.strip() or len(samples) > 3 * 16000)
    )
    if not eligible:
        return False
    from actions import action, request_text
    from speech import command_text
    from voice import route

    q = request_text(command_text(text))
    result = action(q)
    return not route(q) and (not result or result[0] == "error")


def recover_short_question(text, samples, decode):
    """Recover a clipped question only when two bounded replays agree."""
    import re
    from speech import command_text

    if (
        samples is None
        or not isinstance(text, str)
        or not 12000 <= len(samples) <= 36000
    ):
        return text
    word = command_text(text)
    # A clipped opening can leave a statement like “... Toy Story 3 released”.
    # Require independent decodes to agree on an explicit question about the
    # same numbered title. Never promote a negation or a command to a lookup.
    if re.fullmatch(r"[a-z' -]{3,55} [2-9] (?:released|releasing)", word) and not re.search(
        r"\b(?:when|no|not|never|don.t|cancel|stop|my|our|private|secret|forget|remember)\b", word
    ):
        import numpy as np
        from movie import movie_turn
        accepted = None
        for rate in (1.02, 0.98):
            retry = decode(np.interp(
                np.arange(0, len(samples), rate), np.arange(len(samples)), samples
            ).astype("f"))
            if not isinstance(retry, str) or not command_text(retry).startswith("when "):
                return text
            route = movie_turn(retry, [])
            if not route or route[0] != "search" or not route[1].endswith(" movie release date"):
                return text
            title = route[1].removesuffix(" movie release date").casefold()
            if not re.search(r"\b" + re.escape(title) + r" (?:released|releasing)$", word):
                return text
            if accepted and accepted != title:
                return text
            accepted = title
        return retry
    if not re.fullmatch(r"[a-z]{5,}", word) or word in {
        "hello",
        "thanks",
        "cancel",
        "pause",
        "repeat",
        "continue",
        "weather",
        "forecast",
        "timer",
        "search",
        "music",
        "movie",
        "movies",
        "goodbye",
    }:
        return text
    import numpy as np
    from profile_myme import profile_answer

    def replay(rate):
        return decode(
            np.interp(
                np.arange(0, len(samples), rate), np.arange(len(samples)), samples
            ).astype("f")
        )

    candidate = replay(1.05)
    q = command_text(candidate)
    if len(q.split()) < 3 or not (
        profile_answer(q)
        or q
        in {
            "what time is it",
            "what day is it",
            "what is the date",
            "can you hear me",
        }
    ):
        return text
    return candidate if command_text(replay(0.90)) == q else text


def recognize_live(capture, stop, report=None, *, film=None, hints=()):
    """Reuse the same ASR stage when a paused speaker continues."""
    from speech import asr_mode

    mode = asr_mode()
    retained = None
    with child("warm-asr", film if mode in ("tinyasr", "moon-small", "moon-medium") else None) as pipe:

        if hints:
            pipe.send(('vocabulary',hints))

        def decode(samples):
            nonlocal retained
            if mode in ("moon-hybrid", "moon-small", "moon-medium"):
                retained = samples
            if stop.is_set():
                return ""
            pipe.send(samples)
            return next(receive(pipe, stop), "")

        if mode in ("moon-tiny", "moon-hybrid", "moon-small", "moon-medium"):

            def feed(block):
                if stop.is_set():
                    raise InterruptedError()
                pipe.send(("feed", block))

            decode.feed = feed
            decode.discard = lambda: pipe.send(("discard", None))
        text = capture(decode)
        if mode == "moon-small" and not stop.is_set():
            start = time.monotonic()
            original = text
            text = recover_short_question(text, retained, decode)
            if report and original != text:
                report(True, (time.monotonic() - start) * 1000)

    # Join Tiny before spawning Small. Never retry an interim hypothesis.
    if stop.is_set():
        raise InterruptedError()
    if mode != "moon-hybrid" or not should_retry(text, retained):
        return text
    start = time.monotonic()
    try:
        answer = run("moon-retry", retained, stop)
    except InterruptedError:
        raise
    except (OSError, EOFError, MemoryError):
        answer = ""
    if report:
        report(bool(answer.strip()), (time.monotonic() - start) * 1000)
    return answer.strip() or text


class Staged:
    def __init__(self, stop):
        self.stop = stop
        self.voice = self

    def speak(self, text, name=None):
        return run("synthesize", (text, name), self.stop)

    def speak_chunks(self, text, name=None):
        with child("audio-stream", (text, name)) as pipe:
            yield from receive(pipe, self.stop)

    def tokens(self, history, question):
        with child("generate-stream", (history, question)) as pipe:
            for index, text in enumerate(receive(pipe, self.stop)):
                yield (" " if index else "") + text
