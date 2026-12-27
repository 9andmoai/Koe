"""Koe の画面。話した文・辞書・設定の3つ。閉じてもトレイで動き続ける。"""
import os
import re
import time
import winsound

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from . import autostart, look
from .dictionary import ALWAYS, check, read_rows, write_rows
from .hotkeys import KEYS

RESULTS = {"moved": "入力先が変わったので貼っていない", "unread": "貼れなかった", "busy": "貼れなかった", "keep": "クリップボードを守るため貼っていない", "cut": "途中で切れた", "cancelled": "取り消した", "error": "文字にできなかった"}
STATES = {"starting": ("準備中", "sub"), "idle": ("使えます", "accent"), "recording": ("録音中", "rec"), "working": ("文字にしています", "accent"), "broken": ("使えません", "rec")}
DAYS = "月火水木金土日"


def label(text, name="", wrap=False): w = QLabel(text); w.setObjectName(name); w.setWordWrap(wrap); return w
def pretty(key): return " + ".join(p.capitalize() for p in key.split("+"))


def row(*items, gap=8, margins=(0, 0, 0, 0)):
    b = QHBoxLayout(); b.setSpacing(gap); b.setContentsMargins(*margins)
    for i in items: b.addStretch(1) if i is None else b.addLayout(i) if isinstance(i, (QHBoxLayout, QVBoxLayout)) else b.addWidget(i)
    return b


def column(*items, gap=6, margins=(0, 0, 0, 0)):
    b = QVBoxLayout(); b.setSpacing(gap); b.setContentsMargins(*margins)
    for i in items: b.addStretch(1) if i is None else b.addLayout(i) if isinstance(i, (QHBoxLayout, QVBoxLayout)) else b.addWidget(i)
    return b


class Glyph(QToolButton):
    """絵だけの小さなボタン。名前は読み上げと、マウスを乗せたときの説明に使う。"""
    def __init__(self, name, tip, click): super().__init__(); self.name = name; self.setToolTip(tip); self.setAccessibleName(tip); self.setCursor(Qt.PointingHandCursor); self.setIconSize(QSize(16, 16)); self.clicked.connect(click); self.restyle()
    def restyle(self): self.setIcon(look.glyph_icon(self.name, look.colors()["sub"]))


class Logo(QWidget):
    """左上のロゴと「koe.」。"""
    def __init__(self): super().__init__(); self.setFixedSize(150, 44); self.setAccessibleName("Koe")
    def paintEvent(self, _):
        p, c = QPainter(self), look.colors(); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform); k = self.devicePixelRatioF(); m = look.tile(round(44 * k)); m.setDevicePixelRatio(k)
        p.drawPixmap(0, 0, m); look.draw_word(p, QRectF(58, 6, 66, 31), c["ink"], c["dot"])


class Search(QLineEdit):
    def __init__(self, hint): super().__init__(); self.setPlaceholderText(hint); self.setClearButtonEnabled(True); self.icon = self.addAction(look.glyph_icon("search", look.colors()["sub"]), QLineEdit.LeadingPosition)
    def restyle(self): self.icon.setIcon(look.glyph_icon("search", look.colors()["sub"]))


class Said(QFrame):
    """話した文 1つ。"""
    def __init__(self, r, page):
        super().__init__(objectName="card"); self.r = r; text = r.get("text") or ""
        self.said = label(text or "文字にできませんでした。録音は残っています", "said" if text else "sub", True); self.said.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard); self.said.setCursor(Qt.IBeamCursor)
        chips = row(gap=6); why = RESULTS.get(r.get("result")) if text else None
        if why: chips.addWidget(label(why, "warnchip"))
        for a, b in (r.get("used") or []) + (r.get("chosen") or []): chips.addWidget(label(f"{a} → {b}", "chip"))
        chips.addStretch(1); mid = column(self.said, gap=8)
        if chips.count() > 1: mid.addLayout(chips)
        mid.addStretch(1); buttons = row(gap=0, margins=(0, 0, 0, 0))
        if text: buttons.addWidget(Glyph("copy", "コピー", lambda: page.app.copy(text)))
        sound = page.app.config.recordings / r["audio"] if r.get("audio") else None
        if sound and sound.exists(): buttons.addWidget(Glyph("play", "録音を聞く", lambda: winsound.PlaySound(str(sound), winsound.SND_FILENAME | winsound.SND_ASYNC)))
        if text: buttons.addWidget(Glyph("add", "なぞった所を辞書に足す", lambda: page.teach.emit(self.said.selectedText())))
        when = label(r["at"][11:16], "time"); when.setFixedWidth(44); when.setContentsMargins(0, 6, 0, 0); mid.setContentsMargins(0, 4, 0, 4); body = row(when, mid, buttons, gap=8, margins=(16, 8, 10, 8)); body.setStretch(1, 1)
        for i in (0, 2): body.setAlignment(body.itemAt(i).widget() or body.itemAt(i).layout(), Qt.AlignTop)
        self.setLayout(body)


class HistoryPage(QWidget):
    teach = Signal(str)

    def __init__(self, app):
        super().__init__(objectName="page"); self.app = app; self.search = Search("話した文を探す"); self.search.setFixedWidth(250); self.search.setAccessibleName("話した文を探す")
        self.wait = QTimer(self, singleShot=True, interval=150, timeout=self.fill); self.search.textChanged.connect(lambda: self.wait.start())
        self.setFocusProxy(self.search); self.list = QWidget(objectName="list"); self.box = column(gap=8, margins=(28, 4, 22, 24)); self.list.setLayout(self.box); self.area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame); self.area.setWidget(self.list); self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setLayout(column(row(column(label("話した文", "title"), label("違う字になった所をなぞって ＋ を押すと、辞書に足せます", "sub"), gap=2), None, self.search, margins=(28, 24, 28, 10)), self.area, gap=0))

    def fill(self):
        while self.box.count():
            if w := self.box.takeAt(0).widget(): w.hide(); w.deleteLater()
        find = self.search.text().strip().lower(); every = self.app.history.entries(200); shown = [r for r in every if find in (r.get("text") or "").lower()][:100]; day = None
        for r in shown:
            if r["at"][:10] != day: day = r["at"][:10]; self.box.addWidget(label(self._day(day), "day"))
            self.box.addWidget(Said(r, self))
        if not shown: self.box.addWidget(label(f"「{self.search.text().strip()}」を含む文はありません", "sub") if every else self._empty(), 0, Qt.AlignCenter if not every else Qt.AlignTop)
        self.box.addStretch(1)

    def _day(self, d):
        t = time.strptime(d, "%Y-%m-%d"); ago = (time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) - time.mktime(t)) // 86400
        return {0: "今日", 1: "昨日"}.get(ago) or f"{t.tm_mon}月{t.tm_mday}日（{DAYS[t.tm_wday]}）"

    def _empty(self):
        w, art, k = QWidget(), QLabel(), self.devicePixelRatioF(); m = QPixmap(str(look.ASSETS / "empty.png"))
        if not m.isNull(): m = m.scaledToWidth(int(300 * k), Qt.SmoothTransformation); m.setDevicePixelRatio(k); art.setPixmap(m)
        w.setLayout(column(art, label("話すと、カーソルの場所に文字が入ります", "name"), label(f"文字を入れたい場所を押してから、{pretty(self.app.config['hotkey'])} を押しながら話してください", "sub"), gap=10, margins=(0, 40, 0, 0)))
        for i in range(3): w.layout().itemAt(i).setAlignment(Qt.AlignHCenter)
        return w

    def restyle(self): self.search.restyle(); self.fill()


class WordDelegate(QStyledItemDelegate):
    def sizeHint(self, *_): return QSize(100, 58)

    def paint(self, p, o, i):
        c, r, p_ = look.colors(), i.data(Qt.UserRole), p; p.save(); p.setRenderHint(QPainter.Antialiasing); box = QRectF(o.rect).adjusted(0, 2, -4, -2); on = r["enabled"] != "0"
        if o.state & (QStyle.State_Selected | QStyle.State_MouseOver): p.setPen(Qt.NoPen); p.setBrush(QColor(c["soft"] if o.state & QStyle.State_Selected else c["hover"])); p.drawRoundedRect(box, 8, 8)
        f = look.font(15, QFont.DemiBold); p.setFont(f); p.setPen(QColor(c["ink" if on else "sub"])); a = QRect(int(box.x()) + 12, int(box.y()) + 6, int(box.width()) - 24, 22); p.drawText(a, Qt.AlignVCenter, QFontMetrics(f).elidedText(r["word"], Qt.ElideRight, a.width()))
        f = look.font(12); p.setFont(f); p.setPen(QColor(c["sub"])); a.translate(0, 22); p.drawText(a, Qt.AlignVCenter, QFontMetrics(f).elidedText(about(r), Qt.ElideRight, a.width())); p.restore()


def many(text): return [x.strip() for x in re.split(r"[|、，,\n]", text or "") if x.strip()]


def about(r):
    out = [] if r["enabled"] != "0" else ["休み"]
    if r["confuse"]: out.append("「" + "・".join(many(r["confuse"])) + "」と文脈で選ぶ")
    if r["wrong"]: out.append("「" + "・".join(many(r["wrong"])) + "」を直す")
    return "　".join(out + ([] if r["confuse"] or r["wrong"] else many(r["readings"]))) or "この字で書く"


class DictionaryPage(QWidget):
    def __init__(self, app):
        super().__init__(objectName="page"); self.app, self.rows, self.at, self.gone, self.before = app, [], None, None, None
        self.search = Search("語を探す"); self.search.setAccessibleName("語を探す"); self.search.textChanged.connect(lambda: self.fill(keep=True))
        self.list = QListWidget(mouseTracking=True, verticalScrollMode=QAbstractItemView.ScrollPerPixel); self.list.setItemDelegate(WordDelegate(self.list)); self.list.setAccessibleName("登録した語"); self.list.currentItemChanged.connect(self._picked)
        self.setFocusProxy(self.search); self.new = QPushButton("語を足す", objectName="main"); self.new.clicked.connect(lambda: self.start()); self.count = label("", "sub")
        left = QWidget(); left.setFixedWidth(290); left.setLayout(column(self.search, self.list, gap=10))
        self.word, self.readings, self.wrong, self.confuse, self.like = (QLineEdit() for _ in range(5)); self.on = look.Switch("この語を使う", True)
        fields = [("書いてほしい形", "", self.word, "例: 山田研"), ("読み", "カタカナで。聞き取りの手がかりになります", self.readings, "例: ヤマダケン"),
                  ("いつも直す間違い", "この字が出たら、必ず上の形に直します", self.wrong, "例: 山田県"), ("音が似た別の語", "どちらの語かを、前後の文から選びます（階数 と 回数 など）", self.confuse, "例: 回数")]
        self.name, self.note = label("", "name"), label("", "error", True); self.use = QWidget(); self.use.setLayout(row(label("この語を使う", "sub"), self.on)); form = column(row(self.name, None, self.use), gap=4, margins=(22, 16, 22, 8)); form.addSpacing(6)
        for title, help_, box, hint in fields: self._field(form, title, help_, box, hint)
        self.extra = QWidget(); e = column(gap=4); self._field(e, "代わりの語", "珍しい名前のとき、文脈を比べるのに使う同じ種類の普通の語（ハナセル → アプリ）", self.like, "例: アプリ"); self.extra.setLayout(e); form.addWidget(self.extra)
        self.save = QPushButton("保存", objectName="main"); self.save.clicked.connect(self.store); self.drop = QPushButton("この語を消す"); self.drop.clicked.connect(self.remove); self.undo = QPushButton("元に戻す"); self.undo.clicked.connect(self.restore)
        form.addStretch(1)
        for w in (self.word, self.readings, self.wrong, self.confuse, self.like): w.textChanged.connect(self._edited); w.returnPressed.connect(self.store)
        self.on.toggled.connect(self._edited); fields_ = QWidget(objectName="fields"); fields_.setLayout(form); area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame); area.setWidget(fields_); area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        card = QFrame(objectName="card"); card.setLayout(column(area, column(self.note, row(self.save, self.drop, self.undo, None), gap=8, margins=(22, 8, 22, 16)), gap=0, margins=(1, 1, 1, 1)))   # 保存のボタンは、いつも見える所に置く
        body = row(left, card, gap=16, margins=(28, 0, 28, 24)); body.setStretch(1, 1)
        self.setLayout(column(row(column(label("辞書", "title"), self.count, gap=2), None, self.new, margins=(28, 24, 28, 14)), body, gap=0)); self.start(ask=False)

    def _field(self, form, title, help_, box, hint):
        box.setPlaceholderText(hint); box.setAccessibleName(title); form.addWidget(label(title, "field"))
        form.addWidget(box)
        if help_: form.addWidget(label(help_, "sub", True))
        form.addSpacing(6)

    # --- 一覧 ---
    def load(self):
        """ファイルから読み直す。編集中なら、終わるまで待つ。"""
        if self.dirty(): return
        try: self.rows = read_rows(self.app.config.dictionary)
        except (OSError, ValueError) as e: self._say(f"辞書を読めません: {e}", bad=True); return
        self.fill(keep=True)

    def fill(self, keep=False):
        find = self.search.text().strip().lower(); self.list.blockSignals(True); self.list.clear()
        for n, r in enumerate(self.rows):
            if find and not any(find in r[k].lower() for k in ("word", "readings", "wrong", "confuse")): continue
            i = QListWidgetItem(r["word"]); i.setData(Qt.UserRole, r); i.setData(Qt.UserRole + 1, n); self.list.addItem(i)
            if keep and n == self.at: self.list.setCurrentItem(i)
        self.list.blockSignals(False); self.count.setText(f"{len(self.rows)}語を登録しています")

    def _picked(self, now, _):
        if not now: return
        n = now.data(Qt.UserRole + 1)
        if n == self.at: return
        if not self.leave(): QTimer.singleShot(0, lambda: self.fill(keep=True)); return
        self.show_row(n); self.fill(keep=True)

    # --- 編集 ---
    def _now(self): return (self.word.text(), self.readings.text(), self.wrong.text(), self.confuse.text(), self.like.text(), self.on.isChecked())
    def dirty(self): return self.before is not None and self._now() != self.before

    def _edited(self):
        self.extra.setVisible(bool(self.confuse.text().strip()) or bool(self.like.text().strip())); self.save.setEnabled(self.dirty())
        if self.dirty(): self._say("")

    def _put(self, r):
        for w, v in ((self.word, r["word"]), (self.readings, "、".join(many(r["readings"]))), (self.wrong, "、".join(many(r["wrong"]))), (self.confuse, "、".join(many(r["confuse"]))), (self.like, r["like"])): w.setText(v); w.setCursorPosition(0)
        self.on.setChecked(r["enabled"] != "0"); self.before = self._now(); self.drop.setVisible(self.at is not None); self.use.setVisible(self.at is not None); self.undo.hide(); self._edited(); self._say("")

    def show_row(self, n): self.at = n; self.name.setText(self.rows[n]["word"]); self._put(self.rows[n])

    def start(self, wrong="", ask=True):
        """新しい語を足す用意をする。wrong は、履歴でなぞった間違い。"""
        if ask and not self.leave(): return
        self.at = None; self.name.setText("新しい語"); self._put(dict(word="", readings="", wrong="", confuse="", like="", enabled="1")); self.fill()
        if wrong: self.wrong.setText(wrong.strip())
        self.word.setFocus()

    def leave(self):
        """保存していない変更があれば、どうするかを聞く。進んでよければ True。"""
        if not self.dirty(): return True
        b = QMessageBox(self); b.setWindowTitle("Koe"); b.setText("まだ保存していない変更があります。"); s, d = b.addButton("保存する", QMessageBox.AcceptRole), b.addButton("捨てる", QMessageBox.DestructiveRole); b.addButton("戻る", QMessageBox.RejectRole); b.exec()
        if b.clickedButton() == s: return self.store()
        if b.clickedButton() == d: self.before = self._now(); return True
        return False

    def store(self):
        r = {k: "" for k in ("set", "hint")} | (self.rows[self.at] if self.at is not None else {"set": ALWAYS, "hint": "1"})
        r |= dict(word=self.word.text().strip(), readings="|".join(many(self.readings.text())), wrong="|".join(many(self.wrong.text())), confuse="|".join(many(self.confuse.text())), like=self.like.text().strip(), enabled="1" if self.on.isChecked() else "0")
        others = [x for n, x in enumerate(self.rows) if n != self.at]
        if why := check(r, others): self._say(why, bad=True); return False
        rows = list(self.rows); at = self.at if self.at is not None else 0; rows[at:at + (self.at is not None)] = [r]
        if not self._write(rows): return False
        self.show_row(at); self.fill(keep=True); self._say("保存しました。次に話すときから効きます"); return True

    def remove(self):
        if self.at is None: return
        gone = (self.at, self.rows[self.at])
        if not self._write(self.rows[:self.at] + self.rows[self.at + 1:]): return
        self.before = None; self.start(ask=False); self.gone = gone; self._say(f"「{gone[1]['word']}」を消しました"); self.undo.show()

    def restore(self):
        at, r = self.gone
        if self._write(self.rows[:at] + [r] + self.rows[at:]): self.before = None; self.show_row(at); self.fill(keep=True); self._say("元に戻しました")

    def _write(self, rows):
        try: write_rows(self.app.config.dictionary, rows)
        except OSError: self._say("保存できませんでした。辞書を Excel などで開いていたら、閉じてからもう一度押してください", bad=True); return False
        self.rows = rows; self.app.words.reload(); return True

    def _say(self, text, bad=False): self.note.setObjectName("error" if bad else "done"); self.note.setText(text); self.note.setVisible(bool(text)); self.note.style().unpolish(self.note); self.note.style().polish(self.note)
    def restyle(self): self.search.restyle(); self.list.viewport().update()


class KeyButton(QPushButton):
    """押すと、次に押したキーの組を受け取る。決まるのはキーを離したとき（押したまま登録すると、その場で録音が始まってしまうため）。"""
    picked, listening = Signal(str), Signal(bool)
    NAMES = {v: k for k, v in KEYS.items()}

    def __init__(self, key): super().__init__(pretty(key)); self.key, self.on, self.want = key, False, None; self.setAccessibleName("話すキー"); self.setMinimumWidth(170); self.clicked.connect(lambda: self._listen(True))

    def _listen(self, on):
        if on == self.on: return
        self.on, self.want = on, None; self.setText("キーを押してください" if on else pretty(self.key)); self.listening.emit(on)

    def event(self, e):
        if self.on and e.type() == QEvent.ShortcutOverride: e.accept(); return True
        if self.on and e.type() == QEvent.KeyPress: self._take(e); return True
        if self.on and e.type() == QEvent.KeyRelease:
            if self.want and e.nativeVirtualKey() == self.want[0] and not e.isAutoRepeat(): key = self.want[1]; self._listen(False); self.picked.emit(key)
            return True
        return super().event(e)

    def _take(self, e):
        vk, m = e.nativeVirtualKey(), e.modifiers()
        if vk == 0x1B: self._listen(False); return
        mods = [n for n, f in (("ctrl", Qt.ControlModifier), ("alt", Qt.AltModifier), ("shift", Qt.ShiftModifier), ("win", Qt.MetaModifier)) if m & f]; key = self.NAMES.get(vk)
        if key and ([x for x in mods if x != "shift"] or re.fullmatch(r"f\d+|pause|insert", key)): self.want = vk, "+".join(mods + [key]); self.setText(pretty(self.want[1]))

    def focusOutEvent(self, e): self._listen(False); super().focusOutEvent(e)


class SettingsPage(QWidget):
    def __init__(self, app):
        super().__init__(objectName="page"); self.app = app; c = app.config; self.note = label("", "error", True); self.note.hide()
        self.key = KeyButton(c["hotkey"]); self.key.listening.connect(app.pause_keys); self.key.picked.connect(self._key)
        self.auto = look.Switch("PC をつけたら自動で起動する", autostart.is_on()); self.auto.clicked.connect(self._auto)
        self.tidy = look.Switch("「えーと」などを省く", app.engine.s.get("options", {}).get("transcript_mode") != "verbatim"); self.tidy.clicked.connect(lambda on: self._tell(app.set_tidy(on)))
        self.keep = QSpinBox(minimum=0, maximum=1000, value=c["keep_recordings"], suffix=" 件", buttonSymbols=QSpinBox.NoButtons, alignment=Qt.AlignCenter); self.keep.setAccessibleName("残す録音の数"); self.keep.setFixedWidth(90); self.keep.editingFinished.connect(self._keep)
        folder = QPushButton("フォルダを開く"); folder.clicked.connect(lambda: os.startfile(c.home)); self.models = label("", "sub", True)
        cards = [("話すキー", "押しながら話して、離すと終わり。短く押したときは、もう一度押すと終わり。Esc で取り消し", self.key), ("PC をつけたら自動で起動する", "トレイで静かに待ちます", self.auto),
                 ("「えーと」などを省く", "切ると、話したとおりに書きます", self.tidy), ("残す録音の数", "古いものから消えます。0 にすると残しません", self.keep), ("設定と記録の場所", str(c.home), folder)]
        body = column(row(label("設定", "title"), margins=(0, 0, 0, 8)), self.note, gap=8, margins=(28, 24, 28, 24))
        for title, help_, w in cards:
            f = QFrame(objectName="card"); t = column(label(title), label(help_, "sub", True), gap=2); b = row(t, w, gap=16, margins=(18, 13, 18, 13)); b.setStretch(0, 1); f.setLayout(b); body.addWidget(f)
        body.addSpacing(8); body.addWidget(self.models); body.addStretch(1); inner = QWidget(objectName="page"); inner.setLayout(body); area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame); area.setWidget(inner); self.setLayout(column(area))

    def load(self):
        a = self.app; self.auto.setChecked(autostart.is_on()); model = os.path.basename(str(a.engine.s.get("model", "")))
        self.models.setText(f"聞き取りのモデル: {model}\n文脈で語を選ぶ機能: " + (a.context.error or ("動いています" if a.context.model else "切ってあります" if not a.context.settings else "準備中")))

    def _tell(self, why): self.note.setText(why or ""); self.note.setVisible(bool(why)); return not why

    def _key(self, key):
        if self._tell(self.app.set_hotkey(key)): self.key.key = key; self.key.setText(pretty(key))

    def _auto(self, on): self._tell(autostart.set_on(on)); self.auto.setChecked(autostart.is_on())
    def _keep(self): self.app.history.keep = self.keep.value(); self._tell(self.app.save_setting("keep_recordings", self.keep.value()))
    def restyle(self): pass


class Window(QWidget):
    def __init__(self, app):
        super().__init__(objectName="window"); self.app = app; self.told = False; self.setAttribute(Qt.WA_StyledBackground); self.setWindowTitle("Koe"); self.setWindowIcon(look.app_icon()); self.resize(960, 680); self.setMinimumSize(800, 540)
        self.history, self.words, self.settings = HistoryPage(app), DictionaryPage(app), SettingsPage(app); self.pages, self.group, side = QStackedWidget(), QButtonGroup(self), QWidget(objectName="side"); side.setAttribute(Qt.WA_StyledBackground); side.setFixedWidth(188); self.nav = []
        menu = column(row(Logo(), None, margins=(4, 0, 0, 18)), gap=4, margins=(14, 22, 14, 18))
        for n, (name, icon, page) in enumerate((("話した文", "history", self.history), ("辞書", "book", self.words), ("設定", "settings", self.settings))):
            b = QPushButton("  " + name, objectName="nav", checkable=True); b.setFocusPolicy(Qt.TabFocus); b.setIconSize(QSize(16, 16)); b.setProperty("glyph", icon); b.clicked.connect(lambda _=0, n=n: self.go(n)); self.group.addButton(b); self.nav.append(b); menu.addWidget(b); page.setAttribute(Qt.WA_StyledBackground); self.pages.addWidget(page)
        self.state, self.key = label(""), label("", "sub"); menu.addStretch(1); menu.addLayout(column(self.state, self.key, gap=2, margins=(8, 0, 0, 0))); side.setLayout(menu); body = row(side, self.pages, gap=0); body.setStretch(1, 1); self.setLayout(body)
        self.history.teach.connect(self.teach); app.changed.connect(self.status); self.restyle()

    def go(self, n):
        if self.pages.currentWidget() is self.words and n != 1 and not self.words.leave(): self.nav[1].setChecked(True); return
        self.nav[n].setChecked(True); self.pages.setCurrentIndex(n); self.refresh()

    def refresh(self): {0: self.history.fill, 1: self.words.load, 2: self.settings.load}[self.pages.currentIndex()]()

    def open(self, n=None):
        self.go(self.pages.currentIndex() if n is None else n); self.showNormal() if self.isMinimized() else self.show(); self.raise_(); self.activateWindow(); self.pages.currentWidget().setFocus()

    def teach(self, wrong=""): self.open(1); self.words.start(wrong)

    def status(self):
        text, color = STATES[self.app.state]; self.state.setText(f"<span style='color:{look.colors()[color]}'>●</span>　{text}"); self.key.setText(pretty(self.app.config["hotkey"]))
        if self.isVisible() and self.pages.currentIndex() != 1 and self.app.state == "idle": self.refresh()

    def restyle(self):
        for b in self.nav: b.setIcon(look.glyph_icon(b.property("glyph"), look.colors()["accent"]))
        for i in range(3): self.pages.widget(i).restyle()
        self.status()

    def closeEvent(self, e):
        if not self.words.leave(): e.ignore(); return
        e.ignore(); self.hide()
        if not self.told: self.told = True; self.app.overlay.say("ok", "Koe はトレイで動いています", 2.2)
