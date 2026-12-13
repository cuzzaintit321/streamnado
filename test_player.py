"""Run with QT_QPA_PLATFORM=offscreen python3 test_player.py /path/to/clip.mp4"""
import time
from streamnado import *
from PyQt5.QtTest import QTest


def wait(check, note, timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        QTest.qWait(40)
        if check():
            print('PASS',note,flush=True)
            return
    raise AssertionError(note+'  '+w.status.text())


if __name__=='__main__':
    file=sys.argv[1]
    extra=sys.argv[2] if len(sys.argv)>2 else file
    a=QApplication([])
    w=Window(silent=True)
    w.show()
    try:
        w.add([file,extra])
        wait(lambda:w.screen.image is not None and w.duration>2,'decode')
        wait(lambda:w.player.position()>.2,'play')
        w.toggle()
        QTest.qWait(200)
        pos=w.player.position()
        QTest.qWait(180)
        assert abs(w.player.position()-pos)<.1
        print('PASS pause')
        w.toggle()
        wait(lambda:w.player.position()>pos+.1,'resume')
        goal=w.duration/2
        w.timeline.setValue(5000)
        w.scrub()
        wait(lambda:abs(w.player.position()-goal)<.4,'seek')
        w.speed(4)
        wait(lambda:w.player.rate==1.5,'speed')
        w.mute()
        assert w.volume.value()==0
        w.mute()
        assert w.volume.value()==75
        print('PASS volume controls')
        w.player.seek(w.duration-.4)
        wait(lambda:w.index==1 and w.screen.image is not None,'playlist advance')
        wait(lambda:w.player.position()>.15,'second clip playback')
        for bad in ('https://','http://username:secret@example.invalid','file:///tmp/none'):
            try:
                source(bad)
            except ValueError:
                continue
            raise AssertionError('unexpected input accepted')
        assert source('https://example.org/demo.mp4')[1]=='demo.mp4'
        print('PASS URL validation')
    finally:
        w.close()
