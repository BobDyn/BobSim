"""Conservative CPU and memory budgets for local simulation workers."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import sys
import subprocess
import re

GIB = 1024**3


def available_memory() -> int | None:
    """Return currently available bytes, or None when the OS cannot report them."""
    try:
        if sys.platform.startswith('linux'):
            fields = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
            available = int(fields['MemAvailable'].split()[0]) * 1024
            # Containers may see host RAM while being constrained by cgroup v2.
            group = Path('/sys/fs/cgroup')
            limit = (group / 'memory.max').read_text().strip() if (group / 'memory.max').exists() else 'max'
            if limit != 'max':
                available = min(available, max(0, int(limit) - int((group / 'memory.current').read_text())))
            return available
        if sys.platform == 'darwin':
            output = subprocess.check_output(['/usr/bin/vm_stat'], text=True, timeout=1)
            page_size = int(re.search(r'page size of (\d+) bytes', output).group(1))
            pages = dict(re.findall(r'^(Pages [^:]+):\s+(\d+)\.', output, re.MULTILINE))
            return page_size * sum(int(pages.get(name, 0)) for name in
                                   ('Pages free', 'Pages inactive', 'Pages speculative'))
        if sys.platform == 'win32':
            class Memory(ctypes.Structure):
                _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong),
                            *[(name, ctypes.c_ulonglong) for name in
                              ('total', 'available', 'page_total', 'page_available', 'virtual',
                               'virtual_available', 'extended')]]
            memory = Memory()
            memory.length = ctypes.sizeof(memory)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
                return int(memory.available)
    except (OSError, ValueError, KeyError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def available_cpus() -> int:
    """Read the process CPU limit, including affinity and cgroup quotas."""
    cpus = (getattr(os, 'process_cpu_count', os.cpu_count)() or 1)
    try:
        cpus = min(cpus, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    try:
        quota, period = Path('/sys/fs/cgroup/cpu.max').read_text().split()
        if quota != 'max':
            cpus = min(cpus, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    return cpus


def reserved_cpus(cpus: int) -> int:
    """Return the CPU threads to keep free for interactive work.

    The default keeps two threads free, but never more than a quarter of the
    host. A 4-thread CI runner then runs 3 workers, not 2. Set
    ``BOBSIM_RESERVED_CPUS`` to choose the count, for example 0 on a CI runner.

    Parameters
    ----------
    cpus : int
        CPU threads available to this process.
    """
    configured = os.environ.get('BOBSIM_RESERVED_CPUS')
    if configured is not None and configured.strip():
        return max(0, int(configured))
    return min(2, cpus // 4)


def worker_budget(tasks: int, *, memory_per_worker: int = 1536 * 1024**2) -> dict:
    """Reserve CPU threads and 2 GiB for interactive work; cap nested pools.

    Parameters
    ----------
    tasks : int
        Independent work items currently available.
    memory_per_worker : int
        Conservative estimated peak working set per item, in bytes.
    """
    cpus = available_cpus()
    available = available_memory()
    memory_slots = max(1, (available - 2 * GIB) // memory_per_worker) if available is not None else 1
    cap = max(1, int(os.environ.get('BOBSIM_MAX_WORKERS', '8')))
    reserved = reserved_cpus(cpus)
    workers = max(1, min(tasks, max(1, cpus - reserved), memory_slots, cap))
    return {'workers': workers, 'cpu_threads': cpus, 'reserved_cpu_threads': reserved,
            'available_memory_bytes': available,
            'memory_per_worker_bytes': memory_per_worker, 'reserved_memory_bytes': 2 * GIB}
