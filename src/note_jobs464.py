"""Per-window explanation jobs. API settings live only in the transient queue."""
from dataclasses import dataclass, field
from threading import Event

from ai_usage362 import track
import resume_ai465


WAIT = '等待讲解…'


@dataclass(eq=False, repr=False)
class Job:
    index: int
    ticket: tuple
    feature: str
    depth: str
    home: object
    lesson: object
    key: str
    prior: str
    retry: bool
    auto: Event | None
    pending: object = None
    error: str = ''
    result: str = ''
    cancelled: Event = field(default_factory=Event)
    started: Event = field(default_factory=Event)

    @property
    def line(self):
        return self.ticket[2]

    @property
    def state(self):
        if self.result:
            return self.result
        if self.cancelled.is_set():
            return '已取消'
        return '请求中' if self.started.is_set() else '等待中'

    def current(self, w):
        """Only plain Python state here. The worker must never read Qt widgets."""
        return (not w.retired and not w.account_page.frozen and not w.account_page.expiring
                and self.home == w.study_home and self.lesson == w.lesson_dir
                and self.ticket[0] == w.course and w.note_jobs.get(self.index) is self
                and not self.cancelled.is_set())

    def unchanged(self, w):
        i = self.index
        return (self.current(w) and w.current_request(i, 'note', self.ticket)
                and (w.key_at(i) if i in w.cues else '') == self.key
                and (i != w.lines.currentRow() or w.edit.text().strip() == self.line)
                and (i not in w.cues or w.note_for(i) == self.prior))


@dataclass(repr=False)
class Request:
    job: Job
    cfg: tuple
    previous: str
    context: dict
    program: str
    store: object

    def run(self, w, teach):
        job = self.job
        if not job.current(w) or job.auto is not None and job.auto.is_set():
            return job, None, None, ''
        job.started.set()
        w.emit('note_started', job)
        usage = []
        try:
            with track(self.store, job.feature, self.program, retry=job.retry) as ledger:
                if not job.current(w):
                    return job, None, None, ''
                w._note_inflight.set()
                try:
                    text = teach(self.cfg, job.line, self.previous, self.context, depth=job.depth, usage=usage)
                finally:
                    w._note_inflight.clear()
                if not isinstance(text, str) or not text.strip():
                    raise ValueError()
                # completion() normally finishes the ledger. finish is idempotent.
                ledger.finish(usage[0] if usage else None, True)
                return job, text, ledger.tokens, ''
        except Exception as exc:
            if job.auto is not None:
                job.auto.set()  # Stop the rest before the GUI receives this failure.
            timeout = isinstance(getattr(exc, 'reason', exc), TimeoutError)
            reason = '讲解请求超时。' if timeout else '讲解失败，请检查接口、模型名称和密钥。'
            return job, None, None, reason


class NoteJobs:
    def notes_in_flight(self):
        """Cancellation cannot recall a request already sent by the serial worker."""
        return self._note_inflight.is_set()

    def reset_notes(self):
        for job in getattr(self, 'note_jobs', {}).values():
            job.cancelled.set()
            if job.pending:
                job.pending.finish(job.index)
        self.note_jobs = {}
        self._auto_stop = Event()

    def can_retry(self, i):
        job = self.note_jobs.get(i)
        return bool(job and job.state == '失败' and job.unchanged(self)
                    and self.rows[i][2] == (job.prior or job.error))

    def ask(self, i, auto, feature=None, *, retry=False, pending=False):
        if (self.retired or self.account_page.frozen or self.account_page.expiring
                or not 0 <= i < len(self.rows) or self.rows[i][2] == WAIT):
            return
        if retry:
            if not self.can_retry(i):
                return
            feature = self.note_jobs[i].feature
        elif self.can_retry(i):
            return
        if not retry and (auto or feature == '批量') and self.note_for(i):
            return
        prior = self.note_for(i) if i in self.cues else self.rows[i][2]
        if retry:
            prior = self.note_jobs[i].prior
        ticket = self.issue(i, 'note')
        job = Job(i, ticket, feature or ('自动逐句' if auto else '单句'), self.depth.currentText(),
                  self.study_home, self.lesson_dir, self.key_at(i) if i in self.cues else '',
                  prior, retry, self._auto_stop if auto else None)
        job.pending = resume_ai465.begin(self, job.feature, [i]) if pending is False else pending
        self.note_jobs[i] = job
        self.rows[i][2] = WAIT
        if i == self.lines.currentRow():
            self.notes.setPlainText(WAIT)
        self.tasks.put(Request(job, self.reader.cfg(), self.rows[i][3], self.context(i),
                               self.program_label(), self.ai_usage))
        return ticket

    def _cancel_job(self, job):
        if job.result:
            return
        job.cancelled.set()
        if job.pending:
            job.pending.finish(job.index)
        i = job.index
        if (self.current_request(i, 'note', job.ticket) and self.rows[i][2] == WAIT
                and self.study_home == job.home and self.lesson_dir == job.lesson):
            self.rows[i][2] = self.note_for(i) if i in self.cues else job.prior
            if i == self.lines.currentRow():
                self.note_visibility(self.edit.text())

    def stop_auto_notes(self):
        self._auto_stop.set()
        for job in self.note_jobs.values():
            if job.auto is self._auto_stop:
                self._cancel_job(job)
        self._auto_stop = Event()

    def cancel_notes(self):
        # Block dispatch before refreshing any widgets for a long queue.
        group = self._auto_stop
        group.set()
        for job in self.note_jobs.values():
            self._cancel_job(job)
        self.auto.setChecked(False)
        if group is self._auto_stop:
            self._auto_stop = Event()
        self.desk.cancel()
        if self.desk.isVisible():
            self.desk.refresh()

    def finish_note(self, job, text, tokens, error):
        i = job.index
        if self.note_jobs.get(i) is not job or job.result:
            return
        if not (text or error) or not job.unchanged(self) or self.rows[i][2] != WAIT:
            already_cancelled = job.cancelled.is_set()
            self._cancel_job(job)
            if self.desk.ticket == job.ticket:
                self.desk.record_result(i, job.ticket, False, tokens, False)
            elif not already_cancelled and self.desk.isVisible():
                self.desk.refresh()
            return
        if error:
            job.result, job.error = '失败', error
            self.status.setText(error)
            text = job.prior or error
            if job.auto is self._auto_stop:
                self.auto.setChecked(False)
                if self._auto_stop is job.auto:
                    self.stop_auto_notes()
        else:
            job.result = '已完成'
            self.keep_note(i, text, job.depth, tokens)
        if job.pending and not self.book_dirty:
            job.pending.finish(i)
        self.rows[i][2] = text
        if i == self.lines.currentRow():
            self.line_labels(i)
            self.explain.setText('重新讲解' if not error or self.note_for(i) else '讲解此句')
            self.notes.setPlainText(text)
        self.desk.record_result(i, job.ticket, not error, tokens, True)
