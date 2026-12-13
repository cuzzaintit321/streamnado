#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $(id -u) == 0 ]]; then echo "Run as your desktop user." >&2; exit 1; fi
python_bin=/usr/bin/python3
if [[ ! -x $python_bin ]]; then python_bin=$(command -v python3); fi
check_runtime() {
  "$python_bin" - <<'PY'
from PyQt5 import QtWidgets
from engine import make, release
for name in (b'playbin',b'appsink',b'videoconvert',b'autoaudiosink',b'qtdemux',b'souphttpsrc',b'vp8dec'):
    e=make(name,None)
    if not e:
        raise SystemExit('Missing GStreamer element '+name.decode())
    release(e)
PY
}
if ! check_runtime 2>/dev/null; then
  if command -v dnf >/dev/null; then
    sudo dnf install python3-qt5 gstreamer1-plugins-base gstreamer1-plugins-good gstreamer1-plugins-bad-free
  elif command -v apt-get >/dev/null; then
    sudo apt-get install python3-pyqt5 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav
  elif command -v pacman >/dev/null; then
    sudo pacman -S --needed python-pyqt5 gst-plugins-base gst-plugins-good gst-plugins-bad gst-libav
  else
    echo 'Install Python 3, PyQt5, GStreamer 1.x and its base, good and bad plugins, then rerun.' >&2
    exit 1
  fi
fi
check_runtime
"$python_bin" - <<'PY'
from engine import make,release
for name in (b'avdec_h264',b'openh264dec',b'vah264dec',b'vaapih264dec',b'nvh264dec'):
    e=make(name,None)
    if e:
        release(e)
        break
else:
    print('No common H.264 decoder detected. Some MP4 videos may require additional system codecs.')
PY
base="$HOME/.local"
dir="$base/share/streamnado"
install -d "$dir" "$base/bin" "$base/share/applications"
install -m644 engine.py streamnado.py streamnado.png LICENSE "$dir/"
printf '#!/usr/bin/env bash\nexec %q %q "$@"\n' "$python_bin" "$dir/streamnado.py" > "$base/bin/streamnado"
chmod 755 "$base/bin/streamnado"
cat > "$base/share/applications/streamnado.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=StreamNado
Comment=Play local videos and direct network streams
Exec="$base/bin/streamnado" %F
Icon=$dir/streamnado.png
Terminal=false
Categories=AudioVideo;Video;Player;
MimeType=video/mp4;video/webm;video/x-matroska;video/quicktime;video/x-msvideo;video/ogg;
DESKTOP
if command -v update-desktop-database >/dev/null; then
  update-desktop-database "$base/share/applications" || true
fi
echo 'StreamNado installed. Launch from the applications menu or ~/.local/bin/streamnado'
