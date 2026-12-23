![StreamNado — Linux Video Player](assets/cover.png)

# StreamNado — Linux Video Player

[![Automated checks](https://github.com/cuzzaintit321/streamnado/actions/workflows/desktop-tests.yml/badge.svg)](https://github.com/cuzzaintit321/streamnado/actions/workflows/desktop-tests.yml)

A Linux desktop player for local videos and direct HTTP or HTTPS media URLs. Built with Python 3, PyQt5 and GStreamer 1.x.

![StreamNado playing the PulseNado demo video](assets/preview.png)

## Engineering overview

A native Linux media player using Qt for interaction and GStreamer for decoding and playback. Local files and authorized direct stream URLs share a playback queue, while codec availability and network conditions remain runtime constraints.

**Source map**

- [`streamnado.py`](streamnado.py) — Desktop interface.
- [`engine.py`](engine.py) — Playback pipeline.
- [`demo.webm`](demo.webm) — Local playback fixture.
- [`test_player.py`](test_player.py) — Regression checks.

## Get started

Run these commands as your desktop user. If you extracted the ZIP, open the extracted folder in a terminal and skip the first two commands.

```bash
git clone https://github.com/cuzzaintit321/StreamNado.git
cd StreamNado
bash install.sh
~/.local/bin/streamnado
```

To check playback, open `demo.webm` from the project folder. Turn down the volume first because the three-second clip contains a test tone. Launch StreamNado from the applications menu or Open With to use your own files. The installer leaves the default player unchanged. To run without installing when dependencies are already available, use `/usr/bin/python3 streamnado.py`.

The installer checks for Python 3, PyQt5 and common GStreamer elements and can request missing packages with DNF, APT or pacman. Package names and codecs vary by distribution. Install compatible GStreamer decoders for your formats, especially H.264 and AAC on Fedora. A file extension alone does not guarantee playback.

## Playback

- Drag one or more files into the window or press Ctrl+O. Files are added to the queue and playback starts with the first new item. Press P for the playlist. Double-click a title to play it.
- Ctrl+L opens a direct media URL. Use trusted sources. Website pages and DRM services are unsupported. Network playback depends on the stream, plugins and connectivity.
- Space toggles pause. Left and right skip ten seconds. Drag the timeline for precise seeking. Live streams may disable seeking and speed changes.
- Press M to toggle mute. F, F11 or a double-click toggles full screen. Escape leaves full screen.
- Ctrl+S saves the displayed frame as a PNG. Ctrl+Q quits.

## Tests

Run `QT_QPA_PLATFORM=offscreen /usr/bin/python3 test_player.py demo.webm` with QtTest installed. Audio is routed to a test sink. Tests cover playback, control changes, playlist transitions and URL parsing. Network connectivity and speaker output need separate checks.

## Remove

Close StreamNado and run

```bash
rm -f ~/.local/bin/streamnado ~/.local/share/applications/streamnado.desktop
rm -f ~/.local/share/streamnado/{streamnado.py,engine.py,streamnado.png,LICENSE}
```

## License

Copyright © 2026 Jason Paul Edwards. All rights reserved. See [LICENSE](LICENSE). Third-party dependencies retain their own terms.
