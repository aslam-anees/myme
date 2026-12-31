"""Private, inherited stdio only. Reader remains responsive during native inference."""

import sys

if __name__=="__main__" and sys.platform=="linux":
    from privacy import restrict_linux
    restrict_linux()

import audio_log
import region
import options
from pathlib import Path
from preroll import LeadIn
from media_input import input_device
from echo import Speaker
from memory import memory_turn
from movie import lookup_retry, movie_turn, numbered_topic
from facts import event_preview, public_question, public_terms, public_subject
from dialogue import Fact, fact_route, repeat_request, after_dismissal
from calculate_turn import calculate_turn
from actions import action, NUMBERS, request_text
from weather_intent import CITY_PROMPT
import local_tools
import needle
import organizer
from schedule import schedule_turn
from reader import excerpt
from speech import make_vad, live_vad, recognizer_class, InputIssue
from types import SimpleNamespace
from context import personal_answer, expand_followup, greeting_answer
from contextlib import ExitStack
from speech import (
    command_text,
    spoken_question,
    Capture,
    VOICES,
    save_voice,
    selected_voice,
)
import json
import queue
import re
import threading
import time
import os

import numpy as np
from profile_myme import companion_answer, profile_answer, identity_answer, wrong_identity, IDENTITY
from voice import MODEL_LABEL, Models, route, context_for, model_question


_output_lock = threading.Lock()


def history_for(request, question, stop):
    """Fetch private journal context over the inherited worker pipe."""
    fallback = request.get("history", [])
    ready = request.get("context_ready")
    if ready is None or stop.is_set():
        return fallback
    emit(request["id"], "context-search", question[:320])
    deadline = time.monotonic() + 0.5
    while not stop.is_set() and time.monotonic() < deadline:
        if ready.wait(0.02):
            return request.get("context_history", fallback)
    return fallback


def select_turn_context(history, question, retriever, stop, lead, turn, session=None):
    """Keep live barge-in responsive while local retrieval is running."""
    from recall import select_context
    finished = threading.Event()
    watcher = None
    if lead and getattr(lead, "session", False):
        lead.arm()
        def watch():
            while not finished.wait(0.02) and not stop.is_set():
                if lead.interrupted():
                    stop.set()
                    emit(turn, "interrupt")
                    return
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
    try:
        return select_context(history, question, retriever, stop, session)
    finally:
        finished.set()
        if watcher:
            watcher.join()

def emit(turn, event, text=""):
    # Preview frames and voice events share one newline-delimited pipe.
    with _output_lock:
        print(json.dumps(dict(id=turn, event=event, text=text)), flush=True)


def listen(models, turn, stop, notify=None):
    import sounddevice as sd

    if notify is None:
        notify = emit
    lead = getattr(models, "lead", None)
    ears = models.ears
    adaptive = bool(
        lead
        and getattr(lead, "session", False)
        and os.getenv("MYME_ENDPOINT") != "fixed"
    )
    if lead and getattr(lead, "session", False):
        transcribe = ears.transcribe
        decode_ms = 0
        passes = 0

        def timed_decode(samples):
            nonlocal decode_ms, passes
            start = time.monotonic()
            text = transcribe(samples)
            decode_ms += (time.monotonic() - start) * 1000
            passes += 1
            return text

        ears = SimpleNamespace(
            vad=lead.capture_vad,
            transcribe=timed_decode,
            feed=getattr(ears, "feed", None),
            discard=getattr(ears, "discard", None),
        )
    capture = Capture(ears, adaptive=adaptive)
    try:
        with (
            lead.capture(True)
            if lead
            else sd.InputStream(
                device=input_device(sd),
                samplerate=16000,
                channels=1,
                dtype="float32",
                blocksize=640,
                latency="low",
            )
        ) as mic:
            prefix = lead.prefix if lead else 0
            audio_origin = time.monotonic() - prefix * 0.040
            notify(turn, "listening")
            for frame in range(600):
                if stop.is_set():
                    return ""
                audio, overflow = mic.read(640)
                raw = getattr(mic, "raw", None) if lead else None
                audio_log.block("01-captured", raw if isinstance(raw, np.ndarray) else audio)
                audio_log.block("02-after-echo", audio)
                if frame % 2 == 0:
                    # Send one coarse level, never the transcript or samples.
                    rms = float(np.sqrt(np.mean(audio * audio)))
                    level = round(
                        100 * min(1.0, max(0.0, (np.log10(rms + 1e-8) + 3.5) / 2.25))
                    )
                    notify(turn, "level", str(level))
                if overflow:
                    raise BufferError("Input overflow")
                if capture.push(audio[:, 0].copy()):
                    # Retain a small overlap across quiet live windows so that a
                    # word starting at the seven-second boundary survives.
                    if (
                        lead
                        and getattr(lead, "session", False)
                        and not capture.started
                        and ears.vad.empty()
                        and frame < 575
                    ):
                        tail = capture.blocks[-10:]
                        capture.clear()
                        capture = Capture(ears, adaptive=adaptive)
                        for block in tail:
                            capture.push(block)
                        continue
                    # Ignore speech that already ended before activation.
                    if frame < prefix and not getattr(lead, "interrupt_prefix", False):
                        capture.clear()
                        capture = Capture(ears, adaptive=adaptive)
                    else:
                        break
        if stop.is_set():
            return ""
        notify(
            turn,
            "capture",
            f"{(frame + 1) * 40} ms recorded · {prefix * 40} ms lead-in · 16 kHz mono · peak {20 * np.log10(max(capture.peak, 1e-6)):.0f} dBFS"
            + (
                f" · {passes} provisional ASR passes · {decode_ms:.0f} ms"
                if adaptive
                else ""
            ),
        )
        if adaptive and capture.last is not None:
            # Align the last Silero speech sample with monotonic time, even
            # after rolling quiet windows or a provisional decode backlog.
            end_sample = (frame + 1) * 640 - capture.count + capture.last
            since_speech = time.monotonic() - audio_origin - end_sample / 16000
            notify(turn, "endpoint", str(max(0, round(since_speech * 1000))))
        if lead and getattr(lead, "identify", False) and capture.started and capture.filtered:
            lead.voice_sample = capture._samples(capture.first or 0, capture.last or capture.count)
        return capture.finish()
    finally:
        capture.clear()


def phrases(tokens, stop, update):
    pending = ""
    for piece in tokens:
        if stop.is_set():
            return
        update(piece)
        pending += piece
        if (
            re.search(r"(?<!\d)\.$|[!?]$", pending)
            and len(pending.strip()) > 3
            or (
                len(pending) > 150
                and (
                    pending.endswith((",", ";"))
                    or (len(pending) > 215 and pending[-1:].isspace())
                )
            )
        ):
            yield pending.strip()
            pending = ""
    if re.search(r"\w", pending):
        yield pending.strip()


SMALL_NUMBERS = dict(
    zip(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        range(21),
    )
)
SMALL_NUMBERS.update(too=2, to=2, won=1)
SMALL_NUMBERS["for"] = 4


def arithmetic(question):
    match = re.fullmatch(
        r"(?:(?:what is|what's|whats|calculate|how much is) )?([a-z]+|[0-9]{1,6}) (plus|minus|times|multiplied by|divided by) ([a-z]+|[0-9]{1,6})(?: the)?",
        question,
    )
    if not match:
        return None

    def number(word):
        return int(word) if word.isdigit() else SMALL_NUMBERS.get(word)

    left, right = number(match[1]), number(match[3])
    if left is None or right is None:
        return None
    if match[2] == "plus":
        value = left + right
    elif match[2] == "minus":
        value = left - right
    elif match[2] == "divided by":
        if right == 0:
            return "You can't divide by zero."
        value = round(left / right, 5)
    else:
        value = left * right
    return ("Minus " if value < 0 else "") + str(abs(value)).removesuffix(".0") + "."


def local_answer(question, history):
    q = question.lower().strip(" .!?,").replace("’", "'")
    if identity := companion_answer(q, history) or profile_answer(q):
        return identity
    if request_text(q) in ("leave that part", "leave that", "never mind", "nevermind", "skip that", "moving on"):
        return "Okay."
    if greeting := greeting_answer(q, history):
        return greeting
    q = re.sub(r"^(?:hello|hi|hey) (?:my ?me )?", "", q)
    if response := personal_answer(q, history):
        return response
    if q in (
        "can you hear me",
        "are you listening",
        "can you hear me now",
        "do you hear me",
    ):
        return "Yes, I can hear you."
    if clock := region.clock_answer(q):
        return clock
    if q in (
        "what did i just ask",
        "what did it just ask",
        "what did he just ask",
        "what did she just ask",
        "what did they just ask",
        "what was my last question",
    ):
        prev = next((m["text"] for m in reversed(history) if m["role"] == "user"), "")
        if q.startswith("what did ") and q != "what did i just ask":
            # ASR often confuses unstressed pronouns. We have no speaker IDs.
            if not prev:
                return "I didn't hear an earlier question."
            return "The last thing I heard was " + prev
        return "You asked " + prev if prev else "This is our first question."
    if q in (
        "who are you",
        "what is your name",
        "what's your name",
        "whats your name",
        "tell me your name",
        "what should i call you",
        "what are you called",
        "what's your name again",
    ):
        return IDENTITY
    if q in (
        "what is my name",
        "what's my name",
        "whats my name",
        "do you know my name",
        "what did i say my name was",
    ):
        for msg in reversed(history):
            if msg["role"] == "user" and (name := given_name(msg["text"])):
                return f"You told me your name is {name}."
        return "I don't know your name yet. What should I call you?"
    if name := given_name(q):
        return f"Nice to meet you, {name}."
    if result := arithmetic(q):
        return result
    numeric = re.sub(
        r"\b[a-z]+\b",
        lambda m: str(NUMBERS.get(m[0], m[0])) if m[0] not in ("a", "an") else m[0],
        q,
    )
    result = local_tools.answer(numeric)
    if result:
        return result
    if q.startswith("convert ") and " to " in q:
        return "Try a length, weight, or temperature conversion."
    return None


def given_name(text):
    match = re.fullmatch(
        r"(?:my name is|call me) ([a-z]+(?: [a-z]+)?)", text.strip(" .!?"), re.I
    )
    return match[1].title() if match else None


_inference = threading.Lock()


def output_stream():
    import sounddevice as sd

    return sd.OutputStream(
        samplerate=24000, channels=1, dtype="float32", blocksize=480, latency="low"
    )


def play(out, audio, stop, interrupt=None):
    for start in range(0, len(audio), 480):
        if stop.is_set() or (interrupt and interrupt()):
            out.abort()
            return
        out.write(audio[start : start + 480])


def preview(models, turn, name, stop):
    if name not in VOICES:
        emit(turn, "error", "Voice unavailable. Run Setup.")
        return
    if not stop.is_set():
        save_voice(name)
        models.voice.name = name
        emit(turn, "selected", name)


def greeting_clip(text):
    """Only shipped phrases, never cache chat or microphone audio."""
    try:
        with np.load(
            Path(__file__).with_name("greetings.npz"), allow_pickle=False
        ) as bank:
            return bank[selected_voice() + "|" + text].astype("f") / 32768
    except (OSError, ValueError, KeyError):
        return None


def answer(
    models, turn, question, history, stop, silent=False, reading=None, *, source=False, evidence=None,
    context=None,
):
    """Pipeline generation, synthesis and low latency playback with bounded lookahead."""
    chunks = queue.Queue(2)

    def enqueue(item):
        while not stop.is_set():
            try:
                chunks.put(item, timeout=0.02)
                return
            except queue.Full:
                pass

    def produce():
        # A native call already in progress can finish while the next mic opens.
        # Serialize model use, then drop all audio from superseded turns.
        with _inference:
            try:
                if stop.is_set():
                    return
                if isinstance(models, Models):
                    models.stop = stop
                quick = reading or local_answer(question, history)
                if evidence is not None:
                    # Selection runs on the producer so live VAD stays responsive.
                    quick = grounded(models, history, evidence, reading, stop)
                    if evidence.get("public"):
                        evidence["selected"]=quick
                    if stop.is_set():
                        return
                emit(
                    turn,
                    "route",
                    ("Selected source" if source or evidence or (reading and not question) else "Local answer")
                    if quick
                    else f"{MODEL_LABEL} · {len(context if context is not None else context_for(history, question))} context messages selected",
                )
                if not quick:
                    emit(turn, "prompt", model_question(question))
                tokens = [quick] if quick else models.tokens(context if context is not None else history, question)
                for part in phrases(tokens, stop, lambda p: emit(turn, "delta", p)):
                    if stop.is_set():
                        break
                    emit(turn, "synthesis", part)
                    audio = greeting_clip(part) if quick and not reading else None
                    if audio is not None:
                        buffers = (audio,)
                    elif hasattr(models.voice, "speak_chunks"):
                        buffers = models.voice.speak_chunks(part)
                    else:
                        buffers = (models.voice.speak(part),)
                    has_audio = False
                    for index, audio in enumerate(buffers):
                        if stop.is_set():
                            return
                        has_audio = True
                        enqueue((part if index == 0 else "", audio))
                        if stop.is_set():
                            return
                    if not has_audio:
                        raise ValueError("No speech buffers")
                    # Commit the phrase only after all of its buffers played.
                    enqueue((part, None))
            except (MemoryError, EOFError, TimeoutError, BrokenPipeError) as exc:
                enqueue(exc)
            except Exception:
                enqueue(False)
            finally:
                enqueue(None)

    lead = getattr(models, "lead", None)
    if lead and not silent:
        lead.arm()

    def interrupt():
        if lead and lead.interrupted() and not stop.is_set():
            stop.set()
            emit(turn, "interrupt")
            return True
        return False

    producer = threading.Thread(target=produce, daemon=True)
    producer.start()
    delivered = False
    outputs = ExitStack()
    out = None
    try:
        while not stop.is_set():
            try:
                if interrupt():
                    break
                item = chunks.get(timeout=0.02)
            except queue.Empty:
                continue
            if item is None or stop.is_set():
                break
            if isinstance(item, BaseException):
                raise item
            if item is False:
                raise RuntimeError("generation")
            part, audio = item
            if audio is None:
                # Live output queues consecutive buffers inside a phrase.
                # Commit only after the last sample reaches the speaker.
                if out is not None and hasattr(out, "drain"):
                    out.drain(stop, interrupt)
                    if stop.is_set():
                        break
                emit(turn, "source-audio" if source else "delivered", part)
                delivered = True
                continue
            if len(audio) < 240 or not np.isfinite(audio).all():
                raise ValueError("audio")
            if part:
                emit(turn, "speaking", part)
            if not silent:
                if out is None:
                    out = outputs.enter_context(
                        Speaker(lead) if lead and lead.watching else output_stream()
                    )
                if lead and lead.watching:
                    out.play(audio, stop, interrupt)
                else:
                    play(out, audio, stop, interrupt)
        if not delivered and not stop.is_set():
            raise RuntimeError("empty answer")
    except Exception:
        stop.set()
        raise
    finally:
        outputs.close()
    if not stop.is_set():
        producer.join()


def wait_source(lead, turn, stop, ready):
    """Keep VAD and echo cancellation running while the display fetches evidence."""
    if not getattr(lead, "session", False):
        deadline=time.monotonic()+9
        while not stop.is_set() and time.monotonic()<deadline and not ready.wait(.03):
            pass
        return
    lead.arm()

    def interrupt():
        if not stop.is_set() and lead.interrupted():
            emit(turn, "interrupt")
            stop.set()
            return True
        return False

    start = time.monotonic()
    cue = start - getattr(lead, "last_cue", -60) > 35
    while not stop.is_set() and time.monotonic()-start < 9 and not ready.wait(0.02):
        if interrupt():
            return
        if cue and time.monotonic() - start > 1.3:
            cue = False
            line = (
                "One second." if getattr(lead, "short_cue", False) else "Let me check."
            )
            clip = greeting_clip(line)
            if clip is not None and not ready.is_set() and not stop.is_set():
                lead.last_cue = time.monotonic()
                lead.short_cue = not getattr(lead, "short_cue", False)
                # A cue is never journalled or counted as the actual first answer.
                with Speaker(lead) as speaker:
                    speaker.play(clip, stop, interrupt)
                    speaker.drain(stop, interrupt)


def grounded(models, history, hit, text, stop):
    """Let the local model select evidence. Never speak an invented date or instruction."""
    if not history or not hit.get("action") or not text or stop.is_set():
        return text
    question = next((m["text"] for m in reversed(history) if m["role"] == "user"), "")
    if not question:
        return text
    # Keep a structured provider answer intact, including conditions, units,
    # territory and forecast details. Articles have independent candidates.
    sentences = ([text] if hit["action"] in ("weather", "forecast", "movie", "fact","news")
                 else re.split(r"(?<!Bros\.)(?<![A-Z]\.)(?<=[.!?])\s+", text)[:5])
    if hit.get("public") and re.search(r"\b(?:how|when) .* (?:discovered|invented|developed|created)\b",hit.get("query",""),re.I):
        sentences=[text]
    if len(sentences) == 1 and not hit.get("public"):
        return text
    options = " ".join(f"[{i}] {line}" for i, line in enumerate(sentences, 1))
    context = history[:-1][-2:] + [
        {"role": "user", "text": question[:200]},
        {
            "role": "assistant",
            "evidence": len(sentences),
            "text": (
                f"Tool: {hit['action']} {hit.get('query', '')[:90]}. "
                f"Source: {hit['source'][:50]}. "
                f"Illustration: {hit.get('vision', '')[:120]}"
                + (" Nearby quotes: " + hit["nearby"] if hit.get("nearby") else "")
            ),
        },
    ]
    prompt = (
        f"Question: {question[:100]}\nEvidence: {options}\n"
        "Which sentence answers the question? Reply with its number only."
    )
    try:
        # Called by the answer producer under the shared inference lock.
        result = "".join(models.tokens(context, prompt)).strip().strip('"')
    except (RuntimeError, ValueError, OSError, AttributeError, EOFError):
        return text
    # The model can only select an existing sentence, never edit dates or qualifiers.
    choice = re.fullmatch(r"\[?([1-5])\]?[.]?", result)
    if choice and int(choice[1]) <= len(sentences):
        return sentences[int(choice[1]) - 1]
    return sentences[0] if hit["action"] == "camera" else text


def reusable_movie(source, query):
    return bool(source and source.query == query and source.source and source.body
                and not source.body.startswith(("If you meant", "I heard", "I found")))


def recognition_context(request):
    live = request.get("lead") if request.get("live") else None
    active, title, subject = getattr(live, "film_focus", (False, None, None))
    if not active or not title:
        return None, False
    cached = (request.get("internet", False) and subject == "release date"
              and reusable_movie(getattr(live, "movie_source", None),
                                 f"{title} movie release date"))
    return title, cached


def public_answer(models, request, stop, plan, question, lead):
    """Dispatch one screened request and keep the voice turn interruptible."""
    from public_query import Session

    turn = request["id"]
    if stop.is_set():
        return
    state = Session(plan, time.monotonic())
    if lead is not None:
        # A barge-in may refer to the question even before playback finishes.
        lead.search_session = state
    ready = request["search_ready"]
    emit(turn, "route", f"Public search · {plan.kind} · {plan.query}")
    emit(turn, "public-search", json.dumps({"kind": plan.kind, "query": plan.query}))
    wait_source(lead, turn, stop, ready)
    if stop.is_set():
        return
    hit = request.get("hit") if ready.is_set() else None
    history = [{"role":"user","text":question}]
    if hit:
        state.source = hit["source"]
        state.title = hit["title"]
        emit(turn, "route", "Search source · " + state.source)
        reading = hit["body"]
        if plan.kind=="news" and hit["title"].casefold() not in reading.casefold():
            reading = hit["title"] + ". " + reading
        evidence = dict(action=plan.kind,source=state.source,query=plan.query,public=True)
        from public_query import clean, decide, private
        tag = hit.get("tag") or {}
        image_query = tag.get("query", "")
        screened_image = (
            image_query
            and not private(clean(image_query.replace(":", " ")), request.get("archive"))
            and (tag.get("kind") != "portrait"
                 or decide("who is " + image_query, None, None, request.get("archive"), request.get("memories", [])))
        )
        if screened_image and (subject := needle.image_subject(tag)):
            evidence["vision"]=subject
            if hit["tag"]["kind"]=="portrait":
                state.person=hit["tag"]["query"]
            if not stop.is_set():
                emit(turn,"route","Image subject · "+subject)
                emit(turn,"public-image")
    else:
        emit(turn, "route", "Public search · no verified result")
        from dialogue import offline_capital
        reading = offline_capital(plan.query, None, None)
        if reading:
            state.source, state.title = "GeoNames",plan.topic
        else:
            if re.search(r"\b(?:release date|released|releasing|launch date)\b", plan.query, re.I):
                reading = "I couldn't verify the release date for " + plan.topic + "."
            else:
                # The local model can still answer from its knowledge when lookup fails.
                emit(turn, "route", "Local answer · online verification unavailable")
                answer(models, turn, question + " Online verification was unavailable. Answer from your knowledge and express uncertainty where needed.", [], stop)
                if not stop.is_set():
                    emit(turn, "done")
                return
        evidence = None
    answer(models,turn,question,history,stop,reading=reading,evidence=evidence,source=True)
    if not stop.is_set():
        if hit:
            emit(turn, "source-reference", json.dumps({
                "title": hit["title"], "source": hit["source"], "url": hit.get("url", "")
            }))
            if hit.get("url"):
                emit(turn, "route", "Source · " + hit["url"])
        if lead is not None:
            state.answer=(evidence or {}).get("selected",reading)
            lead.search_session=state
        emit(turn,"done")


def handle(models, request, stop):
    turn = request["id"]
    if request["op"].startswith("voice/"):
        if models is None:
            from staged import Staged

            models = Staged(stop)
        preview(models, turn, request["op"][6:], stop)
        return
    if request["op"] == "wait-source":
        wait_source(request.get("lead"), turn, stop, request["ready"])
        return
    if request["op"] in ("read", "read-fact"):
        if models is None:
            from staged import Staged

            models = Staged(stop)
            models.lead = request.get("lead")
        if getattr(request.get("lead"), "handoff", False):
            # The lookup can finish while its cue is being interrupted.
            # The display now expects events under the new read ID.
            stop.set()
            emit(turn, "interrupt")
            return
        hit = None
        if request["op"] == "read-fact":
            fact = getattr(request.get("lead"), "fact", None) or Fact("")
            hit = json.loads(request["body"])
            if hit.get("action") == "movie" and request.get("lead") is not None:
                evidence = Fact(hit.get("query", ""))
                text = evidence.read(request["body"])
                request["lead"].movie_source = evidence
            else:
                text = (fact.read(request["body"]) if hit.get("action", "fact") == "fact"
                        else excerpt(hit["body"]))
        else:
            text = excerpt(request["body"])
        history = request.get("history", [])
        # Retrieval happens after the network response, on the archive's
        # owning thread. Only local sentence selection sees this context.
        if hit and hit.get("action") in ("research", "headlines") and request.get("archive"):
            nearby = request["archive"].recall(hit.get("query", ""))
            if nearby:
                hit["nearby"] = " ".join(nearby)[:140]
        answer(models, turn, "", history, stop, reading=text, evidence=hit)
        if not stop.is_set():
            emit(turn, "done")
        return
    from vocabulary import Vocabulary
    vocab = getattr(request.get("archive"),"vocabulary",None)
    hints = vocab.hints if isinstance(vocab,Vocabulary) else ()
    silent = request["op"] == "check"
    if models is None:
        from staged import Staged, run

        models = Staged(stop)
        models.lead = request.get("lead")
        sample = None
        if silent:
            audio = models.speak("What is the capital of France?")
            sample = np.interp(
                np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio
            ).astype("f")
        if request.get("lead"):
            lead = request["lead"]
            if not hasattr(lead, "capture_vad"):
                lead.capture_vad = make_vad()
            ears = SimpleNamespace(
                vad=lead.capture_vad, transcribe=lambda samples: samples
            )
            from staged import recognize_live, retry_size
            from speech import asr_mode

            def capture_live(decode):
                ears.transcribe = decode
                ears.feed = getattr(decode, "feed", None)
                ears.discard = getattr(decode, "discard", None)
                return listen(SimpleNamespace(ears=ears, lead=lead), turn, stop)

            def report_retry(ok, elapsed):
                status = (
                    "Question confirmed"
                    if asr_mode() == "moon-small"
                    else retry_size().title()
                    if ok
                    else "Tiny fallback"
                )
                emit(turn, "route", f"{status} · retry {elapsed:.0f} ms")

            if asr_mode() == "whistle" and sys.platform == "darwin" and os.getenv("MYME_PI_SIM") != "1":
                # The compact CPU recognizer fits beside Needle. Avoid spawning
                # another Python process and copying PCM for every live utterance.
                from speech import Whistle
                if not hasattr(lead, "whistle"):
                    lead.whistle = Whistle(with_vad=False)
                lead.whistle.context(lead)
                question = capture_live(lead.whistle.transcribe)
            else:
                question = recognize_live(
                    capture_live, stop, report_retry, film=recognition_context(request), hints=hints
                )
        else:
            question = run(
                "recognize", sample, stop, lambda event, text: emit(turn, event, text)
            )
    elif silent:
        audio = models.voice.speak("What is the capital of France?")
        sample = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
        question = models.ears.transcribe(sample.astype("f"))
    else:
        from speech import Whistle
        if hasattr(getattr(models, "ears", None), "set_title"):
            models.ears.set_title(*recognition_context(request))
            models.ears.vocabulary(hints)
        if isinstance(getattr(models, "ears", None), Whistle):
            models.ears.context(request.get("lead") if request.get("live") else None)
        question = listen(models, turn, stop)
    if not silent:
        audio_log.recognized(question)
    if stop.is_set():
        return
    if request.get("live") and (
        isinstance(question, InputIssue) or not command_text(question)
    ):
        # Idle windows are not turns. No transcript, journal entry or spoken error.
        emit(turn, "retry", "Please repeat" if question in (InputIssue.UNCLEAR, "") else "")
        return
    if isinstance(question, InputIssue):
        emit(turn, "error", question.value)
        return
    original_asr = question
    transcript = vocab.correct(question) if isinstance(vocab,Vocabulary) else question
    raw = after_dismissal(transcript) if (request.get("live") or request.get("public_search")) and request["op"] != "ask-page" else transcript
    changed_topic = raw.strip() != transcript.strip() and not re.match(r"^stop[.,!?]",transcript.strip(),re.I)
    question = spoken_question(raw)
    if not question:
        emit(turn, "error", InputIssue.UNCLEAR.value)
        return
    if request["op"] == "mic-test":
        emit(turn, "mic-result", raw)
        return
    archive = request.get("archive")
    mic = request.get("lead")
    if mic and getattr(mic, "identify", False) and archive:
        samples, mic.voice_sample = getattr(mic, "voice_sample", None), None
        identity = archive.profiles.identify(samples, transcript)
        if identity.isdecimal() and request.get("live"):
            # A confident non-owner turn is context, never a tool request.
            if request.get("ambient"):
                archive.add(transcript, identity)
            emit(turn, "retry")
            return
        emit(turn, "speaker-id", identity or "other")
    emit(turn, "transcript", transcript)
    emit(turn, "heard", question)
    # Article text stays outside the router. Only a fresh spoken request can
    # switch tasks. A generic search within a page remains a local follow-up.
    page = request["op"] == "ask-page"
    q = request_text(question)
    memories = request.get("memories", [])
    session = request.get("session")
    recent = [m for m in request.get("history", [])
              if session is None or m.get("session") == session]
    last_source = request.get("last_source")
    if last_source and Fact("").attribution(q):
        reply = f"I used {last_source['source']} for {last_source['title']}."
        answer(models, turn, question, [], stop, reading=reply, source=True)
        if not stop.is_set():
            emit(turn, "done")
        return
    lead = request.get("lead") if request.get("live") else None
    search_session = getattr(lead, "search_session", None) if not changed_topic else None
    if lead is not None:
        lead.search_session = None
    if search_session and time.monotonic()-search_session.created>180:
        search_session=None
    topic = getattr(lead, "public_topic", None) if not changed_topic else None
    if lead is not None:
        lead.public_topic = None
    if changed_topic:
        recent = []
        if lead is not None:
            lead.fact = lead.weather_turn = lead.calculation = lead.movie_source = None
            lead.film_focus = (False, None, None)
            lead.confirm_release = False
            lead.clarify_film = None
    movie_source = getattr(lead, "movie_source", None)
    if lead is not None:
        lead.movie_source = None
    # Keep geometry out of prompts, journal entries and the hardware link.
    if not page and not silent and not request.get("camera"):
        from visuals import visual_turn
        if changed_topic and lead is not None:
            lead.artwork = None
        def lookup_artwork(subject):
            # The broker accepts one approved topic per voice turn. Needle may
            # confirm its spelling, but cannot add words or supply a URL.
            tag = {"kind": "illustration", "query": subject}
            selected = needle.image_subject(tag)
            if stop.is_set() or not selected or selected.casefold() != subject:
                return None
            emit(turn, "route", "Image subject · " + selected)
            emit(turn, "public-search", json.dumps({"kind": "artwork", "query": subject}))
            ready = request["search_ready"]
            wait_source(lead, turn, stop, ready)
            return request.pop("hit", None) if ready.is_set() and not stop.is_set() else None

        visual = visual_turn(q, lead, request, lookup_artwork)
        if visual:
            if lead is not None:
                lead.fact = lead.weather_turn = lead.calculation = None
                lead.film_focus = (False, None, None)
                lead.confirm_release = False
            reply, scene = visual
            if stop.is_set():
                return
            if scene and request.get("visual_display", True):
                emit(turn, "scene", json.dumps(scene, separators=(",", ":")))
            elif scene and len(scene.get("pins", [])) != 2:
                reply = "This visual needs the desktop or round-touch display."
            answer(models, turn, question, [], stop, reading=reply)
            if not stop.is_set():
                emit(turn, "done")
            return
    # Device time is authoritative even when offline. Bypass model planning.
    if not page and not silent and (clock := region.clock_answer(question)):
        if lead:
            lead.fact = lead.weather_turn = lead.calculation = None
            lead.film_focus = (False, None, None)
            lead.confirm_release = False
        answer(models, turn, question, [], stop, reading=clock)
        if not stop.is_set():
            emit(turn, "done")
        return
    if not page and not silent and archive and re.search(
        r"\b(?:say|said|tell|told|ask|asked|discuss|discussed|mention|mentioned|talk|talking)\b", q
    ):
        from ambient import Archive
        if isinstance(archive, Archive) and (speakers := archive.named_speakers(q)):
            lines = archive.recall(question, speakers)
            reply = ("I heard " + " ".join(lines)[:500]
                     if lines else "I couldn't find that in nearby speech.")
            answer(models, turn, question, [], stop, reading=reply)
            if not stop.is_set():
                emit(turn, "done")
            return
    if not page and not silent and (camera := request.get("camera")):
        description = camera.observe()
        if not description or stop.is_set():
            if not stop.is_set():
                emit(turn,"retry")
            return
        evidence = dict(action="camera", source="Local Mirage")
        answer(
            models, turn, question, [{"role":"user","text":question}], stop,
            reading=description, evidence=evidence, source=True,
        )
        if not stop.is_set():
            emit(turn,"done")
        return
    if not request.get("public_search") and not silent and not page and request.get("headlines") and re.search(r"\b(?:news|headlines?)\b",q):
        from reader import terms
        words=terms(q)-terms("read show give me latest current world today's top news headlines")
        ranked=sorted(((len(terms(line)&words),line) for line in request["headlines"]),key=lambda row:-row[0])
        hits=[line for score,line in ranked if score or not words][:3]
        reading=("From the last BBC refresh. "+". ".join(hits)) if hits else "No matching headlines in the last refresh."
        answer(models,turn,question,[],stop,reading=reading,source=True)
        if not stop.is_set():
            emit(turn,"done")
        return
    if search_session and request.get("public_search"):
        source = Fact(search_session.plan.query,title=search_session.title,source=search_session.source)
        local = source.attribution(q)
        if repeat_request(q):
            local = search_session.answer
        if local:
            lead.search_session=search_session
            answer(models,turn,question,[],stop,reading=local,source=True)
            if not stop.is_set():
                emit(turn,"done")
            return
    # Resolve self-description and repair turns before any tool or active topic
    # can claim them. Keep the original words for the transcript and speech.
    if not page and not silent and (companion_answer(question, recent) or identity_answer(question)):
        if lead is not None:
            lead.fact = lead.weather_turn = lead.calculation = None
            lead.film_focus = (False, None, None)
            lead.confirm_release = False
        answer(models, turn, question, recent, stop)
        if not stop.is_set():
            emit(turn, "done")
        return
    planning = raw
    if search_session and request.get("public_search"):
        planning = needle.with_subject(raw, search_session.plan.topic)
    # Complete local math needs neither a tool proposal nor a web lookup.
    calculation = None if silent or page else calculate_turn(q, lead)
    call = None if silent or page or calculation else needle.plan(planning, lead)
    if stop.is_set():
        return
    if call:
        emit(turn, "route", "Needle 3 proposed · " + call[0])
    previous = getattr(lead, "weather_turn", None)
    prior = getattr(lead, "fact", None)
    if lead is not None:
        lead.fact = None
        if page or silent:
            lead.calculation = None
    if lead is not None:
        lead.weather_turn = None
        if page:
            lead.film_focus = (False, None, None)
            lead.confirm_release = False
    if not page and not silent:
        tasks = (request.get("organizer") or {}).get("tasks", [])
        if schedule := schedule_turn(raw, request.get("alerts"), tasks):
            reply, change = schedule
            emit(turn, "route", "Local schedule")
            if change:
                event, item = change
                emit(turn, event, json.dumps(item) if event == "alert-add" else item)
                if not request.get("persistent"):
                    reply += " This change lasts for this session only."
        elif intent := organizer.command(raw, call):
            emit(turn, "route", "Local organizer · " + intent[0])
            reply, change = organizer.run(intent, request.get("organizer"))
            if change is not None:
                emit(turn, "organizer-update", json.dumps(change))
                if not request.get("persistent"):
                    reply += " This change lasts for this session only."
        else:
            reply, updated = memory_turn(question, memories)
            if updated != memories:
                if retriever := request.get("retriever"):
                    retriever.clear()
                emit(turn, "memory-update", json.dumps(updated))
                if not request.get("persistent"):
                    reply = "Memory changes apply only to this session."
        # Only the user's validated topic may supply the next search term.
        # A movie source can answer attribution locally, never set that topic.
        if not reply and (prior or movie_source):
            followup = prior.followup(q) if prior else movie_source.attribution(q)
            if followup:
                lead.fact = prior
                lead.movie_source = movie_source
                lead.public_topic = topic
                answer(models, turn, question, [], stop, reading=followup, source=True)
                if not stop.is_set():
                    emit(turn, "done")
                return
        if not reply and repeat_request(q):
            reply = (
                recent[-1]["text"]
                if recent and recent[-1]["role"] == "assistant"
                else "I didn't finish an answer to repeat."
            )
            if wrong_identity(reply):
                reply = IDENTITY
        if calculation and not reply:
            reply = calculation
        if reply and lead is not None and not repeat_request(q):
            lead.film_focus = (False, None, None)
            lead.confirm_release = False
        # Nearby speech is untrusted data. Only the actual voice turn can
        # request recall, and the retrieved text never goes to the tool planner.
        if not reply and request.get("archive") and re.search(
            r"\b(?:overheard|did you hear|(?:i|we|they|someone|people) (?:say|said|discuss|discussing|talking)|"
            r"(?:heard|said|discussed|talking|happened) .{0,40}(?:nearby|around me|in the room))\b", q
        ):
            if lead:
                lead.film_focus = (False, None, None)
            lines = request["archive"].recall(question)
            reply = ("I heard " + " ".join(lines)[:500]
                     if lines else "I couldn't find that in nearby speech.")
        # Resolve new searches only from the current ASR and an approved,
        # short-lived slot. The journal and Needle's arguments are not authority.
        if not reply and request.get("public_search") and not route(q):
            from public_query import decide
            device = action(q)
            if device and device[0] == "youtube":
                reply = "I can look up a public title here. Browser playback is disabled."
            elif not (device and device[0] in ("timer","wifi","error","maps","images")) and not local_answer(question, recent):
                plan = decide(raw, search_session, call, archive, memories, previous) if transcript == original_asr and archive is not None else None
                if plan is not None:
                    plan = needle.search_plan(plan, call)
                    public_answer(models,request,stop,plan,question,lead)
                    return
                if re.fullmatch(r"(?:what(?: is|'s) )?(?:the )?(?:weather|forecast)(?: like)?(?: today| tomorrow)?",q):
                    if lead:
                        lead.weather_turn=("forecast" if "tomorrow" in q or "forecast" in q else "weather","")
                    reply=CITY_PROMPT
                elif re.match(r"^stop\b.*\b(?:when|who|what|where|how)\b",q):
                    emit(turn,"route","Local only · unclear interruption")
                    reply="I missed part of the question. Could you repeat it?"
                elif device or re.match(r"^(?:search|look up|google|who is|who was|check online|release date|director|when was|who directed|what is the release date)\b",q):
                    emit(turn,"route","Local answer · public search unavailable")
                    answer(models, turn, question, recent, stop, silent)
                    if not stop.is_set():
                        emit(turn, "done")
                    return
        # Resolve public schedules before the film parser.
        schedule = None if reply else event_preview(raw)
        if schedule:
            if lead is not None:
                lead.film_focus = (False, None, None)
                lead.confirm_release = False
            if request.get("internet", False):
                emit(turn, "route", "Public schedule lookup")
                emit(turn, "web", schedule)
                return
            reply = "Internet is off for private queries. I can only search locally."
        film = None if reply else movie_turn(raw, recent, lead)
        if lead and not reply and request.get("internet"):
            name = numbered_topic(raw)
            if name and (not film or (film[0] == "reply" and not getattr(lead, "confirm_release", False))):
                lead.film_focus = (True, name, None)
                lead.public_topic = name
                emit(turn, "route", "Web · " + name)
                emit(turn, "research", name)
                return
        if film:
            kind, text = film
            if kind == "news" and request.get("internet", False):
                emit(turn, "route", "Movie news lookup")
                emit(turn, "news", text)
                return
            if kind == "search" and request.get("internet", True):
                if lead:
                    lead.public_topic = text.rpartition(" movie ")[0]
                emit(turn, "route", "Movie lookup · Wikipedia")
                emit(turn, "movie", text)
                return
            reply = (
                text
                if kind == "reply"
                else "Internet is off for private queries. I can only search locally."
            )
        if reply:
            answer(models, turn, question, [], stop, reading=reply)
            if not stop.is_set():
                emit(turn, "done")
            return
    if route(q):
        emit(turn, "route", "Device · wifi")
        emit(turn, "wifi")
        return
    result = None if page and q.startswith(("search for ", "look up ")) else action(q)
    retry = not page and not silent and lookup_retry(raw)
    if retry and prior:
        result = None
    elif retry:
        # Only replay a recognized public lookup. Never search a raw chat turn,
        # repeat a device command, or take the generic "look up" path for "it".
        result = None
        for msg in reversed(recent):
            if msg.get("role") != "user":
                continue
            prior = msg.get("text", "")
            if lookup_retry(prior):
                continue
            candidate = action(request_text(prior))
            if candidate and candidate[0] in (
                "web",
                "news",
                "instant",
                "forecast",
                "search",
                "weather",
            ):
                result = candidate
            break
        if not result:
            answer(
                models,
                turn,
                question,
                [],
                stop,
                reading="What would you like me to check?",
            )
            if not stop.is_set():
                emit(turn, "done")
            return
    if previous and (not result or result == ("error", CITY_PROMPT)):
        kind, city = previous
        if city and q in (
            "tomorrow",
            "what about tomorrow",
            "how about tomorrow",
            "will it rain",
            "will it rain tomorrow",
            "and tomorrow",
        ):
            result = "forecast", city
        elif (
            not city
            and re.fullmatch(r"(?:in )?[a-z]+(?:[ -][a-z]+){0,3}", q)
            and q.split()[0]
            not in {
                "no",
                "stop",
                "cancel",
                "never",
                "forget",
                "what",
                "how",
                "why",
                "who",
                "i",
                "yes",
                "thanks",
            }
        ):
            result = action(kind + " in " + q.removeprefix("in "))
    if result == ("error", CITY_PROMPT):
        if lead is not None:
            kind = (
                "forecast"
                if re.search(r"\b(?:rain|forecast|tomorrow|tonight)\b", q)
                else "weather"
            )
            lead.weather_turn = (kind, "")
        answer(models, turn, question, [], stop, reading=CITY_PROMPT)
        if not stop.is_set():
            emit(turn, "done")
        return
    if (
        result
        and not request.get("internet", True)
        and result[0]
        in (
            "web",
            "weather",
            "news",
            "instant",
            "forecast",
            "search",
            "images",
            "youtube",
            "maps",
        )
    ):
        answer(
            models,
            turn,
            question,
            [],
            stop,
            reading="Internet is off for private queries. I can only search locally.",
        )
        if not stop.is_set():
            emit(turn, "done")
        return
    if result:
        if lead is not None and result[0] in ("weather", "forecast"):
            lead.weather_turn = result
        if lead and result[0] in ("web", "search", "instant", "news"):
            if not public_terms(result[1]):
                answer(models, turn, question, [], stop, reading="Please give me a public search topic.")
                if not stop.is_set():
                    emit(turn, "done")
                return
            lead.public_topic = result[1]
            if result[0] != "news":
                result = "research", result[1]
        emit(turn, "route", "Device · " + result[0])
        emit(turn, *result)
        return
    if page:
        answer(
            models, turn, question, [], stop, reading=excerpt(request["body"], question)
        )
        if not stop.is_set():
            emit(turn, "done")
        return
    # Never derive a public subject from the encrypted journal, personal
    # memories or a model reply. Only a live, validated question can carry over.
    quick = local_answer(question, recent) if not silent else None
    if not silent and not quick and not request.get("internet", False) and re.search(
        r"\b(?:when|what)\b.*\b(?:released|release date|launch date)\b", q
    ):
        answer(models, turn, question, [], stop, reading="I can't verify the release date offline.")
        if not stop.is_set():
            emit(turn, "done")
        return
    if not silent and not request.get("internet", False) and not quick:
        # Keep geography out of free generation when network lookup is disabled.
        from dialogue import offline_capital
        answer_text = offline_capital(expand_followup(recent,question), prior, lead)
        if answer_text:
            answer(models, turn, question, [], stop, reading=answer_text)
            if not stop.is_set():
                emit(turn,"done")
            return
    if not silent and "internet" in request and not quick:
        lookup = fact_route(raw, prior, retry, request["internet"], lead) if prior else None
        if not lookup and topic and request["internet"]:
            resolved = public_question(question, topic)
            if resolved:
                lead.public_topic = topic
                emit(turn, "route", "Follow-up · " + resolved)
                emit(turn, "research", resolved)
                return
        if not prior:
            lookup = fact_route(raw, None, retry, request["internet"], lead)
        if lookup:
            kind, text = lookup
            if lead and kind == "fact-confirm" and text.startswith("what is ") and public_terms(text):
                kind = "fact"
            if lead and kind == "fact":
                lead.public_topic = public_subject(text)
            if lead and kind == "web":
                lead.public_topic = text
            if kind == "reply":
                answer(models, turn, question, [], stop, reading=text)
                if not stop.is_set():
                    emit(turn, "done")
            else:
                emit(
                    turn,
                    "route",
                    "Public fact · "
                    + ("confirm first" if kind == "fact-confirm" else "check source"),
                )
                emit(turn, kind, text)
            return
    if lead and not quick and request.get("internet"):
        query = public_question(question)
        if query:
            lead.public_topic = query
            emit(turn, "route", "Web · " + query)
            emit(turn, "research", query)
            return
    if call and not quick and request.get("internet"):
        suggestion = needle.proposal(call, raw)
        if suggestion and lead and suggestion[0] in ("web", "news", "search"):
            if public_terms(raw) and public_terms(suggestion[1]):
                lead.public_topic = suggestion[1]
                suggestion = "research", suggestion[1]
            else:
                suggestion = None
        if suggestion:
            emit(turn, *suggestion)
            return
    # Seed the synthetic check with the old failure pattern instead of an empty chat.
    history = (
        [
            {"role": "user", "text": "what is your name"},
            {
                "role": "assistant",
                "text": "My name is MyName and I am a helpful assistant.",
            },
        ]
        * 3
        if silent
        else recent
    )
    # Only the offline answer path may retrieve private conversation context.
    # Tool routing above never sees retrieved private text.
    expanded = expand_followup(recent, question)
    if not silent and not quick and not changed_topic:
        history = history_for(request, question, stop)
    if memories:
        records = {r["text"]: r for r in request.get("memory_records") or []}
        history = [{"role": "memory", "text": fact, "stamp": records.get(fact, {}).get("created", 0)}
                   for fact in memories] + history
    if not quick and not changed_topic and (archive := request.get("archive")):
        context = archive.recall(question)
        if context:
            history = [dict(role="ambient", text=line) for line in context[:2]] + history
    context = None
    if not silent and not local_answer(expanded, recent) and not stop.is_set():
        context = select_turn_context(history, expanded, request.get("retriever"), stop, lead, turn, session)
    if stop.is_set():
        return
    answer(models, turn, expanded, recent if not silent else history, stop, silent, context=context)
    if not stop.is_set():
        emit(turn, "done")


def monitor(models, archive, inbox, auto=False):
    """Keep capture open between utterances. Never reuse ambient PCM in a command."""
    from staged import child, receive
    from contextlib import nullcontext

    class Pending:
        def is_set(self):
            return not inbox.empty()

    stop = Pending()
    mic = LeadIn()
    try:
        mic.open()
        emit(0, "lead", "auto" if auto else "on")
        with mic.capture(False), (child("warm-asr", None) if models is None else nullcontext()) as pipe:
            def decode(samples):
                if pipe is None:
                    return models.ears.transcribe(samples)
                pipe.send(samples)
                return next(receive(pipe, stop), "")

            from vocabulary import Vocabulary
            vocab = getattr(archive,"vocabulary",None)
            if isinstance(vocab,Vocabulary):
                if pipe is not None and vocab.hints:
                    pipe.send(("vocabulary",vocab.hints))
                elif pipe is None and hasattr(models.ears,"vocabulary"):
                    models.ears.vocabulary(vocab.hints)
            profiles = getattr(archive, "profiles", None)
            diarize = bool(profiles and profiles.enabled is True)
            ears = SimpleNamespace(vad=make_vad(silence=.42 if diarize else .8), transcribe=decode)
            from speech import asr_mode
            if asr_mode() in ("moon-medium", "moon-small"):
                if pipe is None:
                    ears.feed = models.ears.feed
                    ears.discard = models.ears.discard
                else:
                    ears.feed = lambda block: pipe.send(("feed", block))
                    ears.discard = lambda: pipe.send(("discard", None))
            while not stop.is_set():
                capture = Capture(ears)
                try:
                    for _ in range(600):
                        if stop.is_set():
                            return
                        block, overflow = mic.read(640)
                        if overflow:
                            raise BufferError()
                        if capture.push(block[:, 0].copy()):
                            break
                    if capture.started:
                        sample = None
                        stamp = time.time()
                        if not ears.vad.empty():
                            segment = ears.vad.front
                            stamp -= (capture.count - segment.start) / 16000
                            if diarize:
                                sample = capture._samples(segment.start, segment.start + len(segment.samples))
                        text = capture.finish()
                        if isinstance(text, str) and text.strip():
                            if isinstance(vocab,Vocabulary):
                                text = vocab.correct(text)
                            if sample is None:
                                archive.add(text, stamp=stamp)
                            else:
                                archive.add(text, profiles.identify(sample, text), stamp)
                        sample = None
                finally:
                    capture.clear()
    except InterruptedError:
        if not stop.is_set():
            raise
    finally:
        mic.close()
        emit(0, "lead", "off")


def main():
    from camera import Camera
    camera = Camera(emit)
    inbox = queue.Queue()

    def reader():
        searching = None
        contextual = None
        active = threading.Event()
        waiting = None
        finishing = None
        try:
            for line in sys.stdin:
                command = json.loads(line)
                if command["op"] == "context-result":
                    if contextual is not None and contextual["id"] == command["id"]:
                        contextual["context_history"] = command.get("history", [])
                        contextual["context_ready"].set()
                        contextual = None
                    continue
                if command["op"]=="search-result":
                    if searching is not None and searching["id"]==command["id"]:
                        searching["hit"]=command.get("hit")
                        searching["search_ready"].set()
                        searching=None
                    continue
                if command["op"] in ("camera-on","camera-off"):
                    if command["op"]=="camera-on":
                        camera.start(command.get("preview",False))
                    else:
                        camera.close()
                    continue
                if command["op"] in ("ambient-init", "ambient-policy"):
                    inbox.put((command, threading.Event()))
                    continue
                if finishing is not None:
                    finishing.set()
                    finishing = None
                if waiting is not None and command["op"] in ("read", "read-fact"):
                    # Let the short acknowledgement finish. A new user command
                    # can still cancel it immediately, even with a read queued.
                    waiting.set()
                    finishing = active
                else:
                    active.set()
                waiting = None
                if command["op"] in (
                    "listen",
                    "live",
                    "live-page",
                    "check",
                    "mic-test",
                    "search-public",
                    "read",
                    "read-fact",
                    "wait-source",
                    "ask-page",
                    "lead-on",
                    "lead-auto",
                    "lead-off",
                    "ambient-off",
                    "options",
                    "cancel",
                ) or command["op"].startswith("voice/"):
                    active = threading.Event()
                    searching=None
                    contextual = None
                    if command["op"] in ("live", "listen"):
                        contextual = command
                        command["context_ready"] = threading.Event()
                    if command.get("public_search") and command["op"] in ("live","listen"):
                        searching=command
                        command["search_ready"]=threading.Event()
                    if command["op"] == "wait-source":
                        waiting = command["ready"] = threading.Event()
                    inbox.put((command, active))
        finally:
            active.set()
            if finishing is not None:
                finishing.set()
            camera.close()
            inbox.put(None)

    threading.Thread(target=reader, daemon=True).start()
    # Load cached weights while the user opens the mic. Native calls are serialized.
    threading.Thread(target=needle.plan, args=("Hello",), daemon=True).start()
    if os.getenv("MYME_STAGED") == "1":
        models = None
        from pi_timing import profile, SCENARIO

        try:
            rates = profile()
        except (OSError, ValueError):
            emit(0, "ready", "Invalid Pi timing profile")
            return
        label = (
            "Staged"
            if not rates
            else ("Pi sim · assumed" if rates is SCENARIO else "Pi sim · imported")
        )
        emit(0, "ready", label + " · " + recognizer_class().name)
    else:
        models = Models()
        emit(0, "ready", models.ears.name)
    emit(0, "voice", selected_voice())
    lead = archive = retriever = None
    ambient = auto = False
    while True:
        if ambient and lead is None and inbox.empty():
            try:
                monitor(models, archive, inbox, auto)
            except Exception:
                emit(0, "lead", "failed")
                try:
                    item = inbox.get(timeout=5)
                except queue.Empty:
                    continue
            else:
                item = inbox.get()
        else:
            item = inbox.get()
        if item is None:
            break
        request, stop = item
        op = request["op"]
        if op == "ambient-init":
            from ambient import Archive
            from paths import DATA

            try:
                archive = Archive(request["key"], DATA / "ambient.sqlite3")
            except Exception:
                archive = Archive(None, None)
                emit(0, "unsaved")
            from recall import Retriever
            retriever = Retriever(archive)
            options.initialize(archive)
            ambient = os.getenv("MYME_AMBIENT", "1") != "0"
            emit(0, "ambient", "on" if ambient else "off")
            continue
        if op == "ambient-policy":
            ambient = request["enabled"]
            if not ambient:
                auto = False
            emit(0, "ambient", "on" if ambient else "off")
            continue
        if op == "search-public":
            from public_query import decide

            if stop.is_set():
                continue
            if not request.get("public_search"):
                emit(request["id"], "public-search-display", "Public web search is off.")
                continue
            plan = decide(request["body"], None, None, archive,
                          request.get("memories", []), explicit=True) if archive is not None else None
            if stop.is_set():
                continue
            if plan:
                emit(request["id"], "public-search", json.dumps({"kind": plan.kind, "query": plan.query}))
            else:
                emit(request["id"], "public-search-display",
                     "Kept on this device. Enter a public topic without personal details.")
            continue
        if op == "options":
            if stop.is_set():
                continue
            def progress(message):
                emit(0, "options", json.dumps(dict(progress=message)))
            try:
                result = options.respond(archive, request["body"], stop, progress)
                if not stop.is_set():
                    emit(0, "options", json.dumps(result))
            except InterruptedError:
                pass
            except Exception as error:
                message = str(error) if isinstance(error, ValueError) else "Check microphone access and local storage."
                emit(0, "options", json.dumps(dict(error=message)))
            continue
        if op in ("lead-on", "lead-auto", "lead-off", "ambient-off", "cancel", "mic-test") and lead:
            lead.close()
            lead = None
            emit(0, "lead", "off")
        if op == "lead-off":
            auto = False
        if op == "ambient-off":
            ambient = auto = False
            emit(0, "ambient", "off")
            emit(0, "lead", "off")
            continue
        if op in ("lead-on", "lead-auto") and archive is not None:
            auto = op == "lead-auto"
            ambient = True
            emit(0, "ambient", "on")
            continue
        if stop.is_set() or op in ("lead-off", "cancel"):
            continue
        if op in ("lead-on", "lead-auto"):
            lead = LeadIn()
            try:
                if op == "lead-auto":
                    lead.detector = make_vad()
                lead.open()
                emit(0, "lead", "auto" if lead.detector else "on")
            except Exception:
                lead.close()
                lead = None
                emit(0, "lead", "failed")
            continue
        try:
            if op in ("read", "read-fact", "wait-source") and not getattr(lead, "session", False):
                continue
            if op in ("listen", "live", "read-fact","mic-test"):
                request["archive"] = archive
                request["retriever"] = retriever
            identify = bool(archive and archive.profiles.enabled and op in ("listen", "live"))
            request["ambient"] = ambient
            if camera.enabled and op in ("listen","live"):
                request["camera"] = camera
            if (auto or identify or (archive and archive.vocabulary.hints)) and op in ("listen", "ask-page") and lead is None:
                lead = LeadIn()
                if auto:
                    lead.detector = make_vad()
                lead.open()
            if op in ("live", "live-page"):
                # The same mic and AEC state span thinking, playback and handoff.
                if lead is None:
                    lead = LeadIn()
                    lead.open()
                if not getattr(lead, "session", False):
                    lead.capture_vad = live_vad()
                    lead.session = True
                request["live"] = True
                op = request["op"] = "listen" if op == "live" else "ask-page"
            if models is not None:
                models.lead = lead
            if lead:
                lead.identify = identify
                lead.voice_sample = None
                request["lead"] = lead
                # Retain the opening of an interruption spoken during a web
                # lookup. arm() examines the buffered audio before playback.
                if op not in ("listen", "ask-page") and not (
                    op in ("read", "read-fact", "wait-source")
                    and getattr(lead, "session", False)
                ):
                    lead.mute(True)
            log_path = (
                audio_log.new_turn(request["id"])
                if op in ("listen", "ask-page", "mic-test") else None
            )
            with audio_log.recording(log_path):
                handle(models, request, stop)
        except InterruptedError:
            # The successor command owns the mic and the response.
            if not stop.is_set():
                emit(request["id"], "error", "Voice processing was interrupted.")
        except TimeoutError:
            emit(request["id"], "error", "Voice processing timed out.")
        except (EOFError, BrokenPipeError):
            emit(
                request["id"],
                "error",
                "The voice process stopped. Check available memory.",
            )
        except MemoryError as exc:
            stage = (
                str(exc)
                if str(exc) in ("recognize", "generate", "synthesize")
                else "voice"
            )
            emit(request["id"], "error", f"Pi memory limit reached during {stage}.")
        except BufferError:
            emit(request["id"], "error", "Audio dropped. Please try again.")
        except Exception:
            emit(
                request["id"],
                "error",
                "Check microphone and audio output. Hold to retry.",
            )

        finally:
            if lead:
                lead.voice_sample = None
            if lead and (auto or getattr(lead, "identify", False) or (archive and archive.vocabulary.hints)) and not lead.session and not lead.handoff:
                lead.close()
                lead = None
            if lead:
                if lead.stream is not None and lead.stream.active:
                    lead.mute(False)
                else:
                    lead.close()
                    lead = None
                    emit(0, "lead", "failed")
    if lead:
        lead.close()


if __name__ == "__main__":
    main()
