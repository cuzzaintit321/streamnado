#!/usr/bin/env python3
import sys
from pathlib import Path
from PyQt5.QtCore import Qt, QTimer, QUrl, QSize, QRectF, QPointF
from PyQt5.QtGui import QPainter, QPixmap, QColor, QPolygonF, QIcon, QKeySequence
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QLabel, QVBoxLayout,
    QHBoxLayout, QPushButton, QSlider, QInputDialog, QFileDialog, QListWidget,
    QComboBox, QShortcut, QMessageBox)
from engine import Player

VIDEO = 'mp4 mkv mov webm avi m4v mpg mpeg ts ogv flv wmv m2ts'.split()
FILTER = 'Videos ('+' '.join('*.'+ext for ext in VIDEO)+');;All files (*)'


def icon(size):
    pm = QPixmap(size,size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size/64,size/64)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#72e5c4'))
    p.drawRoundedRect(QRectF(1,1,62,62),18,18)
    p.setBrush(QColor('#092320'))
    p.drawPolygon(QPolygonF([QPointF(23,15),QPointF(49,32),QPointF(23,49)]))
    p.end()
    return pm


def clock(sec):
    h, rem = divmod(int(sec),3600)
    return (f'{h}:' if h else '')+f'{rem//60:02}:{rem%60:02}'


def source(raw):
    if raw.lower().startswith(('https://','http://')):
        u=QUrl(raw)
        if not u.isValid() or not u.host() or u.userInfo():
            raise ValueError('Enter a direct HTTP or HTTPS media URL without embedded credentials.')
        return bytes(u.toEncoded()).decode(), u.fileName() or u.host()
    path=Path(raw).expanduser().absolute()
    if not path.is_file():
        raise ValueError('Choose an existing local media file.')
    return path.as_uri(),path.name


class Screen(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window=window
        self.image=None
        layout=QVBoxLayout(self)
        layout.addStretch()
        self.welcome=QWidget()
        mid=QVBoxLayout(self.welcome)
        mid.setSpacing(16)
        mark=QLabel()
        mark.setPixmap(icon(78))
        mid.addWidget(mark,0,Qt.AlignCenter)
        mid.addWidget(QLabel('<b style="font-size:26px">Play a video</b>'),0,Qt.AlignCenter)
        mid.addWidget(QLabel('<span style="color:#afbacc">Drop files here or open a direct stream URL</span>'),0,Qt.AlignCenter)
        buttons=QHBoxLayout()
        buttons.addStretch()
        window.button(buttons,'Open files',window.open_files,True)
        window.button(buttons,'Open URL',window.open_url)
        buttons.addStretch()
        mid.addLayout(buttons)
        layout.addWidget(self.welcome)
        layout.addStretch()

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor('#090c11'))
        if self.image is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            size=self.image.size().scaled(self.size(),Qt.KeepAspectRatio)
            target=QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,
                          size.width(),size.height())
            p.drawImage(target,self.image)

    def mouseDoubleClickEvent(self,e):
        self.window.fullscreen()


class Window(QMainWindow):
    def __init__(self,silent=False):
        super().__init__()
        self.player=Player(silent)
        self.items=[]
        self.index=-1
        self.active=False
        self.duration=0
        self.tick=0
        self.setWindowIcon(QIcon(icon(128)))
        self.setWindowTitle('StreamNado')
        self.setAcceptDrops(True)
        self.resize(1080,730)
        self.setMinimumSize(760,430)
        root=QWidget()
        self.setCentralWidget(root)
        layout=QVBoxLayout(root)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        self.header=QWidget()
        top=QHBoxLayout(self.header)
        top.setContentsMargins(18,12,18,12)
        mark=QLabel()
        mark.setPixmap(icon(32))
        top.addWidget(mark)
        top.addWidget(QLabel('<b style="font-size:18px">StreamNado</b>'))
        top.addStretch()
        self.button(top,'Open files',self.open_files)
        self.button(top,'Open URL',self.open_url)
        self.button(top,'Playlist',self.toggle_queue)
        layout.addWidget(self.header)
        center=QHBoxLayout()
        center.setSpacing(0)
        self.screen=Screen(self)
        center.addWidget(self.screen,1)
        self.queue=QListWidget()
        self.queue.setFixedWidth(245)
        self.queue.itemDoubleClicked.connect(lambda item:self.play(self.queue.row(item)))
        self.queue.hide()
        center.addWidget(self.queue)
        layout.addLayout(center,1)
        controls=QWidget()
        bottom=QVBoxLayout(controls)
        bottom.setContentsMargins(18,10,18,14)
        bottom.setSpacing(9)
        self.status=QLabel('Ready')
        self.status.setTextFormat(Qt.PlainText)
        self.status.setStyleSheet('color:#b1bed1;font-size:13px')
        self.status.setMinimumWidth(1)
        bottom.addWidget(self.status)
        line=QHBoxLayout()
        self.now=QLabel('00:00')
        self.end=QLabel('00:00')
        self.timeline=QSlider(Qt.Horizontal)
        self.timeline.setRange(0,10000)
        self.timeline.setEnabled(False)
        self.timeline.sliderReleased.connect(self.scrub)
        self.timeline.actionTriggered.connect(self.slider_action)
        line.addWidget(self.now)
        line.addWidget(self.timeline,1)
        line.addWidget(self.end)
        bottom.addLayout(line)
        row=QHBoxLayout()
        self.button(row,'Prev',lambda:self.play(self.index-1))
        self.button(row,'−10s',lambda:self.skip(-10))
        self.play_button=self.button(row,'Play',self.toggle,True)
        self.play_button.setMinimumWidth(83)
        self.button(row,'+10s',lambda:self.skip(10))
        self.button(row,'Next',lambda:self.play(self.index+1))
        row.addStretch()
        self.speeds=QComboBox()
        self.speeds.addItems(['0.5×','0.75×','1×','1.25×','1.5×','2×'])
        self.speeds.setCurrentIndex(2)
        self.speeds.activated.connect(self.speed)
        row.addWidget(self.speeds)
        self.mute_button=self.button(row,'Mute',self.mute)
        self.volume=QSlider(Qt.Horizontal)
        self.volume.setRange(0,100)
        self.volume.setFixedWidth(95)
        self.volume.valueChanged.connect(self.level)
        self.volume.setValue(75)
        row.addWidget(self.volume)
        self.button(row,'Full screen',self.fullscreen)
        bottom.addLayout(row)
        layout.addWidget(controls)
        for key,fn in [('Space',self.toggle),('Left',lambda:self.skip(-10)),
                       ('Right',lambda:self.skip(10)),('F',self.fullscreen),('F11',self.fullscreen),
                       ('Esc',self.exit_full),('M',self.mute),('Ctrl+O',self.open_files),
                       ('Ctrl+L',self.open_url),('Ctrl+Q',self.close),('P',self.toggle_queue),
                       ('Ctrl+S',self.snapshot)]:
            QShortcut(QKeySequence(key),self,activated=fn)
        self.setStyleSheet("""
        QWidget{background:#171c25;color:#f0f4fa;font:14px 'Inter','Noto Sans',sans-serif}
        QPushButton,QComboBox{padding:8px 12px;background:#262e3b;border:1px solid #344051;border-radius:8px}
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
        self.screen.welcome.setStyleSheet('QWidget,QLabel{background:#090c11} QPushButton{background:#262e3b}')
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(15)

    def button(self,layout,title,fn,accent=False):
        b=QPushButton(title)
        if accent:
            b.setObjectName('primary')
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(fn)
        layout.addWidget(b)
        return b

    def level(self,n):
        if n:
            self.last_volume=n
        self.player.volume(n/100)
        self.mute_button.setText('Mute' if n else 'Unmute')

    def mute(self):
        self.volume.setValue(0 if self.volume.value() else self.last_volume)

    def toggle_queue(self):
        self.queue.setVisible(not self.queue.isVisible())

    def open_files(self):
        files,_=QFileDialog.getOpenFileNames(self,'Open videos','',FILTER)
        self.add(files)

    def open_url(self):
        url,ok=QInputDialog.getText(self,'Open stream','Direct HTTP or HTTPS media URL')
        if ok and url.strip():
            if url.strip().lower().startswith(('http://','https://')):
                self.add([url.strip()])
            else:
                self.status.setText('Enter an HTTP or HTTPS media URL.')

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self,event):
        urls=event.mimeData().urls()
        self.add([u.toLocalFile() if u.isLocalFile() else u.toString()
                  for u in urls if u.isLocalFile() or u.scheme() in ('http','https')])
        event.acceptProposedAction()

    def add(self,paths):
        first=len(self.items)
        for raw in paths:
            try:
                uri,title=source(raw)
            except ValueError as error:
                self.status.setText(str(error))
                continue
            self.items.append((uri,title))
            self.queue.addItem(title)
        if first<len(self.items):
            self.play(first)
            if len(self.items)-first>1:
                self.queue.show()

    def play(self,i):
        if not 0<=i<len(self.items):
            return
        self.index=i
        self.queue.setCurrentRow(i)
        uri,title=self.items[i]
        self.status.setText('Opening  ·  '+title)
        self.screen.welcome.hide()
        self.screen.image=None
        self.screen.update()
        self.duration=0
        self.timeline.setEnabled(False)
        self.timeline.setValue(0)
        self.now.setText('00:00')
        self.end.setText('—')
        self.speeds.setCurrentIndex(2)
        self.player.load(uri)
        self.active=True
        self.play_button.setText('Pause')

    def toggle(self):
        if not self.items:
            self.open_files()
        elif not self.active:
            self.play(self.index)
        else:
            self.player.pause(not self.player.paused)
            self.play_button.setText('Play' if self.player.paused else 'Pause')

    def slider_action(self,action):
        if not self.timeline.isSliderDown():
            QTimer.singleShot(0,self.scrub)

    def scrub(self):
        if self.active and self.duration:
            self.player.seek(self.duration*self.timeline.sliderPosition()/10000)

    def skip(self,n):
        if self.active and self.duration:
            self.player.seek(min(self.duration,self.player.position()+n))

    def speed(self,i):
        if not self.active or not self.player.seek(self.player.position(),float(self.speeds.itemText(i)[:-1])):
            self.speeds.setCurrentText(f'{self.player.rate:g}×')
            self.status.setText('Speed changes require a seekable source.')

    def fullscreen(self):
        if self.isFullScreen():
            self.exit_full()
        else:
            self.header.hide()
            self.queue.hide()
            self.showFullScreen()

    def exit_full(self):
        if self.isFullScreen():
            self.header.show()
            self.showNormal()

    def snapshot(self):
        image=self.screen.image
        if image is None:
            return
        path,_=QFileDialog.getSaveFileName(self,'Save frame','frame.png','PNG (*.png)')
        if path and not image.save(path,'PNG'):
            QMessageBox.warning(self,'StreamNado','Cannot save the frame.')

    def poll(self):
        if not self.active:
            return
        for kind,detail in self.player.events():
            self.active=False
            self.player.stop()
            self.play_button.setText('Play')
            self.timeline.setEnabled(False)
            if kind=='error':
                self.status.setText('Playback error  ·  '+detail)
                self.screen.welcome.show()
            elif self.index+1<len(self.items):
                self.play(self.index+1)
            else:
                self.status.setText('Finished  ·  '+self.items[self.index][1])
                self.timeline.setValue(10000)
                self.now.setText(self.end.text())
            return
        frame=self.player.frame()
        if frame is not None:
            if self.screen.image is None:
                self.status.setText(f'{self.items[self.index][1]}    ·    {frame.width()} × {frame.height()}')
            self.screen.image=frame
            self.screen.update()
        self.tick+=1
        if self.tick%10==0:
            pos=self.player.position()
            self.duration=self.player.position(True)
            self.timeline.setEnabled(self.duration>0)
            self.end.setText(clock(self.duration) if self.duration else '—')
            if not self.timeline.isSliderDown():
                self.now.setText(clock(pos))
                if self.duration:
                    self.timeline.setValue(int(pos/self.duration*10000))

    def closeEvent(self,e):
        self.timer.stop()
        self.player.close()
        e.accept()


if __name__=='__main__':
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app=QApplication(sys.argv)
    app.setApplicationName('StreamNado')
    app.setDesktopFileName('streamnado')
    window=Window()
    window.show()
    window.add(sys.argv[1:])
    sys.exit(app.exec_())
