"""Offline word reading, listening practice and source-linked review."""
from lexicon import Lexicon
from examples352 import STATES, vocabulary, highlights
from word_forms import forms, selection_key
import sqlite3, re, wave, io
from design import Choice, Percent, Check
from PySide6.QtCore import Qt,Signal,QRectF,QEvent,QObject,QSignalBlocker
from PySide6.QtGui import QColor,QPainter,QFont,QFontMetrics,QShortcut,QKeySequence
from PySide6.QtWidgets import *
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from study import ROOT
from themes454 import is_dark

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
    pointing=Signal(int,int)
    def __init__(self):
        super().__init__()
        self.data=[];self.cells=[];self.marked=set();self.states={}
        self.ruby=True;self.fine=True
        self.reading_family='Yu Gothic UI'
        self.reading_size=0
        self.setMouseTracking(True)
        self.hover=self.anchor=-1
        self.setToolTip('点一个词查释义，拖过多个词查表达。金色下划线表示有语法提示。')
    def resizeEvent(self,e):
        if e.size().width()!=e.oldSize().width():
            self.reflow()
    def reflow(self):
        self.cells=[];self.runs=[];self.anchor=-1
        x=y=3
        self.fonts=[QFont(self.reading_family), QFont(self.reading_family)]
        self.fonts[0].setWeight(QFont.DemiBold)
        for font,size in zip(self.fonts,(17,12)):
            font.setPixelSize(size+self.reading_size)
        big,small=map(QFontMetrics,self.fonts)
        available=max(1,self.width()-20)
        row_height=0
        for surface,kana,*_ in self.data:
            parts=ruby_parts(surface,kana) if self.fine else [(surface,kana)]
            run=[(s,k,max(big.horizontalAdvance(s),small.horizontalAdvance(k) if self.ruby else 0)) for s,k in parts]
            width=sum(n for _,_,n in run)
            flags=Qt.AlignCenter
            body=big.height()
            reading=small.height() if self.ruby else 0
            if width>available:
                # Wrap an oversized token as one target, without guessing ruby splits.
                width=available
                flags |= Qt.TextWrapAnywhere
                run=[(surface,kana,width)]
                body=big.boundingRect(0,0,width,0,flags,surface).height()
                if self.ruby and kana:
                    reading=small.boundingRect(0,0,width,0,flags,kana).height()
            width+=14
            if x>3 and x+width>self.width()-3:
                x=3;y+=row_height+4;row_height=0
            height=body+reading+10
            self.cells.append(QRectF(x,y,width,height))
            self.runs.append((run,reading,flags))
            row_height=max(row_height,height)
            x+=width+4
        self.setFixedHeight(y+row_height+4);self.update()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        dark=is_dark(self)
        for i,(rect,(run,reading,flags)) in enumerate(zip(self.cells,self.runs)):
            selected=self.anchor>=0 and min(self.anchor,self.hover)<=i<=max(self.anchor,self.hover)
            fill=STATES.get(self.states.get(i))
            night=dark and not fill and not selected and i!=self.hover
            fill=fill or ('#343957' if night else '#f1f0fc')
            p.setPen(Qt.NoPen);p.setBrush(QColor('#c5bfff' if selected else '#dcd9ff' if i==self.hover else fill))
            p.drawRoundedRect(rect,6,6)
            if i in self.marked:p.fillRect(rect.adjusted(4,rect.height()-3,-4,-1),QColor('#c5842e'))
            x=rect.x()+7
            for word,kana,width in run:
                if self.ruby:
                    p.setFont(self.fonts[1]);p.setPen(QColor('#d1caff' if night else '#6357b7'))
                    p.drawText(QRectF(x,rect.y()+3,width,reading),flags,kana)
                p.setFont(self.fonts[0]);p.setPen(QColor('#f2f3ff' if night else '#272853'))
                p.drawText(QRectF(x,rect.y()+3+reading,width,rect.height()-reading-10),flags,word)
                x+=width
        p.end()
    def hit(self,e):
        return next((i for i,r in enumerate(self.cells) if r.contains(e.position())),-1)
    def mouseMoveEvent(self,e):
        i=self.hit(e)
        if i>=0 or self.anchor<0:self.hover=i
        self.pointing.emit(self.anchor if self.anchor>=0 else i,i)
        self.setCursor(Qt.PointingHandCursor if self.hover>=0 else Qt.ArrowCursor)
        if self.anchor>=0:
            scroll=self.parentWidget().parentWidget()
            scroll.ensureVisible(int(e.position().x()),int(e.position().y()),0,14)
        self.update()
    def leaveEvent(self,e):
        if self.anchor<0:
            self.hover=-1
            self.pointing.emit(-1,-1)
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

class PeekGuard(QObject):
    """A popup or window switch may swallow the button's ordinary release."""
    def eventFilter(self,obj,event):
        kind=event.type()
        if kind not in (QEvent.MouseMove,QEvent.MouseButtonRelease,QEvent.FocusOut,QEvent.Hide,QEvent.EnabledChange,
                        QEvent.WindowDeactivate,QEvent.UngrabMouse,QEvent.Show,QEvent.ApplicationStateChange):
            return False
        host=self.parent()
        reveal=getattr(host,'reveal',None)
        if reveal is None:
            return False
        if not host.peeking:
            # Dragging back into a cancelled press must not reveal a new line.
            return (obj is reveal and kind==QEvent.MouseMove and not reveal.isDown()
                    and bool(event.buttons() & Qt.LeftButton))
        if ((obj in (reveal,reveal.window(),host) and kind in
             (QEvent.FocusOut,QEvent.Hide,QEvent.WindowDeactivate,QEvent.UngrabMouse))
                or (kind==QEvent.EnabledChange and obj is reveal and not reveal.isEnabled())
                or (kind==QEvent.Show and isinstance(obj,QWidget) and
                    (obj.windowType()==Qt.Popup or isinstance(obj,QDialog)))
                or kind==QEvent.ApplicationStateChange
                or (kind==QEvent.MouseButtonRelease and event.button()==Qt.LeftButton
                    and (obj is not reveal or not reveal.rect().contains(event.position().toPoint())))):
            host.cancel_peek()
        return False


class Practice:
    def init_practice(self,box,side,btn):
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
        scroll.setMinimumHeight(65);scroll.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet('QScrollArea{border:1px solid #d4e4e5;border-radius:7px} QWidget{background:white}')
        self.ruby=Check('假名');self.ruby.setChecked(True)
        self.ruby.toggled.connect(self.annotate)
        from design import row,label
        row(box,label('分词精读','head'),None,label('点词 / 拖选','hint'))
        row(box,self.colors,self.ruby,self.fine,None,gap=5)
        box.addWidget(scroll,1)
        self.grammar.setStyleSheet('background:#fff4d8;color:#905712;text-align:left')
        box.addWidget(self.grammar)
        self.words.pointing.connect(self.highlight_words)
        self.edit.textChanged.connect(self.annotate)
        self.blind=Check('盲听  F8')
        self.blind_level=Choice()
        self.blind_level.addItems(['纯听','日文','假名重点','译文讲解'])
        self.blind_level.setAccessibleName('盲听提示层级')
        self.blind_level.setToolTip('纯听 · 日文 · 假名与重点 · 译文与讲解')
        self.blind_level.currentIndexChanged.connect(self.change_blind_level)
        self.mask=Check('遮字幕')
        self.top=Percent();self.top.setRange(0,99);self.top.setValue(72);self.top.setSuffix('%')
        self.height_pct=Percent();self.height_pct.setRange(1,100);self.height_pct.setValue(28);self.height_pct.setSuffix('%')
        self.reveal=btn('按住看答案',lambda:None)
        self.reveal.setEnabled(False)
        self.peeking=False
        self.peek_guard=PeekGuard(self)
        self.reveal.installEventFilter(self.peek_guard)
        self.reveal.pressed.connect(self.peek_answer)
        self.reveal.released.connect(self.cancel_peek)
        self.blind.toggled.connect(self.switch_blind)
        for w in [self.mask,self.top,self.height_pct]:
            (w.toggled if w==self.mask else w.valueChanged).connect(self.update_band)
        self.blind_shortcut(self)
        self.hidden_answers=False
        self.db_path=self.study_home/'收藏.sqlite3'
    def step(self,delta):
        i=self.lines.currentRow()+delta
        while i in self.cues and self.lines.item(i).isHidden():i+=delta
        if i in self.cues:
            self.lines.setCurrentRow(i);self.play()
    def blind_shortcut(self,window):
        shortcut=QShortcut(QKeySequence('F8'),window,activated=self.toggle_blind)
        shortcut.setAutoRepeat(False)

    def toggle_blind(self):
        if (self.current_page()=='studio' and not QApplication.activePopupWidget()
                and QApplication.activeModalWidget() in (None,self.full_surface)):
            self.blind.toggle()

    def switch_blind(self,on):
        if on:
            with QSignalBlocker(self.blind_level):
                self.blind_level.setCurrentIndex(0)
        self.subtitle_mode.setVisible(not on)
        self.blind_level.setVisible(on)
        self.mask.setEnabled(not on)
        self.change_blind_level()

    def blind_stage(self):
        return self.blind_level.currentIndex() if self.blind.isChecked() and not self.peeking else 3

    def peek_answer(self):
        if (self.blind_stage()==3 or not self.reveal.isEnabled() or self.current_page()!='studio'
                or QApplication.activePopupWidget() or QApplication.activeModalWidget() not in (None,self.full_surface)):
            return
        self.peeking=True
        QApplication.instance().installEventFilter(self.peek_guard)
        self.apply_blind_stage()

    def cancel_peek(self):
        if self.peeking:
            self.peeking=False
            QApplication.instance().removeEventFilter(self.peek_guard)
            self.reveal.setDown(False)
            self.apply_blind_stage()

    def change_blind_level(self):
        if self.peeking:
            self.cancel_peek()
        else:
            self.apply_blind_stage()
        can_peek=self.blind.isChecked() and self.blind_level.currentIndex()<3
        self.reveal.setEnabled(can_peek)
        self.reveal.setVisible(can_peek)

    def apply_blind_stage(self):
        self.track.dismiss()
        self.notes.dismiss()
        QToolTip.hideText()
        self.hidden_answers=self.blind_stage()<3
        self.program_name.setVisible(not self.hidden_answers)
        self.update_columns()
        self.captions()
        self.update_band()

    def update_band(self,*_):
        on=self.hidden_answers or (not self.blind.isChecked() and self.mask.isChecked())
        self.video.band=(True,0,100) if self.blind_stage()==0 else (on,self.top.value(),self.height_pct.value())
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
        self.grammar.setText('语法提示 · '+str(len(self.hits))+('   '+self.hits[0][2][:12] if self.hits else ''))
        groups=[]
        for word,k,_,pos,*_ in self.words.data:
            if groups and pos.startswith(('助词','助动词','标点','符号')):
                groups[-1]+=k or word
            else:
                groups.append(k or word)
        reading=' / '.join(groups)
        self.guide.setText(reading)
        self.guide.setToolTip(reading)
        self.grammar.setToolTip('\n'.join(h[2]+'  '+h[4] for h in self.hits) or '查看整句逐词参考')
        self.words.marked={i for a,b,*_ in self.hits for i in range(a,b+1)}
        self.words.ruby=self.ruby.isChecked()
        self.words.fine=self.fine.isChecked()
        self.fine.setEnabled(self.words.ruby)
        self.words.reflow()
        self.paint_vocabulary()
    def explain_range(self,a,b):
        self.today.read()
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
        self.today.watch(text)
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
        ask=QPushButton('问 AI 助教');row.addWidget(ask)
        ask.clicked.connect(lambda:(d.accept(),self.ask_word(phrase)))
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
        self.today.read()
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
        self.show_word(word,self.morphemes[i].part_of_speech(),*self.definitions(word,key),index=i)

    def show_word(self,saved_word,parts,items,error,index=None):
        self.today.read()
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
        self.today.watch(choices)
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
        if parts:
            detail,pairs=forms(b,parts)
            if index is not None and parts[0]=='動詞':
                te=dict(pairs).get('て形')
                phrase=''.join(w[0] for w in self.words.data[index:index+4])
                if te and phrase.startswith(te+'た'):
                    label(f'本句口语缩略　{b} → {te} → {te}いた → {te}た','color:#5344c3;font-weight:600')
            v.addWidget(forms_panel(b,detail,pairs))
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
        ask=QPushButton('问 AI 助教')
        ask.clicked.connect(lambda:(d.accept(),self.ask_word(s)))
        row(v,play,find,ask,None,save)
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
        current=self.lines.currentRow()
        if not word and self.lesson_dir and current in self.cues and not self.streaming:
            return self.sentences.save('save')
        i=current
        if word and self.passage.rows:
            # Prefer the line containing the selected word over the mouse release row.
            i=next((j for form in (word[0],word[2]) if form for j in self.passage.rows
                    if j in self.cues and form in self.rows[j][1]),current)
        manual=bool(word and 0<=i<len(self.rows) and i not in self.cues)
        if (not manual and i not in self.cues) or (not self.streaming and not self.start.isEnabled()):
            self.status.setText('请先选择一句台词并等待分析完成');return False
        line=self.edit.text().strip() if i==current else self.rows[i][1]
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
            zh=self.ocrline.text() if i==current else self.zh[i]
            saved=self.save_card(lesson,source,a,b,line,zh,self.rows[i][2],
                                 buf.getvalue(),word,quick)
            self.refresh_vocabulary()
            self.sentences.reload()
            self.status.setText('已收藏到本机 · 点击「收藏与复习」查看' if saved else '生词已收藏，沿用原有释义和复习进度')
            return True
        except Exception as e:
            QMessageBox.warning(self,'收藏失败',str(e));return False
