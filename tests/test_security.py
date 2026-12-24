"""Unit tests for StreamNado URI validation, snapshot safety, and engine lifecycle."""

from __future__ import annotations

import ctypes
import math
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import engine  # noqa: E402
import validation  # noqa: E402


class FakeGstApi:
    """In-memory fake GStreamer C API for unit-testing Player without display/audio hardware."""

    def __init__(self, fail_on_factory: bytes | None = None):
        self.fail_on_factory = fail_on_factory
        self.next_handle = 100
        self.live_handles: set[int] = set()
        self.released_handles: list[int] = []
        self.states: list[tuple[int, int]] = []
        self.props: list[tuple[int, bytes, object]] = []
        self.bus_messages: list[int] = []
        self.released_messages: list[int] = []
        self.flushed_buses: list[tuple[int, int]] = []
        self.released_samples: list[int] = []
        self.pending_sample: int = 0
        self.sample_caps_map: dict[int, int] = {}
        self.caps_struct_map: dict[int, int] = {}
        self.dims_map: dict[int, tuple[int, int]] = {}
        self.sample_buf_map: dict[int, int] = {}
        self.buf_size_map: dict[int, int] = {}
        self.seek_calls: list[tuple] = []
        self.seek_result = 1

    def make(self, factory, _name):
        if self.fail_on_factory == factory:
            return 0
        self.next_handle += 1
        self.live_handles.add(self.next_handle)
        return self.next_handle

    def ref_sink(self, ptr):
        return ptr

    def release(self, ptr):
        self.released_handles.append(ptr)
        self.live_handles.discard(ptr)

    def set_arg(self, _ptr, _key, _value):
        return None

    def set_prop(self, ptr, key, value, _sentinel):
        raw_val = getattr(value, 'value', value)
        self.props.append((ptr, key, raw_val))

    def set_state(self, ptr, state):
        self.states.append((ptr, state))
        return 1

    def get_bus(self, _pipeline):
        self.next_handle += 1
        self.live_handles.add(self.next_handle)
        return self.next_handle

    def pending(self, _bus):
        if self.bus_messages:
            return self.bus_messages.pop(0)
        return 0

    def set_bus_flushing(self, bus, flushing):
        self.flushed_buses.append((bus, flushing))

    def release_message(self, msg):
        self.released_messages.append(msg)

    def parse_error(self, msg, err_ptr, _dbg):
        err_obj = getattr(self, 'error_map', {}).get(msg)
        if err_obj is not None:
            ctypes.cast(err_ptr, ctypes.POINTER(ctypes.POINTER(engine.Error)))[0] = ctypes.pointer(
                err_obj
            )
            self.parsed_errors = getattr(self, 'parsed_errors', 0) + 1

    def free_error(self, _err):
        self.freed_errors = getattr(self, 'freed_errors', 0) + 1

    def query_pos(self, _pipeline, _fmt, _val_ptr):
        return 0

    def query_length(self, _pipeline, _fmt, _val_ptr):
        return 0

    def seek_to(self, *args):
        self.seek_calls.append(args)
        return self.seek_result

    def pull(self, _sink, _timeout):
        return self.pending_sample

    def preroll(self, _sink, _timeout):
        return self.pending_sample

    def sample_caps(self, sample):
        return self.sample_caps_map.get(sample, 0)

    def sample_buffer(self, sample):
        return self.sample_buf_map.get(sample, 0)

    def caps_struct(self, caps, _idx):
        return self.caps_struct_map.get(caps, 0)

    def get_int(self, desc, key, out_ptr):
        dims = self.dims_map.get(desc)
        if dims is None:
            return 0
        idx = 0 if key == b'width' else 1
        out_ptr._obj.value = dims[idx]
        return 1

    def buffer_size(self, buf):
        return self.buf_size_map.get(buf, 0)

    def extract(self, _buf, _offset, _dest, count):
        return count

    def release_sample(self, sample):
        self.released_samples.append(sample)


class FakeQImage:
    """Minimal QImage stand-in for testing Player.frame bounds without PyQt5."""

    Format_RGB32 = 4

    def __init__(self, width, height, _fmt):
        self._w = width
        self._h = height

    def isNull(self):
        return self._w <= 0 or self._h <= 0

    def sizeInBytes(self):
        return self._w * self._h * 4

    def bits(self):
        return 0x1000


class TestMediaSourceValidation(unittest.TestCase):
    def test_valid_http_and_https_urls(self):
        uri, title = validation.source('https://example.org/demo.mp4')
        self.assertEqual(uri, 'https://example.org/demo.mp4')
        self.assertEqual(title, 'demo.mp4')

        uri, title = validation.source('HTTP://Example.COM:8080/live/feed.ts?q=1')
        self.assertEqual(uri, 'http://example.com:8080/live/feed.ts?q=1')
        self.assertEqual(title, 'feed.ts')

        uri, title = validation.source('https://[::1]:8443/')
        self.assertEqual(uri, 'https://[::1]:8443/')
        self.assertEqual(title, '::1')

    def test_rejects_disallowed_schemes(self):
        bad_inputs = [
            'javascript:alert(1)',
            'ftp://example.org/clip.mp4',
            'rtsp://example.org/stream',
            'rtsps://example.org/stream',
            'pipe:cat',
            'pipe://cat',
            'fd://0',
            'fdsrc://0',
            'appsrc://custom',
            'v4l2:///dev/video0',
            'smb://server/share/video.mp4',
            'data:video/mp4;base64,AAAA',
            'gst-launch:playbin',
        ]
        for item in bad_inputs:
            with self.subTest(item=item), self.assertRaises(ValueError):
                validation.source(item)

    def test_rejects_credentials_bad_hosts_and_control_chars(self):
        bad_inputs = [
            '',
            '   ',
            'https://',
            'http:///missing-host.mp4',
            'http://user:secret@example.org/video.mp4',
            'https://user@example.org/video.mp4',
            'http://example.org:99999/video.mp4',
            'https://example.org/clip name.mp4',
            'https://example.org/clip\n.mp4',
            'https://example.org/clip\x00.mp4',
            'file:///tmp/demo\x00.webm',
            'file:///tmp/demo%00.webm',
            'file://remotehost/tmp/demo.webm',
            'file:///tmp/demo.webm?query=1',
            'file:///tmp/demo.webm#frag',
        ]
        for item in bad_inputs:
            with self.subTest(item=item), self.assertRaises(ValueError):
                validation.source(item)

    def test_valid_and_invalid_local_files(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            media = tmp_path / 'sample.webm'
            media.write_bytes(b'webm')

            uri, title = validation.source(str(media))
            self.assertEqual(uri, media.resolve().as_uri())
            self.assertEqual(title, 'sample.webm')

            uri2, title2 = validation.source(media.resolve().as_uri())
            self.assertEqual(uri2, uri)
            self.assertEqual(title2, 'sample.webm')

            with self.assertRaises(ValueError):
                validation.source(str(tmp_path))

            with self.assertRaises(ValueError):
                validation.source(str(tmp_path / 'missing.webm'))

            fifo = tmp_path / 'pipe.webm'
            os.mkfifo(fifo)
            with self.assertRaises(ValueError):
                validation.source(str(fifo))
            with self.assertRaises(ValueError):
                validation.source(fifo.resolve().as_uri())

            if os.geteuid() != 0:
                unreadable = tmp_path / 'secret.webm'
                unreadable.write_bytes(b'x')
                os.chmod(unreadable, 0)
                try:
                    with self.assertRaises(ValueError):
                        validation.source(str(unreadable))
                finally:
                    os.chmod(unreadable, stat.S_IRUSR | stat.S_IWUSR)

    def test_validate_media_uri_requires_canonical_scheme(self):
        self.assertEqual(
            validation.validate_media_uri('https://example.org/clip.mp4'),
            'https://example.org/clip.mp4',
        )
        for bad in (
            'demo.webm',
            str(REPO_ROOT / 'demo.webm'),
            'fdsrc://0',
            'rtsp://example.org/x',
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validation.validate_media_uri(bad)

    def test_sanitization_helpers(self):
        self.assertEqual(
            validation.sanitize_display_text('clip\r\n\x1b[31m.webm'),
            'clip [31m.webm',
        )
        self.assertEqual(validation.sanitize_filename('../../etc/passwd'), 'passwd')
        self.assertEqual(validation.sanitize_filename('...hidden\x00file'), 'hidden_file')


class TestSnapshotSafety(unittest.TestCase):
    def test_snapshot_path_validation_and_atomic_write(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            base = Path(tmp_dir)
            outside = Path(tempfile.mkdtemp())
            try:
                target = validation.validate_snapshot_path('frame', base_dir=base)
                self.assertEqual(target, base.resolve() / 'frame.png')

                validation.write_bytes_atomic(target, b'\x89PNG\r\n\x1a\nDATA')
                self.assertEqual(target.read_bytes(), b'\x89PNG\r\n\x1a\nDATA')
                leftovers = [p for p in base.iterdir() if p.name.startswith('.streamnado-tmp-')]
                self.assertEqual(leftovers, [])

                link = base / 'sym.png'
                link.symlink_to(target)
                with self.assertRaises(ValueError):
                    validation.validate_snapshot_path(str(link), base_dir=base)
                with self.assertRaises(ValueError):
                    validation.write_bytes_atomic(link, b'x')

                sub_link = base / 'escape_dir'
                sub_link.symlink_to(outside)
                with self.assertRaises(ValueError):
                    validation.validate_snapshot_path('escape_dir/out.png', base_dir=base)

                for bad in (
                    '../escape.png',
                    str(outside / 'outside.png'),
                    'shot.jpg',
                    'bad\x00.png',
                    '',
                ):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        validation.validate_snapshot_path(bad, base_dir=base)
            finally:
                outside.rmdir()


class TestEngineLifecycleAndSecurity(unittest.TestCase):
    def test_player_load_enforces_uri_allowlist(self):
        api = FakeGstApi()
        with (
            mock.patch.object(engine, '_ensure_gst', return_value=api),
            engine.Player(silent=True) as player,
        ):
            for bad in ('fdsrc://0', 'rtsp://example.org/a', 'pipe://cat', 'demo.webm', 'a\x00b'):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    player.load(bad)
            self.assertEqual(api.props[-1][1], b'audio-sink')

            player.load('https://example.org/video.webm')
            self.assertTrue(
                any(k == b'uri' and v == b'https://example.org/video.webm' for _, k, v in api.props)
            )

    def test_player_init_failure_releases_partial_handles(self):
        api = FakeGstApi(fail_on_factory=b'appsink')
        with (
            mock.patch.object(engine, '_ensure_gst', return_value=api),
            self.assertRaises(RuntimeError),
        ):
            engine.Player()
        self.assertEqual(api.live_handles, set())

    def test_player_frame_dimension_and_null_guards(self):
        api = FakeGstApi()
        with (
            mock.patch.object(engine, '_ensure_gst', return_value=api),
            mock.patch.object(engine, 'QImage', FakeQImage),
            engine.Player() as player,
        ):
            api.pending_sample = 1
            api.sample_caps_map[1] = 2
            api.caps_struct_map[2] = 3
            api.dims_map[3] = (-10, -10)
            self.assertIsNone(player.frame())
            self.assertEqual(api.released_samples, [1])

            api.dims_map[3] = (20_000, 20_000)
            self.assertIsNone(player.frame())

            api.dims_map[3] = (320, 240)
            api.sample_buf_map[1] = 4
            api.buf_size_map[4] = 10
            self.assertIsNone(player.frame())

            api.buf_size_map[4] = 320 * 240 * 4
            img = player.frame()
            self.assertIsNotNone(img)

    def test_player_volume_seek_and_idempotent_close(self):
        api = FakeGstApi()
        with mock.patch.object(engine, '_ensure_gst', return_value=api):
            player = engine.Player()
            player.volume(2.5)
            player.volume(math.nan)
            vol_props = [v for _, k, v in api.props if k == b'volume']
            self.assertEqual(vol_props, [1.0])

            self.assertFalse(player.seek(math.nan))
            self.assertFalse(player.seek(1.0, rate=-1.0))
            self.assertFalse(player.seek(1.0, rate=32.0))
            self.assertTrue(player.seek(-5.0, rate=1.5))
            self.assertEqual(player.rate, 1.5)

            api.bus_messages.extend([501, 502])
            player.close()
            player.close()
            self.assertEqual(api.live_handles, set())
            self.assertEqual(api.released_messages, [501, 502])
            self.assertEqual(api.flushed_buses, [(player.bus or api.released_handles[0], 1)])
            self.assertFalse(player.pause(True))
            self.assertEqual(player.events(), [])
            self.assertIsNone(player.frame())
            with self.assertRaises(RuntimeError):
                player.load('https://example.org/demo.webm')

    def test_player_events_eos_error_and_null_message(self):
        api = FakeGstApi()
        eos_msg = engine.Message(kind=1)
        err_msg = engine.Message(kind=2)
        null_err_msg = engine.Message(kind=2)
        err_struct = engine.Error(domain=1, code=7, message=b'decode failure')
        null_err_struct = engine.Error(domain=1, code=9, message=None)
        api.error_map = {
            ctypes.addressof(err_msg): err_struct,
            ctypes.addressof(null_err_msg): null_err_struct,
        }
        with (
            mock.patch.object(engine, '_ensure_gst', return_value=api),
            engine.Player() as player,
        ):
            api.bus_messages.extend(
                [
                    ctypes.addressof(eos_msg),
                    ctypes.addressof(err_msg),
                    ctypes.addressof(null_err_msg),
                ]
            )
            ev = player.events()
            self.assertEqual(
                ev,
                [
                    ('end', ''),
                    ('error', 'decode failure'),
                    ('error', 'Playback failed.'),
                ],
            )
            self.assertEqual(api.freed_errors, 2)
            self.assertEqual(len(api.released_messages), 3)


if __name__ == '__main__':
    unittest.main()
