# Termux Foundation Stability Evidence 2026-12-31

Same epoch38 checkpoint, Termux CPU, greedy generation.
Original foundation prompts already recorded separately at 6/6 execution.
This run changes prompt wording only. No training.

Load: 13.275 seconds. Total wall time: 6m54.233s.
STABILITY_NAME 8/12 by exec-namespace check.
STABILITY_EXEC 2/12.

Note on the name metric: the script counts a name only when exec succeeds
and the name exists in the namespace. All four NAME_FAIL outputs still had
the correct function name in the generated text but failed syntax, so
textual function name is 12/12. Correct signature is 10/12.

| Function | Variant | Result | Generated behavior |
| --- | --- | --- | --- |
| add | paraphrase | FAIL | return a * b instead of a + b |
| add | fix_style | FAIL | syntax error, garbled guard line |
| reverse_text | paraphrase | FAIL | return str(steps), NameError |
| reverse_text | fix_style | FAIL | return s[s[-1], unclosed bracket |
| divide | write_style | FAIL | return a > b instead of division |
| divide | fix_paraphrase | PASS | guard b == 0, return 0, return a / b |
| first_item | write_style | FAIL | extra arg i, syntax error, hit 100 tokens |
| first_item | fix_paraphrase | FAIL | return xs[-1] instead of xs[0] |
| parse_number | write_style | FAIL | signature (steps, index), wrong body |
| parse_number | fix_paraphrase | FAIL | return None instead of 0, undefined satrix |
| get_item | write_style | FAIL | syntax error in guard line |
| get_item | fix_paraphrase | PASS | bounds guard, return None, return xs[i] |

By variant family: write_style 0/4, paraphrase 0/2, fix_style 0/2,
fix_paraphrase 2/4.

Conclusion: the checkpoint is tightly bound to the original prompt
wording. Small wording changes break operator choice, signature, and
guard values while the function name usually survives. This is prompt
generalization failure, not tokenizer or runtime failure.

Next: prompt-diversity targeted data design on CPU. No training until
GPU is available and BIG1 / TARGETED2 are measured against BASE_CR4.
