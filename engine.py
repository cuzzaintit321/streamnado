"""Small interface to the public GStreamer 1.x C API on Linux."""

from __future__ import annotations

import ctypes as C
import math
from contextlib import suppress

from validation import validate_media_uri

try:
    from PyQt5.QtGui import QImage
except ImportError:  # pragma: no cover - allows pure unit testing without PyQt5
    QImage = None

C_PTR, C_STR, C_INT, C_UINT, C_INT64, C_SIZE, C_DBL = (
    C.c_void_p,
    C.c_char_p,
    C.c_int,
    C.c_uint,
    C.c_int64,
    C.c_size_t,
    C.c_double,
)

TIME = 3
NULL, PAUSED, PLAYING = 1, 3, 4
SECOND = 1_000_000_000
MAX_SEEK_SECONDS = 86_400 * 365
MAX_BUS_MESSAGES = 256
MAX_FRAME_DIM = 16_384
MAX_FRAME_PIXELS = 40_000_000


class Error(C.Structure):
    """GLib GError layout on LP64 Linux."""

    _fields_ = [('domain', C.c_uint32), ('code', C.c_int32), ('message', C_STR)]


class MiniObject(C.Structure):
    """GStreamer GstMiniObject layout."""

    _fields_ = [
        ('type', C_SIZE),
        ('refcount', C_INT),
        ('lockstate', C_INT),
        ('flags', C_UINT),
        ('copy', C_PTR),
        ('dispose', C_PTR),
        ('free', C_PTR),
        ('priv_uint', C_UINT),
        ('priv', C_PTR),
    ]


class Message(C.Structure):
    """GStreamer GstMessage layout."""

    _fields_ = [('mini_object', MiniObject), ('kind', C_UINT)]


def _bind(lib, name, result, *args):
    func = getattr(lib, name)
    func.restype = result
    func.argtypes = list(args)
    return func


class _GstApi:
    """Lazy-loaded GStreamer 1.x / GLib ctypes bindings."""

    def __init__(self):
        try:
            gst = C.CDLL('libgstreamer-1.0.so.0')
            app = C.CDLL('libgstapp-1.0.so.0')
            obj = C.CDLL('libgobject-2.0.so.0')
            glib = C.CDLL('libglib-2.0.so.0')
        except OSError as exc:
            raise RuntimeError(f'Missing required GStreamer/GLib runtime library: {exc}') from exc

        _bind(gst, 'gst_init', None, C_PTR, C_PTR)(None, None)
        self.make = _bind(gst, 'gst_element_factory_make', C_PTR, C_STR, C_STR)
        self.ref_sink = _bind(gst, 'gst_object_ref_sink', C_PTR, C_PTR)
        self.release = _bind(gst, 'gst_object_unref', None, C_PTR)
        self.set_arg = _bind(gst, 'gst_util_set_object_arg', None, C_PTR, C_STR, C_STR)
        self.set_prop = _bind(obj, 'g_object_set', None, C_PTR, C_STR)
        self.set_state = _bind(gst, 'gst_element_set_state', C_INT, C_PTR, C_INT)
        self.get_bus = _bind(gst, 'gst_element_get_bus', C_PTR, C_PTR)
        self.pending = _bind(gst, 'gst_bus_pop', C_PTR, C_PTR)
        self.set_bus_flushing = _bind(gst, 'gst_bus_set_flushing', None, C_PTR, C_INT)
        self.release_message = _bind(gst, 'gst_message_unref', None, C_PTR)
        self.parse_error = _bind(gst, 'gst_message_parse_error', None, C_PTR, C_PTR, C_PTR)
        self.free_error = _bind(glib, 'g_error_free', None, C_PTR)
        self.query_pos = _bind(gst, 'gst_element_query_position', C_INT, C_PTR, C_INT, C_PTR)
        self.query_length = _bind(gst, 'gst_element_query_duration', C_INT, C_PTR, C_INT, C_PTR)
        self.seek_to = _bind(
            gst,
            'gst_element_seek',
            C_INT,
            C_PTR,
            C_DBL,
            C_INT,
            C_INT,
            C_INT,
            C_INT64,
            C_INT,
            C_INT64,
        )
        self.pull = _bind(app, 'gst_app_sink_try_pull_sample', C_PTR, C_PTR, C.c_uint64)
        self.preroll = _bind(app, 'gst_app_sink_try_pull_preroll', C_PTR, C_PTR, C.c_uint64)
        self.sample_caps = _bind(gst, 'gst_sample_get_caps', C_PTR, C_PTR)
        self.sample_buffer = _bind(gst, 'gst_sample_get_buffer', C_PTR, C_PTR)
        self.caps_struct = _bind(gst, 'gst_caps_get_structure', C_PTR, C_PTR, C_UINT)
        self.get_int = _bind(gst, 'gst_structure_get_int', C_INT, C_PTR, C_STR, C_PTR)
        self.buffer_size = _bind(gst, 'gst_buffer_get_size', C_SIZE, C_PTR)
        self.extract = _bind(gst, 'gst_buffer_extract', C_SIZE, C_PTR, C_SIZE, C_PTR, C_SIZE)
        self.release_sample = _bind(gst, 'gst_sample_unref', None, C_PTR)


_GST_API = None


def _ensure_gst() -> _GstApi:
    global _GST_API
    if _GST_API is None:
        _GST_API = _GstApi()
    return _GST_API


def make(factory, name=None):
    """Instantiate a GStreamer element by factory name."""
    return _ensure_gst().make(factory, name)


def release(obj_ptr):
    """Release a GStreamer object reference."""
    if obj_ptr:
        _ensure_gst().release(obj_ptr)


def element(factory):
    """Create and sink-reference a GStreamer element, raising if unavailable."""
    api = _ensure_gst()
    value = api.make(factory, None)
    if not value:
        raise RuntimeError('Missing GStreamer plugin: ' + factory.decode(errors='replace'))
    return api.ref_sink(value)


class Player:
    """Safe wrapper around a GStreamer ``playbin`` + ``appsink`` pipeline."""

    def __init__(self, silent=False):
        self._api = None
        self.pipeline = None
        self.sink = None
        self.bus = None
        self.paused = False
        self.rate = 1.0
        self._closed = False
        self._api = _ensure_gst()
        try:
            self.pipeline = element(b'playbin')
            self.sink = element(b'appsink')
            self.bus = self._api.get_bus(self.pipeline)
            if not self.bus:
                raise RuntimeError('Unable to acquire GStreamer pipeline bus.')
            for key, value in [
                (b'caps', b'video/x-raw,format=BGRA,pixel-aspect-ratio=1/1'),
                (b'max-buffers', b'2'),
                (b'drop', b'true'),
                (b'sync', b'true'),
            ]:
                self._api.set_arg(self.sink, key, value)
            self._api.set_prop(self.pipeline, b'video-sink', C_PTR(self.sink), C_PTR())
            if silent:
                audio = element(b'fakesink')
                try:
                    self._api.set_arg(audio, b'sync', b'true')
                    self._api.set_prop(self.pipeline, b'audio-sink', C_PTR(audio), C_PTR())
                finally:
                    self._api.release(audio)
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def __del__(self):
        with suppress(Exception):
            self.close()

    def _drain_bus(self):
        if not self.bus:
            return
        for _ in range(MAX_BUS_MESSAGES):
            msg = self._api.pending(self.bus)
            if not msg:
                break
            self._api.release_message(msg)

    def stop(self):
        """Stop playback and transition pipeline to NULL state."""
        if self._closed or not self.pipeline:
            return
        self._api.set_state(self.pipeline, NULL)
        self._drain_bus()

    def load(self, uri):
        """Validate *uri* against allowlisted schemes and start playback."""
        if self._closed or not self.pipeline:
            raise RuntimeError('Player has been closed.')
        safe_uri = validate_media_uri(uri)
        self.stop()
        self.rate = 1.0
        self._api.set_prop(self.pipeline, b'uri', C_STR(safe_uri.encode('utf-8')), C_PTR())
        self.pause(False)

    def pause(self, paused):
        """Toggle between PAUSED and PLAYING pipeline states."""
        if self._closed or not self.pipeline:
            return False
        self.paused = bool(paused)
        return self._api.set_state(self.pipeline, PAUSED if self.paused else PLAYING) != 0

    def volume(self, fraction):
        """Set playback volume clamped to ``[0.0, 1.0]``."""
        if self._closed or not self.pipeline:
            return
        value = float(fraction)
        if not math.isfinite(value):
            return
        clamped = max(0.0, min(1.0, value))
        self._api.set_prop(self.pipeline, b'volume', C_DBL(clamped), C_PTR())

    def position(self, length=False):
        """Query current playback position or total duration in seconds."""
        if self._closed or not self.pipeline:
            return 0.0
        val = C_INT64()
        query = self._api.query_length if length else self._api.query_pos
        if query(self.pipeline, TIME, C.byref(val)):
            return max(0.0, val.value / SECOND)
        return 0.0

    def seek(self, seconds, rate=None):
        """Seek accurately to *seconds* and optionally update playback *rate*."""
        if self._closed or not self.pipeline:
            return False
        pos = float(seconds)
        if not math.isfinite(pos):
            return False
        clamped_pos = max(0.0, min(MAX_SEEK_SECONDS, pos))
        target_rate = self.rate if rate is None else float(rate)
        if not math.isfinite(target_rate) or target_rate <= 0.0 or target_rate > 16.0:
            return False
        # FLUSH | ACCURATE, set start time and keep the current stop time.
        if self._api.seek_to(
            self.pipeline,
            target_rate,
            TIME,
            3,
            1,
            int(clamped_pos * SECOND),
            0,
            -1,
        ):
            self.rate = target_rate
            return True
        return False

    def events(self):
        """Drain up to ``MAX_BUS_MESSAGES`` bus messages and return EOS/error pairs."""
        if self._closed or not self.pipeline or not self.bus:
            return []
        events = []
        for _ in range(MAX_BUS_MESSAGES):
            msg = self._api.pending(self.bus)
            if not msg:
                return events
            try:
                kind = Message.from_address(msg).kind
                if kind == 1:
                    events.append(('end', ''))
                elif kind == 2:
                    err = C.POINTER(Error)()
                    self._api.parse_error(msg, C.byref(err), None)
                    if err:
                        try:
                            raw_msg = err.contents.message or b'Playback failed.'
                            events.append(('error', raw_msg.decode(errors='replace')))
                        finally:
                            self._api.free_error(err)
            finally:
                self._api.release_message(msg)
        return events

    def frame(self):
        """Pull the latest decoded video frame as a ``QImage``, or ``None``."""
        if self._closed or not self.pipeline or not self.sink:
            return None
        if QImage is None:
            raise RuntimeError('PyQt5 is required to extract video frames.')
        pull_fn = self._api.preroll if self.paused else self._api.pull
        sample = pull_fn(self.sink, 0)
        if not sample:
            return None
        try:
            caps = self._api.sample_caps(sample)
            if not caps:
                return None
            desc = self._api.caps_struct(caps, 0)
            if not desc:
                return None
            w, h = C_INT(), C_INT()
            if not (
                self._api.get_int(desc, b'width', C.byref(w))
                and self._api.get_int(desc, b'height', C.byref(h))
            ):
                return None
            if not (1 <= w.value <= MAX_FRAME_DIM and 1 <= h.value <= MAX_FRAME_DIM):
                return None
            if w.value * h.value > MAX_FRAME_PIXELS:
                return None
            image = QImage(w.value, h.value, QImage.Format_RGB32)
            if image.isNull():
                return None
            count = image.sizeInBytes()
            buf = self._api.sample_buffer(sample)
            if not buf or self._api.buffer_size(buf) < count:
                return None
            bits = image.bits()
            if bits is None:
                return None
            if self._api.extract(buf, 0, int(bits), count) == count:
                return image
            return None
        finally:
            self._api.release_sample(sample)

    def close(self):
        """Stop the pipeline, flush bus messages, and release GStreamer references."""
        if self._closed:
            return
        self._closed = True
        if self._api is None:
            self.bus = None
            self.sink = None
            self.pipeline = None
            return
        try:
            if self.pipeline:
                self._api.set_state(self.pipeline, NULL)
            if self.bus:
                self._api.set_bus_flushing(self.bus, 1)
                self._drain_bus()
        finally:
            for ptr in (self.bus, self.sink, self.pipeline):
                if ptr:
                    self._api.release(ptr)
            self.bus = None
            self.sink = None
            self.pipeline = None
