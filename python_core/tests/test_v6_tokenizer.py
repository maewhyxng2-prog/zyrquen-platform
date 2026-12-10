import unittest

from python_core.ci_repair.v6_tokenizer import (
    MAX_SEQ_LEN, PAD, TOKENIZER_VERSION,
    SEP_PATCH, SEP_FAIL, SEP_CTX,
    buggy_failing_line, build_input, encode, encode_candidate,
)


class V6TokenizerTests(unittest.TestCase):
    def setUp(self):
        self.task = {
            "symbol": "load_config",
            "category": "import_error",
            "buggy_text": "def load_config():\n    return json.loads(data)",
            "failure": "NameError: name 'json' is not defined",
        }
        self.candidate = {
            "label": 1,
            "patch": "import json\n",
        }

    def test_pipeline_contract_and_patch_first_order(self):
        text = build_input(self.task, self.candidate)
        self.assertTrue(text.startswith(SEP_PATCH + self.candidate["patch"]))
        self.assertLess(text.index(SEP_PATCH), text.index(SEP_FAIL))
        self.assertLess(text.index(SEP_FAIL), text.index(SEP_CTX))
        self.assertEqual(TOKENIZER_VERSION, "byte_utf8_v2_256_patch_first_compact_buggy")

    def test_failing_line_uses_last_nonempty_line(self):
        self.assertEqual(
            buggy_failing_line(self.task),
            "    return json.loads(data)",
        )

    def test_utf8_byte_ids_and_padding_match_contract(self):
        encoded, meta = encode("A")
        ids, mask = encoded
        self.assertEqual(ids[0], ord("A") + 1)
        self.assertEqual(ids[1], PAD)
        self.assertEqual(mask[0], 1)
        self.assertEqual(mask[1], 0)
        self.assertEqual(meta["status"], "OK")
        self.assertEqual(len(ids), MAX_SEQ_LEN)

    def test_unicode_is_encoded_as_utf8_bytes(self):
        encoded, meta = encode("ก")
        ids, mask = encoded
        self.assertEqual(ids[:3], [b + 1 for b in "ก".encode("utf-8")])
        self.assertEqual(sum(mask), len("ก".encode("utf-8")))
        self.assertEqual(meta["bytes"], len("ก".encode("utf-8")))

    def test_oversized_input_is_blocked_not_truncated(self):
        encoded, meta = encode("x" * (MAX_SEQ_LEN + 1))
        self.assertIsNone(encoded)
        self.assertEqual(meta["status"], "BLOCKED")
        self.assertEqual(meta["reason"], "INPUT_EXCEEDS_256")

    def test_candidate_encoder_retains_original_candidate(self):
        result = encode_candidate(self.task, self.candidate)
        self.assertIs(result["candidate"], self.candidate)
        self.assertEqual(result["meta"]["status"], "OK")


if __name__ == "__main__":
    unittest.main()
