# Changelog

All notable changes to StreamNado are documented in this file.

## Unreleased

### Security
- Added `validation.py` enforcing a strict media URI scheme allowlist (`file`, `http`, `https`), rejecting control characters/null bytes, embedded URL credentials, remote `file://` hosts, and non-regular local files (directories, FIFOs, devices).
- Enforced URI allowlist validation inside `engine.Player.load()` as a defense-in-depth guard before passing URIs to GStreamer `playbin`.
- Hardened PNG frame capture (`save_snapshot`, `validate_snapshot_path`, `write_bytes_atomic`) with path traversal checks, symlink overwrite refusal, sanitized default filenames, in-memory PNG encoding, and atomic `os.replace` writes.
- Hardened `install.sh` to avoid silent `sudo` elevation, validate `$HOME` and source files, escape `.desktop` `Exec=` values, use atomic temp-file writes, and validate generated desktop entries with `desktop-file-validate`.

### Reliability
- Made GStreamer `CDLL` loading lazy in `engine.py`, guarded partial initialization against handle leaks, added bus flushing/draining and idempotent `Player.close()` teardown, bounded bus polling, and fixed negative frame dimension checks and null pointer guards.
- Added bounded playlists (`MAX_PLAYLIST_ITEMS = 500`), explicit `SIGINT`/`SIGTERM` graceful shutdown handling, clean error handling on media load failures, and sanitized plain-text status updates in `streamnado.py`.

### Testing & Documentation
- Added `pyproject.toml` and `tests/test_security.py` covering URI/scheme validation, snapshot path safety, atomic writes, and `Player` lifecycle/security invariants.
- Expanded `test_player.py` and upgraded `.github/workflows/desktop-tests.yml` with `ruff`, `bandit`, `shellcheck`, `compileall`, `-W error::ResourceWarning` test runs, and non-sudo installer smoke testing.
- Added `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `docs/ARCHITECTURE.md`, and updated `README.md`.

## 0.1.0 - 2026-12-23

- Initial StreamNado Linux PyQt5 + GStreamer video player, user installer (`install.sh`), offscreen playback test (`test_player.py`), `demo.webm`, artwork, and GitHub Actions workflow.
