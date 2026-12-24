#!/usr/bin/env python3
"""StreamNado desktop multimedia player built with PyQt5 and GStreamer 1.x."""

from __future__ import annotations

import logging
import signal
import sys
from pathlib import Path

from PyQt5.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QPolygonF
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from engine import Player
from validation import (
    MAX_PLAYLIST_ITEMS,
    sanitize_display_text,
    sanitize_filename,
    source,
    validate_http_url,
    validate_snapshot_path,
    write_bytes_atomic,
)

logger = logging.getLogger('streamnado')

VIDEO = [
    'mp4',
    'mkv',
    'mov',
    'webm',
    'avi',
    'm4v',
    'mpg',
    'mpeg',
    'ts',
    'ogv',
    'flv',
    'wmv',
    'm2ts',
]
FILTER = 'Videos (' + ' '.join('*.' + ext for ext in VIDEO) + ');;All files (*)'


def icon(size):
    """Render the StreamNado geometric play-mark icon at *size* pixels."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#72e5c4'))
    p.drawRoundedRect(QRectF(1, 1, 62, 62), 18, 18)
    p.setBrush(QColor('#092320'))
    p.drawPolygon(QPolygonF([QPointF(23, 15), QPointF(49, 32), QPointF(23, 49)]))
    p.end()
    return pm


def clock(sec):
    """Format non-negative seconds as ``MM:SS`` or ``H:MM:SS``."""
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    return (f'{h}:' if h else '') + f'{rem // 60:02}:{rem % 60:02}'


def save_snapshot(image, raw_path, base_dir=None):
    """Encode *image* as PNG and write it atomically to a validated destination."""
    if image is None:
        raise ValueError('No decoded frame is currently displayed.')
    target = validate_snapshot_path(raw_path, base_dir=base_dir)
    buf = QBuffer()
    if not buf.open(QIODevice.WriteOnly):
        raise OSError('Unable to open memory buffer for PNG encoding.')
    try:
        if not image.save(buf, 'PNG'):
            raise ValueError('Failed to encode video frame as PNG.')
        data = bytes(buf.data())
    finally:
        buf.close()
    if not data:
        raise ValueError('Encoded PNG frame is empty.')
    write_bytes_atomic(target, data)
    return target


class Screen(QWidget):
    """Video viewport widget displaying decoded frames or welcome overlay."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.image = None
        self.setAccessibleName('Video viewport')
        layout = QVBoxLayout(self)
        layout.addStretch()
        self.welcome = QWidget()
        mid = QVBoxLayout(self.welcome)
        mid.setSpacing(16)
        mark = QLabel()
        mark.setPixmap(icon(78))
        mid.addWidget(mark, 0, Qt.AlignCenter)
        mid.addWidget(QLabel('<b style="font-size:26px">Play a video</b>'), 0, Qt.AlignCenter)
        mid.addWidget(
            QLabel(
                '<span style="color:#afbacc">Drop files here or open a direct stream URL</span>'
            ),
            0,
            Qt.AlignCenter,
        )
        buttons = QHBoxLayout()
        buttons.addStretch()
        window.button(buttons, 'Open files', window.open_files, True, tip='Open local video files')
        window.button(buttons, 'Open URL', window.open_url, tip='Open direct HTTP or HTTPS stream')
        buttons.addStretch()
        mid.addLayout(buttons)
        layout.addWidget(self.welcome)
        layout.addStretch()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#090c11'))
        if self.image is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            size = self.image.size().scaled(self.size(), Qt.KeepAspectRatio)
            target = QRectF(
                (self.width() - size.width()) / 2,
                (self.height() - size.height()) / 2,
                size.width(),
                size.height(),
            )
            p.drawImage(target, self.image)

    def mouseDoubleClickEvent(self, e):
        self.window.fullscreen()


class Window(QMainWindow):
    """Main StreamNado application window."""

    def __init__(self, silent=False):
        super().__init__()
        self.player = Player(silent)
        self.items = []
        self.index = -1
        self.active = False
        self.duration = 0
        self.tick = 0
        self.last_volume = 75
        self._closed = False
        self._shutdown_requested = False

        self.setWindowIcon(QIcon(icon(128)))
        self.setWindowTitle('StreamNado')
        self.setAcceptDrops(True)
        self.resize(1080, 730)
        self.setMinimumSize(760, 430)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header = QWidget()
        top = QHBoxLayout(self.header)
        top.setContentsMargins(18, 12, 18, 12)
        mark = QLabel()
        mark.setPixmap(icon(32))
        top.addWidget(mark)
        top.addWidget(QLabel('<b style="font-size:18px">StreamNado</b>'))
        top.addStretch()
        self.button(top, 'Open files', self.open_files, tip='Open local media files (Ctrl+O)')
        self.button(top, 'Open URL', self.open_url, tip='Open HTTP or HTTPS media URL (Ctrl+L)')
        self.button(top, 'Playlist', self.toggle_queue, tip='Toggle playlist queue (P)')
        layout.addWidget(self.header)

        center = QHBoxLayout()
        center.setSpacing(0)
        self.screen = Screen(self)
        center.addWidget(self.screen, 1)
        self.queue = QListWidget()
        self.queue.setAccessibleName('Playlist queue')
        self.queue.setFixedWidth(245)
        self.queue.itemDoubleClicked.connect(lambda item: self.play(self.queue.row(item)))
        self.queue.hide()
        center.addWidget(self.queue)
        layout.addLayout(center, 1)

        controls = QWidget()
        bottom = QVBoxLayout(controls)
        bottom.setContentsMargins(18, 10, 18, 14)
        bottom.setSpacing(9)
        self.status = QLabel('Ready')
        self.status.setTextFormat(Qt.PlainText)
        self.status.setStyleSheet('color:#b1bed1;font-size:13px')
        self.status.setMinimumWidth(1)
        self.status.setAccessibleName('Playback status')
        bottom.addWidget(self.status)

        line = QHBoxLayout()
        self.now = QLabel('00:00')
        self.now.setTextFormat(Qt.PlainText)
        self.end = QLabel('00:00')
        self.end.setTextFormat(Qt.PlainText)
        self.timeline = QSlider(Qt.Horizontal)
        self.timeline.setAccessibleName('Playback timeline')
        self.timeline.setRange(0, 10000)
        self.timeline.setEnabled(False)
        self.timeline.sliderReleased.connect(self.scrub)
        self.timeline.actionTriggered.connect(self.slider_action)
        line.addWidget(self.now)
        line.addWidget(self.timeline, 1)
        line.addWidget(self.end)
        bottom.addLayout(line)

        row = QHBoxLayout()
        self.button(row, 'Prev', lambda: self.play(self.index - 1), tip='Previous playlist item')
        self.button(row, '−10s', lambda: self.skip(-10), tip='Seek back 10 seconds (Left)')
        self.play_button = self.button(row, 'Play', self.toggle, True, tip='Play or pause (Space)')
        self.play_button.setMinimumWidth(83)
        self.button(row, '+10s', lambda: self.skip(10), tip='Seek forward 10 seconds (Right)')
        self.button(row, 'Next', lambda: self.play(self.index + 1), tip='Next playlist item')
        row.addStretch()

        self.speeds = QComboBox()
        self.speeds.setAccessibleName('Playback speed')
        self.speeds.setToolTip('Playback speed')
        self.speeds.addItems(['0.5×', '0.75×', '1×', '1.25×', '1.5×', '2×'])
        self.speeds.setCurrentIndex(2)
        self.speeds.activated.connect(self.speed)
        row.addWidget(self.speeds)

        self.mute_button = self.button(row, 'Mute', self.mute, tip='Toggle mute (M)')
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setAccessibleName('Volume')
        self.volume.setToolTip('Volume')
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(95)
        self.volume.valueChanged.connect(self.level)
        self.volume.setValue(75)
        row.addWidget(self.volume)
        self.button(row, 'Full screen', self.fullscreen, tip='Toggle full screen (F / F11)')
        bottom.addLayout(row)
        layout.addWidget(controls)

        for key, fn in [
            ('Space', self.toggle),
            ('Left', lambda: self.skip(-10)),
            ('Right', lambda: self.skip(10)),
            ('F', self.fullscreen),
            ('F11', self.fullscreen),
            ('Esc', self.exit_full),
            ('M', self.mute),
            ('Ctrl+O', self.open_files),
            ('Ctrl+L', self.open_url),
            ('Ctrl+Q', self.close),
            ('P', self.toggle_queue),
            ('Ctrl+S', self.snapshot),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)

        self.setStyleSheet("""
        QWidget{background:#171c25;color:#f0f4fa;font:14px 'Inter','Noto Sans',sans-serif}
        QPushButton,QComboBox{
            padding:8px 12px;background:#262e3b;border:1px solid #344051;border-radius:8px
        }
        QPushButton:hover,QComboBox:hover{background:#38465a}
        QPushButton#primary{background:#72e5c4;color:#092320;font-weight:600}
        QPushButton#primary:hover{background:#99f4db}
        QSlider::groove:horizontal{background:#384252;height:5px;border-radius:2px}
        QSlider::sub-page:horizontal{background:#72e5c4;border-radius:2px}
        QSlider::handle:horizontal{background:#edf6ff;width:13px;margin:-4px 0;border-radius:6px}
        QListWidget{border:none;background:#11161f;padding:8px}
        QListWidget::item{padding:10px}
        QListWidget::item:selected{background:#24473e;color:#86f2d6;border-radius:6px}
        """)
        self.screen.welcome.setStyleSheet(
            'QWidget,QLabel{background:#090c11} QPushButton{background:#262e3b}'
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(15)

    def button(self, layout, title, fn, accent=False, tip=''):
        """Create and register a styled toolbar button."""
        b = QPushButton(title)
        if accent:
            b.setObjectName('primary')
        b.setAccessibleName(title)
        if tip:
            b.setToolTip(tip)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(fn)
        layout.addWidget(b)
        return b

    def request_shutdown(self):
        """Signal-safe request to close the player cleanly on next timer tick."""
        self._shutdown_requested = True

    def level(self, n):
        """Update playback volume and mute button text."""
        if n:
            self.last_volume = n
        self.player.volume(n / 100)
        self.mute_button.setText('Mute' if n else 'Unmute')

    def mute(self):
        """Toggle between muted and previous volume level."""
        self.volume.setValue(0 if self.volume.value() else self.last_volume)

    def toggle_queue(self):
        """Toggle visibility of the playlist sidebar."""
        self.queue.setVisible(not self.queue.isVisible())

    def open_files(self):
        """Prompt user for local video files and enqueue valid selections."""
        files, _ = QFileDialog.getOpenFileNames(self, 'Open videos', '', FILTER)
        self.add(files)

    def open_url(self):
        """Prompt user for a direct HTTP or HTTPS media URL and enqueue it."""
        url, ok = QInputDialog.getText(self, 'Open stream', 'Direct HTTP or HTTPS media URL')
        if not ok or not url.strip():
            return
        try:
            normalized, _ = validate_http_url(url)
        except ValueError as error:
            logger.warning('Rejected stream URL: %s', error)
            self.status.setText(str(error))
            return
        self.add([normalized])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()[:MAX_PLAYLIST_ITEMS]
        candidates = [u.toLocalFile() if u.isLocalFile() else u.toString() for u in urls]
        self.add(candidates)
        event.acceptProposedAction()

    def add(self, paths):
        """Validate and append *paths* up to ``MAX_PLAYLIST_ITEMS``, starting playback."""
        if self._closed:
            return
        if len(self.items) >= MAX_PLAYLIST_ITEMS:
            self.status.setText(f'Playlist limit ({MAX_PLAYLIST_ITEMS} items) reached.')
            return

        first = len(self.items)
        truncated = False
        for raw in paths:
            if len(self.items) >= MAX_PLAYLIST_ITEMS:
                truncated = True
                break
            try:
                uri, title = source(raw)
            except ValueError as error:
                logger.warning('Rejected media input: %s', error)
                self.status.setText(str(error))
                continue
            self.items.append((uri, title))
            self.queue.addItem(title)

        if first < len(self.items):
            self.play(first)
            if len(self.items) - first > 1:
                self.queue.show()
        if truncated:
            self.status.setText(f'Playlist limit ({MAX_PLAYLIST_ITEMS} items) reached.')

    def play(self, i):
        """Start playing playlist entry at index *i*."""
        if self._closed or not 0 <= i < len(self.items):
            return
        self.index = i
        self.queue.setCurrentRow(i)
        uri, title = self.items[i]
        self.status.setText('Opening  ·  ' + title)
        self.screen.welcome.hide()
        self.screen.image = None
        self.screen.update()
        self.duration = 0
        self.timeline.setEnabled(False)
        self.timeline.setValue(0)
        self.now.setText('00:00')
        self.end.setText('—')
        self.speeds.setCurrentIndex(2)
        try:
            self.player.load(uri)
        except (ValueError, RuntimeError) as error:
            logger.warning('Unable to open media %s: %s', title, error)
            self.active = False
            self.play_button.setText('Play')
            self.screen.welcome.show()
            self.status.setText('Cannot open media  ·  ' + sanitize_display_text(str(error)))
            return
        self.active = True
        self.play_button.setText('Pause')

    def toggle(self):
        """Toggle play/pause or open file picker when playlist is empty."""
        if not self.items:
            self.open_files()
        elif not self.active:
            self.play(self.index)
        else:
            self.player.pause(not self.player.paused)
            self.play_button.setText('Play' if self.player.paused else 'Pause')

    def slider_action(self, action):
        if not self.timeline.isSliderDown():
            QTimer.singleShot(0, self.scrub)

    def scrub(self):
        """Seek to current timeline slider position."""
        if self.active and self.duration:
            self.player.seek(self.duration * self.timeline.sliderPosition() / 10000)

    def skip(self, n):
        """Jump relative to current playback position by *n* seconds."""
        if self.active and self.duration:
            self.player.seek(min(self.duration, self.player.position() + n))

    def speed(self, i):
        """Update playback speed rate for seekable sources."""
        if not self.active or not self.player.seek(
            self.player.position(), float(self.speeds.itemText(i)[:-1])
        ):
            self.speeds.setCurrentText(f'{self.player.rate:g}×')
            self.status.setText('Speed changes require a seekable source.')

    def fullscreen(self):
        """Toggle full-screen presentation mode."""
        if self.isFullScreen():
            self.exit_full()
        else:
            self.header.hide()
            self.queue.hide()
            self.showFullScreen()

    def exit_full(self):
        """Restore normal window chrome from full-screen mode."""
        if self.isFullScreen():
            self.header.show()
            self.showNormal()

    def _default_snapshot_path(self):
        stem = 'frame'
        if 0 <= self.index < len(self.items):
            stem = sanitize_filename(Path(self.items[self.index][1]).stem, fallback='frame')
        filename = f'{stem}-frame.png'
        pictures = Path.home() / 'Pictures'
        base = pictures if pictures.is_dir() else Path.cwd()
        return str(base / filename)

    def snapshot(self):
        """Save the currently displayed frame safely as a PNG image."""
        image = self.screen.image
        if image is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            'Save frame',
            self._default_snapshot_path(),
            'PNG (*.png)',
        )
        if not path:
            return
        try:
            saved = save_snapshot(image, path)
        except (ValueError, OSError) as error:
            logger.warning('Snapshot save failed: %s', error)
            QMessageBox.warning(self, 'StreamNado', f'Cannot save the frame: {error}')
            return
        self.status.setText('Saved frame  ·  ' + sanitize_display_text(saved.name))

    def poll(self):
        """Poll GStreamer bus events, video frames, and playback progress."""
        if self._shutdown_requested:
            self.close()
            return
        if not self.active:
            return
        for kind, detail in self.player.events():
            self.active = False
            self.player.stop()
            self.play_button.setText('Play')
            self.timeline.setEnabled(False)
            if kind == 'error':
                safe_detail = sanitize_display_text(detail, fallback='Playback failed.')
                logger.warning('GStreamer playback error: %s', safe_detail)
                self.status.setText('Playback error  ·  ' + safe_detail)
                self.screen.welcome.show()
            elif self.index + 1 < len(self.items):
                self.play(self.index + 1)
            else:
                self.status.setText('Finished  ·  ' + self.items[self.index][1])
                self.timeline.setValue(10000)
                self.now.setText(self.end.text())
            return

        frame = self.player.frame()
        if frame is not None:
            if self.screen.image is None:
                self.status.setText(
                    f'{self.items[self.index][1]}    ·    {frame.width()} × {frame.height()}'
                )
            self.screen.image = frame
            self.screen.update()

        self.tick += 1
        if self.tick % 10 == 0:
            pos = self.player.position()
            self.duration = self.player.position(True)
            self.timeline.setEnabled(self.duration > 0)
            self.end.setText(clock(self.duration) if self.duration else '—')
            if not self.timeline.isSliderDown():
                self.now.setText(clock(pos))
                if self.duration:
                    self.timeline.setValue(int(pos / self.duration * 10000))

    def cleanup(self):
        """Idempotently stop timers and release GStreamer and frame resources."""
        if self._closed:
            return
        self._closed = True
        self.active = False
        self.timer.stop()
        self.screen.image = None
        self.player.close()

    def closeEvent(self, e):
        self.cleanup()
        e.accept()


def install_signal_handlers(app, window):
    """Install SIGINT/SIGTERM handlers that trigger clean Qt + GStreamer shutdown."""

    def _handle_signal(_signum, _frame):
        window.request_shutdown()

    for sig_name in ('SIGINT', 'SIGTERM'):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, _handle_signal)
    app.aboutToQuit.connect(window.cleanup)


def main():
    """CLI entrypoint launching the StreamNado desktop window."""
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(name)s: %(message)s')
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app = QApplication(sys.argv)
    app.setApplicationName('StreamNado')
    app.setDesktopFileName('streamnado')
    window = Window()
    install_signal_handlers(app, window)
    window.show()
    window.add(sys.argv[1:])
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
