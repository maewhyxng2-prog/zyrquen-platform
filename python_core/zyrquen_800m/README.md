# ZYRQUEN 800M — New Architecture

This model family is independent of Native V2. It does not import, convert, or mutate Native V2 checkpoints.

## Initial architecture

| Setting | Value |
|---|---:|
| Vocabulary | 258 byte-level tokens |
| Hidden width | 2,048 |
| Transformer blocks | 16 |
| Attention heads | 16 |
| SwiGLU width | 5,400 |
| Context target | 2,048 tokens |
| Normalization | RMSNorm |
| Position encoding | RoPE |
| Attention | Causal scaled-dot-product attention |
| Parameters | 800,401,408 |

The count is expected from the instantiated modules, not a manually reported training metric. It is approximately 800.4M parameters.

## Memory boundary

FP32 weights alone require about 3.20 GB (decimal); BF16 weights about 1.60 GB. Full training requires additional gradient, optimizer, and activation memory. Do not start full training until GPU model, VRAM, dtype, batch size, sequence length, and optimizer-state memory have been measured.

## Status

Architecture implementation is committed. Training has not started. No pretrained/external weights are used. No claim of learned capability is made.
