WHISPER VIDEO MAKER - LINUX UPDATER v1
=====================================

SUPPORTED PLATFORM
------------------
- Ubuntu, Debian, Linux Mint and Pop!_OS using APT.
- This updater is Linux-first. Windows/WinGet support is not included yet.
- Python 3.10 through 3.13 is selected for the current WhisperX release.

RUN
---
The main app (video-maker.sh) automatically runs a fast, read-only preflight
before showing its menu. If a required package, Python dependency, or model is
missing, it starts the interactive updater and offers to install/download only
what is missing.

Manual commands from the project root:
    bash updater.sh                 # install/download missing dependencies and models
    bash updater.sh --quick-check   # fast read-only check; no tests/model load into RAM
    bash updater.sh --check         # full read-only check, including actual offline model load

Useful modes:
    ./updater.sh --quick-check  # fast read-only check, no model load into RAM
    ./updater.sh --check        # inspect only; no installs/downloads, full model verification
    ./updater.sh --skip-models  # install/verify dependencies, skip model prefetch
    ./updater.sh --yes          # automatically accept missing packages/models

AUTOMATIC STARTUP INTEGRATION
-----------------------------
video-maker.sh runs ./updater.sh --quick-check before showing the menu.
The quick check is read-only: it checks system packages, FFmpeg capabilities,
Installed package metadata, pip consistency, and the configured model cache.
It avoids importing Torch/WhisperX and does not run unit tests or load the large
alignment model into RAM, keeping repeated app startup lighter.
If anything is missing or invalid, video-maker.sh starts the full interactive
updater. The updater asks before system/package/model changes and applies disk
space guards. Set WHISPER_SKIP_AUTO_SETUP=1 for a one-time bypass when debugging.

WHAT IT CHECKS / INSTALLS
-------------------------
System packages (APT, only when missing):
- ffmpeg + ffprobe; verifies subtitles/libass and libx264 support
- python3-venv
- fontconfig + DejaVu Sans fonts
- util-linux (flock, used by the project)

Python environments:
- whisperx-venv: torch, torchvision, torchaudio, WhisperX, Transformers,
  Hugging Face Hub.
- venv: OpenAI Whisper CLI compatibility path used by mode1-worker.sh.

For a FRESH installation, Whisper and WhisperX share whisperx-venv. The updater
creates small compatibility launchers under venv/bin so existing project
scripts continue to work. This avoids installing a second PyTorch distribution.
The venv/ path is then a compatibility shim, not a separately activatable venv.
Use whisperx-venv for Python development.

Existing real venv/ and whisperx-venv/ directories are preserved. The updater
never deletes, rebuilds, or moves an existing environment automatically. If an
existing environment is broken, it reports that state rather than destroying it.

MODEL PREFETCH
--------------
- ASR: reads the active --model value from mode1-worker.sh (currently small).
  It checks the OpenAI Whisper cache and verifies the model file's SHA-256.
- Alignment: reads ALIGN_MODEL_ID and ALIGN_MODEL_REVISION from
  subtitle_pipeline.py, then downloads only the files listed in
  setup/updater_config.json. The current pinned alignment checkpoint is about
  385 MB; audio examples and unrelated repository files are not downloaded.
- Cached models are reused. No model is copied into the project directory.
- Qwen is not part of the current pipeline and is not downloaded by this updater.

STORAGE / SAFETY BEHAVIOUR
--------------------------
- Uses CPU-only PyTorch wheels from the official PyTorch CPU index. This avoids
  installing CUDA runtime wheels on the current CPU-only pipeline.
- Uses --no-cache-dir for pip; no second wheel cache is left behind.
- Does not run apt upgrade, pip upgrade, apt autoremove, or broad package updates.
- Installs only missing packages; Python package versions are pinned in the
  editable setup/updater_config.json file.
- Uses official APT, PyPI (or a user-configured PIP_INDEX_URL), PyTorch CPU,
  and Hugging Face sources. It does not silently switch to an unknown mirror.
- Retries network operations. Hugging Face downloads use its managed cache and
  resume behaviour; Whisper model download verifies its expected SHA-256.
- Checks available disk space before large installs/model downloads. Low-space
  prompts default to NO.
- Never deletes MP3, MP4, VTT, ASS, source code, model cache, or existing venvs.

CUSTOMIZATION
-------------
Edit setup/updater_config.json:
- python.minimum / python.maximum / python.preferred
- package versions and the official CPU wheel index
- environment folder names
- ASR model fallback value if mode1-worker.sh no longer contains an explicit
  --model argument
- alignment files requested from the pinned model repository
- disk-space warning thresholds and pip-cache policy

The active ASR model is read from mode1-worker.sh first. Change that script's
--model value to change which Whisper model the updater prefetches.

IMPORTANT MODEL LICENSE
-----------------------
The current Vietnamese alignment checkpoint is listed as CC BY-NC 4.0 on its
Hugging Face model page. Review its license before any commercial use.

UPDATER DOES NOT
----------------
- Install Qwen3-ASR-1.7B or switch ASR models silently.
- Add CUDA or GPU packages to a CPU-only setup.
- Update already-working Python packages just to chase the newest versions.
- Repair or overwrite a damaged existing venv automatically.
- Claim that a successful dependency check guarantees transcription accuracy.

After setup, run the project normally:
    bash video-maker.sh

To skip automatic preflight for one launch (not recommended unless debugging):
    WHISPER_SKIP_AUTO_SETUP=1 bash video-maker.sh

MODEL LOAD VERIFICATION
-----------------------
After required model files are present, the updater attempts to load the actual
pinned Vietnamese alignment checkpoint in offline mode. It checks that the
custom feature_transform layer is present, then releases the model from RAM.
If currently available RAM is below the configured safety threshold
(minimum_available_ram_gb_for_model_check), the heavy load test is skipped and
reported; cached files are still checked. The check timeout is configurable via
models.verify_load_timeout_seconds.

LOW-DISK OVERRIDE
-----------------
The normal low-disk prompts default to NO. Supplying --yes does not bypass this
protection. Only use --force-low-space after checking free disk space yourself.

EXAMPLES
--------
    ./updater.sh                 # interactive: install/download only missing items
    ./updater.sh --check         # read-only dependency/cache check + safe model-load test
    ./updater.sh --skip-models   # repair packages without prefetching model weights
    ./updater.sh --yes           # auto-accept missing items; low-disk guards remain active
    ./updater.sh --yes --force-low-space  # explicit low-disk override

DISK MANAGER
------------
Open menu item 3 (Bảo trì) -> 1 for a read-only storage report or 2 for
interactive safe cleanup. It reports the project source, Python environments,
Whisper/Hugging Face caches, pip cache, temporary workspaces, and media output
folders. The reported folder sizes can overlap (for example, project totals
include environments); do not add those rows together.

Cleanup only targets old, app-owned Whisper temporary folders in the configured
temporary directory (default age: 72 hours) and skips folders that appear to
be in use by a same-user process. Pip cache purge is a separate explicit
choice because that cache can be shared with other Python projects. Model
caches, virtual environments, user media, and `.whisper-stage` recovery data
are never cleaned by this tool.

For large jobs, the app estimates temporary space before producing merged FLAC
or rendering MP4. To place temporary work on another disk, set
`WHISPER_TEMP_DIR=/path/to/directory` before starting the app. The estimate is
conservative but cannot predict every encoder output size.

DEPENDENCY VERSION MANAGER
--------------------------
Menu item 3 -> 3 reports differences against a local snapshot; 4 captures the
first snapshot; 5 refreshes it after changes have been verified; 6 explicitly
restores locked versions. Snapshot creation requires `pip check` and core
imports to pass. Restore is never automatic, requires confirmation and a free
space check, uses CPU PyTorch wheels, and does not remove extra packages.

Snapshots are machine-local JSON files under `.state/dependency-locks/` and are
git-ignored. They record exact installed distribution versions plus Python and
platform metadata. A snapshot from another Python version or architecture is
not restored. No package is automatically upgraded merely because a newer
version exists.

## Incremental project updates

The app source has a separate project version in `VERSION`. Small compatible
releases use `3.1`, `3.2`, `3.3`; major releases use `4.0`. To apply a patch,
put `Whisper-vX.Y-update.zip` in `~/Downloads`, then use **Bảo trì → 8) Updater
→ 1) Cài bản cập nhật trong Downloads**. The updater validates source version,
base-file SHA-256, payload SHA-256, protected paths and disk space; it backs up
replaced files under `.state/updater/backups/` and supports a rollback from
**Updater → 2) Khôi phục bản cập nhật gần nhất**. It deletes only the selected
update ZIP after every apply attempt. See `docs/INCREMENTAL_UPDATER.md` for the
maintainer package format and build command.
