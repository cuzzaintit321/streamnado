"""Input, media URI, filename, and snapshot path validation helpers."""

from __future__ import annotations

import os
import re
import stat
import tempfile
from contextlib import suppress
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit, urlunsplit

ALLOWED_MEDIA_SCHEMES = frozenset({'file', 'http', 'https'})
ALLOWED_NETWORK_SCHEMES = frozenset({'http', 'https'})
MAX_PLAYLIST_ITEMS = 500
MAX_URI_LENGTH = 4096
MAX_TITLE_LENGTH = 160
MAX_FILENAME_LENGTH = 120

_SCHEME_RE = re.compile(r'^([A-Za-z][A-Za-z0-9+.-]*):')
_SAFE_FILENAME_RE = re.compile(r'[^A-Za-z0-9._-]+')


def contains_control_chars(value: str) -> bool:
    """Return True if *value* contains ASCII control characters or DEL."""
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)


def sanitize_display_text(
    value: str,
    fallback: str = 'Media',
    max_len: int = MAX_TITLE_LENGTH,
) -> str:
    """Normalize arbitrary text for safe single-line UI display and logging."""
    cleaned = ''.join(' ' if ord(ch) < 0x20 or ord(ch) == 0x7F else ch for ch in value)
    collapsed = ' '.join(cleaned.split())
    if not collapsed:
        return fallback
    return collapsed[:max_len]


def sanitize_filename(value: str, fallback: str = 'frame') -> str:
    """Sanitize a media title or name into a safe single path component stem."""
    raw = str(value).replace('\\', '/').rsplit('/', 1)[-1]
    raw = raw.lstrip('.')
    stem = _SAFE_FILENAME_RE.sub('_', raw).strip('._-')
    if not stem or stem in {'.', '..'}:
        return fallback
    return stem[:MAX_FILENAME_LENGTH]


def _extract_scheme(raw: str) -> str | None:
    match = _SCHEME_RE.match(raw)
    return match.group(1).lower() if match else None


def _validate_regular_file(path: Path) -> Path:
    path_str = str(path)
    if contains_control_chars(path_str):
        raise ValueError('Media path contains invalid control characters.')
    try:
        resolved = path.resolve(strict=True)
        st = os.stat(resolved)
    except OSError as exc:
        raise ValueError('Choose an existing local media file.') from exc
    if not stat.S_ISREG(st.st_mode):
        raise ValueError('Choose a regular local media file.')
    if not os.access(resolved, os.R_OK):
        raise ValueError('Selected media file is not readable.')
    return resolved


def validate_http_url(raw: str) -> tuple[str, str]:
    """Validate and normalize a direct HTTP or HTTPS media URL without credentials."""
    if not isinstance(raw, str):
        raise ValueError('Enter a direct HTTP or HTTPS media URL.')
    if contains_control_chars(raw):
        raise ValueError('Media URL contains invalid control characters.')
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > MAX_URI_LENGTH:
        raise ValueError('Enter a valid HTTP or HTTPS media URL.')
    if any(ch.isspace() for ch in cleaned):
        raise ValueError('Media URL must not contain spaces.')

    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_NETWORK_SCHEMES:
        raise ValueError('Enter a direct HTTP or HTTPS media URL.')
    if (
        not parsed.netloc
        or '\\' in parsed.netloc
        or '@' in parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError('Enter a direct HTTP or HTTPS media URL without embedded credentials.')

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError('Enter a valid HTTP or HTTPS media URL.') from exc

    hostname = parsed.hostname
    if not hostname:
        raise ValueError('Enter a direct HTTP or HTTPS media URL.')
    hostname = hostname.lower()
    host_part = f'[{hostname}]' if ':' in hostname else hostname
    netloc = f'{host_part}:{port}' if port is not None else host_part

    normalized = urlunsplit((scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    leaf = unquote(PurePosixPath(parsed.path).name) if parsed.path else ''
    title = sanitize_display_text(leaf, fallback=hostname)
    return normalized, title


def validate_file_uri(raw: str) -> tuple[str, str]:
    """Validate a local ``file://`` URI pointing to an existing readable regular file."""
    if not isinstance(raw, str):
        raise ValueError('Choose an existing local media file.')
    if contains_control_chars(raw):
        raise ValueError('Media URI contains invalid control characters.')
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > MAX_URI_LENGTH:
        raise ValueError('Choose an existing local media file.')

    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() != 'file':
        raise ValueError('Unsupported media scheme.')
    if parsed.netloc and parsed.netloc.lower() != 'localhost':
        raise ValueError('Remote file:// hosts are not supported.')
    if parsed.query or parsed.fragment:
        raise ValueError('Local file URIs must not include queries or fragments.')

    decoded_path = unquote(parsed.path)
    if contains_control_chars(decoded_path) or not decoded_path.startswith('/'):
        raise ValueError('Choose an existing local media file.')

    resolved = _validate_regular_file(Path(decoded_path))
    return resolved.as_uri(), sanitize_display_text(resolved.name)


def source(raw: str) -> tuple[str, str]:
    """Validate a user-supplied path or URI and return ``(canonical_uri, title)``."""
    if not isinstance(raw, str):
        raise ValueError('Choose a valid local media file or HTTP/HTTPS URL.')
    if contains_control_chars(raw):
        raise ValueError('Media location contains invalid control characters.')
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > MAX_URI_LENGTH:
        raise ValueError('Choose a valid local media file or HTTP/HTTPS URL.')

    scheme = _extract_scheme(cleaned)
    if scheme is not None:
        if scheme in ALLOWED_NETWORK_SCHEMES:
            return validate_http_url(cleaned)
        if scheme == 'file':
            return validate_file_uri(cleaned)
        raise ValueError(
            f'Unsupported media scheme "{scheme}". Only local files, HTTP, and HTTPS are allowed.'
        )

    resolved = _validate_regular_file(Path(cleaned).expanduser())
    return resolved.as_uri(), sanitize_display_text(resolved.name)


def validate_media_uri(uri: str) -> str:
    """Validate that *uri* uses an allowlisted ``file``, ``http``, or ``https`` URI."""
    if not isinstance(uri, str):
        raise ValueError('Invalid media URI.')
    if contains_control_chars(uri):
        raise ValueError('Media URI contains invalid control characters.')
    cleaned = uri.strip()
    scheme = _extract_scheme(cleaned)
    if scheme in ALLOWED_NETWORK_SCHEMES:
        normalized, _ = validate_http_url(cleaned)
        return normalized
    if scheme == 'file':
        normalized, _ = validate_file_uri(cleaned)
        return normalized
    raise ValueError('Media URI must use an allowlisted file, http, or https scheme.')


def validate_snapshot_path(raw_path: str, base_dir: Path | None = None) -> Path:
    """Validate a PNG snapshot output path against traversal, control chars, and symlinks."""
    if not isinstance(raw_path, str):
        raise ValueError('Choose a valid PNG file path.')
    if contains_control_chars(raw_path):
        raise ValueError('Snapshot path contains invalid control characters.')
    cleaned = raw_path.strip()
    if not cleaned or len(cleaned) > MAX_URI_LENGTH:
        raise ValueError('Choose a valid PNG file path.')

    candidate = Path(cleaned).expanduser()
    if '..' in candidate.parts:
        raise ValueError('Path traversal segments are not allowed in snapshot paths.')
    if not candidate.name or candidate.name in {'.', '..'}:
        raise ValueError('Choose a valid PNG filename.')
    if candidate.suffix == '':
        candidate = candidate.with_suffix('.png')
    elif candidate.suffix.lower() != '.png':
        raise ValueError('Snapshots must use a .png file extension.')

    if base_dir is not None:
        try:
            resolved_base = base_dir.resolve(strict=True)
        except OSError as exc:
            raise ValueError('Snapshot base directory does not exist.') from exc
        if not candidate.is_absolute():
            candidate = resolved_base / candidate

    if candidate.is_symlink():
        raise ValueError('Refusing to overwrite a symbolic link.')

    try:
        resolved_parent = candidate.parent.resolve(strict=True)
    except OSError as exc:
        raise ValueError('Snapshot parent directory does not exist.') from exc
    if not resolved_parent.is_dir():
        raise ValueError('Snapshot parent path is not a directory.')

    target = resolved_parent / candidate.name
    if base_dir is not None and not target.is_relative_to(resolved_base):
        raise ValueError('Snapshot path escapes the allowed directory.')
    if target.is_symlink():
        raise ValueError('Refusing to overwrite a symbolic link.')
    if target.exists() and target.is_dir():
        raise ValueError('Snapshot target path is a directory.')
    return target


def write_bytes_atomic(target: Path, data: bytes) -> None:
    """Atomically write *data* to *target* without following symlinks."""
    if target.is_symlink():
        raise ValueError('Refusing to overwrite a symbolic link.')
    fd, tmp_name = tempfile.mkstemp(
        prefix='.streamnado-tmp-',
        suffix='.png',
        dir=target.parent,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if target.is_symlink():
            raise ValueError('Refusing to overwrite a symbolic link.')
        os.replace(tmp_path, target)
    except BaseException:
        with suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise
