"""Structural & AST-Guided Constrained Syntax Decoder for ByteTokenizer (torch + pure Python)."""

from __future__ import annotations

from typing import Any, Iterable, List, Optional, Sequence

from .ast_validator import ASTValidator
from .structural_state import StructuralStateTracker

_CLOSE_TO_OPEN = {")": "(", "]": "[", "}": "{"}
_NEGATIVE_MASK = -1e9


class ConstrainedSyntaxDecoder:
    """Applies real incremental Python bracket, indent, and AST completion constraints to logits.

    Compatible with ByteTokenizer (vocab_size=258, PAD=256, EOS=257) across both PyTorch
    logit tensors and Pure-Python float lists.
    """

    def __init__(
        self,
        *,
        pad_id: int = 256,
        eos_id: int = 257,
        vocab_size: int = 258,
    ) -> None:
        self.pad_id = int(pad_id)
        self.eos_id = int(eos_id)
        self.vocab_size = int(vocab_size)

    def forbidden_token_ids(
        self,
        state: StructuralStateTracker,
        current_text: Optional[str] = None,
    ) -> List[int]:
        """Compute token IDs forbidden by the current incremental Python structural state."""
        forbidden: List[int] = [0, self.pad_id]

        # When outside strings/comments, disallow unmatched closing brackets
        if not state.in_string and not state.in_comment:
            for close_ch, open_ch in _CLOSE_TO_OPEN.items():
                if not state.bracket_stack or state.bracket_stack[-1] != open_ch:
                    forbidden.append(ord(close_ch))

        # Indentation enforcement immediately after `:\n`
        if (
            state.expect_indent
            and state.at_line_start
            and not state.in_string
            and not state.in_comment
            and state.current_indent <= state.indent_stack[-1]
        ):
            # Only spaces or tabs are legal until indentation exceeds the enclosing block level
            for tid in range(1, min(self.vocab_size, 256)):
                if tid not in (ord(" "), ord("\t")):
                    forbidden.append(tid)
            forbidden.append(self.eos_id)

        # Disallow EOS when brackets/strings are unclosed or AST is not yet complete
        must_continue = bool(state.bracket_stack or state.in_string or state.expect_indent)
        if not must_continue and current_text is not None:
            stripped = current_text.rstrip()
            if stripped.endswith(("return", ":", "=", "+", "-", "*", "/", ",")):
                must_continue = True
            else:
                ast_res = ASTValidator.inspect(current_text)
                if not (ast_res.valid and ast_res.compilable):
                    must_continue = True

        if must_continue and self.eos_id not in forbidden:
            forbidden.append(self.eos_id)

        return sorted({tid for tid in forbidden if 0 <= tid < self.vocab_size})

    def apply_syntax_mask(
        self,
        logits: Any,
        state_or_stack: StructuralStateTracker | Sequence[str],
        current_text: Optional[str] = None,
    ) -> Any:
        """Mask illegal next tokens on either a PyTorch Tensor or a Python float list."""
        if isinstance(state_or_stack, StructuralStateTracker):
            state = state_or_stack
        else:
            state = StructuralStateTracker()
            state.bracket_stack = list(state_or_stack)

        forbidden = self.forbidden_token_ids(state, current_text=current_text)
        if not forbidden:
            return logits

        # Pure-Python list[float] path
        if isinstance(logits, list):
            masked = list(logits)
            for tid in forbidden:
                if tid < len(masked):
                    masked[tid] = _NEGATIVE_MASK
            # Safety guard: never leave every token masked
            if all(v <= _NEGATIVE_MASK * 0.5 for v in masked):
                return list(logits)
            return masked

        # PyTorch Tensor path
        masked_tensor = logits.clone()
        for tid in forbidden:
            if tid < masked_tensor.shape[-1]:
                masked_tensor[..., tid] = _NEGATIVE_MASK
        return masked_tensor
