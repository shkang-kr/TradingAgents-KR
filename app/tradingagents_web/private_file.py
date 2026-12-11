# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import os
import secrets
import stat
from pathlib import Path
from typing import Any


class UnsafeFileError(RuntimeError):
    pass


def ensure_private_directory(path: Path) -> None:
    try:
        current = path.lstat()
    except FileNotFoundError:
        path.mkdir(parents=True, mode=0o700)
        current = path.lstat()
    if not stat.S_ISDIR(current.st_mode) or path.is_symlink():
        raise UnsafeFileError("state path is not a private directory")
    if hasattr(os, "getuid") and current.st_uid != os.getuid():
        raise UnsafeFileError("state directory has another owner")
    if os.name != "nt" and stat.S_IMODE(current.st_mode) != 0o700:
        path.chmod(0o700)


def _open_private(path: Path) -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        raise
    except OSError as error:
        raise UnsafeFileError("private file cannot be opened safely") from error
    details = os.fstat(descriptor)
    if not stat.S_ISREG(details.st_mode):
        os.close(descriptor)
        raise UnsafeFileError("private path is not a regular file")
    if hasattr(os, "getuid") and details.st_uid != os.getuid():
        os.close(descriptor)
        raise UnsafeFileError("private file has another owner")
    if os.name != "nt" and details.st_mode & 0o077:
        os.close(descriptor)
        raise UnsafeFileError("private file permissions are too broad")
    return descriptor


def read_private_json(path: Path) -> dict[str, Any] | None:
    try:
        descriptor = _open_private(path)
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "r", encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise UnsafeFileError("private file must contain a JSON object")
    return value


def write_private_json(path: Path, value: dict[str, Any]) -> None:
    ensure_private_directory(path.parent)
    if path.exists() or path.is_symlink():
        descriptor = _open_private(path)
        os.close(descriptor)
    temporary = path.parent / f".{secrets.token_hex(8)}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        payload = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
        os.write(descriptor, payload)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    try:
        os.replace(temporary, path)
        if os.name != "nt":
            path.chmod(0o600)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        except OSError:
            pass
        finally:
            os.close(directory)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
