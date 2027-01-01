# Tokenizer and Prompt Compatibility Audit 2026-12-31

CPU audit only. No training. Main checkpoint untouched.

## Confirmed from repo code

- Vocab size: 258
- Byte tokens: 0-255, UTF-8 bytes
- BOS / start token: 256
- EOS / end token: 257
- Sequence format: [256] + prompt + [10, 10] + target + [257]
- Token 10 is the newline byte, so [10, 10] is the blank line between
  prompt and target.
- Evidence: scripts/zyrquen_readiness_check.py computes sequence length as
  len((prompt + "\n\n" + target).encode("utf-8")) + 2 and checks
  encoded = [256] + list(sample_prompt.encode("utf-8")) + [257] with
  TOKENIZER_VOCAB 258.
- Termux foundation inference used ids = [256] + prompt bytes + [10, 10]
  with greedy generation stopping at 257. This matches the format above.

## Foundation prompt audit

| Task | Prompt bytes | IDS length |
| --- | --- | --- |
| foundation_add | 46 | 49 |
| foundation_reverse_text | 57 | 60 |
| foundation_divide | 125 | 128 |
| foundation_first_item | 140 | 143 |
| foundation_parse_number | 149 | 152 |
| foundation_get_item | 153 | 156 |

All six: first token 256, last two tokens [10, 10], no EOS inside prompt,
byte roundtrip exact. TOKENIZER_PROMPT_AUDIT PASS.
Audit script: scripts/experiments/audit-tokenizer-prompt.py

## Still missing in repo

- No explicit tokenizer class or encode/decode definition in python_core.
- Experiment cells call a generate function supplied by the Colab
  namespace; that definition is not in this repo.
- Training-side sequence construction is implied by the readiness check
  length formula, not shown as explicit encode code in this repo.

## Prompt-format failure case

Signature-only prompt "def add(a, b):" produced "def addd(a, b):" with
"return a is b". Tokenizer format was the same; the prompt carried no
instruction. Recorded as prompt-format sensitivity, not tokenizer failure.

Next step: foundation stability across prompt variants, no extra training.
