# StreamNado Architecture

StreamNado is structured as a three-module Linux desktop multimedia application designed to isolate input validation, native GStreamer bindings, and the PyQt5 presentation layer.

## Component Overview

```text
+------------------------------------------------------------------+
|                         streamnado.py                            |
|  PyQt5 Window, Screen, Playlist Queue, Shortcuts, Signal Handler |
+-------------------------------+----------------------------------+
                |                               |
                v                               v
+-------------------------------+   +------------------------------+
|         validation.py         |   |          engine.py           |
|  URI allowlist, path checks,  |<--|  Lazy ctypes GStreamer 1.x   |
|  sanitization, atomic writes  |   |  playbin + appsink wrapper   |
+-------------------------------+   +------------------------------+
                                                |
                                                v
                                    +------------------------------+
                                    |  libgstreamer-1.0 / libgstapp|
                                    |  libgobject-2.0 / libglib-2.0|
                                    +------------------------------+
```

## Modules

### `validation.py`
Pure-Python security and filesystem boundary module with zero GUI or C-library dependencies:
- **`source(raw)` / `validate_http_url(raw)` / `validate_file_uri(raw)`**: Normalizes and validates user-supplied paths and URLs against the `file`, `http`, `https` scheme allowlist while rejecting credentials, control characters, NUL bytes, remote `file://` hosts, and non-regular files.
- **`validate_media_uri(uri)`**: Engine-level gate requiring canonical allowlisted URIs before GStreamer pipeline assignment.
- **`validate_snapshot_path(raw_path, base_dir=None)` & `write_bytes_atomic(target, data)`**: Enforces `.png` extensions, blocks `..` traversal and symlinks, and writes bytes via `tempfile.mkstemp`, `fsync`, and `os.replace`.
- **`sanitize_display_text(...)` & `sanitize_filename(...)`**: Prevents control characters and path separators from entering UI labels or default snapshot filenames.

### `engine.py`
Minimal `ctypes` interface to GStreamer 1.x and GLib on LP64 Linux:
- **Lazy binding (`_GstApi` / `_ensure_gst`)**: Defers loading `libgstreamer-1.0.so.0`, `libgstapp-1.0.so.0`, `libgobject-2.0.so.0`, and `libglib-2.0.so.0` until `make()`, `release()`, or `Player()` is invoked.
- **Explicit factory construction**: Builds `playbin` + `appsink` (and `fakesink` in silent test mode) solely via `gst_element_factory_make`, avoiding `gst_parse_launch`.
- **Pipeline lifecycle (`Player`)**:
  - `load(uri)` re-validates via `validate_media_uri`, stops any previous pipeline state, assigns `uri`, and starts `PLAYING`.
  - `frame()` pulls BGRA samples from `appsink`, validates non-null caps/buffers and bounded positive dimensions (`1..16384`, `<= 40M` pixels), and copies into a `QImage(Format_RGB32)`.
  - `events()` pops up to `MAX_BUS_MESSAGES` (`256`) bus messages per tick, parses EOS/error safely, and releases all `GstMessage`/`GError` handles.
  - `close()` idempotently sets `Gst.State.NULL`, flushes/drains the bus, and releases `bus`, `sink`, and `pipeline`.

### `streamnado.py`
PyQt5 desktop UI and application coordinator:
- **`Window` & `Screen`**: Renders decoded `QImage` frames, provides transport controls, timeline scrubbing, speed selector (`0.5×`–`2×`), volume/mute controls, bounded playlist queue (`MAX_PLAYLIST_ITEMS = 500`), and full-screen mode.
- **Drag-and-drop & dialogs**: Passes file picker, URL dialog, CLI arguments, and dropped URLs through `validation.py` before queueing.
- **Snapshot export (`save_snapshot`)**: Encodes the displayed `QImage` to an in-memory `QBuffer` before atomic disk write via `write_bytes_atomic`.
- **Graceful shutdown (`install_signal_handlers`, `cleanup`)**: Translates `SIGINT`/`SIGTERM` into a flag polled on the UI timer and connects `app.aboutToQuit` to `Window.cleanup()`.

## Installer (`install.sh`)

`install.sh` performs a per-user installation under `~/.local` (`~/.local/share/streamnado`, `~/.local/bin/streamnado`, `~/.local/share/applications/streamnado.desktop`) without `sudo`, validates `.desktop` entries via `desktop-file-validate` when available, and only invokes `sudo` for missing OS dependencies when explicitly authorized via `--install-deps` or interactive confirmation.
