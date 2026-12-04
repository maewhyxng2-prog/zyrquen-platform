"""Incremental Python Structural & Lexical State Tracker (Real stdlib implementation)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

_OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}
_CLOSE_TO_OPEN = {")": "(", "]": "[", "}": "{"}


@dataclass(frozen=True)
class StructuralSnapshot:
    bracket_stack: Tuple[str, ...]
    indent_stack: Tuple[int, ...]
    in_string: bool
    string_delim: str
    in_comment: bool
    escaped: bool
    at_line_start: bool
    current_indent: int
    expect_indent: bool
    unmatched_closing_detected: bool
    chars_processed: int
    last_non_ws_char: str


class StructuralStateTracker:
    """Tracks incremental Python brackets, strings, comments, and indentation across UTF-8 bytes."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.bracket_stack: List[str] = []
        self.indent_stack: List[int] = [0]
        self.in_string: bool = False
        self.string_delim: str = ""
        self.in_comment: bool = False
        self.escaped: bool = False
        self.at_line_start: bool = True
        self.current_indent: int = 0
        self.expect_indent: bool = False
        self.unmatched_closing_detected: bool = False
        self.chars_processed: int = 0
        self.last_non_ws_char: str = ""
        self._buffer: List[str] = []

    @property
    def text(self) -> str:
        return "".join(self._buffer)

    def feed_text(self, text: str) -> None:
        i = 0
        n = len(text)
        while i < n:
            # Handle triple-quoted string boundaries cleanly
            if not self.in_comment and not self.escaped:
                tri = text[i : i + 3]
                if self.in_string and self.string_delim in ("'''", '"""'):
                    if tri == self.string_delim:
                        self._buffer.extend(tri)
                        self.chars_processed += 3
                        self.in_string = False
                        self.string_delim = ""
                        self.at_line_start = False
                        self.last_non_ws_char = tri[0]
                        i += 3
                        continue
                elif not self.in_string and tri in ("'''", '"""'):
                    self._buffer.extend(tri)
                    self.chars_processed += 3
                    self.in_string = True
                    self.string_delim = tri
                    self.at_line_start = False
                    self.last_non_ws_char = tri[0]
                    i += 3
                    continue
            self.feed_char(text[i])
            i += 1

    def feed_char(self, ch: str) -> None:
        if not ch:
            return
        if len(ch) > 1:
            self.feed_text(ch)
            return

        self._buffer.append(ch)
        self.chars_processed += 1

        if self.in_comment:
            if ch == "\n":
                self.in_comment = False
                self._on_newline()
            return

        if self.in_string:
            if self.escaped:
                self.escaped = False
                return
            if ch == "\\":
                self.escaped = True
                return
            if len(self.string_delim) == 1 and ch == self.string_delim:
                self.in_string = False
                self.string_delim = ""
                self.last_non_ws_char = ch
            elif len(self.string_delim) == 1 and ch == "\n":
                # Single-line string broken by newline; close state defensively
                self.in_string = False
                self.string_delim = ""
                self._on_newline()
            elif ch == "\n":
                self._on_newline()
            return

        if ch == "\n":
            self._on_newline()
            return

        if self.at_line_start:
            if ch == " ":
                self.current_indent += 1
                return
            if ch == "\t":
                self.current_indent += 4
                return
            self.at_line_start = False
            if self.expect_indent and self.current_indent > self.indent_stack[-1]:
                self.indent_stack.append(self.current_indent)
                self.expect_indent = False
            elif self.current_indent < self.indent_stack[-1] and not self.bracket_stack:
                while len(self.indent_stack) > 1 and self.current_indent < self.indent_stack[-1]:
                    self.indent_stack.pop()

        if ch == "#":
            self.in_comment = True
            return

        if ch in ("'", '"'):
            self.in_string = True
            self.string_delim = ch
            self.last_non_ws_char = ch
            return

        if ch in _OPEN_TO_CLOSE:
            self.bracket_stack.append(ch)
            self.last_non_ws_char = ch
            return

        if ch in _CLOSE_TO_OPEN:
            expected_open = _CLOSE_TO_OPEN[ch]
            if self.bracket_stack and self.bracket_stack[-1] == expected_open:
                self.bracket_stack.pop()
            else:
                self.unmatched_closing_detected = True
            self.last_non_ws_char = ch
            return

        if not ch.isspace():
            self.last_non_ws_char = ch

    def _on_newline(self) -> None:
        if not self.in_string and not self.bracket_stack and self.last_non_ws_char == ":":
            self.expect_indent = True
        self.at_line_start = True
        self.current_indent = 0

    def expected_closing_bracket(self) -> Optional[str]:
        if not self.bracket_stack:
            return None
        return _OPEN_TO_CLOSE.get(self.bracket_stack[-1])

    def snapshot(self) -> StructuralSnapshot:
        return StructuralSnapshot(
            bracket_stack=tuple(self.bracket_stack),
            indent_stack=tuple(self.indent_stack),
            in_string=self.in_string,
            string_delim=self.string_delim,
            in_comment=self.in_comment,
            escaped=self.escaped,
            at_line_start=self.at_line_start,
            current_indent=self.current_indent,
            expect_indent=self.expect_indent,
            unmatched_closing_detected=self.unmatched_closing_detected,
            chars_processed=self.chars_processed,
            last_non_ws_char=self.last_non_ws_char,
        )

    def clone(self) -> "StructuralStateTracker":
        copy_tr = StructuralStateTracker()
        copy_tr.bracket_stack = list(self.bracket_stack)
        copy_tr.indent_stack = list(self.indent_stack)
        copy_tr.in_string = self.in_string
        copy_tr.string_delim = self.string_delim
        copy_tr.in_comment = self.in_comment
        copy_tr.escaped = self.escaped
        copy_tr.at_line_start = self.at_line_start
        copy_tr.current_indent = self.current_indent
        copy_tr.expect_indent = self.expect_indent
        copy_tr.unmatched_closing_detected = self.unmatched_closing_detected
        copy_tr.chars_processed = self.chars_processed
        copy_tr.last_non_ws_char = self.last_non_ws_char
        copy_tr._buffer = list(self._buffer)
        return copy_tr
