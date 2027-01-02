#!/usr/bin/env python3
"""Real PTY bridge for ZYRQUEN live terminal.

Reads one JSON config line on stdin:
  {"command": "...", "cwd": "...", "cols": 80, "rows": 24, "cwdFile": "/tmp/..."}

Runs /bin/bash in a real pseudo-terminal (stdout+stdin on PTY slave so isatty()
and TIOCSWINSZ resize work natively; stderr on a separate OS pipe so stderr
streams distinctly). Emits NDJSON frames on stdout:
  {"t": "out", "d": "<base64>"}
  {"t": "err", "d": "<base64>"}
  {"t": "exit", "code": <int|null>, "signal": <int|null>}

Accepts control NDJSON lines on stdin while running:
  {"t": "resize", "cols": <int>, "rows": <int>}
  {"t": "signal", "name": "SIGINT"|"SIGTERM"|"SIGKILL"}
  {"t": "input", "d": "<base64>"}
"""

import base64
import errno
import fcntl
import json
import os
import pty
import selectors
import signal
import struct
import subprocess
import sys
import termios


def emit(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def set_winsize(fd, cols, rows):
    cols = max(20, min(500, int(cols)))
    rows = max(5, min(200, int(rows)))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


def set_nonblocking(fd):
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)


def main():
    header = sys.stdin.readline()
    if not header:
        emit({"t": "exit", "code": 1, "signal": None})
        return

    cfg = json.loads(header)
    command = str(cfg.get("command", ""))
    cwd = str(cfg.get("cwd", os.getcwd()))
    cols = int(cfg.get("cols", 80))
    rows = int(cfg.get("rows", 24))
    cwd_file = str(cfg.get("cwdFile", ""))

    master_fd, slave_fd = pty.openpty()
    try:
        set_winsize(slave_fd, cols, rows)
    except OSError:
        pass

    # Disable OPOST CRLF mangling so line endings stay clean LF.
    try:
        attrs = termios.tcgetattr(slave_fd)
        attrs[1] &= ~termios.ONLCR
        termios.tcsetattr(slave_fd, termios.TCSANOW, attrs)
    except termios.error:
        pass

    wrapper = 'trap \'printf "%s" "$PWD" > "$1"\' EXIT; eval "$2"'
    argv = ["/bin/bash", "-c", wrapper, "zyrquen-sh", cwd_file, command]

    proc = subprocess.Popen(
        argv,
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=os.environ.copy(),
        start_new_session=True,
        close_fds=True,
    )
    os.close(slave_fd)

    stderr_fd = proc.stderr.fileno()
    stdin_fd = sys.stdin.fileno()

    set_nonblocking(master_fd)
    set_nonblocking(stderr_fd)
    set_nonblocking(stdin_fd)

    sel = selectors.DefaultSelector()
    sel.register(master_fd, selectors.EVENT_READ, "out")
    sel.register(stderr_fd, selectors.EVENT_READ, "err")
    sel.register(stdin_fd, selectors.EVENT_READ, "ctl")

    open_streams = {"out", "err"}
    ctl_buffer = b""
    sig_map = {
        "SIGINT": signal.SIGINT,
        "SIGTERM": signal.SIGTERM,
        "SIGKILL": signal.SIGKILL,
    }

    try:
        while open_streams:
            events = sel.select(timeout=0.1)
            for key, _ in events:
                tag = key.data
                if tag in ("out", "err"):
                    try:
                        chunk = os.read(key.fd, 16384)
                    except OSError as exc:
                        if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                            continue
                        if exc.errno == errno.EIO:
                            chunk = b""
                        else:
                            chunk = b""
                    if not chunk:
                        sel.unregister(key.fd)
                        open_streams.discard(tag)
                    else:
                        emit({"t": tag, "d": base64.b64encode(chunk).decode("ascii")})
                elif tag == "ctl":
                    try:
                        chunk = os.read(stdin_fd, 4096)
                    except OSError as exc:
                        if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                            continue
                        chunk = b""
                    if not chunk:
                        sel.unregister(stdin_fd)
                        continue
                    ctl_buffer += chunk
                    while b"\n" in ctl_buffer:
                        line, ctl_buffer = ctl_buffer.split(b"\n", 1)
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            msg = json.loads(line.decode("utf-8"))
                        except Exception:
                            continue
                        msg_type = msg.get("t")
                        if msg_type == "resize":
                            try:
                                set_winsize(master_fd, msg.get("cols", cols), msg.get("rows", rows))
                            except OSError:
                                pass
                        elif msg_type == "signal":
                            sig = sig_map.get(msg.get("name"))
                            if sig is not None and proc.poll() is None:
                                try:
                                    os.killpg(proc.pid, sig)
                                except ProcessLookupError:
                                    pass
                        elif msg_type == "input":
                            raw = msg.get("d", "")
                            try:
                                os.write(master_fd, base64.b64decode(raw))
                            except Exception:
                                pass
            if proc.poll() is not None and not events:
                # Drain any remaining buffered bytes once child exits.
                for tag, fd in (("out", master_fd), ("err", stderr_fd)):
                    if tag not in open_streams:
                        continue
                    try:
                        chunk = os.read(fd, 16384)
                        if chunk:
                            emit({"t": tag, "d": base64.b64encode(chunk).decode("ascii")})
                        else:
                            try:
                                sel.unregister(fd)
                            except Exception:
                                pass
                            open_streams.discard(tag)
                    except OSError:
                        try:
                            sel.unregister(fd)
                        except Exception:
                            pass
                        open_streams.discard(tag)
    finally:
        sel.close()
        try:
            os.close(master_fd)
        except OSError:
            pass
        try:
            proc.stderr.close()
        except OSError:
            pass

    rc = proc.wait()
    if rc < 0:
        sig_num = -rc
        emit({"t": "exit", "code": 128 + sig_num, "signal": sig_num})
    else:
        emit({"t": "exit", "code": rc, "signal": None})


if __name__ == "__main__":
    main()
