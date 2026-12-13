"""Small interface to the public GStreamer 1.x C API on Linux."""
import ctypes as C
from PyQt5.QtGui import QImage

P, S, I, U, L, N, D = C.c_void_p, C.c_char_p, C.c_int, C.c_uint, C.c_int64, C.c_size_t, C.c_double
gst = C.CDLL('libgstreamer-1.0.so.0')
app = C.CDLL('libgstapp-1.0.so.0')
obj = C.CDLL('libgobject-2.0.so.0')
glib = C.CDLL('libglib-2.0.so.0')


def bind(lib, name, result, *args):
    func = getattr(lib, name)
    func.restype = result
    func.argtypes = list(args)
    return func


bind(gst, 'gst_init', None, P, P)(None, None)
make = bind(gst, 'gst_element_factory_make', P, S, S)
ref_sink = bind(gst, 'gst_object_ref_sink', P, P)
release = bind(gst, 'gst_object_unref', None, P)
set_arg = bind(gst, 'gst_util_set_object_arg', None, P, S, S)
set_prop = bind(obj, 'g_object_set', None, P, S)
set_state = bind(gst, 'gst_element_set_state', I, P, I)
get_bus = bind(gst, 'gst_element_get_bus', P, P)
pending = bind(gst, 'gst_bus_pop', P, P)
release_message = bind(gst, 'gst_message_unref', None, P)
parse_error = bind(gst, 'gst_message_parse_error', None, P, P, P)
free_error = bind(glib, 'g_error_free', None, P)
query_pos = bind(gst, 'gst_element_query_position', I, P, I, P)
query_length = bind(gst, 'gst_element_query_duration', I, P, I, P)
seek_to = bind(gst, 'gst_element_seek', I, P, D, I, I, I, L, I, L)
pull = bind(app, 'gst_app_sink_try_pull_sample', P, P, C.c_uint64)
preroll = bind(app, 'gst_app_sink_try_pull_preroll', P, P, C.c_uint64)
sample_caps = bind(gst, 'gst_sample_get_caps', P, P)
sample_buffer = bind(gst, 'gst_sample_get_buffer', P, P)
caps_struct = bind(gst, 'gst_caps_get_structure', P, P, U)
get_int = bind(gst, 'gst_structure_get_int', I, P, S, P)
extract = bind(gst, 'gst_buffer_extract', N, P, N, P, N)
release_sample = bind(gst, 'gst_sample_unref', None, P)
TIME = 3
NULL, PAUSED, PLAYING = 1, 3, 4
SECOND = 1_000_000_000


class Error(C.Structure):
    _fields_ = [('domain', U), ('code', I), ('message', S)]


class MiniObject(C.Structure):
    _fields_ = [('type', N), ('refcount', I), ('lockstate', I), ('flags', U),
                ('copy', P), ('dispose', P), ('free', P), ('priv_uint', U), ('priv', P)]


class Message(C.Structure):
    _fields_ = [('mini_object', MiniObject), ('kind', U)]


def element(factory):
    value = make(factory, None)
    if not value:
        raise RuntimeError('Missing GStreamer plugin: '+factory.decode())
    return ref_sink(value)


class Player:
    def __init__(self, silent=False):
        self.pipeline = element(b'playbin')
        self.sink = element(b'appsink')
        self.bus = get_bus(self.pipeline)
        for key, value in [(b'caps', b'video/x-raw,format=BGRA,pixel-aspect-ratio=1/1'),
                           (b'max-buffers', b'2'), (b'drop', b'true'), (b'sync', b'true')]:
            set_arg(self.sink, key, value)
        set_prop(self.pipeline, b'video-sink', P(self.sink), P())
        if silent:
            audio = element(b'fakesink')
            set_arg(audio,b'sync',b'true')
            set_prop(self.pipeline, b'audio-sink', P(audio), P())
            release(audio)
        self.paused = False
        self.rate = 1.

    def stop(self):
        set_state(self.pipeline, NULL)

    def load(self, uri):
        self.stop()
        self.rate = 1.
        set_prop(self.pipeline, b'uri', S(uri.encode()), P())
        self.pause(False)

    def pause(self, paused):
        self.paused = paused
        return set_state(self.pipeline, PAUSED if paused else PLAYING) != 0

    def volume(self, fraction):
        set_prop(self.pipeline, b'volume', D(fraction), P())

    def position(self, length=False):
        val = L()
        query = query_length if length else query_pos
        if query(self.pipeline, TIME, C.byref(val)):
            return max(0., val.value / SECOND)
        return 0.

    def seek(self, seconds, rate=None):
        rate = rate or self.rate
        # FLUSH | ACCURATE, set start time and keep the current stop time.
        if seek_to(self.pipeline, rate, TIME, 3, 1, int(max(0,seconds)*SECOND), 0, -1):
            self.rate = rate
            return True
        return False

    def events(self):
        events = []
        while True:
            msg = pending(self.bus)
            if not msg:
                return events
            try:
                kind = Message.from_address(msg).kind
                if kind == 1:
                    events.append(('end',''))
                elif kind == 2:
                    err = C.POINTER(Error)()
                    parse_error(msg, C.byref(err), None)
                    if err:
                        events.append(('error',err.contents.message.decode(errors='replace')))
                        free_error(err)
            finally:
                release_message(msg)

    def frame(self):
        sample = (preroll if self.paused else pull)(self.sink, 0)
        if not sample:
            return None
        try:
            desc = caps_struct(sample_caps(sample), 0)
            w, h = I(), I()
            if not (get_int(desc,b'width',C.byref(w)) and get_int(desc,b'height',C.byref(h))):
                return None
            if not 0 < w.value*h.value <= 40_000_000:
                return None
            image = QImage(w.value,h.value,QImage.Format_RGB32)
            if image.isNull():
                return None
            count = image.sizeInBytes()
            if extract(sample_buffer(sample), 0, int(image.bits()), count) == count:
                return image
        finally:
            release_sample(sample)

    def close(self):
        if self.pipeline:
            self.stop()
            for ptr in (self.bus, self.sink, self.pipeline):
                release(ptr)
            self.pipeline = None
