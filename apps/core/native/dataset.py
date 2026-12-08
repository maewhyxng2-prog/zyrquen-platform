"""Canonical dataset manifest schema constants for ZYRQUEN native pipelines."""

from __future__ import annotations

SCHEMA = "zyrquen.dataset-manifest.v1"
V11_SPLITS: tuple[str, ...] = ("train", "validation", "unseen", "ood")

__all__ = ["SCHEMA", "V11_SPLITS"]
