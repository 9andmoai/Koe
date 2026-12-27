"""画面の下に出る小さな表示。操作は奪わず、クリックも下のアプリへ通す。"""
import math
import time

from PySide6.QtCore import QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import look

DISC = {"rec": look.RED, "work": look.MINT, "ok": look.MINT, "warn": look.AMBER}
EDGE, HIGH, BARS, WIDEST = 22, 52, 30, 430   # 影のための余白、高さ、波の本数、文の最大の幅


class Overlay(QWidget):
    def __init__(self, level):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.level, self.kind, self.text, self.bars, self.loud, self.began = level, "ok", "", [0.0] * BARS, 0.0, 0.0
        self.font_ = look.font(15, QFont.DemiBold)
        self.anim, self.hider = QTimer(self, interval=33, timeout=self._tick), QTimer(self, singleShot=True, timeout=self.leave)
        self.shown = 0.0; self.fade = QVariantAnimation(self, duration=150); self.fade.valueChanged.connect(self._fade); self.fade.finished.connect(self._faded)

    def say(self, kind, text="", seconds=0):
        """kind: rec（録音中。波と秒数だけ）/ work / ok / warn。文がなければ丸い印だけ。seconds が 0 なら、次の表示まで出し続ける。"""
        if kind == "rec" and self.kind != "rec": self.bars, self.loud, self.began = [0.0] * BARS, 0.0, time.monotonic()
        self.kind, self.text = kind, text; high = HIGH
        if kind == "rec": w = 54 + BARS * 6 + 10 + 40 + 16
        elif not text: w = HIGH
        else:
            m = QFontMetricsF(self.font_); full = m.horizontalAdvance(text); w = 54 + min(full + 2, WIDEST) + 24
            if full > WIDEST: high = int(m.boundingRect(QRectF(0, 0, WIDEST, 200), Qt.TextWordWrap | Qt.TextWrapAnywhere, text).height()) + 26
        area = (QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()).availableGeometry()
        w, h = int(min(w, area.width() - 40)) + EDGE * 2, high + EDGE * 2
        self.setGeometry(area.center().x() - w // 2, area.bottom() - h - 6, w, h)
        self.hider.stop()
        if kind in ("rec", "work"): self.anim.start()
        else: self.anim.stop()
        if seconds: self.hider.start(int(seconds * 1000))
        self._go(1.0); self.show(); self.update()

    def leave(self): self._go(0.0)

    def _go(self, to):
        self.fade.stop()
        if to == self.shown: self._fade(to); return
        self.fade.setStartValue(self.shown); self.fade.setEndValue(to); self.fade.start()

    def _fade(self, v): self.shown = v; self.setWindowOpacity(v); self.update()

    def _faded(self):
        if self.shown == 0: self.anim.stop(); self.kind = "ok"; self.hide()

    def _tick(self):
        if self.kind == "rec":
            v = self.level(); v = min(1.0, max(0.0, (20 * math.log10(v) + 46) / 40)) if v > 0 else 0.0   # 小さな声でも動きが見えるように
            self.loud += (v - self.loud) * (.6 if v > self.loud else .25); self.bars = self.bars[1:] + [self.loud]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.translate(0, (1 - self.shown) * 8)
        r = QRectF(self.rect()).adjusted(EDGE, EDGE, -EDGE, -EDGE); round_ = min(26, r.height() / 2); p.setPen(Qt.NoPen)
        for i in range(EDGE - 6, 0, -2): p.setBrush(QColor(0, 0, 0, 7)); p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 4), round_ + i, round_ + i)
        p.setBrush(QColor(look.INK)); p.setPen(QPen(QColor(255, 255, 255, 34), 1)); p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), round_, round_)
        d, mid, x = QRectF(r.x() + 10, r.center().y() - 16, 32, 32), r.center().y(), r.x() + 54; p.setPen(Qt.NoPen)
        if self.kind == "rec": p.setBrush(QColor(234, 74, 92, 80)); g = self.loud * 5; p.drawEllipse(d.adjusted(-g, -g, g, g))
        p.setBrush(QColor(DISC[self.kind])); p.drawEllipse(d)
        if self.kind == "rec": self._recording(p, r, d, x, mid); return
        if self.kind == "work": t = time.monotonic() * 8; self._voice(p, d, look.INK, [.55 + .45 * math.sin(t - i * 1.1) for i in range(3)])
        else:
            p.setPen(QPen(QColor(look.INK), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); c = d.center()
            if self.kind == "ok": p.drawPolyline([c.__class__(c.x() - 6, c.y() + .5), c.__class__(c.x() - 1.8, c.y() + 4.7), c.__class__(c.x() + 6.4, c.y() - 4.4)])
            else: p.drawLine(c.__class__(c.x(), c.y() - 7), c.__class__(c.x(), c.y() + 1.5)); p.drawPoint(c.__class__(c.x(), c.y() + 6.8))
        p.setPen(QColor(look.PAPER)); p.setFont(self.font_); p.drawText(QRectF(x, r.y(), r.right() - x - 20, r.height()), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap | Qt.TextWrapAnywhere, self.text)

    def _voice(self, p, d, color, heights):
        """ロゴの右半分（3本の棒と点）。声に合わせて棒が伸び縮みする。"""
        c = d.center(); p.setPen(Qt.NoPen); p.setBrush(QColor(color))
        for x, h in zip((-9.5, -4, 1.5), heights): h = 3 + h * 13; p.drawRoundedRect(QRectF(c.x() + x, c.y() - h / 2, 3, h), 1.5, 1.5)
        p.drawEllipse(QRectF(c.x() + 6.8, c.y() - 2, 4, 4))

    def _recording(self, p, r, d, x, mid):
        v = self.loud; self._voice(p, d, look.PAPER, [.1 + v * .7, .15 + v * .9, .2 + v * 1.1])   # 声に合わせて棒が伸びる
        for i, b in enumerate(self.bars):   # 右が今の声。古いほど薄くなる
            c = QColor(look.MINT); c.setAlphaF(.22 + .78 * i / BARS); h = 3 + b * 27; p.setBrush(c); p.drawRoundedRect(QRectF(x + i * 6, mid - h / 2, 3, h), 1.5, 1.5)
        x += BARS * 6 + 10; s = int(time.monotonic() - self.began); row = lambda x, w: QRectF(x, r.y(), w, r.height())
        p.setPen(QColor(look.PAPER)); p.setFont(self.font_); p.drawText(row(x, 40), Qt.AlignVCenter | Qt.AlignLeft, f"{s // 60}:{s % 60:02d}")
