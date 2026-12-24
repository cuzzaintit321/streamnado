# Contributing to StreamNado

Thank you for helping improve StreamNado.

## Prerequisites

- Linux desktop or headless environment with Python 3.10+
- System packages for full runtime & offscreen UI tests (Ubuntu/Debian example):
  - `python3-pyqt5`
  - `python3-gi`
  - `gir1.2-gstreamer-1.0`
  - `gir1.2-gst-plugins-base-1.0`
  - `gstreamer1.0-plugins-base`
  - `gstreamer1.0-plugins-good`
  - `desktop-file-utils`
  - `shellcheck`
- Python lint/security tools (`ruff`, `bandit`)

## Development Workflow

1. Create a feature or fix branch from `main`.
2. Keep changes focused and modular:
   - Input/URI/path validation belongs in `validation.py`.
   - GStreamer C API bindings and pipeline lifecycle belong in `engine.py`.
   - PyQt5 interface and desktop event handling belong in `streamnado.py`.
3. Add or update unit tests in `tests/` and offscreen regression checks in `test_player.py`.
4. Run all local verification checks before opening a pull request:

```bash
bash -n install.sh
shellcheck install.sh
ruff check .
bandit -r streamnado.py engine.py validation.py
python3 -m compileall -q streamnado.py engine.py validation.py test_player.py tests
python3 -W error::ResourceWarning -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen /usr/bin/python3 -W error::ResourceWarning test_player.py demo.webm
```

## Code Style and Safety Guidelines

- Follow `pyproject.toml` Ruff rules (`E`, `F`, `I`, `B`, `S`, `UP`, `SIM`, 100-character max line length).
- Never bypass URI scheme validation, introduce `gst_parse_launch`, leak raw tracebacks into UI dialogs, or write unvalidated paths.
- Ensure every change passes with zero `ResourceWarning`s and cleans up GStreamer/Qt resources deterministically.

## Licensing

By contributing, you acknowledge the proprietary terms specified in [LICENSE](LICENSE) unless otherwise agreed in writing with the copyright holder.
