# Incremental Project Updater

## User workflow

1. Download an update ZIP to `~/Downloads` using the exact name `Whisper-vX.Y-update.zip`.
2. Open Whisper Video Maker → `3) Bảo trì` → `8) Updater`.
3. Choose `1) Cài bản cập nhật trong Downloads`, select the ZIP and confirm.
4. Restart Whisper after success so the currently running shell loads the new files.
5. If the update breaks the project, open the same menu and choose `2) Khôi phục bản cập nhật gần nhất`.

Only the selected update ZIP is deleted after an apply attempt, including validation failure or cancellation. Other downloaded files are untouched.

## Patch compatibility rules

- Project versions use `MAJOR.MINOR`, for example `3.1`, `3.2`, `3.3`; `4.0` is reserved for a major release.
- An update manifest must match the installed `VERSION` exactly (`from_version`).
- The target `VERSION` must be newer and must be included in the payload.
- Every payload entry contains a `base_sha256` of the installed source file (or `null` only for a new file) and a `sha256` of the new payload.
- The ZIP must contain exactly the manifest and its listed payload files.
- The updater rejects local edits to a target file instead of overwriting them.
- The updater does not support deleting project files in a patch.
- Model, cache, state, virtual-environment, log, and media paths are blocked.
- Only regular files with mode `0644` or `0755` are accepted.

## Release package generation

Build the source and target directories from clean release commits/tags. Change `VERSION` in the target directory, then list every changed application file explicitly. Always include `VERSION`.

```bash
python3 tools/build_update.py \
  --from-dir /path/to/clean-v3.2 \
  --to-dir /path/to/clean-v3.3 \
  --files VERSION video-maker.sh setup/project_updater.py \
          tests/test_project_updater.py docs/INCREMENTAL_UPDATER.md \
  --output ~/Downloads
```

This creates `Whisper-v3.3-update.zip`. The tool never walks the whole project; the explicit file list prevents media, model files, local state, or virtual environments from entering a patch accidentally.

## Integrity and trust

SHA-256 verifies that payload bytes and installed base files match the manifest. It detects corruption and version drift but is not a publisher signature: someone who can replace the ZIP can also replace its manifest. Users should install updates only from the project's trusted GitHub Releases. A future signed-update implementation needs a publisher private key kept outside the repository and a pinned public key distributed with the app.
