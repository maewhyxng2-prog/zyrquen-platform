import unittest

import torch

from python_core.ci_repair.v6_ranker import (
    V6Ranker, rank_encoded_candidates, VOCAB_SIZE, MAX_LEN,
)


class V6RankerRuntimeTests(unittest.TestCase):
    def test_state_dict_matches_recovered_tensor_shapes(self):
        model = V6Ranker()
        state = model.state_dict()
        self.assertEqual(tuple(state["emb.weight"].shape), (257, 128))
        self.assertEqual(tuple(state["pos.weight"].shape), (256, 128))
        self.assertEqual(tuple(state["enc.layers.3.self_attn.in_proj_weight"].shape), (384, 128))
        self.assertEqual(tuple(state["head.weight"].shape), (1, 128))
        self.assertEqual(len(state), 52)

    def test_forward_returns_one_score_per_candidate(self):
        model = V6Ranker().eval()
        ids = torch.tensor([[1, 2, 0], [3, 4, 5]], dtype=torch.long)
        mask = torch.tensor([[1, 1, 0], [1, 1, 1]], dtype=torch.long)
        with torch.inference_mode():
            scores = model(ids, mask)
        self.assertEqual(tuple(scores.shape), (2,))
        self.assertTrue(torch.isfinite(scores).all().item())

    def test_encoded_candidate_ranking_is_deterministic(self):
        torch.manual_seed(7)
        model = V6Ranker().eval()
        candidates = [([1, 2, 3], [1, 1, 1]), ([4, 5], [1, 1])]
        first = rank_encoded_candidates(model, candidates)
        second = rank_encoded_candidates(model, candidates)
        self.assertEqual([x["candidate_index"] for x in first],
                         [x["candidate_index"] for x in second])
        self.assertEqual([x["rank"] for x in first], [1, 2])

    def test_rejects_token_outside_vocab(self):
        model = V6Ranker().eval()
        with self.assertRaises(ValueError):
            model(torch.tensor([[VOCAB_SIZE]]), torch.tensor([[1]]))

    def test_rejects_sequence_longer_than_checkpoint_limit(self):
        model = V6Ranker().eval()
        ids = torch.zeros((1, MAX_LEN + 1), dtype=torch.long)
        with self.assertRaises(ValueError):
            model(ids, torch.ones_like(ids))


if __name__ == "__main__":
    unittest.main()
