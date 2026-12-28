"""Opt-in resource preparation. Keep the existing library usable while offline."""
from pathlib import Path
import queue
import threading

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QProgressBar, QVBoxLayout

import resource_setup as setup
from design import Check, button, label, panel, row


def amount(size):
    if size >= 1024**3:
        return f'{size / 1024**3:.2f} GiB'
    if size >= 1024**2:
        return f'{size / 1024**2:.1f} MiB'
    return f'{size:,} 字节'


def _work(root, mode, source, gpu, events, stop):
    def progress(*args):
        events.put(('progress', args))

    try:
        if mode == 'check':
            result = setup.check(root, progress=progress, stop=stop)
        else:
            result = setup.prepare(root, source=source, gpu=gpu, progress=progress, stop=stop)
    except (setup.ResourceError, InterruptedError) as exc:
        events.put(('error', str(exc)))
    except Exception:
        events.put(('error', '资源准备中断。请检查程序目录的可写权限，再点「重新校验」。'))
    else:
        events.put(('result', result))


class ResourceDialog(QDialog):
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.report = None
        self.busy = False
        self.closing = False
        self.setWindowTitle('识别资源 · 絵星☆放送部')
        self.resize(590, 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        layout.addWidget(label('准备日语识别', 'title'))
        intro = label('用 CPU 即可转写。可从旧版导入，或从 Hugging Face 下载模型。'
                      '暂时跳过也能回听旧课、学习带日文字幕的本地节目。', 'muted')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        box, body = panel()
        layout.addWidget(box)
        self.space = label('完整转写模型约 ' + amount(setup.ASR_BYTES), 'head')
        self.space.setWordWrap(True)
        body.addWidget(self.space)
        where = label('保存到 ' + str(self.root / 'model'), 'hint')
        where.setWordWrap(True)
        where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.addWidget(where)
        self.extras = label('本地校验无需联网。', 'muted')
        self.extras.setWordWrap(True)
        body.addWidget(self.extras)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        body.addWidget(self.progress)
        self.message = label('', 'muted')
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.addWidget(self.message)
        self.gpu = Check(f'从旧版同时导入 GPU 组件（可选，约 {amount(setup.GPU_BYTES)}）')
        layout.addWidget(self.gpu)
        local_tip = label('请选择旧版程序所在目录。只读取 model、assets 和 gpu 中的指定资源，'
                          '不迁移学习记录。导入 GPU 后请重启。', 'hint')
        local_tip.setWordWrap(True)
        layout.addWidget(local_tip)
        self.online = button('下载转写模型', lambda: self.start('download'), 'go')
        self.local = button('从旧版导入', self.choose)
        self.verify = button('重新校验', lambda: self.start('check'))
        self.leave = button('暂时跳过', self.reject, 'ghost')
        row(layout, self.verify, self.local, self.online, None, self.leave)
        self.events = queue.Queue()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.drain)
        self.start('check')

    def choose(self):
        source = QFileDialog.getExistingDirectory(self, '选择旧版程序目录', str(self.root.parent))
        if source:
            self.start('import', Path(source))

    def start(self, mode, source=None):
        if self.busy or (mode == 'import' and source is None):
            return
        self.busy = True
        self.mode = mode
        self.stop = threading.Event()
        for item in (self.online, self.local, self.verify, self.gpu):
            item.setEnabled(False)
        self.leave.setText('暂时跳过' if mode == 'check' else '取消准备')
        self.progress.show()
        self.progress.setValue(0)
        self.message.setText('正在校验已有文件，合格的文件将直接复用…')
        self.poll.start(80)
        threading.Thread(target=_work, args=(self.root, mode, source,
                         mode == 'import' and self.gpu.isChecked(), self.events, self.stop),
                         daemon=True).start()

    def drain(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == 'progress':
                phase, name, done, total = value
                self.progress.setValue(int(100 * done / max(1, total)))
                if not self.stop.is_set():
                    self.message.setText(f'{phase} {name}  ·  {amount(done)} / {amount(total)}')
                continue
            self.poll.stop()
            self.busy = False
            self.leave.setEnabled(True)
            self.progress.hide()
            for item in (self.local, self.verify, self.gpu):
                item.setEnabled(True)
            if kind == 'result':
                self.show_report(value)
            else:
                self.message.setText(value)
                self.online.setEnabled(self.mode == 'download' or (
                    self.mode == 'import' and self.report is not None
                    and not self.report.asr_ready and self.report.free_bytes >= self.report.required_bytes))
                self.online.setText('重试下载' if self.mode == 'download' else '下载转写模型')
                self.leave.setText('关闭')
            if self.closing:
                super().reject()
            return

    def show_report(self, result):
        self.report = result
        self.space.setText(
            ('转写模型已就绪' if result.asr_ready else '需下载 ' + amount(result.download_bytes))
            + '  ·  可用空间 ' + amount(result.free_bytes))
        self.extras.setText('    '.join(name + (' ✓' if ok else ' 未就绪') for name, ok in (
            ('中文字幕', result.ocr_ready), ('人声分离', result.vocal_ready),
            ('GPU 组件', result.gpu_ready))))
        detail = []
        if result.asr_ready:
            detail.append('现在可以离线转写。')
        else:
            detail.append('待补齐或修复 ' + '、'.join(Path(k).name for k in result.asr_issues))
        if result.free_bytes < result.required_bytes:
            detail.append('空间不足，请先腾出 ' + amount(result.required_bytes - result.free_bytes) + '。')
        if result.warnings:
            detail.append(result.warnings[0])
            self.message.setToolTip('\n'.join(result.warnings))
        else:
            self.message.setToolTip('')
        if self.mode == 'import' and self.gpu.isChecked() and not result.gpu_ready:
            detail.append('所选目录未提供完整 GPU 组件，可继续使用 CPU。')
        self.message.setText('\n'.join(detail))
        self.online.setText('下载转写模型')
        self.online.setEnabled(not result.asr_ready and result.free_bytes >= result.required_bytes)
        self.leave.setText('完成' if result.asr_ready else '暂时跳过')

    def reject(self):
        if not self.busy:
            super().reject()
            return
        self.closing = self.mode == 'check'
        self.stop.set()
        self.leave.setEnabled(False)
        self.message.setText('正在停止，已验证的文件会保留…')

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            self.reject()
            self.closing = True
        else:
            super().closeEvent(event)
