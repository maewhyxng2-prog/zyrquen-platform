# ZYRQUEN GPU foundation evidence

Date: 2026-12-31
Device: Mali-G52 MC2
Runtime: Termux, Vulkan
Checkpoint source: ZYRQUEN_ONE.pt epoch38
Prompt format: [256] + UTF-8 prompt bytes + [10, 10]
Decoding: greedy argmax, maximum 100 generated tokens, EOS 257
Result: GPU_FOUNDATION 6/6

| Task | Prompt len | Executed | Generated | Total ms | Ms per executed | Result |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| add | 49 | 80 | 32 | 7054.337 | 88.179 | PASS |
| reverse_text | 60 | 99 | 40 | 9214.785 | 93.079 | PASS |
| divide | 128 | 194 | 67 | 19281.778 | 99.391 | PASS |
| first_item | 143 | 214 | 72 | 21322.833 | 99.639 | PASS |
| parse_number | 152 | 231 | 80 | 23196.123 | 100.416 | PASS |
| get_item | 156 | 243 | 88 | 24474.891 | 100.720 | PASS |

Totals: executed 1061 positions, generated 379 tokens including EOS,
total 104544.747 ms, weighted average 98.534 ms per executed position.
Record overhead total was 6460.692 ms. Timings include prefill,
command recording, queue submission, waiting, and greedy argmax.

Generated outputs:

add:
    def add(a, b):
        return a + b

reverse_text:
    def reverse_text(s):
        return s[::-1]

divide:
    def divide(a, b):
        if b == 0:
            return 0
        return a / b

first_item:
    def first_item(xs):
        if not xs:
            return None
        return xs[0]

parse_number:
    def parse_number(s):
        if not s.isdigit():
            return 0
        return int(s)

get_item:
    def get_item(xs, i):
        if i < 0 or i >= len(xs):
            return None
        return xs[i]

Scope limits:
This evidence covers only the six foundation tasks above.
It does not replace the separate stability result of 2/12.
It does not prove complex or unseen repository repair.
A separate signature-only add prompt generated return a * b and failed.
