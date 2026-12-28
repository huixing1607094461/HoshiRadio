"""Synthetic transfers and restartable course work without accounts or remote calls."""
import io
import sys
import threading
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import patch

import test_library as library
from courses import read
from resume353 import Control, recognize_zh, speed_text


def segment(start, end, text):
    return SimpleNamespace(start=start, end=end, text=text, avg_logprob=-.1)


def response(data, offset=0):
    r = io.BytesIO(data[offset:])
    r.headers = Message()
    r.headers['Content-Type'] = 'video/mp4'
    r.headers['ETag'] = '"sample"'
    r.headers['Content-Length'] = str(len(data)-offset)
    r.status = 206 if offset else 200
    if offset:
        r.headers['Content-Range'] = f'bytes {offset}-{len(data)-1}/{len(data)}'
    return r


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Workers(library.Fixtures):
    def test_resume_validator_and_server_restart(self):
        from download import direct
        path = self.home/'direct.mp4'
        url = 'https://example.org/file.mp4'
        data = bytes(320000)+b'tail'
        stop = Control()

        def received(kind, value):
            if value[1]:
                stop.set()

        with patch('download.urlopen', return_value=response(data)):
            with self.assertRaises(InterruptedError):
                direct(url, path, stop, received)
        stop.clear()
        n = path.stat().st_size
        self.assertTrue(0<n<len(data))
        with patch('download.urlopen', return_value=response(data,n)) as request:
            direct(url, path, stop, lambda *_: None)
            req = request.call_args.args[0]
            self.assertEqual(req.get_header('Range'), f'bytes={n}-')
            self.assertEqual(req.get_header('If-range'), '"sample"')
        self.assertEqual(path.read_bytes(),data)
        path.write_bytes(data[:n])
        with patch('download.urlopen', return_value=response(b'fresh')):
            direct(url,path,stop,lambda *_:None)
        self.assertEqual(path.read_bytes(),b'fresh')
        self.assertIn('约剩 3 秒', speed_text(1000000,3000000))

    def test_pause_keeps_cancel_clears_and_success_publishes(self):
        from download import download
        dest = self.home/'ready.mp4'
        url = 'https://example.org/clip.mp4'
        data = bytes(310000)
        for keep in (False,True):
            stop = Control()
            stop.keep = keep
            def progress(event, value):
                if event=='download_progress' and value[1]:
                    stop.set()
            with patch('download.urlopen',return_value=response(data)), self.assertRaises(InterruptedError):
                download(url,dest,stop,progress,80)
            self.assertFalse(dest.exists())
            self.assertEqual(bool(list(self.home.glob('.hoshi-part-*'))),keep)
        with patch('download.urlopen',return_value=response(data,256*1024)), patch('download.validate'):
            download(url,dest,Control(),lambda *_:None)
        self.assertEqual(dest.read_bytes(), data)
        self.assertFalse(list(self.home.glob('.hoshi-part-*')))

    def test_resume_both_tracks_and_changed_bytes(self):
        from download import transfer_tracks
        v,a = self.home/'video.m4s',self.home/'audio.m4s'
        video,audio = {'id':80},{'id':30216}
        chunks = []
        def load(_,track,stop,label,start,size,expected=0):
            chunks.append((track['id'], start))
            return bytes([track['id']%256])*min(size,400000-start),400000
        with patch('download.track_chunk',side_effect=load):
            for i in range(2):
                transfer_tracks(None,video,audio,v,a,Control(),lambda *_:None)
                if not i:
                    v.write_bytes(v.read_bytes()[:230000])
                    a.write_bytes(bytes(180000))
                    chunks.clear()
        self.assertIn((80,230000),chunks)
        self.assertIn((30216,131072),chunks)
        self.assertEqual(v.read_bytes(),bytes([80])*400000)
        self.assertEqual(a.read_bytes(),bytes([30216%256])*400000)

    def test_resume_transcription(self):
        import recording
        self.enterContext(patch('recording.HOME',self.home))
        src = str(self.folder/'audio.wav')
        folder = recording.folder_for(src)
        stop = Control()
        events = {}
        def parts():
            yield segment(0,2,'一')
            stop.set()
            yield segment(3,4,'二')
        with patch('recording.load_whisper') as model:
            transcribe = model.return_value.transcribe
            transcribe.return_value = (parts(),None)
            recording.run(src,stop,events.__setitem__,'cpu',False)
            self.assertFalse((folder/'turbo10.json').exists())
            self.assertEqual(read(folder/'asr353.json',{})['frame'],32000,events)
            stop.clear()
            transcribe.return_value = ([segment(1,2,'二')],None)
            recording.run(src,stop,events.__setitem__,'cpu',False)
            self.assertEqual(len(transcribe.call_args.args[0]),160000)
            self.assertEqual(events['lesson'][1],[[0,2,'一',False],[3,4,'二',False]])
            self.assertFalse((folder/'asr353.json').exists())

    def test_resume_ocr(self):
        src = self.folder/'audio.wav'
        lines = [[i,i+1,'文',False] for i in range(23)]
        stop = Control()
        calls = []
        def batch(_,rows,*args,**kwargs):
            calls.append(rows[0][0])
            if len(calls)==1:
                stop.set()
            return ['中']*len(rows)
        with patch('study.Reader'), patch('study.subtitles',side_effect=batch):
            with self.assertRaises(InterruptedError):
                recognize_zh(src,src,lines,stop,lambda *_:None,.7,False)
            stop.clear()
            result = recognize_zh(src,src,lines,stop,lambda *_:None,.7,False)
        self.assertEqual(calls,[0,10,20])
        self.assertEqual(result,['中']*23)

    def test_only_redo_selected_stage(self):
        import recording
        src = str(self.folder/'audio.wav')
        events = {}
        with patch('recording.folder_for',return_value=self.folder), patch('recording.decode') as decode:
            with patch('recording.analyze') as analyze, patch('study.Reader'), patch(
                    'study.subtitles',return_value=['第一','第二']):
                recording.run(src,Control(),events.__setitem__,'cpu',True,top=.7,redo=2)
                self.assertEqual(events.get('lesson',[])[4:],(['第一','第二'],False,src),events)
                analyze.assert_not_called()
            events.clear()
            with patch('recording.analyze',return_value=[[4,8,'再試行',False]]), patch('study.Reader') as ocr:
                recording.run(src,Control(),events.__setitem__,'cpu',True,top=.7,redo=1)
                self.assertEqual(events.get('lesson',[])[4:],(['第二'],False,src),events)
                ocr.assert_not_called()
            decode.assert_not_called()


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class Desktop(library.Fixtures):
    launch = library.Interface.launch
    wait_for = library.Interface.wait_for
    def setUp(self):
        super().setUp()
        from Hasu import QApplication
        self.app=QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))
        self.enterContext(patch('recording.HOME',self.home))
        self.enterContext(patch('import_video.HOME',self.home))

    def test_stream_while_paused(self):
        from import_video import AUDIO
        w = self.launch()
        gate = threading.Event()
        def parts():
            yield segment(0,2,'日本語')
            gate.wait(10)
            yield segment(3,5,'勉強')
        with patch('recording.load_whisper') as model:
            model.return_value.transcribe.return_value = (parts(),None)
            w.launch_analysis(str(self.folder/'audio.wav'),AUDIO,('cpu',False,False,None))
            try:
                self.wait_for(lambda:w.streaming and w.player.duration()>0)
                w.pause_task()
                w.play()
                self.assertIsNotNone(w.segment)
                w.silence()
                w.edit.setText('日本語。')
                w.correct()
                self.assertTrue(w.bookmark())
                w.ocrline.setText('日语')
                w.ocrline.textEdited.emit('日语')
            finally:
                gate.set()
                if w.stop.paused.is_set():
                    w.pause_task()
            self.wait_for(lambda:not w.analyzing)
        self.assertEqual(len(w.cues),2)
        self.assertEqual(w.lines.currentRow(),0)
        self.assertEqual(w.edit.text(),'日本語。')
        self.assertEqual(w.zh[0],'日语')
        self.assertEqual(w.rows[1][3],'日本語。')

    def test_queue_and_preferences(self):
        from tasks353 import TaskDialog
        w = self.launch()
        dialog = TaskDialog(w)
        dialog.links.setPlainText('https://example.org/a.mp4\ninvalid\nhttps://example.org/a.mp4\nhttps://example.org/b.mp4')
        dialog.quality.setCurrentIndex(dialog.quality.findData(80))
        calls = []
        def transfer(url,dest,stop,emit,*args):
            calls.append(dest.name)
            if len(calls)==1:
                emit('download_error','测试中断')
            else:
                emit('saved',dest)
        with patch('tasks353.worker',side_effect=transfer):
            dialog.enqueue()
            self.assertEqual(dialog.links.toPlainText(),'invalid')
            self.wait_for(lambda:len(w.transfers)==2 and w.transfers[1].state=='完成')
            dialog.render()
            dialog.retry_job()
            self.wait_for(lambda:w.transfers[0].state=='完成')
        self.assertEqual(calls,['a.mp4','b.mp4','a.mp4'])
        self.assertEqual(set(read(w.preference_file,{})),{'quality','directory'})
        self.assertEqual(self.launch().preferred_quality,80)
