"""Select a local chat checkpoint within the device's memory budget."""
import os
from paths import MODELS

SMALL = "qwen3.5-0.8b-q4_k_m.gguf"
DESKTOP = "qwen3-1.7b-q4_k_m.gguf"


def chat_model():
    # Staged runtimes include the 1 GB Pi. Never select the larger model there.
    if os.getenv("MYME_STAGED") != "1" and os.getenv("MYME_CHAT_MODEL") == "1.7b":
        return MODELS / DESKTOP
    return MODELS / SMALL


def chat_label():
    return "Qwen3 1.7B Q4_K_M" if chat_model().name == DESKTOP else "Qwen3.5 0.8B Q4_K_M"
