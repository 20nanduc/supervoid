"""Resource limits for the fixed offline child, installed before workflow import."""
import ctypes
import os
import sys

CPU_SECONDS = 2
MEMORY_BYTES = 128*1024*1024
FILE_BYTES = 1024*1024
OUTPUT_BYTES = 4096


def profile():
    return dict(cpu_seconds=CPU_SECONDS,memory_bytes=MEMORY_BYTES,database_bytes=FILE_BYTES,
                processes=1,network=False,platform=sys.platform)


def _linux():
    import resource
    for kind,maximum in ((resource.RLIMIT_CPU,CPU_SECONDS),(resource.RLIMIT_AS,MEMORY_BYTES),
                          (resource.RLIMIT_FSIZE,FILE_BYTES),(resource.RLIMIT_NOFILE,32),
                          (resource.RLIMIT_CORE,0)):
        hard = resource.getrlimit(kind)[1]
        cap = maximum if hard==resource.RLIM_INFINITY else min(maximum,hard)
        resource.setrlimit(kind,(cap,cap))
        if resource.getrlimit(kind)!=(cap,cap):
            raise PermissionError("worker limit unavailable")

    # No inherited sockets or extra descriptors. Prevent new sockets, children,
    # threads and program replacement even if the worker stalls or is orphaned.
    import errno
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_load.argtypes = lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.restype = None
    ctx = lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise PermissionError("worker filter unavailable")
    try:
        for name in (b"socket",b"socketpair",b"connect",b"clone",b"clone3",b"fork",b"vfork",
                     b"execve",b"execveat",b"io_uring_setup"):
            number = lib.seccomp_syscall_resolve_name(name)
            if number==-1 or lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,number,0):
                raise PermissionError("worker filter unavailable")
        if lib.seccomp_load(ctx):
            raise PermissionError("worker filter unavailable")
    finally:
        lib.seccomp_release(ctx)


def _windows():
    # Job belongs only to this process. The kernel closes it at worker exit.
    from ctypes import wintypes as w
    class Basic(ctypes.Structure):
        _fields_ = [("cpu",ctypes.c_int64),("total",ctypes.c_int64),("flags",w.DWORD),
                    ("low",ctypes.c_size_t),("high",ctypes.c_size_t),("count",w.DWORD),
                    ("affinity",ctypes.c_size_t),("priority",w.DWORD),("schedule",w.DWORD)]
    class Extended(ctypes.Structure):
        _fields_ = [("basic",Basic),("io",ctypes.c_uint64*6),("memory",ctypes.c_size_t),
                    ("rest",ctypes.c_size_t*3)]
    api = ctypes.WinDLL("kernel32",use_last_error=True)
    api.CreateJobObjectW.restype = api.GetCurrentProcess.restype = w.HANDLE
    api.SetInformationJobObject.argtypes = [w.HANDLE,w.DWORD,w.LPVOID,w.DWORD]
    api.AssignProcessToJobObject.argtypes = [w.HANDLE,w.HANDLE]
    job = api.CreateJobObjectW(None,None)
    limits = Extended()
    limits.basic.flags = 0x2|0x8|0x100  # process time, active process count, process memory
    limits.basic.cpu,limits.basic.count,limits.memory = CPU_SECONDS*10_000_000,1,MEMORY_BYTES
    if not job or not api.SetInformationJobObject(job,9,ctypes.byref(limits),ctypes.sizeof(limits)) \
            or not api.AssignProcessToJobObject(job,api.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())


def enforce():
    if sys.platform=="linux":
        _linux()
    elif os.name=="nt":
        _windows()
    else:
        raise PermissionError("unsupported worker host")

    # Additional guard on the fixed Python surface. This is not a general sandbox.
    def deny(event,args):
        if event.startswith(("socket.","subprocess.","os.exec","os.spawn","os.fork","os.system")):
            raise PermissionError("offline single-process worker")
    sys.addaudithook(deny)
