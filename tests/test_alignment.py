import sys
import tempfile
import unittest
import types
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import subtitle_pipeline as pipeline  # noqa: E402


class VietnameseAlignmentPreparationTests(unittest.TestCase):
    def test_vtt_entities_and_speaker_markers_are_removed(self):
        with tempfile.TemporaryDirectory() as temporary:
            vtt = Path(temporary) / "input.vtt"
            vtt.write_text(
                "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n"
                "&gt;&gt; Em hãy ở lại.\n",
                encoding="utf-8",
            )
            cues = pipeline.parse_vtt(vtt)
        self.assertEqual(cues[0]["text"], "Em hãy ở lại.")

    def test_alignment_copy_removes_punctuation_without_changing_display_text(self):
        source = "&gt;&gt; Vì sợ, chẵn song?!"
        self.assertEqual(
            pipeline.prepare_alignment_text(source),
            "vì sợ chẵn song",
        )
        self.assertEqual(source, "&gt;&gt; Vì sợ, chẵn song?!")

    def test_short_one_word_alignment_is_accepted(self):
        result = {
            "word_segments": [
                {"word": "anh", "start": 1.12, "end": 1.31}
            ]
        }
        aligned = pipeline.get_plausible_alignment(
            result, "anh", 1.0, 1.4
        )
        self.assertIsNotNone(aligned)
        self.assertAlmostEqual(aligned[0], 1.12)
        self.assertAlmostEqual(aligned[1], 1.31)

    def test_no_word_timestamps_use_safe_fallback(self):
        self.assertIsNone(
            pipeline.get_plausible_alignment(
                {"word_segments": []}, "em o lai", 2.0, 3.0
            )
        )


    def test_loader_uses_pinned_custom_architecture_and_checks_weights(self):
        with tempfile.TemporaryDirectory() as temporary:
            model_code = Path(temporary) / "model_handling.py"
            model_code.write_text(
                "class FakeModel:\n"
                "    def __init__(self): self.feature_transform = object(); self.eval_called = False\n"
                "    def to(self, device): return self\n"
                "    def eval(self): self.eval_called = True; return self\n"
                "class Wav2Vec2ForCTC:\n"
                "    @classmethod\n"
                "    def from_pretrained(cls, *args, **kwargs): return FakeModel(), {\n"
                "        'missing_keys': [], 'unexpected_keys': [], 'mismatched_keys': []}\n",
                encoding="utf-8",
            )
            fake_hub = types.ModuleType("huggingface_hub")
            fake_hub.hf_hub_download = lambda **kwargs: str(model_code)
            fake_transformers = types.ModuleType("transformers")

            class Tokenizer:
                pad_token = "<pad>"
                def get_vocab(self): return {"a": 0, "|": 1, "<pad>": 2}

            class Processor:
                tokenizer = Tokenizer()
                @classmethod
                def from_pretrained(cls, *args, **kwargs): return cls()

            fake_transformers.Wav2Vec2Processor = Processor
            with patch.dict(sys.modules, {
                "huggingface_hub": fake_hub,
                "transformers": fake_transformers,
            }):
                model, metadata = pipeline.load_vietnamese_align_model("cpu")

        self.assertTrue(model.eval_called)
        self.assertEqual(metadata["language"], "vi")
        self.assertEqual(metadata["type"], "huggingface")
        self.assertIn("<pad>", metadata["dictionary"])

    def test_loader_rejects_missing_feature_transform_weights(self):
        with tempfile.TemporaryDirectory() as temporary:
            model_code = Path(temporary) / "model_handling.py"
            model_code.write_text(
                "class FakeModel:\n"
                "    def __init__(self): self.feature_transform = object()\n"
                "    def to(self, device): return self\n"
                "    def eval(self): return self\n"
                "class Wav2Vec2ForCTC:\n"
                "    @classmethod\n"
                "    def from_pretrained(cls, *args, **kwargs): return FakeModel(), {\n"
                "        'missing_keys': ['feature_transform.linear1.weight'],\n"
                "        'unexpected_keys': [], 'mismatched_keys': []}\n",
                encoding="utf-8",
            )
            fake_hub = types.ModuleType("huggingface_hub")
            fake_hub.hf_hub_download = lambda **kwargs: str(model_code)
            fake_transformers = types.ModuleType("transformers")

            class Tokenizer:
                pad_token = "<pad>"
                def get_vocab(self): return {"a": 0, "<pad>": 1}

            class Processor:
                tokenizer = Tokenizer()
                @classmethod
                def from_pretrained(cls, *args, **kwargs): return cls()

            fake_transformers.Wav2Vec2Processor = Processor
            with patch.dict(sys.modules, {
                "huggingface_hub": fake_hub,
                "transformers": fake_transformers,
            }):
                with self.assertRaisesRegex(RuntimeError, "feature_transform"):
                    pipeline.load_vietnamese_align_model("cpu")

    def test_display_merge_retains_source_cue_indexes(self):
        cues = [
            {"start": 0.0, "end": 1.0, "text": "Em hãy"},
            {"start": 1.1, "end": 2.0, "text": "ở lại"},
            {"start": 4.0, "end": 5.0, "text": "Mưa rơi."},
        ]
        merged = pipeline.merge_cues(cues)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["_member_indices"], [0, 1])
        self.assertEqual(merged[1]["_member_indices"], [2])
        self.assertEqual(merged[0]["text"], "Em hãy ở lại")


if __name__ == "__main__":
    unittest.main(verbosity=2)
