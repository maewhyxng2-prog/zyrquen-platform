"""Tests that the Exp B authorization callback runs before every AdamW update."""
import unittest
from unittest.mock import patch

from python_core import code_problem_training as training
from python_core.native_neural import NativeTransformerLM
from python_core.native_tokenizer import NativeBPETokenizer


class ExpBOptimizerBoundaryTests(unittest.TestCase):
    def test_authorization_callback_precedes_each_optimizer_update(self):
        train_lines = [
            "def add(a, b): return a + b",
            "def sub(a, b): return a - b",
            "def mul(a, b): return a * b",
            "def div(a, b): return a / b",
        ]
        val_lines = ["def inc(a): return a + 1", "def dec(a): return a - 1"]
        test_lines = ["def square(a): return a * a", "def cube(a): return a * a * a"]
        tokenizer = NativeBPETokenizer.train(
            train_lines, target_vocab_size=48, min_pair_freq=2, version=1
        )
        model = NativeTransformerLM(
            vocab_size=tokenizer.vocab_size,
            d_model=8,
            n_heads=2,
            n_layers=1,
            d_ff=16,
            max_seq_len=32,
            seed=7,
        )
        callback_steps = []
        optimizer_steps = []
        completed_steps = []
        original_step = training._adamw_step

        def authorize(step_number):
            callback_steps.append(step_number)

        def checked_step(*args, **kwargs):
            self.assertTrue(callback_steps, "optimizer update attempted before authorization callback")
            optimizer_steps.append(callback_steps[-1])
            return original_step(*args, **kwargs)

        with patch.object(training, "_adamw_step", side_effect=checked_step):
            result = training._continue_neural_training_from_checkpoint(
                model,
                tokenizer,
                train_lines,
                val_lines,
                test_lines,
                epochs=1,
                lr=0.005,
                grad_accum_steps=1,
                seed=7,
                before_optimizer_step=authorize,
                after_optimizer_step=lambda step, _model, _tokenizer: completed_steps.append(step),
            )

        self.assertTrue(result["ok"], result)
        self.assertGreater(result["optimizer_steps"], 0)
        self.assertEqual(callback_steps, optimizer_steps)
        self.assertEqual(result["optimizer_steps"], len(optimizer_steps))
        self.assertEqual(completed_steps, optimizer_steps)


if __name__ == "__main__":
    unittest.main()
