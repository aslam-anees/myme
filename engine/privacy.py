"""Install the Linux worker's network restrictions before any model threads start."""


def restrict_linux():
    import ctypes as c
    import errno
    import socket

    # Allow Unix domain sockets for local audio and multiprocessing. Deny new
    # network sockets and io_uring. Children inherit this filter across exec.
    lib = c.CDLL("libseccomp.so.2")

    class Comparison(c.Structure):
        _fields_ = [
            ("arg", c.c_uint),
            ("op", c.c_int),
            ("a", c.c_uint64),
            ("b", c.c_uint64),
        ]

    lib.seccomp_init.argtypes = [c.c_uint32]
    lib.seccomp_init.restype = c.c_void_p
    lib.seccomp_rule_add_array.argtypes = [
        c.c_void_p,
        c.c_uint32,
        c.c_int,
        c.c_uint,
        c.POINTER(Comparison),
    ]
    lib.seccomp_load.argtypes = [c.c_void_p]
    lib.seccomp_release.argtypes = [c.c_void_p]
    ctx = lib.seccomp_init(0x7FFF0000)
    if not ctx:
        raise RuntimeError("Cannot initialize network isolation")
    try:
        for name in (b"socket", b"socketpair", b"io_uring_setup"):
            nr = lib.seccomp_syscall_resolve_name(name)
            rule = (
                Comparison(0, 1, socket.AF_UNIX, 0)
                if name.startswith(b"socket")
                else None
            )
            if (
                nr < 0
                or lib.seccomp_rule_add_array(
                    ctx,
                    0x50000 | errno.EPERM,
                    nr,
                    int(rule is not None),
                    c.byref(rule) if rule else None,
                )
                != 0
            ):
                raise RuntimeError("Cannot restrict sockets")
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("Cannot load network restrictions")
    finally:
        lib.seccomp_release(ctx)
