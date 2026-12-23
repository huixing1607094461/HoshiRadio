"""Offline word reading, listening practice and source-linked review."""
from lexicon import Lexicon
from examples352 import STATES, vocabulary, highlights
from word_forms import forms, selection_key
import sqlite3, re, wave, io, time
from pathlib import Path
from design import Choice, Percent, Check
from PySide6.QtCore import QEvent,Qt,QUrl,QTimer,Signal,QRectF
from PySide6.QtGui import QColor,QPainter,QFont,QFontMetrics,QShortcut,QKeySequence
from PySide6.QtWidgets import *
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem,QVideoWidget
from study import ROOT

class Screen(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.item=QGraphicsVideoItem()
        self.scene().addItem(self.item)
        self.cover=self.scene().addRect(QRectF(),Qt.NoPen,QColor('#101b2a'))
        self.setBackgroundBrush(QColor('#101b2a'))
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.band=(False,72,26)
        self.item.nativeSizeChanged.connect(self.refresh)
    def videoSink(self):
        return self.item.videoSink()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.refresh()
    def refresh(self,*_):
        rect=QRectF(self.viewport().rect())
        self.setSceneRect(rect)
        self.item.setSize(rect.size())
        size=self.item.nativeSize()
        if not size.isEmpty():rect.setSize(size.scaled(rect.size(),Qt.KeepAspectRatio))
        rect.moveCenter(self.sceneRect().center())
        on,top,height=self.band
        self.cover.setRect(rect.x(),rect.y()+rect.height()*top/100,rect.width(),rect.height()*min(100-top,height)/100)
        self.cover.setVisible(on)

from language import patterns,ruby_parts
class Words(QWidget):
    clicked=Signal(int)
    selected=Signal(int,int)
    def __init__(self):
        super().__init__()
        self.data=[];self.cells=[];self.marked=set();self.states={}
        self.ruby=True;self.fine=True
        self.setMouseTracking(True)
        self.hover=self.anchor=-1
        self.setToolTip('点一个词查释义，拖过多个词查表达。金色下划线表示有语法提示。')
    def resizeEvent(self,e):
        self.reflow()
    def reflow(self):
        self.cells=[];self.runs=[];self.anchor=-1
        x=y=3
        h=49 if self.ruby else 32
        self.fonts=[QFont('Yu Gothic UI',13,QFont.DemiBold),QFont('Yu Gothic UI',9)]
        big,small=map(QFontMetrics,self.fonts)
        for surface,kana,*_ in self.data:
            parts=ruby_parts(surface,kana) if self.fine else [(surface,kana)]
            run=[(s,k,max(big.horizontalAdvance(s),small.horizontalAdvance(k) if self.ruby else 0)) for s,k in parts]
            width=sum(n for _,_,n in run)+14
            if x>3 and x+width>self.width():x=3;y+=h+4
            self.cells.append(QRectF(x,y,width,h));self.runs.append(run)
            x+=width+4
        self.setMinimumHeight(y+h+4);self.update()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        for i,(rect,run) in enumerate(zip(self.cells,self.runs)):
            selected=self.anchor>=0 and min(self.anchor,self.hover)<=i<=max(self.anchor,self.hover)
            fill=STATES.get(self.states.get(i),'#f1f0fc')
            p.setPen(Qt.NoPen);p.setBrush(QColor('#c5bfff' if selected else '#dcd9ff' if i==self.hover else fill))
            p.drawRoundedRect(rect,6,6)
            if i in self.marked:p.fillRect(rect.adjusted(4,rect.height()-3,-4,-1),QColor('#c5842e'))
            x=rect.x()+7
            for word,kana,width in run:
                r=QRectF(x,rect.y(),width,rect.height())
                if self.ruby:
                    p.setFont(self.fonts[1]);p.setPen(QColor('#6357b7'))
                    p.drawText(r.adjusted(0,1,0,-27),Qt.AlignCenter,kana)
                p.setFont(self.fonts[0]);p.setPen(QColor('#272853'))
                p.drawText(r.adjusted(0,17 if self.ruby else 0,0,0),Qt.AlignCenter,word)
                x+=width
        p.end()
    def hit(self,e):
        return next((i for i,r in enumerate(self.cells) if r.contains(e.position())),-1)
    def mouseMoveEvent(self,e):
        i=self.hit(e)
        if i>=0 or self.anchor<0:self.hover=i
        self.setCursor(Qt.PointingHandCursor if self.hover>=0 else Qt.ArrowCursor)
        if self.anchor>=0:
            scroll=self.parentWidget().parentWidget()
            scroll.ensureVisible(int(e.position().x()),int(e.position().y()),0,14)
        self.update()
    def leaveEvent(self,e):
        if self.anchor<0:self.hover=-1
        self.update()
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.anchor=self.hover=self.hit(e)
            if self.anchor>=0:self.window().silence()
            self.update()
    def mouseReleaseEvent(self,e):
        if e.button()!=Qt.LeftButton or self.anchor<0:return
        a=self.anchor;b=self.hit(e);self.anchor=-1;self.update()
        if b<0:return
        if a==b:self.clicked.emit(a)
        else:self.selected.emit(min(a,b),max(a,b))

def tokenize(tokenizer,line,gloss,normalized=None,morphemes=None):
    result=[]
    for w in tokenizer.tokenize(line):
        s=w.surface()
        if not s.strip():continue
        if morphemes is not None:morphemes.append(w)
        pos=w.part_of_speech()
        label={'名詞':'名词','動詞':'动词','形容詞':'形容词','助詞':'助词','助動詞':'助动词','形状詞':'形容动词词干','副詞':'副词','感動詞':'感叹词','接続詞':'接续词','代名詞':'代词','連体詞':'连体词','接頭辞':'前缀','接尾辞':'后缀','補助記号':'标点','記号':'符号'}.get(pos[0],pos[0])
        form=pos[-1].split('-')[0].replace('連用形','连用形').replace('終止形','终止形').replace('連体形','连体形').replace('仮定形','假定形')
        base=w.dictionary_form()
        reading=w.reading_form()
        kana=''.join(chr(ord(c)-96) if 'ァ'<=c<='ヶ' else c for c in reading)
        if w.is_oov() and re.search('[一-龥]',kana):kana='读音待核'
        if pos[0]=='助詞' and s in ('は','へ'):kana={'は':'わ','へ':'え'}[s]
        meaning=gloss.get(s) or gloss.get(base) or gloss.get(w.normalized_form(),'')
        if pos[0]=='助動詞' and base=='だ' and s=='で':meaning='判断助动词「だ」的连接形式'
        if normalized is not None:normalized.append(w.normalized_form())
        result.append((s,kana if kana!=s else '',base,' · '.join(x for x in (label,form) if x!='*'),meaning))
    return result

class Practice:
    def init_practice(self,outer,box,side,btn):
        self.side=side
        self.tokenizer=None
        self.gloss={}
        self.lexicon=None
        self.saved_words={}
        self.words=Words()
        self.colors=Check('生词')
        self.colors.setToolTip('黄色 已收藏 · 蓝色 学习中 · 红色 待加强 · 绿色 已掌握')
        self.colors.setChecked(True)
        self.colors.toggled.connect(self.paint_vocabulary)
        self.words.clicked.connect(self.lookup)
        self.words.selected.connect(self.explain_range)
        self.hits=[]
        self.grammar=btn('语法',lambda:self.explain_range(0,len(self.words.data)-1))
        self.fine=Check('汉字注音');self.fine.setChecked(True)
        self.fine.setToolTip('关闭时整词注音。若读音无法可靠拆分，保留整词读音。')
        self.fine.toggled.connect(self.annotate)
        self.word_scroll=scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(self.words)
        scroll.setMinimumHeight(65);scroll.setMaximumHeight(122)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet('QScrollArea{border:1px solid #d4e4e5;border-radius:7px} QWidget{background:white}')
        self.ruby=Check('假名');self.ruby.setChecked(True)
        self.ruby.toggled.connect(self.annotate)
        head=QHBoxLayout()
        head.addWidget(QLabel('点词 / 拖选'),1);head.addWidget(self.grammar);head.addWidget(self.colors);head.addWidget(self.ruby);head.addWidget(self.fine)
        box.addLayout(head);box.addWidget(scroll)
        self.edit.textChanged.connect(self.annotate)
        self.blind=Check('盲听  F8')
        self.mask=Check('遮字幕')
        self.top=Percent();self.top.setRange(0,99);self.top.setValue(72);self.top.setSuffix('%')
        self.height_pct=Percent();self.height_pct.setRange(1,100);self.height_pct.setValue(28);self.height_pct.setSuffix('%')
        bar=outer
        self.reveal=btn('按住看答案',lambda:None)
        self.reveal.setEnabled(False)
        self.reveal.pressed.connect(lambda:self.blind_view(False))
        self.reveal.released.connect(lambda:self.blind_view(self.blind.isChecked()))
        self.blind.toggled.connect(self.switch_blind)
        for w in [self.mask,self.top,self.height_pct]:
            (w.toggled if w==self.mask else w.valueChanged).connect(self.update_band)
        for w in [self.blind,self.reveal,self.mask]:
            bar.addWidget(w)
        config=QHBoxLayout()
        for w in [QLabel('遮罩上沿'),self.top,QLabel('高度'),self.height_pct]:
            config.addWidget(w)
        self.settings.layout().insertLayout(4,config)
        bar.addStretch()
        for s,fn in [('上一句',lambda:self.step(-1)),('重听',lambda:self.play()),('下一句',lambda:self.step(1))]:
            bar.addWidget(btn(s,fn))
        QShortcut(QKeySequence('F8'),self,activated=lambda:self.blind.toggle() if self.pages.currentIndex()==1 else None)
        self.hidden_answers=False
        self.db_path=ROOT/'收藏.sqlite3'
    def step(self,delta):
        i=self.lines.currentRow()+delta
        while i in self.cues and self.lines.item(i).isHidden():i+=delta
        if i in self.cues:
            self.lines.setCurrentRow(i);self.play()
    def switch_blind(self,on):
        self.reveal.setEnabled(on);self.blind_view(on)
    def blind_view(self,on):
        self.hidden_answers=on
        self.side.setVisible(not on);self.script_frame.setVisible(not on and not self.focus_mode.isChecked())
        self.captions()
        self.mask.setEnabled(not self.blind.isChecked())
        self.update_band()
    def update_band(self,*_):
        on=self.hidden_answers or (not self.blind.isChecked() and self.mask.isChecked())
        self.video.band=(on,self.top.value(),self.height_pct.value())
        self.video.refresh()
    def refresh_vocabulary(self):
        try:
            self.saved_words=vocabulary(self.db_path)
        except (OSError,sqlite3.Error):
            self.saved_words={}
            self.status.setText('收藏暂时无法读取，生词高亮已暂停')
        self.paint_vocabulary()

    def paint_vocabulary(self,*_):
        self.words.states=highlights(self.words.data,getattr(self,'normalized',[]),
                                     self.saved_words if self.colors.isChecked() else {})
        self.words.update()
        self.captions()

    def annotate(self,*_):
        try:
            if self.tokenizer is None:
                import sudachipy
                self.tokenizer=sudachipy.Dictionary().tokenizer()
                self.gloss=dict(l.split(maxsplit=1) for l in (ROOT/'assets'/'日中词典.txt').read_text('utf-8-sig').splitlines() if len(l.split())>=2)
            self.word_scroll.verticalScrollBar().setValue(0)
            self.normalized=[]
            self.morphemes=[]
            self.words.data=tokenize(self.tokenizer,self.edit.text(),self.gloss,self.normalized,self.morphemes)
        except Exception as e:
            self.words.data=[]
            self.status.setText('注音失败 '+str(e))
        self.hits=patterns(self.words.data)
        self.grammar.setText('语法 · '+str(len(self.hits)))
        self.grammar.setToolTip('\n'.join(h[2]+'  '+h[4] for h in self.hits) or '查看整句逐词参考')
        self.words.marked={i for a,b,*_ in self.hits for i in range(a,b+1)}
        self.words.ruby=self.ruby.isChecked()
        self.words.fine=self.fine.isChecked()
        self.fine.setEnabled(self.words.ruby)
        self.words.reflow()
        self.paint_vocabulary()
    def explain_range(self,a,b):
        self.silence()
        if not 0<=a<=b<len(self.words.data):return
        tokens=self.words.data[a:b+1]
        phrase=''.join(t[0] for t in tokens)
        reading=''.join(t[1] or t[0] for t in tokens)
        d=QDialog(self);d.resize(590,540);d.setWindowTitle('语块与语法 · 离线')
        v=QVBoxLayout(d)
        title=QLabel();title.setTextFormat(Qt.PlainText);title.setText(phrase);title.setWordWrap(True)
        title.setStyleSheet('font-size:15pt;font-weight:bold;color:#11635d')
        v.addWidget(title)
        text=QPlainTextEdit();text.setReadOnly(True);v.addWidget(text)
        content=[reading];save_options=[]
        hits=[h for h in self.hits if h[0]>=a and h[1]<=b]
        for start,end,surface,pattern,hint,example in hits:
            content.append('【'+surface+'】  '+pattern+'\n'+hint+'\n例  '+example)
            save_options.append((surface,''.join(t[1] or t[0] for t in self.words.data[start:end+1]),pattern,'语法',hint+'\n'+example))
        try:
            if self.lexicon is None:self.lexicon=Lexicon(ROOT/'assets'/'ja-zh.sqlite3')
            entries=self.lexicon.find(phrase,phrase,phrase,reading,'')
            for head,kana,defs in entries[:5]:
                content.append('【词典】'+head+'  '+kana+'\n'+defs)
                save_options.append((phrase,reading,head,'表达',defs))
        except sqlite3.Error:content.append('扩展词典暂不可用。')
        if not save_options:content.append('暂未匹配完整句型或词条。以下为逐词参考，也可以回到主界面讲解整句。')
        lines=[]
        for j,(s,k,base,pos,meaning) in enumerate(tokens,a):
            if pos in ('标点','符号'):continue
            if not meaning and self.lexicon:
                try:
                    r=self.lexicon.find(s,base,self.normalized[j],k or s,pos)
                    if r:meaning=r[0][2].splitlines()[0]
                except sqlite3.Error:pass
            lines.append(s+('（'+k+'）' if k else '')+(' → '+base if s!=base else '')+'  ·  '+(meaning or pos))
        content.append('【逐词参考】\n'+'\n'.join(lines))
        content.append('句型按文字匹配，请结合原声判断。词典首义仅供参考。\nJMdict © EDRDG · 中文 © Y1Z · CC BY-SA 4.0')
        text.setPlainText('\n\n'.join(content))
        save_options.append((phrase,reading,phrase,'语块','\n'.join(lines)))
        select=Choice();select.setMinimumContentsLength(15);select.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for s,_,base,pos,_ in save_options:select.addItem('收藏'+pos+'  ·  '+base[:48])
        v.addWidget(select)
        row=QHBoxLayout();v.addLayout(row)
        find=QPushButton('在其他节目中查例句')
        def elsewhere():
            d.accept()
            self.shelf.find_examples(phrase)
        find.clicked.connect(elsewhere);v.addWidget(find)
        play=QPushButton('回听原句');play.clicked.connect(lambda:self.play());row.addWidget(play)
        save=QPushButton('收藏所选与原句');save.setObjectName('go');row.addWidget(save)
        save.clicked.connect(lambda:d.accept() if self.bookmark(save_options[select.currentIndex()]) else None)
        d.exec()


    def definitions(self,word,normalized):
        s,k,b,pos,_=word
        try:
            if self.lexicon is None:
                self.lexicon=Lexicon(ROOT/'assets'/'ja-zh.sqlite3')
            return self.lexicon.find(s,b,normalized,k or s,pos),''
        except sqlite3.Error:
            return (),'扩展词典无法读取，已保留基础释义。'

    def selected_word(self,text):
        if not self.tokenizer:
            return
        normalized,parts=[],[]
        words=tokenize(self.tokenizer,text,self.gloss,normalized,parts)
        if not words:
            return
        word,key,pos=selection_key(text,parts,words,normalized)
        if len(words)>1 and word[2]!=text:
            # A fixed expression can have its own entry, distinct from the first word.
            exact=(text,word[1],text,'表达','')
            hits,_=self.definitions(exact,text)
            if hits:
                return exact,None,hits,''
        hits,error=self.definitions(word,key)
        return word,pos,hits,error

    def lookup(self,i):
        word=self.words.data[i]
        if word[3] in ('标点','符号'):
            return
        key=self.normalized[i]
        self.show_word(word,self.morphemes[i].part_of_speech(),*self.definitions(word,key))

    def show_word(self,saved_word,parts,items,error):
        from word_popup import forms_panel
        self.silence()
        s,k,b,pos,meaning=saved_word
        d=QDialog(self);d.setWindowTitle('离线日汉词典');d.resize(600,610)
        v=QVBoxLayout(d)
        def label(t,style=''):
            l=QLabel();l.setTextFormat(Qt.PlainText);l.setText(t);l.setWordWrap(True)
            l.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if style:l.setStyleSheet(style)
            v.addWidget(l)
        label(s+('   '+k if k else ''),'font-size:18pt;color:#11635d;font-weight:bold')
        from examples352 import norm
        state=self.saved_words.get(norm(b))
        label(pos+('    ·    '+state if state else ''))
        if meaning:label('简释   '+meaning,'font-size:12pt;color:#11635d')
        if error:label(error)
        choices=QListWidget();choices.setWordWrap(True)
        choices.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        choices.setTextElideMode(Qt.ElideNone)
        v.addWidget(choices,1)
        senses=[]
        for head,kana,defs in items:
            title=head+('  〔'+kana+'〕' if head!=kana else '')
            for j,definition in enumerate(defs.splitlines(),1):
                choices.addItem(title+'    '+str(j)+'\n'+definition)
                senses.append(definition)
        if not senses:
            choices.hide()
            label('扩展词典未命中。人名、口语缩略和听写疑点请结合原声核对。')
        else:
            label('点选符合原句的义项再收藏。未选时优先保存简释，否则保存首义。')
            label('JMdict © EDRDG  ·  中文 © Y1Z  ·  CC BY-SA 4.0','color:#56717a;font-size:9pt')
        if parts:v.addWidget(forms_panel(b,*forms(b,parts)))
        def save_word():
            n=choices.currentRow()
            gloss=senses[n] if n>=0 else meaning or (senses[0] if senses else '')
            if self.bookmark((*saved_word[:4],gloss)):d.accept()
        save=QPushButton('收藏生词和原句');save.setObjectName('go')
        save.clicked.connect(save_word)
        find=QPushButton('在其他节目中查例句')
        def elsewhere():
            d.accept()
            self.shelf.find_examples(saved_word[2] or saved_word[0])
        find.clicked.connect(elsewhere)
        play=QPushButton('回听原句')
        play.clicked.connect(lambda:self.play())
        play.setEnabled(self.lines.currentRow() in self.cues)
        from design import row
        row(v,play,find,None,save)
        d.exec()
    def connect_cards(self):
        db=sqlite3.connect(self.db_path)
        db.row_factory=sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS cards(
            id INTEGER PRIMARY KEY, lesson TEXT, source TEXT, a REAL,b REAL,
            line TEXT,zh TEXT,note TEXT,word TEXT,kana TEXT,base TEXT,pos TEXT,meaning TEXT,
            sound BLOB,due INTEGER DEFAULT 0,days INTEGER DEFAULT 0,
            UNIQUE(lesson,a,b,line,word,base))""")
        return db
    def save_card(self,lesson,source,a,b,line,zh,note,sound,word=None,quick=True):
        from contextlib import closing
        conflict='NOTHING' if quick else (
            'UPDATE SET zh=excluded.zh,note=excluded.note,sound=excluded.sound,meaning=excluded.meaning')
        with closing(self.connect_cards()) as db, db:
            return db.execute("""INSERT INTO cards(lesson,source,a,b,line,zh,note,word,kana,base,pos,meaning,sound)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(lesson,a,b,line,word,base)
                DO """+conflict,(lesson,source,a,b,line,zh,note,*(word or ('',)*5),sound)).rowcount

    def bookmark(self,word=None,*,quick=False):
        i=self.lines.currentRow()
        manual=bool(word and 0<=i<len(self.rows) and i not in self.cues)
        if (not manual and i not in self.cues) or (not self.streaming and not self.start.isEnabled()):
            self.status.setText('请先选择一句台词并等待分析完成');return False
        line=self.edit.text().strip()
        if line!=self.rows[i][1]:
            QMessageBox.information(self,'请先确认台词','编辑框中有未确认的改动。核对后请先保存校正，再收藏。');return False
        a,b=(0,0) if manual else self.bounds(i)
        lesson='manual' if manual else self.wav.parent.name
        source='' if manual else self.card_source
        buf=io.BytesIO()
        try:
            if not manual:
                with wave.open(str(self.wav),'rb') as r,wave.open(buf,'wb') as w:
                    w.setparams(r.getparams())
                    start=max(0,int((a-.22)*r.getframerate()))
                    if start>=r.getnframes():raise ValueError("偏移后已超出音频，请减小字幕偏移")
                    r.setpos(start);w.writeframes(r.readframes(int((b+.2)*r.getframerate())-start))
            saved=self.save_card(lesson,source,a,b,line,self.ocrline.text(),self.rows[i][2],
                                 buf.getvalue(),word,quick)
            self.refresh_vocabulary()
            self.status.setText('已收藏到本机 · 点击「收藏与复习」查看' if saved else '生词已收藏，沿用原有释义和复习进度')
            return True
        except Exception as e:
            QMessageBox.warning(self,'收藏失败',str(e));return False
    def collection(self):
        self.silence()
        try:
            db=self.connect_cards()
            self.shelf.stop_preview()
            dialog=Cards(self,db)
            try:dialog.exec()
            finally:db.close()
            self.refresh_vocabulary()
            if dialog.example_query:
                self.shelf.find_examples(dialog.example_query)
        except (sqlite3.Error,OSError) as e:QMessageBox.warning(self,'复习失败',str(e))

class Cards(QDialog):
    def __init__(self,parent,db):
        super().__init__(parent)
        self.db=db;self.setWindowTitle('收藏与复习');self.resize(860,650)
        v=QVBoxLayout(self)
        h=QHBoxLayout();v.addLayout(h)
        self.example_query=''
        self.kind=Choice();self.kind.addItems(['全部收藏','生词','句子','今日复习'])
        self.search=QLineEdit();self.search.setPlaceholderText('搜日语、读音、原形或中文')
        self.count=QLabel()
        self.examples=QPushButton('查真实例句')
        self.examples.setEnabled(False)
        self.examples.clicked.connect(self.find_examples)
        for w in (self.kind,self.search,self.count,self.examples):h.addWidget(w)
        self.list=QListWidget();v.addWidget(self.list,2)
        self.source=QLabel();self.source.setTextFormat(Qt.PlainText);v.addWidget(self.source)
        self.video=QVideoWidget();self.video.setMinimumHeight(160);v.addWidget(self.video,3)
        self.player=QMediaPlayer(self);self.sound=QAudioOutput(self)
        self.player.setAudioOutput(self.sound);self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self.check_end)
        self.player.mediaStatusChanged.connect(self.ready)
        self.player.errorOccurred.connect(lambda *_:self.source.setText('无法播放原片，可选「听存档」'))
        self.answer=QPlainTextEdit();self.answer.setReadOnly(True);v.addWidget(self.answer,2)
        buttons=QHBoxLayout();v.addLayout(buttons)
        for label,fn in [('回看原片',self.replay),('听存档',lambda:self.replay(True)),('停止',self.stop),('看答案',self.show_answer),('再练',lambda:self.grade(False)),('记住了',lambda:self.grade(True)),('移除',self.remove)]:
            btn=QPushButton(label);btn.clicked.connect(fn);buttons.addWidget(btn)
        self.list.currentRowChanged.connect(self.select)
        self.kind.currentIndexChanged.connect(self.fill);self.search.textChanged.connect(self.fill)
        self.end=None;self.pending=None;self.card=None
        self.archived=False
        self.pause_pending=False
        self.finished_clip=False
        # Intercept Space before focused buttons handle the press and release.
        for widget in (self,self.list,self.answer,self.video,*self.findChildren(QPushButton)):
            widget.installEventFilter(self)
        self.video.setToolTip('空格键暂停或继续播放')
        self.finished.connect(self.stop)
        self.fill()
    def eventFilter(self,obj,event):
        kind=event.type()
        if (kind in (QEvent.ShortcutOverride,QEvent.KeyPress,QEvent.KeyRelease)
                and event.key()==Qt.Key_Space and event.modifiers()==Qt.NoModifier
                and self.focusWidget() not in (self.search,self.kind)
                and not QApplication.activePopupWidget()):
            event.accept()
            if kind==QEvent.KeyPress and not event.isAutoRepeat():
                self.toggle_clip()
            return True
        return super().eventFilter(obj,event)

    def toggle_clip(self):
        if self.pending is not None:
            self.pause_pending=not self.pause_pending
        elif self.player.isPlaying():
            self.player.pause()
        elif self.finished_clip or self.player.mediaStatus()==QMediaPlayer.EndOfMedia:
            self.replay(self.archived)
        elif not self.player.source().isEmpty():
            self.player.play()

    def fill(self,*_):
        self.stop();self.card=None;self.list.clear();self.answer.clear();self.source.clear()
        k=self.kind.currentIndex();now=time.time()
        rows=self.db.execute('SELECT id,word,kana,line,base,zh,meaning,due FROM cards ORDER BY due,id DESC').fetchall()
        due=sum(r['due']<=now for r in rows)
        self.ids=[]
        for r in rows:
            if k==1 and not r['word'] or k==2 and r['word'] or k==3 and r['due']>now:continue
            if self.search.text().strip().lower() not in ' '.join(tuple(r)[1:-1]).lower():continue
            self.ids.append(r['id'])
            self.list.addItem(('听力练习  '+str(len(self.ids))) if k==3 else (('词  '+r['word']+'    ·    ') if r['word'] else '句  ')+r['line'])
        self.count.setText(f'共 {len(self.ids)} 条   待复习 {due} 条')
        if self.ids:self.list.setCurrentRow(0)
        else:self.source.setText('暂无匹配的收藏。选中台词后点「收藏本句」，或点击词块收藏生词。')
    def find_examples(self):
        if self.card:
            self.example_query=self.card['base'] or self.card['word'] or self.card['line']
            self.accept()

    def select(self,i):
        self.examples.setEnabled(i>=0 and self.kind.currentIndex()!=3)
        self.stop();self.card=None
        if i<0:return
        r=self.card=self.db.execute('SELECT * FROM cards WHERE id=?',(self.ids[i],)).fetchone()
        a=int(r['a'])
        self.source.setText(f"{Path(r['source']).name or '音频课程 '+r['lesson'][:8]}    {a//60:02d}:{a%60:02d}   ·   复习间隔 {r['days']} 天" if r['days'] else f"{Path(r['source']).name or '音频课程 '+r['lesson'][:8]}    {a//60:02d}:{a%60:02d}   ·   待练习")
        if r['lesson']=='manual':self.source.setText('手动讲解  ·  无关联音频')
        if self.kind.currentIndex()==3:self.answer.setPlainText('点「听存档」盲听，想好后点「看答案」。')
        else:self.show_answer()
    def show_answer(self):
        r=self.card
        if r:self.answer.setPlainText('\n'.join(t for t in ['   '.join(r[x] for x in ('word','kana','base','pos','meaning')).strip(),r['line'],r['zh'],r['note']] if t))
    def stop(self,*_):
        self.end=None;self.pending=None;self.player.stop();self.player.setSource(QUrl())
        self.pause_pending=self.finished_clip=False
    def replay(self,archive=False):
        self.stop()
        r=self.card
        if not r:return
        if not r['sound']:
            self.source.setText('手动讲解中的生词，没有关联音频');return
        path=Path(r['source'])
        self.archived=archive or not path.is_file()
        if self.archived:
            path=Path(self.parent().tmp.name)/('card%d.wav'%r['id'])
            if not path.exists():path.write_bytes(r['sound'])
            self.pending=0
            if not archive:self.source.setText('无本地原片，正在使用收藏时保存的音频')
        else:
            self.pending=max(0,int(r['a']*1000)-220);self.end=int(r['b']*1000)+200
        self.player.setSource(QUrl.fromLocalFile(str(path.resolve())))
    def ready(self,status):
        if self.pending is not None and status==QMediaPlayer.LoadedMedia:
            start,self.pending=self.pending,None
            self.player.setPosition(start)
            if not self.pause_pending:self.player.play()
    def check_end(self,ms):
        if self.end is not None and ms>=self.end:
            self.end=None;self.finished_clip=True;self.player.pause()
    def grade(self,known):
        if not self.card:return
        days=min(90,max(1,self.card['days']*2)) if known else 0
        with self.db:self.db.execute('UPDATE cards SET days=?,due=? WHERE id=?',(days,int(time.time())+days*86400,self.card['id']))
        graded=self.card['id']
        self.fill()
        if len(self.ids)>1 and self.ids[0]==graded:self.list.setCurrentRow(1)
    def remove(self):
        if self.card and QMessageBox.question(self,'移除收藏','只移除这张卡片及其存档音频？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            with self.db:self.db.execute('DELETE FROM cards WHERE id=?',(self.card['id'],))
            self.fill()
