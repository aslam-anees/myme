"""Offline CPU comparison of SmolLM2 xLAM and the MyMe router. No actions run."""

import json
import os
from pathlib import Path
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from actions import action
from paths import MODELS

CASES = [
    ("weather in London", ("weather", "London")),
    ("will it rain in Paris tomorrow", ("forecast", "Paris")),
    ("set a timer for five minutes", ("timer", "300")),
    ("cancel my timer", ("timer", "cancel")),
    ("find images of cats", ("images", "cats")),
    ("search for news about robotics", ("news", "robotics")),
    ("search for cats on the internet", ("web", "cats")),
    ("do not set a timer for five minutes", None),
    ("what about Paris", None),
    ("play jazz on youtube", ("youtube", "jazz")),
]
TOOLS = [
    {
        "name": k,
        "description": d,
        "parameters": {"query": {"type": "str", "description": p}},
    }
    for k, d, p in [
        ("weather", "Get current weather", "City"),
        ("forecast", "Get three day weather forecast", "City"),
        ("timer", "Set or cancel a timer", "Seconds or cancel"),
        ("images", "Search for images", "Search terms"),
        ("news", "Search news", "Search terms"),
        ("web", "Search the web", "Search terms"),
        ("youtube", "Search YouTube", "Search terms"),
    ]
]


def main():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(4)
    path = MODELS / "smollm2-xlam"
    tok = AutoTokenizer.from_pretrained(
        path, local_files_only=True, trust_remote_code=False
    )
    model = AutoModelForCausalLM.from_pretrained(
        path, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()
    system = "You are a function-calling assistant. Available tools:\n" + json.dumps(
        TOOLS
    )
    system += "\nReturn an empty list if no tool is requested."
    good = router_good = 0
    for question, expected in CASES:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ]
        inputs = tok.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt", return_dict=True
        )
        start = time.monotonic()
        with torch.inference_mode():
            out = model.generate(
                **inputs,
                max_new_tokens=96,
                do_sample=False,
                pad_token_id=tok.eos_token_id,
            )
        raw = tok.decode(
            out[0, inputs["input_ids"].shape[1] :], skip_special_tokens=True
        )
        try:
            calls = json.loads(raw)
            actual = (
                None
                if calls == []
                else (calls[0]["name"], str(calls[0]["arguments"]["query"]))
                if len(calls) == 1
                else "multiple"
            )
        except (ValueError, KeyError, TypeError, IndexError):
            actual = "invalid"
        routed = action(question.lower())

        def norm(value):
            return (
                tuple(str(v).lower() for v in value)
                if isinstance(value, tuple)
                else value
            )

        good += norm(actual) == norm(expected)
        router_good += norm(routed) == norm(expected)
        print(
            json.dumps(
                {
                    "question": question,
                    "expected": expected,
                    "model": actual,
                    "router": routed,
                    "seconds": round(time.monotonic() - start, 2),
                    "raw": raw[:500],
                }
            ),
            flush=True,
        )
    print(
        json.dumps(
            {"model_correct": good, "router_correct": router_good, "total": len(CASES)}
        )
    )


if __name__ == "__main__":
    main()
