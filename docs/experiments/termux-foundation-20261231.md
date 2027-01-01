# Termux Foundation Execution Evidence 2026-12-31

Real checkpoint inference on Termux CPU. No training. Main checkpoint untouched.

## Checkpoint

- File: ZYRQUEN_ONE.pt
- Epoch: 38
- Size: 794563684 bytes
- SHA256: [STRIPPED 65 bytes] Config: vocab_size 258, d_model 768, n_layers 28, n_heads 6, d_ff 2048, max_seq_len 2048
- State tensors: 255
- Total params: 198620928
- Converted NPZ: zyrquen_fp16.npz, 397312668 bytes
- NPZ SHA256: 0e3b295090a80775d5b0a31d2cc302e802da7045d214f7aea7d50f179d8f8ae8

## Foundation execution result

Prompt format: ids = [256] + list(prompt.encode("utf-8")) + [10, 10]
Greedy generation, stop at EOS 257. Generated code executed against real test cases.

| Function | Result | Tokens | Gen seconds |
| --- | --- | --- | --- |
| add | PASS | 31 | 16.5 |
| reverse_text | PASS | 39 | 22.6 |
| divide | PASS | 66 | 43.2 |
| first_item | PASS | 71 | 46.0 |
| parse_number | PASS | 79 | 55.5 |
| get_item | PASS | 87 | 62.7 |

FOUNDATION_TERMUX 6/6
Load: 12.309 seconds. Total wall time: 4m20.708s.
Foundation generation total: 373 tokens in 246.5 seconds, about 1.51 tokens/sec.

## Separate prompt-format failure case

Signature-only prompt "def add(a, b):" produced:

    def addd(a, b):
        return a is b

33 tokens, load 18.672 seconds, 1.767 tokens/sec.
Wrong function name and wrong operator. This is recorded separately as
prompt-format sensitivity, not as a foundation result.

## Status

- NPZ load on Termux CPU: PASS
- Code generation on CPU: PASS
- Foundation functional execution: PASS 6/6
- Unseen functional test: NOT RUN on Termux
- Tokenizer and prompt compatibility audit: PENDING
- Production readiness: NOT CLAIMED

This proves basic code generation with execution tests on Termux CPU.
It does not prove complex unseen code repair.
