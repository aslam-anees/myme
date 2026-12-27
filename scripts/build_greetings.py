"""Generate only fixed MyMe greetings, with the same offline voices as live TTS."""

from pathlib import Path
import sys
import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "engine"))
from context import greeting_answer
from speech import Kitten, VOICES
from worker import local_answer, phrases
from threading import Event

if __name__ == "__main__":
    synth = Kitten()
    prompts = [
        "hello",
        "good morning",
        "good afternoon",
        "good evening",
        "how are you",
        "what's up",
    ]
    from profile_myme import EXAMPLES
    lines = [greeting_answer(q, []) for q in prompts]
    lines.extend([EXAMPLES,local_answer("Who are you? What can you do?", [])])
    lines.extend(["Let me check.", "One second."])
    lines.append(greeting_answer("hello", [{"role": "user"}]))
    history = [{"role": "assistant", "text": lines[0]}]
    lines.extend(greeting_answer(q, history) for q in ("good", "not great"))
    lines.extend(
        local_answer(q, [])
        for q in (
            "who are you",
            "who created you",
            "what is your name",
            "what can you do",
            "can you hear me",
            "what is my name",
            "are you muslim",
        )
    )
    lines = list(dict.fromkeys(line for line in lines if line))
    # Match the live token stream, which can split multi-sentence replies.
    chunks = [
        chunk
        for line in lines
        for chunk in phrases(iter(line), Event(), lambda _: None)
    ]
    lines = list(dict.fromkeys([*lines, *chunks]))
    bank = root / "engine" / "greetings.npz"
    clips = {}
    if bank.exists():
        with np.load(bank) as old:
            clips.update({key: old[key] for key in old.files if key.split("|", 1)[0] in VOICES})
    for name in VOICES:
        for text in lines:
            if name + "|" + text in clips:
                continue
            audio = synth.speak(text, name)
            clips[name + "|" + text] = np.rint(np.clip(audio, -1, 1) * 32767).astype(
                "<i2"
            )
    temp = bank.with_suffix(".new.npz")
    np.savez_compressed(temp, **clips)
    temp.replace(bank)
    print(f"Rendered {len(clips)} fixed greeting clips")
