#!/usr/bin/env python3
"""
Read-only inspection of ZYRQUEN_ONE.pt before wiring the native runtime.

Does NOT load the model into RAM and does NOT modify the checkpoint.
It only reads the zip directory + data.pkl strings inside the .pt file
to learn tensor names, and reports numpy/torch availability in Termux.
"""

from __future__ import annotations

import os
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path


def find_checkpoint() -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).expanduser()
    home = Path.home()
    for candidate in (
        home / "zyrquen_termux" / "weights" / "ZYRQUEN_ONE.pt",
        home / "zyrquen_termux" / "ZYRQUEN_ONE.pt",
        Path("/sdcard/Download/ZYRQUEN_ONE.pt"),
    ):
        if candidate.is_file():
            return candidate
    return home / "zyrquen_termux" / "weights" / "ZYRQUEN_ONE.pt"


def env_report() -> None:
    print("PYTHON", sys.version.split()[0], "CPUS", os.cpu_count())
    for name in ("numpy", "torch"):
        try:
            module = __import__(name)
            print(name.upper(), "OK", getattr(module, "__version__", "?"))
        except Exception as exc:  # noqa: BLE001 - report exact import failure
            print(name.upper(), "MISSING", type(exc).__name__, str(exc)[:120])


def find_training_code() -> None:
    home = Path.home()
    roots = [home / "zyrquen_termux", home]
    seen: set[Path] = set()
    hits: list[str] = []
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            depth = len(Path(dirpath).relative_to(root).parts) if dirpath != str(root) else 0
            if depth > 4:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", "node_modules"}]
            for filename in filenames:
                low = filename.lower()
                if low.endswith(".py") and any(k in low for k in ("train_cr", "cr1", "cr2", "runtime", "inference")):
                    path = Path(dirpath) / filename
                    if path not in seen:
                        seen.add(path)
                        hits.append(str(path))
            if len(hits) >= 20:
                break
    print("TRAINING_CODE_FILES", len(hits))
    for hit in hits[:20]:
        print(" ", hit)


def inspect(path: Path) -> None:
    print("CHECKPOINT", path)
    if not path.is_file():
        print("CHECKPOINT_NOT_FOUND")
        return
    print("SIZE_BYTES", path.stat().st_size)
    print("IS_ZIP", zipfile.is_zipfile(path))
    if not zipfile.is_zipfile(path):
        return
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        print("ZIP_ENTRIES", len(infos))
        print("COMPRESSION", dict(Counter(info.compress_type for info in infos)))
        for info in infos[:8]:
            print(" ENTRY", info.filename, info.file_size, "compress", info.compress_type)
        pkl_names = [i.filename for i in infos if i.filename.endswith("data.pkl")]
        print("DATA_PKL", pkl_names)
        if not pkl_names:
            return
        raw = archive.read(pkl_names[0])
    print("DATA_PKL_BYTES", len(raw))
    strings = re.findall(rb"[A-Za-z_][A-Za-z0-9_.\-]{2,}", raw)
    decoded = [s.decode("ascii", "ignore") for s in strings]
    config_words = ("vocab_size", "d_model", "n_layers", "n_heads", "d_ff",
                    "max_seq_len", "norm_eps", "epoch", "step", "config",
                    "model_state_dict", "state_dict", "optimizer")
    found_config = sorted({s for s in decoded if s in config_words})
    print("CONFIG_STRINGS", found_config)
    keys: list[str] = []
    seen: set[str] = set()
    for text in decoded:
        if "." in text and not text.endswith(".") and text not in seen:
            # Tensor names look like blocks.0.attn.q_proj.weight
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+", text):
                seen.add(text)
                keys.append(text)
    print("KEY_CANDIDATES", len(keys))
    layer0 = [k for k in keys if ".0." in k]
    non_layer = [k for k in keys if not re.search(r"\.\d+\.", k)]
    print("NON_LAYER_KEYS", len(non_layer))
    for key in non_layer[:30]:
        print(" ", key)
    print("LAYER0_KEYS", len(layer0))
    for key in layer0[:30]:
        print(" ", key)
    print("FIRST_KEYS")
    for key in keys[:15]:
        print(" ", key)
    print("LAST_KEYS")
    for key in keys[-10:]:
        print(" ", key)


def main() -> int:
    env_report()
    find_training_code()
    inspect(find_checkpoint())
    print("INSPECT_DONE read-only, checkpoint untouched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
