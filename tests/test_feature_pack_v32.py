import ast
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FeatureManagerTests(unittest.TestCase):
    def test_export_presets_are_present(self):
        data = json.loads((ROOT / "config/project_profiles.json").read_text(encoding="utf-8"))
        self.assertEqual(data["export_profiles"]["tiktok_1080x1920"]["width"], 1080)
        self.assertEqual(data["export_profiles"]["tiktok_1080x1920"]["height"], 1920)
        self.assertIn("youtube_1080p", data["export_profiles"])

    def test_model_profiles_are_supported_by_openai_whisper_cli(self):
        src = (ROOT / "setup/feature_manager.py").read_text(encoding="utf-8")
        self.assertIn('"tiny"', src)
        self.assertIn('"small"', src)
        self.assertIn('"large"', src)

    def test_model_setting_is_read_from_local_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "Whisper"
            (project / "setup").mkdir(parents=True)
            shutil.copy2(ROOT / "setup/feature_manager.py", project / "setup/feature_manager.py")
            shutil.copy2(ROOT / "config/project_profiles.json", project / "config.json")
            state = project / ".state"
            state.mkdir()
            (state / "feature-settings.json").write_text(json.dumps({"asr_model": "base"}), encoding="utf-8")
            # The module binds ROOT to its copied location; call the CLI.
            result = subprocess.run([os.sys.executable, str(project / "setup/feature_manager.py"), "get", "asr-model"],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "base")

    def test_export_profile_returns_six_fields(self):
        result = subprocess.run([os.sys.executable, str(ROOT / "setup/feature_manager.py"), "get-export"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.rstrip("\n").split("\t")), 6)

    def test_offline_toggle_persists_in_local_state(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "Whisper"
            (project / "setup").mkdir(parents=True)
            (project / "config").mkdir()
            shutil.copy2(ROOT / "setup/feature_manager.py", project / "setup/feature_manager.py")
            shutil.copy2(ROOT / "config/project_profiles.json", project / "config/project_profiles.json")
            result = subprocess.run([os.sys.executable, str(project / "setup/feature_manager.py"), "menu"],
                                    input="6\n0\n", capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            state = project / ".state/offline.enabled"
            self.assertEqual(state.read_text(encoding="utf-8").strip(), "1")

    def test_custom_project_profile_is_saved_locally(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "Whisper"
            (project / "setup").mkdir(parents=True)
            (project / "config").mkdir()
            shutil.copy2(ROOT / "setup/feature_manager.py", project / "setup/feature_manager.py")
            shutil.copy2(ROOT / "config/project_profiles.json", project / "config/project_profiles.json")
            result = subprocess.run([os.sys.executable, str(project / "setup/feature_manager.py"), "menu"],
                                    input="8\n2\nmy_music\n0\n", capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            profiles = json.loads((project / ".state/user-project-profiles.json").read_text(encoding="utf-8"))
            self.assertIn("my_music", profiles)
            self.assertEqual(profiles["my_music"]["asr_model"], "small")


class AudioPreprocessorTests(unittest.TestCase):
    def test_normalize_preset_builds_alignment_only_mono_command(self):
        from setup.audio_preprocessor import build_command
        command = build_command(Path("input.mp3"), Path("output.wav"), "normalize")
        self.assertIn("16000", command)
        self.assertIn("pcm_s16le", command)
        self.assertIn("loudnorm=I=-18:TP=-1.5:LRA=11", command)

    def test_denoise_preset_adds_ffmpeg_denoiser(self):
        from setup.audio_preprocessor import build_command
        command = build_command(Path("input.mp3"), Path("output.wav"), "denoise")
        self.assertTrue(any("afftdn" in token for token in command))


class SubtitleQualityTests(unittest.TestCase):
    def test_reports_short_long_and_overlapping_cues_without_rewriting(self):
        from setup.subtitle_quality import inspect
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.vtt"
            content = "WEBVTT\n\n00:00:00.000 --> 00:00:00.100\nA\n\n00:00:00.010 --> 00:00:12.000\nB\n"
            path.write_text(content, encoding="utf-8")
            before = path.read_text(encoding="utf-8")
            code, issues = inspect(path)
            self.assertEqual(code, 0)
            self.assertTrue(any("ngắn" in x for x in issues))
            self.assertTrue(any("dài" in x for x in issues))
            self.assertTrue(any("chồng" in x for x in issues))
            self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_malformed_timestamp_is_structural_error(self):
        from setup.subtitle_quality import inspect
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.vtt"
            path.write_text("WEBVTT\n\n00:00:04.000 --> 00:00:03.000\nWrong\n", encoding="utf-8")
            code, issues = inspect(path)
            self.assertEqual(code, 2)
            self.assertTrue(issues)


class PreviewBuilderTests(unittest.TestCase):
    def test_preview_builder_clamps_cues_to_preview_end(self):
        from setup.preview_builder import parse_cues
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.vtt"
            path.write_text(
                "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\nOne\n\n00:00:35.000 --> 00:00:40.000\nTwo\n",
                encoding="utf-8",
            )
            cues, malformed = parse_cues(path)
            self.assertEqual(malformed, 0)
            self.assertEqual(len(cues), 2)
            self.assertEqual(cues[0][2], "One")
            from setup.preview_builder import clip_cues
            clipped = clip_cues(cues, 30)
            self.assertEqual(len(clipped), 1)
            self.assertEqual(clipped[0], (1.0, 4.0, "One"))


class AudioFingerprintTests(unittest.TestCase):
    def test_exact_sha_detects_duplicate_files(self):
        from setup.audio_fingerprint import sha_file
        with tempfile.TemporaryDirectory() as temp:
            a = Path(temp) / "a.mp3"
            b = Path(temp) / "b.mp3"
            a.write_bytes(b"same-audio")
            b.write_bytes(b"same-audio")
            self.assertEqual(sha_file(a), sha_file(b))


class PipelineIntegrationTests(unittest.TestCase):
    def test_main_menu_exposes_batch_queue(self):
        src = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        self.assertIn('echo "4) Hàng đợi xử lý (Batch Queue)"', src)
        self.assertIn("start_batch_queue", src)

    def test_batch_mode2_preserves_selected_sources(self):
        src = (ROOT / "mode2-worker.sh").read_text(encoding="utf-8")
        self.assertIn('WHISPER_KEEP_INPUTS', src)
        self.assertIn("Batch Queue giữ nguyên MP3/VTT nguồn", src)

    def test_make_video_uses_export_profile_and_quality_gate(self):
        src = (ROOT / "make-video.sh").read_text(encoding="utf-8")
        self.assertIn("get-export", src)
        self.assertIn("subtitle_quality.py", src)
        self.assertIn("--resolution", src)

    def test_mode1_reads_selected_asr_model(self):
        src = (ROOT / "mode1-worker.sh").read_text(encoding="utf-8")
        self.assertIn('get asr-model', src)
        self.assertIn('--model "$ASR_MODEL"', src)

    def test_offline_mode_blocks_online_updater(self):
        src = (ROOT / "setup/updater.py").read_text(encoding="utf-8")
        self.assertIn("Offline Mode đang bật", src)

    def test_audio_preprocessing_defaults_off(self):
        tree = ast.parse((ROOT / "setup/feature_manager.py").read_text(encoding="utf-8"))
        value = next(ast.literal_eval(node.value) for node in tree.body
                     if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "DEFAULTS")
        self.assertFalse(value["audio_preprocess"]["enabled"])

    def test_preview_uses_clipped_audio_and_subtitle_before_alignment(self):
        src = (ROOT / "make-video.sh").read_text(encoding="utf-8")
        self.assertIn("preview_builder.py", src)
        self.assertLess(src.index("preview_builder.py"), src.index("subtitle_pipeline.py"))

    def test_preview_disk_preflight_uses_clipped_audio_duration(self):
        src = (ROOT / "make-video.sh").read_text(encoding="utf-8")
        check = src.index("--check-render")
        preview = src.index("preview_builder.py")
        self.assertLess(preview, check)
        self.assertIn('--check-render "$PIPE_AUDIO"', src)

    def test_maintenance_opens_feature_manager(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            project = home / "Whisper"
            (project / "setup").mkdir(parents=True)
            (project / "config").mkdir()
            shutil.copy2(ROOT / "video-maker.sh", project / "video-maker.sh")
            shutil.copy2(ROOT / "setup/feature_manager.py", project / "setup/feature_manager.py")
            shutil.copy2(ROOT / "config/project_profiles.json", project / "config/project_profiles.json")
            env = os.environ.copy()
            env["HOME"] = str(home)
            env["WHISPER_SKIP_AUTO_SETUP"] = "1"
            result = subprocess.run(["bash", str(project / "video-maker.sh")],
                                    input="3\n10\n0\n0\n", text=True,
                                    capture_output=True, env=env, timeout=10, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("CẤU HÌNH DỰ ÁN", result.stdout)
            self.assertIn("Audio Fingerprint", result.stdout)

    def test_batch_queue_is_reachable_from_main_menu(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            project = home / "Whisper"
            project.mkdir()
            shutil.copy2(ROOT / "video-maker.sh", project / "video-maker.sh")
            env = os.environ.copy()
            env["HOME"] = str(home)
            env["WHISPER_SKIP_AUTO_SETUP"] = "1"
            result = subprocess.run(["bash", str(project / "video-maker.sh")],
                                    input="4\n0\n0\n", text=True,
                                    capture_output=True, env=env, timeout=10, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("BATCH QUEUE", result.stdout)
            self.assertIn("Đã thoát.", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
