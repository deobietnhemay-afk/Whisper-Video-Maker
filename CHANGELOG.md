# Changelog

## v1.0 – Public release

## Linux integrated release

- Added automatic, read-only dependency/model preflight before the main menu.
- Added interactive APT + Python environment + model setup when required items are missing.
- Added a fast check that reads package metadata and model-cache status without importing PyTorch/WhisperX or loading the alignment checkpoint into RAM.
- Retained CPU-only PyTorch installation, no pip cache, disk-space guards, and existing virtual-environment preservation.
- Updated the Layer 3 diagnostic for foreground execution, multi-pair mode, and the integrated updater.
- Bundled the current subtitle filtering, WhisperX alignment recovery/context, duplicate-cue protection, one-line ASS, and AutoFit features.


## Integrated Linux v1 – Disk and dependency management
- Added Disk Manager reports for project environments, model caches, pip cache, temp workspaces, outputs, and filesystem free space.
- Added conservative cleanup for stale Whisper-owned temp folders; protects models, venvs, media, and recovery staging.
- Added low-disk preflight before FLAC merge and MP4 render; supports `WHISPER_TEMP_DIR`.
- Added Dependency Version Manager snapshots, drift reporting, and explicit guarded restore. No automatic package upgrades.
- Added maintenance submenu to the main app.


## Menu and Auto Checker refinement
- Changed the main menu to a persistent loop; `0` in Maintenance now returns to the main menu, while `0` at the main menu exits.
- Added a persistent Auto Checker ON/OFF switch in Maintenance (option 7). It defaults to ON; OFF skips startup quick-check and automatic setup.
- Stored the preference in the git-ignored `.state/auto-check.enabled` file.
- Added shell integration tests for menu navigation, default-on behavior, persistence, and disabled-checker behavior.


## Menu navigation UI
- Clear and redraw menus in-place on interactive terminals instead of appending duplicate menus.
- Keep Mode 2 submenu open after a single/multi operation so another selection can be made; `0` returns to main menu.
- Pause after operations so results remain readable before the next screen.
- Scripted/non-interactive sessions keep plain output without ANSI clear codes.

## v3.1 – Incremental project updater
- Added project version tracking in `VERSION`.
- Added Maintenance → 8) Updater to apply small version-to-version ZIP patches from Downloads.
- Added strict manifest, source-version, base-file SHA-256 and payload SHA-256 validation.
- Added protected-path rules for virtual environments, model/cache data, local state, logs and media.
- Added automatic per-file backups and rollback of the most recent update.
- Added automatic deletion of only the selected update ZIP after every apply attempt.
- Added a maintainer tool to build incremental patches from an explicit list of files.

## 3.2
- Added optional FFmpeg audio preprocessing for ASR/alignment (temporary 16 kHz mono, OFF by default).
- Added sequential Batch Queue for multiple MP4s or separate MP3/VTT-to-MP4 jobs; batch inputs are preserved.
- Added YouTube, TikTok portrait and square export profiles with matching ASS canvas.
- Added read-only Subtitle Quality Gate before render.
- Added Whisper ASR Model Profiles with per-model storage warnings and free-space guards.
- Added short Preview Mode that trims input audio/VTT before alignment.
- Added persistent Offline Mode that blocks network installs/downloads.
- Added exact-file and decoded-PCM Audio Fingerprint reports; no automatic file deletion.
- Added built-in Project Profiles; local selection remains in .state.


## 3.3 – Vietnamese in-app user guide
- Added a built-in Vietnamese help page accessible from main menu option 5.
- Added concise descriptions to the main menu, Mode 2, Batch Queue, Maintenance, and Advanced Tools menus.
- Clarified the difference between Batch Queue (separate outputs) and multi-pair merge (one combined MP4).
- Documented source-file deletion/retention rules, updater workflow, disk management, dependency snapshots, model settings, preview, offline mode, and project profiles.


## 3.4 – HDSD phân trang bằng số dễ dùng
- Thay trình xem `less/more` bằng trình xem tích hợp, không cần cài thêm công cụ.
- Cuối mỗi trang hiển thị số trang hiện tại/tổng số trang.
- Nhập `2` để sang trang tiếp, `1` để về trang trước, `0` hoặc `Q` để về menu chính.
- Kích thước trang tự điều chỉnh theo chiều cao và chiều rộng Konsole.
- Khi chạy không tương tác, hướng dẫn vẫn được in thành văn bản thuần để log và kiểm thử.


## 3.5 – Auto Setup thủ công độc lập Auto Checker
- Added Maintenance → 9) Auto Setup to manually inspect and install only missing system packages, Python dependencies, and configured models.
- Manual Auto Setup works even when startup Auto Checker is disabled.
- When Offline Mode is enabled, manual Auto Setup runs local check-only mode and never attempts network downloads/installs.
- Moved Advanced Tools from Maintenance option 9 to option 10.
- Kept the existing updater (option 8), project settings, models, caches, virtual environments, and media untouched.
