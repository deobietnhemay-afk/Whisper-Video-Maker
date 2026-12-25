# Feature Pack v3.2 (Linux)

## Batch Queue

Main menu `4) Hàng đợi xử lý` supports:
- multiple MP4 files processed sequentially into numbered MP3/VTT pairs;
- multiple MP3 files matched to same-stem VTT files and rendered as separate MP4s.

Batch Mode 2 deliberately preserves source MP3/VTT files. Single Mode 2 retains its existing delete-on-success behavior.

## Audio Preprocessor

Disabled by default. When enabled, FFmpeg creates a temporary 16 kHz mono PCM WAV for ASR/alignment only. The original extracted MP3 and final render audio are not replaced.
- `normalize`: single-pass loudness normalization.
- `denoise`: high-pass/low-pass + FFmpeg `afftdn` + normalization.

This is audio conditioning, not vocal isolation/separation. It can change recognition/alignment results, so compare before/after on representative music before enabling globally. Temporary disk capacity is checked first.

## Export Profiles

Built-in profiles in `config/project_profiles.json`:
- `youtube_1080p` (1920x1080)
- `tiktok_1080x1920` (1080x1920)
- `square_1080` (1080x1080)

FPS, x264 preset, CRF and audio bitrate are profile-backed. ASS PlayRes and safe margins follow the selected resolution.

## Subtitle Quality Gate

Runs after the second VTT filter. It checks malformed/empty cues, very short/long cues, long text, time overlap, same-text overlap and cue timestamps beyond the audio duration. Structural errors stop rendering; quality warnings are report-only. It never edits cue text or automatically removes lyrics.

## Model Profiles

ASR profiles use OpenAI Whisper CLI models: tiny, base, small, medium, large. Default remains `small`. Selecting a model changes the local active setting; Auto Checker downloads it only if missing. Larger models display storage/RAM warnings and have higher free-space thresholds. Alignment model remains separate and unchanged.

## Preview Mode

When enabled, `make-video.sh` creates a short preview audio/VTT input before filtering and WhisperX. Only the configured first 10–180 seconds are processed and rendered, so this reduces alignment/render time. The original media is not modified. Preview defaults OFF.

## Offline Mode

Persisted in `.state/offline.enabled`. When ON, Hugging Face/Transformers/PIP network access is disabled and updater install/download operations are blocked. Read-only cache checks remain available. Missing dependencies/models cause a clear error instead of silently reaching the network.

## Audio Fingerprint

Scans MP3/WAV/FLAC/M4A/OGG/OPUS/AAC files in the bán-thành-phẩm MP3 folder and Downloads. Quick mode hashes exact file bytes; full mode hashes decoded mono 8 kHz PCM through FFmpeg, which can take longer. It reports duplicate groups only and never deletes/moves files. It is not a perceptual music-recognition service and may not identify lossy re-encodes whose decoded samples differ.

## Project Profiles

Profiles `balanced`, `tiktok`, `youtube`, `square` select coherent combinations of ASR model, export profile, audio processing, quality gate and preview settings. You can save/delete custom combinations from the Project Profiles submenu. Per-machine settings and custom profiles are stored under `.state/` and remain out of Git.

## Settings access

Open `3) Bảo trì → 10) Công cụ nâng cao`. The Batch Queue is in the main menu at `4`.
