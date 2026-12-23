"""No live service calls. Use the old 3.5 fixtures for real player and restart tests."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from media_title import candidate, reference, local_title, bili_title, platform_title
import test_library as library


class MediaNames(unittest.TestCase):
    def test_platform_names_and_collisions(self):
        title=bili_title({'title':'夏の星空 / 旅の続き','section':'後編'},2)
        self.assertEqual(title,'夏の星空 / 旅の続き · P2 後編')
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)
            p=candidate(folder,title)
            self.assertEqual(p.name,'夏の星空 _ 旅の続き · P2 後編.mp4')
            p.touch()
            self.assertEqual(candidate(folder,title).stem,p.stem+' (2)')
            self.assertEqual(candidate(folder,'CON').name,'_CON.mp4')
            self.assertTrue(len(candidate(folder,'演奏'*250).stem)<=160)

    @unittest.skipUnless(sys.platform=='win32','Desktop media dependencies')
    def test_youtube_metadata_and_safe_ids(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'夜のラジオ [abcdefghijk].mp4'
            self.assertEqual(local_title(path),'夜のラジオ')
            path.with_suffix('.info.json').write_text('{"title":"放送部の夏"}',encoding='utf8')
            self.assertEqual(local_title(path),'放送部の夏')
        self.assertEqual(reference('BV1Test00001-P3-480P-2'),('bili','BV1Test00001',3))
        self.assertFalse(reference('my-local-id'))
        with patch('media_title.urlopen') as request:
            request.return_value.__enter__.return_value.read.return_value=b'{"title":"Radio"}'
            self.assertEqual(platform_title(reference('[abcdefghijk]')),'Radio')
            self.assertEqual(request.call_args.args[0].host,'www.youtube.com')


@unittest.skipUnless(sys.platform=='win32','Desktop Qt')
class Dialogue(library.Fixtures):
    launch=library.Interface.launch
    wait_for=library.Interface.wait_for

    def setUp(self):
        super().setUp()
        try:
            from Hasu import QApplication
        except ImportError as exc:
            self.skipTest(str(exc))
        self.app=QApplication.instance() or QApplication([])
        self.enterContext(patch('workspace35.HOME',self.home))
        self.enterContext(patch('teaching_settings.settings_path',return_value=self.home/'fake.dpapi'))

    def test_whole_program_and_cancellation(self):
        from reading import sections, summarize, request_count
        lines=['発言'+str(i)+'。'*148 for i in range(110)]
        chunks=sections(lines)
        seen=[]
        def model(prompt,data):
            seen.append(data)
            return '内容メモ'
        stop=threading.Event()
        result=summarize(chunks,model,stop,lambda *_:None)
        self.assertEqual(len(result['parts']),len(chunks))
        self.assertEqual(len(seen),request_count(len(chunks)))
        sent=''.join(obj['本段台词'] for obj in seen if '本段台词' in obj)
        self.assertEqual(sent,''.join(f'{i+1} {s}\n' for i,s in enumerate(lines)))
        stop.set()
        with self.assertRaises(InterruptedError):
            summarize(chunks,model,stop,lambda *_:None)

    def test_import_manual_context_and_reload(self):
        from Hasu import QMessageBox
        from courses import read
        w=self.launch()
        w.reader.auto.setChecked(True)
        lines=read(self.folder/'turbo10.json',[])
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes), \
                patch.object(w.reader,'completion',return_value='两人相约吃饭') as model:
            w.load(self.folder/'audio.wav',lines,'模拟导入')
            self.wait_for(lambda:w.reader.job is None)
            self.assertEqual(model.call_count,1)
            self.assertIn('こんにちは！',model.call_args.args[2]['本段台词'])
        self.assertEqual(w.tasks.unfinished_tasks,0)
        with patch('Hasu.completion',return_value='模拟讲解') as model:
            w.manual()
            self.wait_for(lambda:not w.tasks.unfinished_tasks)
            w.tick()
        context=model.call_args.args[2]['辅助']
        self.assertEqual(context['全篇语境'],'两人相约吃饭')
        self.assertEqual(context['前后台词']['2'],'ご飯を食べた。')
        w.close()
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        self.assertEqual(w.reader.data['overview'],'两人相约吃饭')
        w.edit.setText('新しい文です。')
        w.correct()
        self.assertNotIn('全篇语境',w.context(0))
        self.assertNotIn('127.0.0.1',(self.folder/'context35.json').read_text('utf8'))

    def test_no_send_when_declined(self):
        from Hasu import QMessageBox
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.player.duration()>0)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.No), \
                patch.object(w.reader,'completion') as model:
            w.reader.click()
            model.assert_not_called()
        self.assertFalse(w.reader.data)
        self.assertIsNone(w.reader.job)
        self.assertIn('前后台词',w.context(0))

    def test_seek_groove_thumb_edges_and_pause(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt,QPoint
        w=self.launch()
        w.shelf.continue_top()
        self.wait_for(lambda:w.track.maximum()>0)
        t=w.track
        point=lambda frac:QPoint(round((t.width()-1)*frac),t.height()//2)
        click=lambda frac:QTest.mouseClick(t,Qt.LeftButton,pos=point(frac))
        click(.75)
        self.assertAlmostEqual(w.player.position(),9000,delta=200)
        self.assertFalse(w.player.isPlaying())
        QTest.mousePress(t,Qt.LeftButton,pos=t.handle()[0].center())
        QTest.mouseMove(t,point(.35))
        QTest.mouseRelease(t,Qt.LeftButton,pos=point(.35))
        self.assertAlmostEqual(w.player.position(),4200,delta=200)
        w.player.play()
        click(.5)
        self.assertTrue(w.player.isPlaying())
        self.assertAlmostEqual(w.player.position(),6000,delta=200)
        w.player.pause()
        click(0)
        self.assertEqual(t.value(),0)
        click(1)
        self.assertEqual(t.value(),t.maximum())
