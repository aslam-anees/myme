"""FUTO reference decoder with NumPy buffers and the native ExecuTorch runtime."""

import ctypes as c
import hashlib

import sys
from types import SimpleNamespace

import numpy as np


class Array(np.ndarray):
    def clone(self):
        return self.copy()

    def float(self):
        return self.astype(np.float32, copy=False)

    def numpy(self):
        return np.asarray(self)


def zeros(*args, dtype=np.float32):
    return np.zeros(args[0] if len(args) == 1 else args, dtype=dtype)


class Method:
    def __init__(self, lib, name):
        self.lib = lib
        self.name = name.encode()
        self.metadata = self

        def specs(out):
            buf = (c.c_int * 13)()
            count = lib.shape_et(self.name, out, -1, buf)
            if count < 0:
                raise ValueError(name)
            result = []
            for i in range(count):
                n = lib.shape_et(self.name, out, i, buf)
                if n < 0:
                    raise ValueError(name)
                result.append((tuple(buf[1 : n + 1]), buf[0]))
            return result

        self.inp = specs(0)
        self.out = specs(1)

    def num_inputs(self):
        return len(self.inp)

    def num_outputs(self):
        return len(self.out)

    def input_tensor_meta(self, i):
        return SimpleNamespace(
            sizes=lambda: self.inp[i][0], dtype=lambda: self.inp[i][1]
        )

    def output_tensor_meta(self, i):
        return SimpleNamespace(sizes=lambda: self.out[i][0])

    def execute(self, inputs):
        types = {4: np.int64, 5: np.float16, 6: np.float32}
        if len(inputs) != len(self.inp):
            raise ValueError(self.name)
        arr = [
            np.require(x, dtype=types[t], requirements=["C"]).reshape(s)
            for x, (s, t) in zip(inputs, self.inp)
        ]
        outputs = [np.empty(s, types[t]).view(Array) for s, t in self.out]
        arr += outputs
        ptr = (c.c_void_p * len(arr))(*(x.ctypes.data for x in arr))
        sizes = (c.c_size_t * len(arr))(*(x.nbytes for x in arr))
        status = self.lib.run_et(self.name, ptr, sizes)
        if status:
            raise RuntimeError((self.name, status))
        return outputs


def native(d, tier):
    source = d / "asr4all_executorch.py"
    code = source.read_bytes()
    if (
        hashlib.sha256(code).hexdigest()
        != "0918a4dd55806de15943112314c701527e818fc0a3628c4879ba709bbea997af"
    ):
        raise ValueError("Unexpected FUTO code")
    lib = c.CDLL(str(d / ("asr_et.dylib" if sys.platform == "darwin" else "asr_et.so")))
    if lib.configure_et() != 3 or lib.init_et(bytes(d / "asr_encoder.pte")):
        raise RuntimeError("ExecuTorch setup failed")
    methods = {}

    def get(name):
        if name not in methods:
            methods[name] = Method(lib, name)
        return methods[name]

    model = SimpleNamespace(load_method=get, metadata=get)
    shim = SimpleNamespace(
        int64=np.int64,
        long=np.int64,
        float16=np.float16,
        float32=np.float32,
        zeros=zeros,
        full=np.full,
        tensor=np.array,
        from_numpy=np.asarray,
    )
    # Only the pinned decoder runs here. Keep its array adapter local to the
    # decoder so other threads never observe a substitute torch module.
    namespace = {"__name__": "futo_et", "torch": shim}
    exec(
        compile(code.replace(b"\nimport torch\n", b"\n"), str(source), "exec"),
        namespace,
    )
    namespace["_runtime"] = lambda: SimpleNamespace(
        get=lambda: SimpleNamespace(load_program=lambda path: model)
    )
    engine = namespace["Engine"](d)
    engine.set_tier(tier)
    return engine
