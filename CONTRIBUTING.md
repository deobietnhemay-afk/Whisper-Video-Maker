# Contributing

Thanks for helping improve Whisper Video Maker.

## Before opening a pull request

Run the local checks from the project root:

```bash
for f in ./*.sh; do bash -n "$f" || exit 1; done
python3 -m py_compile ./*.py setup/*.py tests/*.py
python3 -m unittest discover -s tests -v
```

## Change rules

- Keep the current Linux pipeline working unless a change explicitly targets it.
- Do not commit MP3/MP4/WAV/FLAC files, generated VTT/ASS, model weights, caches, virtual environments, or credentials.
- Do not silently switch ASR/alignment models or download a CUDA build on the CPU configuration.
- Any automatic installation must be targeted, version-aware, disk-space-aware, and must verify the result.
- Preserve user source media on failures. Document any operation that deletes user-selected files.
- Add tests for bug fixes and new behavior. Keep lyric repeats at different timestamps distinct from duplicated cues at the same timestamp.

## Platform scope

The integrated automatic setup currently targets Ubuntu/Debian and APT-based derivatives. Windows/WinGet and macOS/Homebrew support are not implemented yet.
