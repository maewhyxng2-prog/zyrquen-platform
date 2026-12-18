"""Bubblewrap-backed Linux execution boundary for untrusted Python workloads.

This module deliberately builds a minimal root filesystem instead of bind-mounting
the host root. Only the Python runtime and required system libraries are exposed
read-only; the temporary workspace is the sole writable project mount.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Sequence


class BubblewrapUnavailable(RuntimeError):
    """Raised when hardened isolation cannot be established."""


def _add_parent_directories(argv: list[str], target: Path) -> None:
    missing: list[Path] = []
    parent = target.parent
    while parent != Path("/"):
        missing.append(parent)
        parent = parent.parent
    for directory in reversed(missing):
        argv.extend(["--dir", str(directory)])


def _add_readonly_mount(argv: list[str], source: Path, mounted: set[str]) -> None:
    resolved = source.resolve()
    target = str(resolved)
    if target in mounted or not resolved.exists():
        return
    if resolved.is_relative_to(Path("/usr")) and "/usr" in mounted:
        return
    _add_parent_directories(argv, resolved)
    argv.extend(["--ro-bind", target, target])
    mounted.add(target)


def build_bubblewrap_argv(command: Sequence[str], workspace: Path) -> list[str]:
    """Build a fail-closed bwrap argv with a minimal tmpfs root and no network."""
    if not sys.platform.startswith("linux"):
        raise BubblewrapUnavailable("HARDENED_MODE_REQUIRES_LINUX")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise BubblewrapUnavailable("BUBBLEWRAP_NOT_INSTALLED")

    ws = Path(workspace).resolve()
    if not ws.is_dir():
        raise BubblewrapUnavailable("WORKSPACE_NOT_FOUND")
    if not command or not all(isinstance(part, str) and part for part in command):
        raise ValueError("command must be a non-empty sequence of strings")

    # setup-python and other toolchains may expose sys.executable through a
    # symlink. The minimal root mounts resolved runtime paths, so execute the
    # same canonical path rather than the now-unmounted symlink spelling.
    normalized_command = list(command)
    executable_arg = Path(normalized_command[0])
    if executable_arg.is_absolute():
        try:
            normalized_command[0] = str(executable_arg.resolve(strict=True))
        except (FileNotFoundError, OSError):
            raise BubblewrapUnavailable("PYTHON_EXECUTABLE_NOT_FOUND_IN_HOST")

    argv = [
        bwrap,
        "--unshare-user",     # mandatory: do not silently continue without a user namespace
        "--unshare-ipc",
        "--unshare-pid",
        "--unshare-net",       # mandatory network namespace
        "--unshare-uts",
        "--die-with-parent",
        "--new-session",
        "--cap-drop", "ALL",
    ]
    mounted: set[str] = set()

    # Standard runtime tree. /usr includes /usr/bin, /usr/lib and common Python
    # installations on usr-merged Linux distributions.
    usr = Path("/usr")
    if usr.is_dir():
        argv.extend(["--dir", "/usr", "--ro-bind", "/usr", "/usr"])
        mounted.add("/usr")

    # Preserve the conventional top-level aliases on usr-merged systems.
    # Resolving /lib64 to /usr/lib64 and then skipping its bind mount is not
    # sufficient: ELF binaries still request the interpreter by its literal
    # path (for example /lib64/ld-linux-x86-64.so.2). Recreate the host symlink
    # inside the namespace so that this interpreter path remains resolvable.
    for raw in ("/lib", "/lib64", "/bin", "/sbin"):
        path = Path(raw)
        if not path.exists():
            continue
        if path.is_symlink():
            target = os.readlink(path)
            resolved = path.resolve()
            if resolved.is_relative_to(Path("/usr")) and "/usr" in mounted:
                argv.extend(["--symlink", target, raw])
                mounted.add(raw)
                continue
        _add_readonly_mount(argv, path, mounted)

    # Expose only the active Python installation when it lives outside /usr
    # (e.g. setup-python's toolcache); never expose its parent home/toolcache tree.
    for raw in (sys.prefix, sys.base_prefix):
        prefix = Path(raw).resolve()
        if prefix.exists() and not prefix.is_relative_to(Path("/usr")):
            _add_readonly_mount(argv, prefix, mounted)

    executable = Path(sys.executable).resolve(strict=True)
    if executable.exists() and not executable.is_relative_to(Path("/usr")):
        # Mount the executable's own directory explicitly. Some hosted Python
        # toolchains resolve sys.prefix through a different symlink root; relying
        # on the prefix mount alone can leave sys.executable absent in the jail.
        _add_readonly_mount(argv, executable.parent, mounted)
        # Re-bind the resolved interpreter file at its exact canonical path.
        # A directory bind can still leave the interpreter hidden when the
        # hosted toolcache uses nested symlink/mount layouts; the file bind
        # makes the exec target explicit inside the namespace.
        argv.extend(["--ro-bind", str(executable), str(executable)])

    # Keep /etc, home directories, credentials, sockets, Drive mounts and /var
    # absent from the new root. The dynamic loader uses its standard search paths.

    argv.extend([
        "--proc", "/proc",
        "--dev", "/dev",
        "--tmpfs", "/tmp",
        "--dir", "/workspace",
        "--bind", str(ws), "/workspace",
        "--chdir", "/workspace",
        "--clearenv",
        "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "HOME", "/tmp",
        "--setenv", "TMPDIR", "/tmp",
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--setenv", "PYTHONNOUSERSITE", "1",
        "--",
        *normalized_command,
    ])
    return argv


def bubblewrap_available() -> bool:
    """Return whether this host has a Linux Bubblewrap executable."""
    return sys.platform.startswith("linux") and shutil.which("bwrap") is not None
