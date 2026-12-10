import unittest

from python_core.ci_repair.v6_tokenizer import (
    MAX_SEQ_LEN, PAD, TOKENIZER_VERSION, FRAMING_METHOD,
    build_input, build_short_input, parse_framed, encode, encode_candidate,
)


class V6TokenizerTests(unittest.TestCase):
    def setUp(self):
        self.task = {
            "buggy_code": "def load_config():\n    return json.loads(data)",
            "symbol": "load_config",
            "category": "import_error",
            "buggy_text": "def load_config():\n    return json.loads(data)",
            "failure": "NameError: name 'json' is not defined",
        }
        self.candidate = {"label": 1, "patch": "import json\n"}

    def test_exact_framed_contract(self):
        text = build_input(self.task, self.candidate)
        patch, failure, context = parse_framed(text)
        self.assertEqual(patch, self.candidate["patch"])
        self.assertEqual(failure, self.task["failure"])
        self.assertEqual(context, "load_config|import_error|    return json.loads(data)")
        self.assertEqual(TOKENIZER_VERSION, "byte_utf8_v2_256_framed")
        self.assertEqual(FRAMING_METHOD, "length_prefixed_P_F_C")

    def test_training_short_profile_matches_notebook(self):
        text = build_short_input(self.task, self.candidate)
        patch, failure, context = parse_framed(text)
        self.assertEqual(patch, self.candidate["patch"])
        self.assertEqual(failure, "X")
        self.assertEqual(context, "H|H|    return json.loads(data)")

    def test_length_prefix_counts_utf8_bytes(self):
        task = dict(self.task)
        task["failure"] = "ก"
        _, failure, _ = parse_framed(build_input(task, self.candidate))
        self.assertEqual(failure, "ก")
        raw = build_input(task, self.candidate).encode("latin-1")
        self.assertIn(f"F{len('ก'.encode('utf-8'))}:".encode(), raw)

    def test_encoder_uses_latin1_carrier_byte_for_byte(self):
        text = build_short_input(self.task, self.candidate)
        encoded, meta = encode(text)
        ids, mask = encoded
        raw = text.encode("latin-1")
        self.assertEqual(ids[:len(raw)], [byte + 1 for byte in raw])
        self.assertEqual(sum(mask), len(raw))
        self.assertEqual(len(ids), MAX_SEQ_LEN)
        self.assertEqual(ids[len(raw)], PAD)
        self.assertEqual(meta["status"], "OK")

    def test_oversized_input_is_blocked_not_truncated(self):
        encoded, meta = encode("x" * (MAX_SEQ_LEN + 1))
        self.assertIsNone(encoded)
        self.assertEqual(meta["status"], "BLOCKED")
        self.assertEqual(meta["reason"], "INPUT_EXCEEDS_256")

    def test_candidate_encoder_uses_training_profile(self):
        result = encode_candidate(self.task, self.candidate)
        _, failure, context = parse_framed(result["text"])
        self.assertEqual(failure, "X")
        self.assertTrue(context.startswith("H|H|"))
        self.assertEqual(result["meta"]["status"], "OK")


if __name__ == "__main__":
    unittest.main()
