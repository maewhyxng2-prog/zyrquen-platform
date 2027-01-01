#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ Cyber Dark terminal face.

Live hardware/model status for Termux. No third-party dependencies.
Usage:
  python3 scripts/zyrquen_terminal_face.py
  python3 scripts/zyrquen_terminal_face.py --watch 2
  ZYRQUEN_MODEL=/path/to/ZYRQUEN_ONE.pt python3 scripts/zyrquen_terminal_face.py
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
import time
from pathlib import Path


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"


def rgb(r: int, g: int, b: int) -> str:
    return f"\033[38;2;{r};{g};{b}m"


COLORS = {
    "mint": rgb(94, 234, 212),      # CPU / ready
    "blue": rgb(56, 189, 248),      # GPU
    "purple": rgb(192, 132, 252),   # model
    "yellow": rgb(250, 204, 21),    # warning
    "red": rgb(248, 113, 113),      # error
    "cyan": rgb(103, 232, 249),     # infinity cat
    "text": rgb(226, 232, 240),
    "muted": rgb(148, 163, 184),
    "line": rgb(51, 65, 85),
}


class Painter:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def __call__(self, text: str, color: str, bold: bool = False, dim: bool = False) -> str:
        if not self.enabled:
            return text
        prefix = COLORS[color]
        if bold:
            prefix += BOLD
        if dim:
            prefix += DIM
        return f"{prefix}{text}{RESET}"


def read_text(path: str | Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def cpu_percent(sample_seconds: float = 0.12) -> float | None:
    def snapshot() -> tuple[int, int] | None:
        for line in read_text("/proc/stat").splitlines():
            if line.startswith("cpu "):
                values = [int(x) for x in line.split()[1:]]
                idle = values[3] + (values[4] if len(values) > 4 else 0)
                return sum(values), idle
        return None

    first = snapshot()
    if first is None:
        return None
    time.sleep(sample_seconds)
    second = snapshot()
    if second is None:
        return None
    total_delta = second[0] - first[0]
    idle_delta = second[1] - first[1]
    if total_delta <= 0:
        return None
    return max(0.0, min(100.0, 100.0 * (total_delta - idle_delta) / total_delta))


def cpu_name() -> str:
    info = read_text("/proc/cpuinfo")
    for key in ("model name", "Hardware", "Processor"):
        for line in info.splitlines():
            if line.lower().startswith(key.lower()) and ":" in line:
                value = line.split(":", 1)[1].strip()
                if value:
                    return value
    return platform.processor() or platform.machine() or "unknown"


def memory_info() -> tuple[float, float, float] | None:
    values: dict[str, int] = {}
    for line in read_text("/proc/meminfo").splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        parts = raw.strip().split()
        if parts and parts[0].isdigit():
            values[key] = int(parts[0])  # KiB
    total = values.get("MemTotal")
    available = values.get("MemAvailable", values.get("MemFree"))
    if not total or available is None:
        return None
    total_gb = total / 1024 / 1024
    available_gb = available / 1024 / 1024
    used_percent = 100.0 * (total - available) / total
    return total_gb, available_gb, used_percent


def gpu_info() -> tuple[str, str, bool]:
    mali = Path("/dev/mali0")
    if mali.exists():
        access = os.access(mali, os.R_OK | os.W_OK)
        detail = "/dev/mali0 · access OK" if access else "/dev/mali0 · no RW access"
        return "Mali", detail, access

    for candidate in ("/dev/kgsl-3d0", "/dev/dri/renderD128", "/dev/dri/card0"):
        if Path(candidate).exists():
            access = os.access(candidate, os.R_OK | os.W_OK)
            return "GPU device", f"{candidate} · {'access OK' if access else 'no RW access'}", access

    return "GPU", "not detected", False


def temperature_c() -> float | None:
    temps: list[float] = []
    try:
        paths = list(Path("/sys/class/thermal").glob("thermal_zone*/temp"))
    except OSError:
        return None
    for path in paths:
        raw = read_text(path).strip()
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if value > 1000:
            value /= 1000.0
        if 0 < value < 120:
            temps.append(value)
    return max(temps) if temps else None


def battery_info() -> str | None:
    base = Path("/sys/class/power_supply")
    try:
        supplies = sorted(base.iterdir())
    except OSError:
        return None
    for supply in supplies:
        capacity = read_text(supply / "capacity").strip()
        if capacity.isdigit():
            status = read_text(supply / "status").strip()
            return f"{capacity}%{f' · {status}' if status else ''}"
    return None


def find_model(explicit: str | None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_model = os.environ.get("ZYRQUEN_MODEL")
    if env_model:
        candidates.append(Path(env_model).expanduser())

    home = Path.home()
    candidates.extend([
        home / "zyrquen_termux" / "weights" / "ZYRQUEN_ONE.pt",
        home / "zyrquen_termux" / "ZYRQUEN_ONE.pt",
        Path("/sdcard/Download/ZYRQUEN_ONE.pt"),
        Path.cwd() / "weights" / "ZYRQUEN_ONE.pt",
        Path.cwd() / "ZYRQUEN_ONE.pt",
    ])

    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.2f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.2f} GB"


def status_for(cpu_pct: float | None, ram_used: float | None, gpu_ok: bool, model: Path | None) -> tuple[str, str, list[str]]:
    warnings: list[str] = []
    if model is None:
        warnings.append("model file not found")
    if not gpu_ok:
        warnings.append("GPU not accessible")
    if ram_used is not None and ram_used >= 92:
        warnings.append("RAM nearly full")
    elif ram_used is not None and ram_used >= 82:
        warnings.append("RAM high")
    if cpu_pct is not None and cpu_pct >= 95:
        warnings.append("CPU saturated")

    if model is None:
        return "ERROR", "red", warnings
    if warnings:
        return "WARNING", "yellow", warnings
    return "READY", "mint", warnings


def bar(percent: float | None, width: int = 18) -> str:
    if percent is None:
        return "░" * width
    filled = round(width * max(0.0, min(100.0, percent)) / 100.0)
    return "█" * filled + "░" * (width - filled)


def render(args: argparse.Namespace, frame: int = 0) -> str:
    paint = Painter(enabled=not args.no_color and sys.stdout.isatty())
    term = shutil.get_terminal_size((72, 24))
    width = max(58, min(78, term.columns - 2))
    compact = term.lines < 26  # keyboard open on phone: keep face on one screen
    inner = width - 2

    arch = platform.machine() or "unknown"
    cores = os.cpu_count() or 0
    cpu_pct = cpu_percent()
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    mem = memory_info()
    gpu_name, gpu_detail, gpu_ok = gpu_info()
    model = find_model(args.model)
    temp = temperature_c()
    battery = battery_info()

    ram_used = mem[2] if mem else None
    status, status_color, warnings = status_for(cpu_pct, ram_used, gpu_ok, model)
    mode = "CPU + GPU" if gpu_ok else "CPU ONLY"
    mode_color = "blue" if gpu_ok else "yellow"

    def center(text: str, color: str, bold: bool = False) -> str:
        visible = text.center(inner)
        return paint("│", "line") + paint(visible, color, bold=bold) + paint("│", "line")

    def row(label: str, value: str, color: str, detail: str = "") -> str:
        left = f" {label:<10}"
        right = value
        if detail:
            right += f"  {detail}"
        plain = (left + right)[:inner].ljust(inner)
        # Color only label/value segments while keeping exact terminal width.
        label_part = plain[:11]
        rest = plain[11:]
        return (
            paint("│", "line")
            + paint(label_part, color, bold=True)
            + paint(rest, "text")
            + paint("│", "line")
        )

    def divider(char: str = "─") -> str:
        return paint("├" + char * inner + "┤", "line")

    cat_frames = [
        (r" /\_/\ ", "( ◉.◉ )", ">  ∞  <"),
        (r" /\_/\ ", "( ◉.◉ )", ">  ∞  <"),
        (r" /\_/\ ", "( -.- )", ">  ∞  <"),
        (r" /\_/\ ", "(◉.◉  )", ">  ∞  <"),
        (r" /\_/\ ", "( ◉.◉ )", ">  ∞  <"),
        (r" /\_/\ ", "(  ◉.◉)", ">  ∞  <"),
        (r" /\_/\ ", "( ◉.◉ )", ">  ∞  <"),
        (r" /\_/\ ", "( ^.^ )", ">  ∞  <"),
    ]
    ears, eyes, mouth = cat_frames[frame % len(cat_frames)]
    pulse = ["━"] * 10
    pulse[frame % len(pulse)] = "◆"
    infinity_line = "∞" + "".join(pulse) + "∞"
    title_color = ["purple", "cyan", "blue", "mint"][frame % 4]

    lines: list[str] = []
    lines.append(paint("╭" + "─" * inner + "╮", "line"))
    lines.append(center(ears, "cyan", bold=True))
    lines.append(center(eyes, "cyan", bold=True))
    lines.append(center(mouth, "cyan", bold=True))
    if not compact:
        lines.append(center(infinity_line, "cyan"))
    lines.append(center("ZYRQUEN Ω∞", title_color, bold=True))
    if not compact:
        lines.append(center(infinity_line, "cyan"))
    lines.append(divider())

    cpu_value = f"{arch} · {cores} cores"
    cpu_detail = f"{bar(cpu_pct)} {cpu_pct:.0f}%" if cpu_pct is not None else "usage n/a"
    if load1 is not None:
        cpu_detail += f" · load {load1:.2f}"
    lines.append(row("CPU", cpu_value, "mint", cpu_detail))
    if not compact:
        lines.append(row("", cpu_name()[: max(10, inner - 12)], "mint"))

    lines.append(row("GPU", gpu_name, "blue" if gpu_ok else "yellow", gpu_detail))

    if mem:
        total_gb, available_gb, used_pct = mem
        ram_color = "red" if used_pct >= 92 else "yellow" if used_pct >= 82 else "mint"
        lines.append(row("RAM", f"{total_gb:.1f} GB", ram_color,
                         f"{bar(used_pct)} {used_pct:.0f}% used · {available_gb:.1f} GB free"))
    else:
        lines.append(row("RAM", "unknown", "yellow"))

    if model:
        model_label = "epoch38" if model.name == "ZYRQUEN_ONE.pt" else model.stem
        lines.append(row("MODEL", model_label, "purple", human_size(model.stat().st_size)))
        if not compact:
            lines.append(row("", str(model)[: max(10, inner - 12)], "purple"))
    else:
        lines.append(row("MODEL", "not found", "red", "set ZYRQUEN_MODEL"))

    lines.append(row("MODE", mode, mode_color))
    if temp is not None or battery:
        extras = []
        if temp is not None:
            extras.append(f"temp {temp:.0f}°C")
        if battery:
            extras.append(f"battery {battery}")
        temp_color = "red" if temp is not None and temp >= 80 else "yellow" if temp is not None and temp >= 70 else "mint"
        lines.append(row("DEVICE", " · ".join(extras), temp_color))

    lines.append(divider())
    spinner = "◐◓◑◒"[frame % 4]
    lines.append(row("STATUS", f"{spinner} {status}", status_color,
                     " · ".join(warnings) if warnings else "all live checks passed"))
    if not compact:
        lines.append(center("HARDWARE DETECTION · LIVE SYSTEM REPORT", "muted"))
    lines.append(paint("╰" + "─" * inner + "╯", "line"))
    return "\n".join(lines)

def animate_startup(args: argparse.Namespace, frames: int = 12, delay: float = 0.09) -> None:
    if not sys.stdout.isatty():
        print(render(args))
        return
    print("\033[?25l", end="")  # hide cursor while animating
    try:
        for frame in range(frames):
            print("\033[H\033[2J", end="")
            print(render(args, frame=frame), flush=True)
            time.sleep(delay)
        print("\033[H\033[2J", end="")
        print(render(args, frame=0), flush=True)
    finally:
        print("\033[?25h", end="", flush=True)


def animate_live(args: argparse.Namespace, seconds: float | None = None) -> None:
    paint = Painter(enabled=not args.no_color and sys.stdout.isatty())
    frame = 0
    started = time.monotonic()
    print("\033[?25l", end="")  # hide cursor while animating
    try:
        while seconds is None or time.monotonic() - started < seconds:
            print("\033[H\033[2J", end="")
            print(render(args, frame=frame))
            print(paint("LIVE ANIMATION · Ctrl+C to return to command prompt", "muted"), flush=True)
            frame += 1
            time.sleep(0.28)
    except KeyboardInterrupt:
        print()
    finally:
        print("\033[?25h", end="", flush=True)
    print(render(args, frame=0))


def print_help(paint: Painter) -> None:
    rows = [
        ("help", "show commands"),
        ("status / face", "show live CPU/GPU/RAM/model face again"),
        ("live [seconds]", "animated cat + live hardware, Ctrl+C to stop"),
        ("cpu", "CPU detail"),
        ("gpu", "GPU detail"),
        ("ram", "RAM detail"),
        ("model", "checkpoint path and size"),
        ("model sha", "compute checkpoint SHA-256"),
        ("ask <prompt>", "generate with ZYRQUEN epoch38 native runtime"),
        ("! <command>", "run a Termux shell command"),
        ("clear", "clear screen and redraw face"),
        ("exit", "leave ZYRQUEN terminal"),
        ("zyrquen <cmd>", "calling by name works: zyrquen status"),
        ("สถานะ / เคลื่อนไหว", "Thai commands: สถานะ โมเดล แรม ช่วย ออก"),
    ]
    print(paint("COMMANDS", "cyan", bold=True))
    for command, detail in rows:
        print(f"  {paint(command.ljust(16), 'mint', bold=True)} {paint(detail, 'text')}")


_RUNTIME_SESSION = None


def ask_runtime(args: argparse.Namespace, prompt: str, paint: Painter) -> None:
    """Generate with the native runtime, loaded once per terminal session.

    First ask measures the training-format variant by target NLL and caches
    it (runtime_variant.json); later asks reuse model + measured variant.
    """
    global _RUNTIME_SESSION
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import zyrquen_runtime as zr
    except Exception as exc:  # noqa: BLE001 - show exact import failure
        print(paint(f"ERROR runtime import failed: {exc}", "red", bold=True))
        return
    try:
        if _RUNTIME_SESSION is None:
            checkpoint, model, path = zr.load_model(args.model)
            print(paint("MODEL", "purple", bold=True),
                  f"epoch38 tensors={len(checkpoint.refs)} "
                  f"params={checkpoint.param_count()} mmap read-only")
            variant = zr.ensure_variant(model, path)
            _RUNTIME_SESSION = (zr, checkpoint, model, path, variant)
        zr, _checkpoint, model, _path, variant = _RUNTIME_SESSION
        model.set_rope(variant["rope_style"], variant["rope_theta"])
        tokens = zr.encode_prompt(prompt, variant["bos"], variant["suffix"])
        try:
            max_new = max(1, int(os.environ.get("ZYRQUEN_MAX_NEW", "64")))
        except ValueError:
            max_new = 64
        print(paint("ZYRQUEN Ω∞", "cyan", bold=True),
              f"generating max_new={max_new} {zr.variant_label(variant)}")
        out, reason, elapsed = model.generate(
            tokens, max_new=max_new, eos_ids={256, 257}, stream=True)
        print()
        print(paint("GENERATED", "muted"),
              f"tokens={len(out)} stop={reason} time={elapsed:.1f}s "
              f"tok/s={(len(out) / elapsed if elapsed else 0):.2f}")
    except KeyboardInterrupt:
        print()
        print(paint("GENERATION STOPPED", "yellow", bold=True))
    except Exception as exc:  # noqa: BLE001 - terminal must survive runtime errors
        print(paint(f"ERROR runtime: {type(exc).__name__}: {exc}", "red", bold=True))


def command_loop(args: argparse.Namespace) -> int:
    try:
        import readline  # noqa: F401  # enables arrow-key history in Termux
    except Exception:
        pass

    paint = Painter(enabled=not args.no_color and sys.stdout.isatty())
    if getattr(args, "no_animate", False):
        print(render(args))
    else:
        animate_startup(args)
    print(paint("Type 'help' for commands. Type 'live' for animation. Type 'exit' to leave.", "muted"))

    while True:
        try:
            raw = input(paint("ZYRQUEN Ω∞ > ", "purple", bold=True))
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        line = raw.strip()
        if not line:
            continue
        if line.startswith("/"):
            line = line[1:].lstrip()
        # Accept calling it by name: "zyrquen", "zyrquen status", pasted prompt.
        lowered = line.lower()
        for prefix in ("zyrquen ω∞ >", "zyrquen ω∞", "zyrquen >", "zyrquen"):
            if lowered == prefix:
                line = "status"
                break
            if lowered.startswith(prefix + " "):
                line = line[len(prefix):].strip()
                break
        thai_aliases = {
            "ช่วย": "help", "สถานะ": "status", "หน้า": "status",
            "เคลื่อนไหว": "live", "ขยับ": "live", "โมเดล": "model",
            "แรม": "ram", "ออก": "exit", "ล้างจอ": "clear", "ถาม": "ask",
        }
        first, _, remainder = line.partition(" ")
        if first in thai_aliases:
            line = thai_aliases[first] + (f" {remainder.strip()}" if remainder.strip() else "")
        elif line.startswith("ถาม") and len(line) > 3:
            line = "ask " + line[3:].strip()
        command, _, rest = line.partition(" ")
        command = command.lower()
        rest = rest.strip()

        if command in {"exit", "quit", "q"}:
            print(paint("ZYRQUEN Ω∞ offline", "muted"))
            return 0
        if command in {"help", "?"}:
            print_help(paint)
        elif command in {"status", "face", "refresh"}:
            print(render(args))
        elif command in {"live", "animate", "anim"}:
            seconds = None
            if rest:
                try:
                    seconds = max(0.5, float(rest.split()[0]))
                except ValueError:
                    print(paint("Usage: live [seconds]", "yellow", bold=True))
                    continue
            animate_live(args, seconds=seconds)
        elif command in {"clear", "cls"}:
            print("\033[2J\033[H", end="")
            print(render(args))
        elif command == "cpu":
            pct = cpu_percent()
            load = os.getloadavg() if hasattr(os, "getloadavg") else None
            print(paint("CPU", "mint", bold=True),
                  f"{platform.machine()} · {os.cpu_count() or 0} cores · {cpu_name()}")
            print("usage", f"{pct:.0f}%" if pct is not None else "n/a",
                  "load", " ".join(f"{x:.2f}" for x in load) if load else "n/a")
        elif command == "gpu":
            name, detail, ok = gpu_info()
            print(paint("GPU", "blue" if ok else "yellow", bold=True), name, "·", detail)
        elif command == "ram":
            mem = memory_info()
            if mem:
                total, free, used = mem
                print(paint("RAM", "mint", bold=True),
                      f"{total:.1f} GB total · {used:.0f}% used · {free:.1f} GB free")
            else:
                print(paint("RAM unknown", "yellow", bold=True))
        elif command == "model":
            model = find_model(args.model)
            if model is None:
                print(paint("MODEL not found", "red", bold=True))
            elif rest.lower() == "sha":
                import hashlib
                digest = hashlib.sha256()
                with model.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                        digest.update(chunk)
                print(paint("MODEL SHA-256", "purple", bold=True), digest.hexdigest())
            else:
                label = "epoch38" if model.name == "ZYRQUEN_ONE.pt" else model.stem
                print(paint("MODEL", "purple", bold=True), label, "·", human_size(model.stat().st_size))
                print(model)
        elif command in {"ask", "gen", "generate", "chat"}:
            if not rest:
                print(paint("Usage: ask <prompt>", "yellow", bold=True))
            else:
                model = find_model(args.model)
                if model is None:
                    print(paint("ERROR model checkpoint not found", "red", bold=True))
                else:
                    ask_runtime(args, rest, paint)
        elif line.startswith("!"):
            shell_command = line[1:].strip()
            if shell_command:
                os.system(shell_command)
        else:
            print(paint(f"Unknown command: {command}", "yellow", bold=True),
                  "· type 'help' or 'ช่วย'")


def main() -> int:
    parser = argparse.ArgumentParser(description="ZYRQUEN Ω∞ Cyber Dark terminal face")
    parser.add_argument("--model", help="path to model checkpoint")
    parser.add_argument("--watch", type=float, metavar="SECONDS", help="refresh continuously")
    parser.add_argument("--interactive", "-i", action="store_true",
                        help="open the ZYRQUEN command interface")
    parser.add_argument("--animate", action="store_true",
                        help="run animated live face until Ctrl+C")
    parser.add_argument("--no-animate", action="store_true",
                        help="disable startup animation")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    args = parser.parse_args()

    if args.animate:
        animate_live(args)
        return 0
    if args.interactive:
        return command_loop(args)
    if args.watch:
        frame = 0
        try:
            while True:
                print("\033[2J\033[H", end="")
                print(render(args, frame=frame), flush=True)
                frame += 1
                time.sleep(max(0.5, args.watch))
        except KeyboardInterrupt:
            print()
            return 0
    else:
        print(render(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
