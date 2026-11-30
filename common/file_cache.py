"""Bounded file digests for UI inspection of unchanged local artifacts."""
from functools import lru_cache
import hashlib
from pathlib import Path

FileStamp = tuple[int, int, int, int, int, int]


def file_stamp(path: Path) -> FileStamp:
    """Identify replacement, content, permission and timestamp changes."""
    stat = path.stat()
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_mode)


@lru_cache(maxsize=512)
def _digest(path: Path, stamp: FileStamp) -> str:
    value = hashlib.sha256(path.read_bytes()).hexdigest()
    if file_stamp(path) != stamp:
        raise OSError(f'File changed during inspection: {path}')
    return value


def inspection_sha256(path: Path) -> str:
    """Reuse a UI digest only while the file's full stat signature is unchanged.

    Parameters
    ----------
    path : Path
        File to inspect. Execution validation should hash bytes directly.

    Returns
    -------
    str
        SHA-256 of the stable file contents. No file contents are retained.
    """
    return _digest(path, file_stamp(path))
