"""Run with QT_QPA_PLATFORM=offscreen /usr/bin/python3 test_player.py /path/to/clip.mp4"""

import os
import sys
import tempfile
import time
from pathlib import Path

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from streamnado import Window, save_snapshot, source
from validation import MAX_PLAYLIST_ITEMS


def wait(window, check, note, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QTest.qWait(40)
        if check():
            print('PASS', note, flush=True)
            return
    raise AssertionError(note + '  ' + window.status.text())


def main():
    media_file = sys.argv[1]
    extra_file = sys.argv[2] if len(sys.argv) > 2 else media_file
    app = QApplication([])
    window = Window(silent=True)
    window.show()
    try:
        window.add([media_file, extra_file])
        wait(window, lambda: window.screen.image is not None and window.duration > 2, 'decode')
        wait(window, lambda: window.player.position() > 0.2, 'play')

        window.toggle()
        QTest.qWait(200)
        pos = window.player.position()
        QTest.qWait(180)
        assert abs(window.player.position() - pos) < 0.1
        print('PASS pause')

        window.toggle()
        wait(window, lambda: window.player.position() > pos + 0.1, 'resume')

        goal = window.duration / 2
        window.timeline.setValue(5000)
        window.scrub()
        wait(window, lambda: abs(window.player.position() - goal) < 0.4, 'seek')

        window.speed(4)
        wait(window, lambda: window.player.rate == 1.5, 'speed')

        window.mute()
        assert window.volume.value() == 0
        window.mute()
        assert window.volume.value() == 75
        print('PASS volume controls')

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_path = save_snapshot(window.screen.image, str(tmp_root / 'capture.png'), tmp_root)
            header = out_path.read_bytes()[:8]
            assert header == b'\x89PNG\r\n\x1a\n'

            symlink_target = tmp_root / 'link.png'
            symlink_target.symlink_to(out_path)
            for bad_snap in (
                str(symlink_target),
                str(tmp_root / '..' / 'escape.png'),
                str(tmp_root / 'bad.jpg'),
            ):
                try:
                    save_snapshot(window.screen.image, bad_snap, tmp_root)
                except ValueError:
                    continue
                raise AssertionError(f'unexpected snapshot path accepted: {bad_snap}')
        print('PASS snapshot safety')

        window.player.seek(window.duration - 0.4)
        wait(
            window,
            lambda: window.index == 1 and window.screen.image is not None,
            'playlist advance',
        )
        wait(window, lambda: window.player.position() > 0.15, 'second clip playback')

        for bad in (
            'https://',
            'http://username:secret@example.invalid',
            'file:///tmp/none',
            'javascript:alert(1)',
            'ftp://example.org/demo.mp4',
            'rtsp://example.org/live',
            'pipe://cat',
            'fdsrc://0',
            f'{media_file}\x00.mp4',
        ):
            try:
                source(bad)
            except ValueError:
                continue
            raise AssertionError(f'unexpected input accepted: {bad!r}')

        assert source('https://example.org/demo.mp4')[1] == 'demo.mp4'
        resolved_uri, title = source(Path(media_file).resolve().as_uri())
        assert resolved_uri.startswith('file:///')
        assert title == Path(media_file).name
        print('PASS URL and scheme validation')

        overflow_items = [media_file] * (MAX_PLAYLIST_ITEMS + 5)
        window.add(overflow_items)
        assert len(window.items) == MAX_PLAYLIST_ITEMS
        print('PASS playlist bounds')

        if os.name == 'posix':
            window.request_shutdown()
            wait(window, lambda: window._closed, 'clean shutdown', timeout=2)
    finally:
        window.close()
        app.quit()


if __name__ == '__main__':
    main()
