"""CPU inference for the Haidass 2.0 146M checkpoint."""

import ctypes as C
import hashlib
import math
import json
import mmap
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from paths import DATA, MODELS
from profile_myme import MODEL_LABEL, identity_answer, voice_prompt


def build():
    DATA.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).with_name("haidass_native.cpp")
    suffix = {"darwin": ".dylib", "win32": ".dll"}.get(sys.platform, ".so")
    revision = hashlib.sha256(src.read_bytes() + b"strict-fp-v1").hexdigest()[:16]
    lib = DATA / f"haidass-{revision}{suffix}"
    if not lib.exists():
        tmp = lib.with_name(f"haidass-{revision}-{os.getpid()}{suffix}")
        if sys.platform == "win32":
            compiler = (
                shutil.which("cl") or shutil.which("clang++") or shutil.which("g++")
            )
            if not compiler:
                raise RuntimeError("A C++ compiler is required to build Haidass")
            if Path(compiler).stem.lower() == "cl":
                cmd = [
                    compiler,
                    "/nologo",
                    "/O2",
                    "/EHsc",
                    "/std:c++17",
                    "/LD",
                    str(src),
                    "/Fe:" + str(tmp),
                    "/Fo:" + str(DATA / "haidass_native.obj"),
                ]
            else:
                cmd = [
                    compiler,
                    "-O3",
                    "-std=c++17",
                    "-shared",
                    "-ffp-contract=off",
                    str(src),
                    "-o",
                    str(tmp),
                ]
        else:
            cmd = [
                "c++",
                "-O3",
                "-std=c++17",
                "-shared",
                "-fPIC",
                "-ffp-contract=off",
                str(src),
                "-o",
                str(tmp),
            ]
        subprocess.run(cmd, check=True, cwd=DATA, stdout=sys.stderr)
        os.replace(tmp, lib)
    return lib


class Layer(C.Structure):
    _fields_ = [
        (n, C.c_void_p)
        for n in (
            "in_",
            "post",
            "canon",
            "kn",
            "on",
            "qn",
            "qkv",
            "mix",
            "gate",
            "gu",
            "down",
        )
    ]


class MyMe:
    """Voice inference profile over the unmodified Haidass BF16 tensors."""

    name = MODEL_LABEL

    def __init__(self):
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(MODELS / "haidass2-tokenizer.json"))
        self.lib = C.CDLL(str(build()))
        self.lib.hd_new.argtypes = [C.POINTER(Layer)] + [C.c_void_p] * 8 + [C.c_int]
        self.lib.hd_new.restype = C.c_void_p
        self.lib.hd_free.argtypes = [C.c_void_p]
        self.lib.hd_reset.argtypes = [C.c_void_p]
        self.lib.hd_step.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int]
        self.lib.hd_bind.argtypes = [C.c_void_p] + self.lib.hd_new.argtypes[:-1]
        self.lib.hd_bind.restype = None
        self.weights = open(MODELS / "haidass2-model.safetensors", "rb")
        self.state = None
        self.map_weights()
        self.last_prompt_tokens = 0

    def release_weights(self):
        self.lib.hd_bind(self.state, None, *([None] * 8))
        self.mm.close()

    def map_weights(self):
        self.mm = mmap.mmap(self.weights.fileno(), 0, access=mmap.ACCESS_COPY)
        self.base = C.addressof(C.c_char.from_buffer(self.mm))
        size = struct.unpack_from("<Q", self.mm)[0]
        self.meta = json.loads(self.mm[8 : 8 + size])
        shapes = {
            "embed_tokens.weight": [36864, 512],
            "ngram.table": [234376, 64],
            "ngram.proj": [512, 64],
            "norm.weight": [512],
            "ngram.bigram_keys": [210938],
            "ngram.bigram_rows": [210938],
            "ngram.trigram_keys": [23437],
            "ngram.trigram_rows": [23437],
            "input_layernorm.weight": [512],
            "post_attention_layernorm.weight": [512],
            "self_attn.canon": [1536, 3],
            "self_attn.k_norm.weight": [64],
            "self_attn.o_proj.weight": [512, 512],
            "self_attn.q_norm.weight": [64],
            "self_attn.qkv_proj.weight": [1536, 512],
            "self_attn.value_mix": [2],
            "self_attn.w_gate.weight": [8, 512],
            "mlp.gate_up_proj.weight": [3328, 512],
            "mlp.down_proj.weight": [512, 1664],
        }

        def ptr(name):
            entry = self.meta["model." + name]
            dtype = "I64" if name.endswith(("_keys", "_rows")) else "BF16"
            width = 8 if dtype == "I64" else 2
            start, end = entry["data_offsets"]
            shape = shapes[
                name.split(".", 2)[2] if name.startswith("layers.") else name
            ]
            if (
                entry["dtype"] != dtype
                or entry["shape"] != shape
                or start < 0
                or end < start
                or end - start != math.prod(entry["shape"]) * width
                or 8 + size + end > len(self.mm)
            ):
                raise ValueError("Invalid Haidass tensor: " + name)
            return self.base + 8 + size + start

        layers = []
        for i in range(31):
            p = f"layers.{i}."
            names = [
                "input_layernorm.weight",
                "post_attention_layernorm.weight",
                "self_attn.canon",
                "self_attn.k_norm.weight",
                "self_attn.o_proj.weight",
                "self_attn.q_norm.weight",
                "self_attn.qkv_proj.weight",
                "self_attn.value_mix" if i else "self_attn.canon",
                "self_attn.w_gate.weight",
                "mlp.gate_up_proj.weight",
                "mlp.down_proj.weight",
            ]
            layers.append(Layer(*(ptr(p + n) for n in names)))
        self.layers = (Layer * 31)(*layers)
        args = [
            ptr(n)
            for n in (
                "embed_tokens.weight",
                "ngram.table",
                "ngram.proj",
                "norm.weight",
                "ngram.bigram_keys",
                "ngram.bigram_rows",
                "ngram.trigram_keys",
                "ngram.trigram_rows",
            )
        ]
        if self.state:
            self.lib.hd_bind(self.state, self.layers, *args)
            return
        self.state = self.lib.hd_new(self.layers, *args, 768)
        if not self.state:
            raise MemoryError("generate")

    def __del__(self):
        if getattr(self, "state", None):
            self.lib.hd_free(self.state)
            self.state = None
        if getattr(self, "weights", None):
            self.weights.close()

    def generate(self, history, question, stop=None, *, choices=0):
        if not choices:
            if stop is not None and stop.is_set():
                return
            if identity := identity_answer(question):
                self.last_prompt_tokens = 0
                yield identity
                return
            question = voice_prompt(question)
        # The shipped tokenizer maps the digits 1..5 to consecutive IDs 17..21.
        if choices:
            if not 2 <= choices <= 5 or any(
                self.tok.token_to_id(str(i)) != 16 + i for i in range(1, choices + 1)
            ):
                raise ValueError("Invalid evidence choices or tokenizer")

        def enc(s):
            return self.tok.encode(s, add_special_tokens=False).ids

        turns = []
        for item in history:
            role = item.get("role", "")
            if role in ("user", "assistant"):
                turns.append(
                    enc("<|im_start|>" + role + "\n" + item.get("text", ""))
                    + [36801, 199]
                )
        ids = (
            enc("<|im_start|>user\n" + question)
            + [36801, 199]
            + enc("<|im_start|>assistant\n")
        )
        while len(turns) >= 2 and len(ids) + len(turns[-2]) + len(turns[-1]) <= 680:
            ids = turns[-2] + turns[-1] + ids
            del turns[-2:]
        # A private memory can precede complete user/assistant pairs.
        if len(turns) == 1 and len(ids) + len(turns[0]) <= 680:
            ids = turns[0] + ids
        if len(ids) > 680:
            raise ValueError("Question exceeds the voice context limit")
        self.last_prompt_tokens = len(ids)
        self.lib.hd_reset(self.state)
        last = before = -1
        nxt = 0
        for i, tok in enumerate(ids):
            if stop is not None and stop.is_set():
                return
            nxt = self.lib.hd_step(
                self.state,
                tok,
                last,
                before,
                (choices or 1) if i == len(ids) - 1 else 0,
            )
            before, last = last, tok
        if choices:
            if 17 <= nxt <= 16 + choices:
                yield str(nxt - 16)
            return
        output = []
        emitted = ""
        for _ in range(80):
            if nxt < 0:
                raise ValueError("Invalid Haidass inference state")
            if nxt in (0, 36801) or (stop is not None and stop.is_set()):
                break
            output.append(nxt)
            decoded = self.tok.decode(output, skip_special_tokens=True)
            # Hold incomplete UTF-8 sequences until the next token.
            if not decoded.endswith("\ufffd") and decoded.startswith(emitted):
                chunk = decoded[len(emitted) :]
                emitted = decoded
                if chunk:
                    yield chunk
            nxt2 = self.lib.hd_step(self.state, nxt, last, before, 1)
            before, last = last, nxt
            nxt = nxt2
