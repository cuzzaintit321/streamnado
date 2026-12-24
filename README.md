# ![StreamNado — Linux Video Player](assets/cover.png)

[![Desktop regression tests](https://github.com/cuzzaintit321/streamnado/actions/workflows/desktop-tests.yml/badge.svg)](https://github.com/cuzzaintit321/streamnado/actions/workflows/desktop-tests.yml)

A Linux desktop player for local videos and direct HTTP or HTTPS media URLs, built with Python 3, PyQt5, and GStreamer 1.x.

![StreamNado playing the PulseNado demo video](assets/preview.png)

## Features & Security Boundaries

- **Supported media sources**: Local regular video files (`file://` or filesystem path) and direct `http://` / `https://` media streams. Disallowed schemes (`javascript:`, `ftp:`, `rtsp:`, `pipe:`, `fd:`, `fdsrc:`, etc.), embedded `user:pass@` URL credentials, control characters, and non-regular files (directories, FIFOs, devices) are rejected.
- **Playlist queue**: Bounded queue (`500` items max) supporting multi-file open, drag-and-drop, and auto-advance.
- **Playback controls**: Play/pause, `±10s` skip, timeline scrubbing, playback speed (`0.5×`–`2×`), volume/mute, and full-screen mode.
- **Safe PNG frame capture**: `Ctrl+S` encodes the displayed frame in memory and writes atomically with traversal and symlink checks.
- **Clean lifecycle teardown**: Idempotent GStreamer pipeline shutdown (`NULL` state, bus flush, object unref) on window close, `Ctrl+Q`, `SIGINT`, and `SIGTERM`.

## Installation

Run these commands as your desktop user (never as `root`). If you extracted an archive, open the extracted folder in a terminal and skip the `git clone` step.

```bash
git clone https://github.com/cuzzaintit321/streamnado.git
cd streamnado
bash install.sh
~/.local/bin/streamnado
```

`install.sh` installs StreamNado strictly into `~/.local` without `sudo`. It checks for Python 3, PyQt5, and required GStreamer plugins (`playbin`, `appsink`, `videoconvert`, `autoaudiosink`, `qtdemux`, `souphttpsrc`, `vp8dec`). If system packages are missing:

- Interactive runs prompt before calling `sudo` for DNF, APT, or pacman.
- Non-interactive runs print the required package command, or you can pass `bash install.sh --install-deps` to consent to `sudo` package installation.

To run directly from the checkout when dependencies are already installed:

```bash
/usr/bin/python3 streamnado.py [MEDIA_FILE_OR_URL ...]
```

To verify playback locally, open `demo.webm` from the repository root (turn down speaker volume first—the three-second clip includes a test tone). Package names and codecs vary by Linux distribution; H.264/AAC MP4 playback requires compatible distribution codecs (for example `gstreamer1.0-libav` or `openh264`).

## Usage & Keyboard Shortcuts

| Shortcut / Action | Behavior |
| ----------------- | -------- |
| `Ctrl+O` | Open local video files |
| `Ctrl+L` | Open a direct `http://` or `https://` media URL |
| Drag & drop | Append local files or `http(s)` URLs (plays first new item) |
| `P` | Toggle playlist sidebar (double-click an item to play) |
| `Space` | Play / pause |
| `Left` / `Right` | Skip `-10s` / `+10s` |
| `M` | Toggle mute |
| `F` / `F11` / double-click | Toggle full screen (`Esc` exits full screen) |
| `Ctrl+S` | Save current displayed frame as a PNG |
| `Ctrl+Q` | Quit cleanly |

Website pages and DRM-protected streaming services are unsupported; live/non-seekable streams disable seeking and speed changes.

## Architecture

- `streamnado.py`: PyQt5 desktop UI (`Window`, `Screen`), playlist management, PNG snapshot export, and `SIGINT`/`SIGTERM` shutdown hooks.
- `engine.py`: Lazy-loaded `ctypes` wrapper around GStreamer 1.x (`playbin`, `appsink`, `fakesink`) and GLib/GObject memory management.
- `validation.py`: Pure-Python URI scheme allowlisting, local regular-file checks, display/filename sanitization, and atomic snapshot file writes.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for component diagrams and security invariants, and [SECURITY.md](SECURITY.md) for vulnerability reporting.

## Testing & Verification

Run the security and engine unit tests (works without a display server):

```bash
/usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -v
```

Run the offscreen PyQt5 + GStreamer playback regression suite (requires `python3-pyqt5` and GStreamer base/good plugins):

```bash
QT_QPA_PLATFORM=offscreen /usr/bin/python3 -W error::ResourceWarning test_player.py demo.webm
```

Run static checks and installer validation:

```bash
bash -n install.sh
shellcheck install.sh
ruff check .
bandit -r streamnado.py engine.py validation.py
/usr/bin/python3 -m compileall -q streamnado.py engine.py validation.py test_player.py tests
```

## Uninstall

Close StreamNado and remove the per-user installation files:

```bash
rm -f ~/.local/bin/streamnado ~/.local/share/applications/streamnado.desktop
rm -f ~/.local/share/streamnado/{streamnado.py,engine.py,validation.py,streamnado.png,LICENSE}
rmdir ~/.local/share/streamnado 2>/dev/null || true
```

## License

Copyright © 2026 Jason Paul Edwards. All rights reserved. See [LICENSE](LICENSE). Third-party dependencies retain their own terms.
