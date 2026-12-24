#!/usr/bin/env bash
set -euo pipefail
umask 022

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd -- "$script_dir"

install_deps=false
for arg in "$@"; do
  case "$arg" in
    --install-deps)
      install_deps=true
      ;;
    -h|--help)
      cat <<'USAGE'
Usage: bash install.sh [--install-deps]

Install StreamNado for the current desktop user under ~/.local without sudo.
Pass --install-deps to permit installing missing distro packages via sudo.
USAGE
      exit 0
      ;;
    *)
      printf 'Unknown option: %s\n' "$arg" >&2
      exit 2
      ;;
  esac
done

if [[ "$(id -u)" -eq 0 ]]; then
  echo 'Run as your desktop user, not as root.' >&2
  exit 1
fi

if [[ -z "${HOME:-}" || "$HOME" != /* || "$HOME" == '/' || ! -d "$HOME" || ! -w "$HOME" ]]; then
  echo 'HOME must point to an existing writable user home directory.' >&2
  exit 1
fi

if [[ "$HOME" == *$'\n'* || "$HOME" == *$'\r'* || "$HOME" == *$'\t'* ]]; then
  echo 'HOME contains unsupported control characters.' >&2
  exit 1
fi

python_bin='/usr/bin/python3'
if [[ ! -x "$python_bin" ]]; then
  python_bin=$(command -v python3 || true)
fi
if [[ -z "$python_bin" || ! -x "$python_bin" ]]; then
  echo 'Python 3 executable not found.' >&2
  exit 1
fi

check_runtime() {
  "$python_bin" - <<'PY'
from PyQt5 import QtWidgets  # noqa: F401
from engine import make, release

for name in (
    b'playbin',
    b'appsink',
    b'videoconvert',
    b'autoaudiosink',
    b'qtdemux',
    b'souphttpsrc',
    b'vp8dec',
):
    element = make(name, None)
    if not element:
        raise SystemExit('Missing GStreamer element ' + name.decode())
    release(element)
PY
}

install_system_packages() {
  local -a cmd=()
  if command -v dnf >/dev/null 2>&1; then
    cmd=(dnf install -y python3-qt5 gstreamer1-plugins-base gstreamer1-plugins-good gstreamer1-plugins-bad-free)
  elif command -v apt-get >/dev/null 2>&1; then
    cmd=(apt-get install -y python3-pyqt5 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav)
  elif command -v pacman >/dev/null 2>&1; then
    cmd=(pacman -S --needed python-pyqt5 gst-plugins-base gst-plugins-good gst-plugins-bad gst-libav)
  else
    echo 'Install Python 3, PyQt5, and GStreamer 1.x (base, good, bad plugins), then rerun.' >&2
    return 1
  fi

  if [[ "$install_deps" == true ]]; then
    if ! command -v sudo >/dev/null 2>&1; then
      printf 'Missing dependencies. Run as admin: %s\n' "${cmd[*]}" >&2
      return 1
    fi
    sudo "${cmd[@]}"
    return 0
  fi

  if [[ -t 0 && -t 1 ]] && command -v sudo >/dev/null 2>&1; then
    local answer=''
    printf 'Missing PyQt5 or GStreamer runtime packages.\n' >&2
    printf 'Suggested command: sudo %s\n' "${cmd[*]}" >&2
    read -r -p 'Install missing system packages using sudo now? [y/N] ' answer
    if [[ "$answer" =~ ^[Yy]$ ]]; then
      sudo "${cmd[@]}"
      return 0
    fi
  else
    printf 'Missing dependencies. Install with: sudo %s\n' "${cmd[*]}" >&2
  fi
  return 1
}

if ! check_runtime 2>/dev/null; then
  install_system_packages
fi

check_runtime

"$python_bin" - <<'PY'
from engine import make, release

for name in (b'avdec_h264', b'openh264dec', b'vah264dec', b'vaapih264dec', b'nvh264dec'):
    element = make(name, None)
    if element:
        release(element)
        break
else:
    print('No common H.264 decoder detected. Some MP4 videos may require additional system codecs.')
PY

required_files=(engine.py validation.py streamnado.py streamnado.png LICENSE)
for file in "${required_files[@]}"; do
  if [[ ! -f "$file" || -L "$file" ]]; then
    printf 'Missing or unsafe source file: %s\n' "$file" >&2
    exit 1
  fi
done

base="$HOME/.local"
app_dir="$base/share/streamnado"
bin_dir="$base/bin"
desktop_dir="$base/share/applications"

install -d -m 755 "$app_dir" "$bin_dir" "$desktop_dir"
install -m 644 "${required_files[@]}" "$app_dir/"

tmp_launcher=$(mktemp "$bin_dir/.streamnado.XXXXXX")
tmp_desktop=''
cleanup_tmp() {
  if [[ -n "${tmp_launcher:-}" ]]; then
    rm -f -- "$tmp_launcher"
  fi
  if [[ -n "${tmp_desktop:-}" ]]; then
    rm -f -- "$tmp_desktop"
  fi
}
trap cleanup_tmp EXIT

printf '#!/usr/bin/env bash\nset -euo pipefail\nexec %q %q "$@"\n' \
  "$python_bin" "$app_dir/streamnado.py" > "$tmp_launcher"
chmod 755 "$tmp_launcher"
mv -f -- "$tmp_launcher" "$bin_dir/streamnado"
tmp_launcher=''

desktop_escape_exec() {
  local val="$1"
  val=${val//\\/\\\\}
  val=${val//\"/\\\"}
  val=${val//\$/\\\$}
  val=${val//\`/\\\`}
  printf '%s' "$val"
}

escaped_exec=$(desktop_escape_exec "$bin_dir/streamnado")
tmp_desktop=$(mktemp "$desktop_dir/.streamnado.desktop.XXXXXX")
cat > "$tmp_desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Version=1.0
Name=StreamNado
Comment=Play local videos and direct network streams
Exec="$escaped_exec" %F
Icon=$app_dir/streamnado.png
Terminal=false
Categories=AudioVideo;Video;Player;
MimeType=video/mp4;video/webm;video/x-matroska;video/quicktime;video/x-msvideo;video/ogg;
DESKTOP
chmod 644 "$tmp_desktop"
mv -f -- "$tmp_desktop" "$desktop_dir/streamnado.desktop"
tmp_desktop=''

if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$desktop_dir/streamnado.desktop"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$desktop_dir" || true
fi

echo "StreamNado installed. Launch from the applications menu or $bin_dir/streamnado"
