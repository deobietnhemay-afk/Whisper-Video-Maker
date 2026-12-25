# Whisper Video Maker

Linux-first pipeline for turning MP4 into MP3/VTT and rendering one or multiple MP3/VTT pairs into MP4.

## Linux setup

Supported automatic system setup: Ubuntu/Debian and derivatives using APT.

1. Place this folder at `~/Whisper`.
2. Start with:

   ```bash
   cd ~/Whisper
   bash video-maker.sh
   ```

3. On every launch the app runs a read-only quick check. It checks installed package metadata instead of importing heavy ML frameworks. If a required system package, Python dependency, or active model cache is missing, it opens the interactive updater and offers to install/download only the missing parts.

Manual setup/check commands:

```bash
bash updater.sh              # install/download missing dependencies and active models
bash updater.sh --quick-check # fast, read-only preflight; skips tests and loading the model into RAM
bash updater.sh --check       # full read-only check, including a real offline alignment-model load when RAM permits
bash updater.sh --skip-models # repair dependencies without downloading model weights
```

The Auto Checker is ON by default. In **Bảo trì → 7) Bật/tắt Auto Checker**, you can switch it OFF or ON persistently. The choice is stored locally in `.state/auto-check.enabled` and is not uploaded to GitHub. When OFF, startup skips both the quick-check and the automatic setup prompt; run `bash updater.sh` manually when you want to check or repair dependencies/models.

The automatic setup can also be bypassed for one launch with:

```bash
WHISPER_SKIP_AUTO_SETUP=1 bash video-maker.sh
```

The menus redraw in place on an interactive terminal instead of accumulating below each other. After a Mode 2 operation, the app returns to the Mode 2 submenu so another pair or batch can be selected; choose `0` there to return to the main menu. Choose `0` in Maintenance to return to the main menu, and `0` at the main menu to exit. Operation output remains visible until Enter is pressed. Non-interactive/scripted runs do not emit terminal clear codes.

## Storage and recovery rules

- Uses CPU-only PyTorch wheels; does not install CUDA on the current CPU pipeline.
- Disables pip download cache for setup operations.
- Reuses cached models and downloads only missing files from the configured model repository.
- Fresh installs share one Python environment for Whisper and WhisperX, with a small compatibility shim, to avoid duplicating the multi-GB PyTorch stack.
- Existing `venv/` and `whisperx-venv/` directories are preserved; the updater does not delete or rebuild them automatically.
- Low-disk prompts default to NO. `--yes` does not bypass the low-disk guard; `--force-low-space` is an explicit override.
- MP3/MP4/VTT/ASS user files, model caches, and existing environments are never deleted by the updater.

## Maintenance tools

The main menu includes **Bảo trì (dung lượng / dependency)**:

- Disk Manager reports project environments, Whisper/Hugging Face model caches, pip cache, temporary workspaces, output folders, and free space on their filesystems.
- Safe cleanup can remove only old Whisper-owned temporary folders under the configured temp directory (default 72 hours, and only when no same-user process is using them). Pip cache removal is separate and explicitly confirmed because it may be shared with other Python projects. Model caches, virtual environments, MP3/MP4/VTT/ASS files, and recovery staging folders are protected.
- Dependency Version Manager captures exact installed package versions after `pip check` and core-import checks, detects later drift, and can explicitly restore a compatible snapshot. It never upgrades packages automatically. Restore requires confirmation, checks Python/platform compatibility, uses CPU PyTorch wheels, disables pip cache, and has a free-space guard.
- Local snapshots live under `.state/dependency-locks/` and are git-ignored. They are machine/environment-specific; review them before creating a portable release lock for GitHub.

CLI tools:

```bash
python3 setup/disk_manager.py --report
python3 setup/disk_manager.py --clean
python3 setup/dependency_manager.py --report
python3 setup/dependency_manager.py --capture
python3 setup/dependency_manager.py --refresh
python3 setup/dependency_manager.py --restore
```

Before large operations, Disk Manager estimates temporary space for merged FLAC and MP4 rendering. If the estimate is not met, the process stops by default and lets the user explicitly confirm or move temporary work to another filesystem with `WHISPER_TEMP_DIR=/path/to/fast-or-large-disk`. The estimate is a safety estimate, not a guarantee of exact final file size.

## Pipeline

- Mode 1: MP4 → MP3 + Vietnamese VTT.
- Mode 2: one MP3/VTT pair → MP4, or multiple matching pairs → one MP4.
- Whisper Small performs ASR. WhisperX uses the pinned Vietnamese alignment checkpoint and custom model architecture.
- Subtitle processing supports filtering, alignment recovery, duplicate-cue handling, single-line ASS output, and long-line fitting.

## Hướng dẫn sử dụng tiếng Việt

Trong ứng dụng, chọn **5) Hướng dẫn sử dụng** ở menu chính. Tài liệu đầy đủ nằm tại [docs/HUONG_DAN_SU_DUNG_VI.md](docs/HUONG_DAN_SU_DUNG_VI.md). Các menu cũng có chú thích ngắn ngay dưới từng lựa chọn.

## Documentation

- [Linux auto setup and recovery](docs/LINUX_AUTO_SETUP.md)
- [Model licensing notice](docs/MODEL_NOTICES.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

The configured Vietnamese alignment checkpoint is published under CC BY-NC 4.0. Review that license and all upstream model/dependency terms before redistribution or commercial use. The software repository's license must be chosen separately; no project license is implied by this README.

## Project updater and versioning

Current project version is stored in `VERSION` (currently `1.0`). Small compatible
updates use `MAJOR.MINOR` increments (`3.3`, `3.4`); `4.0` is reserved for a
major/breaking release. A downloaded incremental package is named exactly:

```text
Whisper-v3.3-update.zip
```

Place the package in `~/Downloads`, then open **Bảo trì → 8) Updater → 1) Cài
bản cập nhật trong Downloads**. The updater checks the exact source version,
per-file base hashes, target hashes, safe paths, protected data locations and
free disk space before asking for confirmation. It backs up replaced files to
`.state/updater/backups/` and can restore the most recent update from **Updater
→ 2) Khôi phục bản cập nhật gần nhất**. After an apply attempt, the selected
update ZIP is deleted automatically whether validation/application succeeds,
fails or is declined. Other ZIPs are untouched.

The patch format only adds/replaces explicitly listed project files. It cannot
delete project files and rejects updates to `.state`, virtual environments,
model/cache folders, logs, or user media. SHA-256 checks detect corruption and
base-version drift; they do not authenticate who published a ZIP. Only install
update packages obtained from the project's trusted release source. A future
signed-update design requires a separately managed publisher signing key.

Maintainers build an incremental patch from two clean project directories using
an explicit file list (always include `VERSION`):

```bash
python3 tools/build_update.py \
  --from-dir /path/to/clean-v3.2 \
  --to-dir /path/to/updated-v3.3 \
  --files VERSION video-maker.sh setup/project_updater.py tests/test_project_updater.py \
  --output ~/Downloads
```

This creates `Whisper-v3.3-update.zip`. It packages only the listed files; it
does not include environments, model weights, cache, or media. The updater
requires the installed `VERSION` and each listed base file to match the source
release, so updates are incremental and must be built against the correct base.

## Feature Pack v3.2

The v3.2 Linux incremental update adds:
- **Audio Preprocessor** (OFF by default): optional FFmpeg normalization or denoising for a temporary ASR/alignment-only 16 kHz mono WAV. It is not vocal separation and never replaces the original render audio.
- **Batch Queue** from the main menu: process multiple MP4s sequentially, or multiple matched MP3/VTT pairs into separate MP4 files. Batch Mode 2 keeps source files; single Mode 2 keeps its existing delete-on-success rule.
- **Export Profiles**: YouTube 1080p, TikTok portrait 1080x1920, and square 1080; ASS canvas follows the selected profile.
- **Subtitle Quality Gate**: reports malformed, overlapping, too-short/long or out-of-range cues. Structural corruption blocks render; warnings do not rewrite lyrics.
- **Model Profiles**: tiny/base/small/medium/large Whisper ASR choices. Small remains the default; larger models warn about disk/RAM and use higher storage guards. Alignment model is separate.
- **Preview Mode**: processes only the first configured 10–180 seconds for a fast preview; OFF by default.
- **Offline Mode**: blocks model/package downloads while allowing local cache checks.
- **Audio Fingerprint**: detects exact-file duplicates or decoded-PCM duplicates; report-only, never deletes media.
- **Project Profiles**: balanced, TikTok, YouTube and square combinations, plus save/delete custom profiles. Machine-local settings live in `.state/feature-settings.json`.

Open `Bảo trì → 10) Công cụ nâng cao` for configuration. Batch Queue is available from the main menu as option `4`.


### Maintenance menu (Linux v1.0)
- `8) Updater`: apply a small project patch ZIP / rollback.
- `9) Auto Setup`: manually check and install missing dependencies/models; available even with Auto Checker OFF. In Offline Mode it performs local check-only.
- `10) Advanced Tools`: audio, model, export, preview, offline, fingerprint and project profiles.
