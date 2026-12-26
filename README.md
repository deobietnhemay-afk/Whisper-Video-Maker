# Whisper Video Maker

A Linux-first application for converting MP4 videos into MP3 audio and Vietnamese VTT subtitles, then rendering one or multiple MP3/VTT pairs into MP4 videos.

Whisper Video Maker combines OpenAI Whisper, WhisperX, FFmpeg and a collection of maintenance tools for managing dependencies, model caches, storage, updates and processing settings.

## Features

- **MP4 → MP3 + VTT:** extract audio and generate Vietnamese subtitles using Whisper.
- **MP3 + VTT → MP4:** render a video with synchronized subtitles.
- **Multi-pair rendering:** combine multiple matching MP3/VTT pairs into one MP4.
- **Batch Queue:** process multiple videos or create separate outputs for multiple MP3/VTT pairs.
- **WhisperX Alignment:** align Vietnamese subtitle timestamps using a pinned alignment checkpoint and its matching custom model architecture.
- **Subtitle Processing:** filtering, alignment recovery, duplicate-cue protection, single-line ASS output and long-line fitting.
- **Export Profiles:** YouTube landscape, TikTok portrait and square video layouts.
- **Audio Preprocessor:** optional FFmpeg normalization or denoising for ASR/alignment.
- **Subtitle Quality Gate:** validate subtitle structure and timing before rendering.
- **Model Profiles:** select Tiny, Base, Small, Medium or Large Whisper ASR models.
- **Preview Mode:** render a short section before processing the full input.
- **Offline Mode:** prevent network downloads and installations.
- **Hardware Optimizer:** inspect available hardware and tune supported CPU/PyTorch processing settings.
- **Maintenance Tools:** manage disk space, dependencies, setup, updates and recovery.

## Platform and requirements

### Supported platform

Automatic system setup is supported on:

- Ubuntu
- Debian
- Linux Mint
- Pop!_OS
- Other Ubuntu/Debian derivatives using APT

The project is Linux-first. Windows and WinGet automatic setup are not currently included.

### Software requirements

The automatic setup checks and installs missing components where supported:

- Python 3.10–3.13
- FFmpeg and FFprobe
- FFmpeg subtitle/libass and H.264/libx264 support
- Python virtual-environment support
- Fontconfig and DejaVu Sans fonts
- `util-linux` for process locking
- Whisper, WhisperX, PyTorch and their configured Python dependencies

The current processing pipeline uses CPU-only PyTorch wheels. CUDA is not installed by the setup process.

### Hardware considerations

Processing requirements depend on the selected Whisper model, audio duration, available RAM and CPU performance.

Small is the default ASR model. Medium and Large require more storage and memory and may be significantly slower on lower-powered CPUs.

## Linux installation and startup

1. Place the project folder at `~/Whisper`.
2. Open Konsole and run:

```bash
cd ~/Whisper
bash video-maker.sh
```

On startup, the application runs a read-only quick check when Auto Checker is enabled.

The check examines installed package metadata, system components and active model-cache status without importing heavy ML frameworks or loading the alignment model into RAM.

When a required component is missing or invalid, the application opens the interactive setup process and offers to install or download only the missing components.

### Manual setup and check commands

Run these commands from the project directory:

```bash
bash updater.sh
```

Interactive setup. Installs or downloads missing dependencies and configured models.

```bash
bash updater.sh --quick-check
```

Fast, read-only preflight. Skips the test suite and heavy model loading.

```bash
bash updater.sh --check
```

Full read-only check. Verifies dependencies and cached models and attempts an offline alignment-model load when available RAM permits.

```bash
bash updater.sh --skip-models
```

Checks and repairs dependencies without pre-downloading model weights.

```bash
bash updater.sh --yes
```

Automatically accepts missing package/model installation prompts. Disk-space protection remains active.

```bash
bash updater.sh --yes --force-low-space
```

Explicitly overrides the setup process's low-space guard. Only use this after checking available disk space.

### Skip automatic startup setup once

For debugging or a one-time startup bypass:

```bash
WHISPER_SKIP_AUTO_SETUP=1 bash video-maker.sh
```

This does not permanently change the Auto Checker setting.

## Main workflow

### Mode 1: MP4 → MP3 + Vietnamese VTT

Use Mode 1 when starting with an MP4 video.

The application:

1. Lets you select an MP4 from `~/Downloads`.
2. Extracts audio.
3. Runs Whisper ASR using the selected model.
4. Processes and aligns the Vietnamese subtitle timestamps.
5. Produces an MP3/VTT pair.

Default output locations:

```text
~/Videos/bán thành phẩm mp3/
~/Videos/bán thành phẩm vtt/
```

Output files are numbered automatically. Files with the same number form a pair, such as `1.mp3` and `1.vtt`.

The original MP4 is preserved.

### Mode 2: MP3 + VTT → MP4

Use Mode 2 when an MP3 and its matching VTT subtitle file are already available.

There are two workflows:

**Single-pair rendering**

Select one MP3 and one VTT to create one MP4.

The selected MP3 and VTT are deleted only after the output MP4 has been created and successfully checked. If the operation is cancelled or fails, the source files are kept.

**Multi-pair merge**

Select at least two MP3 files. The application finds matching VTT files by filename stem.

For example:

```text
1.mp3 + 1.vtt
2.mp3 + 2.vtt
3.mp3 + 3.vtt
```

The selected pairs are combined in the chosen order into one continuous MP4.

All original MP3 and VTT files are preserved. Ambiguous or missing subtitle matches stop the operation before rendering.

### Mode 2 and Batch Queue are different

| Workflow | Input | Output | Source files |
|---|---|---|---|
| Mode 2 – single pair | One MP3/VTT pair | One MP4 | Deleted only after successful render and validation |
| Mode 2 – multi-pair | Multiple matching pairs | One combined MP4 | Preserved |
| Batch Queue – Mode 1 | Multiple MP4 files | Separate MP3/VTT pairs | MP4 files preserved |
| Batch Queue – Mode 2 | Multiple matching MP3/VTT pairs | Separate MP4 files | MP3/VTT files preserved |

### Batch Queue

Batch Queue is available from main menu option `4`.

It processes jobs sequentially:

1. **Multiple MP4 → MP3 + VTT:** each input MP4 generates its own MP3/VTT pair.
2. **Multiple MP3/VTT → separate MP4:** each matching pair generates an individual MP4.

Batch Mode 2 does not merge every input into one long video. It creates separate outputs and preserves source MP3/VTT files.

## Subtitle and audio processing

### Whisper ASR

Whisper performs speech recognition and generates subtitle text.

Available ASR models:

- Tiny
- Base
- Small
- Medium
- Large

Small is the default. Larger models display storage/RAM warnings and use higher free-space guards.

### WhisperX alignment

WhisperX aligns the generated subtitle text with audio timestamps using the configured Vietnamese alignment checkpoint.

The alignment model is separate from the selected Whisper ASR model.

Alignment improves timestamp placement; it does not automatically correct words that Whisper recognized incorrectly.

The project uses a pinned model revision and its matching custom architecture.

### Subtitle processing

The subtitle pipeline includes:

- Subtitle filtering.
- WhisperX alignment and alignment recovery.
- Context-aware alignment handling.
- Duplicate-cue protection.
- Single-line ASS output.
- Long-line fitting and AutoFit.
- Subtitle timing and structure validation.

### Subtitle Quality Gate

The read-only Subtitle Quality Gate checks:

- Empty or malformed subtitle cues.
- Very short or excessively long cues.
- Overlapping timestamps.
- Duplicate-text overlaps.
- Subtitle timestamps beyond the audio duration.
- Structural problems that could affect rendering.

Structural errors can block rendering. Quality warnings are reported without automatically rewriting subtitle text or deleting lyrics.

### Audio Preprocessor

Audio Preprocessor is OFF by default.

When enabled, FFmpeg creates a temporary 16 kHz mono PCM WAV for ASR/alignment processing.

Available presets:

- `normalize`: loudness normalization.
- `denoise`: filtering, FFmpeg noise reduction and normalization.

This feature is audio conditioning, not vocal isolation or vocal separation.

The temporary audio is used for recognition/alignment only. It does not replace the original MP3 or the audio used in the final video.

Temporary disk capacity is checked before processing.

## Advanced Tools

Open:

**Bảo trì → 10) Công cụ nâng cao**

The Advanced Tools menu contains eight configuration areas.

### 1. Audio Preprocessor

Enable or disable audio normalization/denoising and choose the available processing preset.

Disabled by default.

### 2. Export Profiles

Choose a video layout:

| Profile | Resolution |
|---|---:|
| YouTube landscape | 1920 × 1080 |
| TikTok portrait | 1080 × 1920 |
| Square | 1080 × 1080 |

FPS, x264 preset, CRF and audio bitrate are profile-backed settings. ASS subtitle canvas and safe margins follow the selected resolution.

### 3. Subtitle Quality Gate

Enable or disable subtitle validation before rendering.

This check reports structural and timing problems; it does not automatically rewrite subtitle text.

### 4. ASR Model Profiles

Select Tiny, Base, Small, Medium or Large.

Model size, RAM use and processing speed vary. The alignment model is configured separately.

### 5. Preview Mode

Enable or disable short preview rendering.

Preview processes only the configured first 10–180 seconds. It is intended for checking subtitle alignment and video appearance before processing the full input.

Preview is OFF by default and does not modify the original media.

### 6. Offline Mode

Offline Mode is stored locally in:

```text
.state/offline.enabled
```

When enabled, it blocks network access for model and package downloads, including Hugging Face, Transformers and pip operations.

Local cache checks remain available. Missing dependencies or models produce an error rather than silently attempting network access.

Updater installation/download operations are blocked while Offline Mode is enabled.

### 7. Audio Fingerprint

Audio Fingerprint scans supported audio files in:

```text
~/Videos/bán thành phẩm mp3/
~/Downloads/
```

Supported formats include MP3, WAV, FLAC, M4A, OGG, OPUS and AAC.

Two comparison methods are available:

- **Quick:** compares file-byte hashes and detects exact copies.
- **Full:** decodes audio to mono 8 kHz PCM through FFmpeg and compares the decoded audio data.

The tool reports duplicate groups only. It does not automatically delete or move files.

It is not a perceptual music-recognition service and may not identify lossy re-encodes whose decoded samples differ.

### 8. Project Profiles

Built-in profiles:

- Balanced
- TikTok
- YouTube
- Square

Profiles combine settings such as ASR model, export format, audio preprocessing, subtitle quality checking and Preview Mode.

You can:

1. Apply a built-in profile.
2. Apply a saved personal profile.
3. Save the current configuration as a personal profile.
4. Delete a personal profile.

Built-in profiles are stored in:

```text
config/project_profiles.json
```

Machine-local settings and custom profiles are stored under `.state/` and are not intended to be committed to Git.

## Hardware Optimizer

The updated application includes a hardware optimization feature accessible from the Maintenance menu.

Its purpose is to adapt supported processing settings to the available system resources.

The feature includes:

- **Hardware Detection:** gathers CPU and RAM information.
- **CPU Thread Optimization:** adjusts supported CPU thread settings for processing.
- **PyTorch Thread Optimization:** configures supported thread settings for Whisper/WhisperX.
- **Native Hardware Probe:** uses the Rust-based probe when available.
- **Fallback Detection:** uses the Python fallback when the native probe is unavailable.

The optimizer is intended to improve resource utilization across different hardware configurations.

It does not guarantee a fixed speed improvement. Actual performance depends on CPU capability, available RAM, model selection, audio duration and other system conditions.

The current pipeline remains CPU-oriented; this feature does not imply that CUDA or GPU acceleration is installed.

## Maintenance

Open:

**Main menu → 3) Bảo trì (dung lượng / dependency)**

The Maintenance menu provides tools for storage, dependency management, startup checking, setup, updates and recovery.

### 1. Disk Manager – Storage Report

Displays information about:

- Project source files.
- Python environments.
- Whisper model cache.
- Hugging Face model cache.
- pip cache.
- Temporary workspaces.
- MP3/VTT intermediate folders.
- MP4 output folders.
- Available filesystem space.

The report is read-only and does not delete files.

### 2. Disk Manager – Safe Cleanup

Finds old Whisper-owned temporary folders under the configured temporary directory.

Cleanup rules:

- Temporary folders must be older than the configured age, 72 hours by default.
- Folders that appear to be in use by a same-user process are skipped.
- Cleanup requires confirmation.
- Only recognized Whisper-owned temporary folders are eligible.

The following are protected:

- Whisper model caches.
- Hugging Face model caches.
- Python virtual environments.
- MP3, MP4, VTT and ASS user files.
- `.whisper-stage` recovery data.

Pip cache cleanup is a separate operation with its own confirmation because the cache may be shared with other Python projects.

### 3. Dependency Version Manager – Check

Compares currently installed package versions with locally saved dependency snapshots.

It reports dependency drift but does not automatically upgrade or downgrade packages.

### 4. Dependency Version Manager – Capture Snapshot

Creates the first local dependency snapshot.

Snapshot creation requires:

- Successful `pip check`.
- Successful core import checks.
- A working environment suitable for recording.

This snapshot becomes a reference for later comparisons and restoration.

### 5. Dependency Version Manager – Refresh Snapshot

Updates the saved snapshot after the user has deliberately changed dependencies and verified that the environment still works.

It should not be refreshed merely because newer package versions exist.

### 6. Dependency Version Manager – Restore

Attempts to restore the exact package versions saved in the selected snapshot.

Restore safeguards include:

- Manual confirmation.
- Python major/minor compatibility checks.
- Platform and architecture compatibility checks.
- A free-space guard.
- CPU-only PyTorch package installation.
- No automatic removal of unrelated extra packages.

The restore process attempts to roll the environment back to its previous package versions if restoration or subsequent checks fail.

A failed rollback may require manual environment inspection.

### Dependency snapshot storage

Snapshots are machine-specific and stored locally:

```text
.state/dependency-locks/
```

The directory is Git-ignored.

Snapshots record installed package versions and environment metadata. They are not full environment backups, do not include model weights/media and should not be treated as portable release lockfiles.

### 7. Auto Checker

Auto Checker is ON by default.

It runs a lightweight startup check and can open the automatic setup process when required components are missing.

The setting can be switched ON/OFF persistently from Maintenance.

Its local state is stored in:

```text
.state/auto-check.enabled
```

When OFF:

- Startup skips the quick-check.
- Startup skips the automatic setup prompt.
- The application does not permanently disable manual setup.
- Auto Setup remains available from Maintenance option `9`.

The setting is stored locally and is not uploaded to GitHub.

### 8. Project Updater

The Updater provides two operations:

1. Install an incremental project update ZIP from `~/Downloads`.
2. Restore the most recently backed-up update.

Recommended update package naming:

```text
Whisper-vX.Y-updater.zip
```

The updater also recognizes the legacy `Whisper-vX.Y-update.zip` naming pattern.

Before applying a package, it validates:

- Source project version.
- Update manifest.
- Per-file base SHA-256 hashes.
- Payload SHA-256 hashes.
- Target paths and file types.
- Protected data locations.
- Available disk space.

Replaced files are backed up under:

```text
.state/updater/backups/
```

The most recent update can be rolled back from the Updater menu.

Only explicitly listed files can be added or replaced. The patch format does not support deleting project files.

The updater rejects protected paths, including local state, model/cache folders, virtual environments, logs and user media.

The selected update ZIP is deleted automatically after every apply attempt, including failed validation or cancellation. Other ZIP files in Downloads remain untouched.

SHA-256 checks detect corruption and base-version drift. They do not authenticate the publisher. Only use packages obtained from the project's trusted release source.

Offline Mode blocks online update installation.

### 9. Auto Setup

Auto Setup manually checks and installs missing system packages, Python dependencies and configured model files.

It is independent of Auto Checker.

This means:

- Auto Checker OFF does not disable manual Auto Setup.
- Users can launch Auto Setup from Maintenance at any time.
- Only missing components are installed or downloaded.
- Existing environments are preserved.
- Offline Mode changes Auto Setup to local check-only behavior.

When Offline Mode is enabled, Auto Setup does not attempt network downloads or installations.

### 10. Advanced Tools

Opens the configuration menu described in the Advanced Tools section.

### 11. Hardware Optimizer

Opens the hardware detection and processing optimization tools described in the Hardware Optimizer section.

## Storage, temporary files and recovery

Whisper Video Maker uses temporary storage for audio conversion, merged FLAC processing, previews and MP4 rendering.

Before large operations, Disk Manager estimates the required temporary space.

If available space is insufficient, the application stops by default and asks before continuing.

The estimate is a safety estimate, not a guarantee of exact final file size.

### Change the temporary directory

The default temporary location is generally `/tmp`.

To use another filesystem:

```bash
mkdir -p "$HOME/Videos/whisper-temp"
WHISPER_TEMP_DIR="$HOME/Videos/whisper-temp" bash ~/Whisper/video-maker.sh
```

For a low-disk override after independently checking available space:

```bash
WHISPER_ALLOW_LOW_DISK=1 bash ~/Whisper/video-maker.sh
```

Do not use the override when the target filesystem does not have sufficient free space.

### Data protection

The setup and updater processes are designed to preserve existing user data.

They do not automatically delete or rebuild existing Python environments.

The updater does not delete:

- MP3 files.
- MP4 files.
- VTT files.
- ASS files.
- Model caches.
- Existing virtual environments.
- Local project state.
- User media.

Existing `venv/` and `whisperx-venv/` directories are preserved.

For fresh installations, Whisper and WhisperX can share one Python environment through a compatibility shim. This avoids downloading and maintaining duplicate multi-gigabyte PyTorch installations.

## CLI maintenance tools

The following commands can be run from the project root.

### Disk Manager

```bash
python3 setup/disk_manager.py --report
python3 setup/disk_manager.py --clean
```

### Dependency Version Manager

```bash
python3 setup/dependency_manager.py --report
python3 setup/dependency_manager.py --capture
python3 setup/dependency_manager.py --refresh
python3 setup/dependency_manager.py --restore
```

The commands use the same local state and safeguards as the Maintenance menu.

## Project updater and versioning

The installed project version is stored in:

```text
VERSION
```

This file is the source of truth for the installed project version.

Compatible updates use `MAJOR.MINOR` increments. Major or breaking releases should use a new major version.

The project version, GitHub Release tag and updater package filename are separate release fields. Maintainers should verify that they are consistent before publishing.

### User update workflow

1. Obtain the updater ZIP from the project's trusted GitHub Release.
2. Place it in `~/Downloads`.
3. Start Whisper Video Maker.
4. Open **Bảo trì → 8) Updater**.
5. Choose **1) Cài bản cập nhật trong Downloads**.
6. Select the update package and confirm.
7. Restart Whisper Video Maker after a successful update.

To restore the most recent update:

**Bảo trì → 8) Updater → 2) Khôi phục bản cập nhật gần nhất**

### Incremental update package rules

An update package:

- Contains a manifest and explicitly listed files.
- Must match the installed source version.
- Verifies the base SHA-256 hash of every replaced file.
- Verifies the SHA-256 hash of every payload file.
- Includes the target `VERSION`.
- Rejects unsafe paths and protected data locations.
- Cannot delete project files.
- Does not contain model weights, caches, virtual environments or user media.

The updater rejects local modifications to files that do not match the expected base hashes rather than silently overwriting them.

SHA-256 validation detects accidental corruption and version drift. It is not a digital signature and does not prove who created the package.

### Maintainer build example

Build an incremental package from two clean project directories and an explicit list of changed files:

```bash
python3 tools/build_update.py \
  --from-dir /path/to/clean-source-version \
  --to-dir /path/to/clean-target-version \
  --files VERSION video-maker.sh setup/project_updater.py \
  --output ~/Downloads
```

Always include `VERSION` in the file list.

Only the listed files are packaged. The build tool does not automatically include the entire project directory.

Review the manifest and package contents before publishing.

## Vietnamese user guide

The application includes a built-in Vietnamese help page.

Open:

**Main menu → 5) Hướng dẫn sử dụng**

The guide uses an integrated numbered-page viewer and does not require `less` or `more`.

Navigation:

- `2`: next page.
- `1`: previous page.
- `0` or `Q`: return to the main menu.

Page dimensions adjust to the terminal size. In non-interactive sessions, the guide is printed as plain text.

Full guide:

[docs/HUONG_DAN_SU_DUNG_VI.md](docs/HUONG_DAN_SU_DUNG_VI.md)

## Documentation

- [Vietnamese user guide](docs/HUONG_DAN_SU_DUNG_VI.md)
- [Linux auto setup and recovery](docs/LINUX_AUTO_SETUP.md)
- [Disk and dependency management](docs/DISK_AND_DEPENDENCY_MANAGER.md)
- [Feature Pack v3.2](docs/FEATURE_PACK_V3.2.md)
- [Incremental Project Updater](docs/INCREMENTAL_UPDATER.md)
- [Model licensing notice](docs/MODEL_NOTICES.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Menu navigation

- Interactive menus redraw in place instead of repeatedly appending new screens.
- Mode 2 returns to its submenu after an operation so another pair or batch can be selected.
- `0` in a submenu returns to the appropriate parent menu.
- `0` in Maintenance returns to the main menu.
- `0` in the main menu exits the application.
- Operation output remains visible until Enter is pressed.
- Non-interactive/scripted runs do not emit terminal clear codes.

## License

The original Whisper Video Maker project source code is licensed under the MIT License.

See [LICENSE](LICENSE) for the full license text.

The MIT License applies to the project's original source code. It does not override separate licenses or terms for third-party software, Python packages, models, checkpoints or external components.

### Vietnamese alignment model

The configured Vietnamese alignment checkpoint:

`nguyenvulebinh/wav2vec2-base-vi-vlsp2020`

is published under **CC BY-NC 4.0**.

The project loads the matching custom model architecture from a pinned source revision. The model implementation and weights are separate from the project's MIT-licensed source code.

The model's non-commercial restriction remains applicable. Review [docs/MODEL_NOTICES.md](docs/MODEL_NOTICES.md) and all upstream licenses before redistributing or using third-party components commercially.
