# Security Policy

## Supported Versions

Security fixes are applied to the active `main` branch of StreamNado.

| Version | Supported |
| ------- | --------- |
| `main`  | Yes       |

## Threat Model and Controls

StreamNado is a local Linux desktop multimedia player that opens user-selected local files and direct `http://` / `https://` media URLs via PyQt5 and GStreamer `playbin`.

Key built-in defenses:

- **Strict URI scheme allowlist**: Both UI input handling (`validation.source`, `streamnado.Window`) and the GStreamer boundary (`engine.Player.load`) enforce an allowlist of `file://`, `http://`, and `https://`. Disallowed schemes (including `javascript:`, `ftp:`, `rtsp:`, `pipe:`, `fd:`, `fdsrc:`, `appsrc:`, `v4l2:`, `smb:`, `data:`) are rejected.
- **No arbitrary pipeline parsing**: GStreamer elements (`playbin`, `appsink`, `fakesink`) are instantiated exclusively via `gst_element_factory_make` with fixed element names—never `gst_parse_launch`.
- **Credential and control-character rejection**: URLs with embedded `user:pass@host` credentials, non-printable ASCII control characters, or NUL bytes (`\x00`, `%00`) are rejected before reaching Qt or GStreamer.
- **Regular-file enforcement**: Local file paths and `file://` URIs are resolved and checked with `stat.S_ISREG` and `os.R_OK` to block directories, FIFOs, Unix sockets, and device nodes, as well as remote `file://` hosts.
- **Safe PNG frame capture**: Snapshot paths validate against `..` traversal, control characters, non-`.png` extensions, and symlink targets, and encode frames in memory before performing an atomic `mkstemp` + `fsync` + `os.replace` write.
- **Bounded playback state**: Playlist additions are bounded (`MAX_PLAYLIST_ITEMS = 500`), bus message polling is capped per tick, and video frame dimensions are strictly validated before buffer extraction.

## Reporting a Vulnerability

Please report suspected vulnerabilities privately rather than opening a public issue:

- Contact: <https://jasonpauledwards.com/> or `caintfukkwityaww@gmail.com`
- Include reproduction steps, affected commit/branch, and sample inputs (without sensitive credentials).

Confirmed security issues will be triaged, patched on a private branch, and documented in `CHANGELOG.md`.
