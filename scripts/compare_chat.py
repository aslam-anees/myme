"""Run each profile in a fresh private Python process. No voice, vault or network."""

import os
from pathlib import Path
import re
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from staged import peak_mib
from voice import Brain
from worker import local_answer

CASES = [
    ("What is the capital of India?", r"new delhi"),
    ("What is the capital of France?", r"paris"),
    (
        "What gas do plants absorb during photosynthesis?",
        r"^(?!.*absorb oxygen).*(?:carbon dioxide|co2)",
    ),
    ("How many days are there in a leap year?", r"^(?!.*367).*366"),
    ("How many legs do three spiders have?", r"24|twenty.four"),
    (
        "Which is larger, 9.9 or 9.11?",
        r"^9\.9(?:\s+is (?:the )?(?:larger|greater|bigger)|[.!]?$)",
    ),
    ("I finally caught the bus without running!", None),
    ("My shoes are soaked. How can I dry them overnight?", None),
    ("Oh good, another meeting that could have been an email.", None),
    ("I feel nervous about my first day at work.", None),
]


def check_legacy(filename, f32_keys=True):
    """Probe published Qwen3 GGUFs without treating invalid logits as replies."""
    import numpy as np
    from llama_cpp import Llama, GGML_TYPE_F32, GGML_TYPE_F16
    from paths import MODELS

    llm = Llama(
        model_path=str(MODELS / filename),
        n_ctx=768,
        n_threads=3,
        n_batch=64,
        n_threads_batch=3,
        n_gpu_layers=0,
        offload_kqv=False,
        op_offload=False,
        type_k=GGML_TYPE_F32 if f32_keys else GGML_TYPE_F16,
        logits_all=True,
        verbose=False,
    )
    for question, _ in CASES:
        text = f"<|im_start|>user\n{question}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        ids = llm.tokenize(text.encode(), add_bos=False, special=True)
        llm.reset()
        llm.eval(ids)
        scores = llm.scores[len(ids) - 1]
        if not np.isfinite(scores).all():
            print(
                filename,
                question,
                "invalid logits",
                np.count_nonzero(~np.isfinite(scores)),
                "/",
                len(scores),
            )
            continue
        print(
            filename,
            question,
            llm(ids, max_tokens=80, temperature=0)["choices"][0]["text"],
        )


def main(profile):
    if profile in ("haidass.gguf", "haidass-q8.gguf"):
        return check_legacy(profile, "--f16-keys" not in sys.argv)
    if profile not in ("auto", "haidass"):
        raise ValueError("Expected auto or haidass")
    os.environ.pop("MYME_PI_SIM", None)
    brain = Brain()
    first, total = [], []
    matches = 0
    for question, pattern in CASES:
        start = time.perf_counter()
        local = local_answer(question, []) if profile == "auto" else None
        chunks = iter([local]) if local else brain.tokens([], question)
        answer = next(chunks, "")
        first.append(round(1000 * (time.perf_counter() - start)))
        answer += "".join(chunks)
        total.append(round(1000 * (time.perf_counter() - start)))
        matches += int(bool(pattern and re.search(pattern, answer, re.I)))
        print(
            "local" if local else "haidass",
            first[-1],
            total[-1],
            question,
            "=>",
            answer,
            flush=True,
        )
    print(
        profile,
        "fact matches",
        matches,
        "/ 6",
        "median first chunk / total ms",
        statistics.median(first),
        statistics.median(total),
        "peak MiB",
        peak_mib(),
    )


if __name__ == "__main__":
    main(sys.argv[1])
