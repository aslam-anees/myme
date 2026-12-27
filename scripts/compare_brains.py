"""Run with the private Python environment and one GGUF path per process on macOS."""

from bench_model import load_model
import sys
import time
import resource
import statistics

m = load_model(
    model_path=sys.argv[1],
    n_ctx=768,
    n_batch=64,
    n_threads=3,
    n_gpu_layers=0,
    verbose=False,
    seed=17,
)
print(m.metadata.get("general.name"), m.chat_format)
t = []
for q in [
    "What are you doing?",
    "Where are we currently?",
    "What is the capital of India?",
    "How many days are there in a leap year?",
    "Which is larger, 9.9 or 9.11?",
    "How many legs do three spiders have?",
    "What did I have for breakfast?",
    "What gas do plants absorb during photosynthesis?",
    "What is the opposite of fragile?",
    "What comes next in 2, 4, 8, 16?",
]:
    m.reset()
    start = time.perf_counter()
    x = m.create_chat_completion(
        messages=[
            dict(
                role="system",
                content="Answer the question directly, in one short sentence.",
            ),
            dict(role="user", content=q),
        ],
        max_tokens=48,
        temperature=0,
        repeat_penalty=1.08,
    )["choices"][0]["message"]["content"]
    t.append(round(1000 * (time.perf_counter() - start)))
    print(t[-1], x[:140], flush=True)
print(
    "median",
    statistics.median(t),
    "peak MiB",
    round(resource.getrusage(0).ru_maxrss / 2**20),
)
