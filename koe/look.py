"""見た目の決まりごと。色・文字・ロゴ・部品の形は、すべてここから使う。"""
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton

ASSETS = Path(__file__).parent / "assets"
LIGHT = dict(bg="#f5f7f6", side="#ebefed", surface="#ffffff", ink="#13161a", sub="#566066", line="#dce2df", accent="#0a7350", main="#13161a", on="#ffffff", soft="#d8f3e6", hover="#eef2f0", rec="#c62f41", warn="#875600", warnsoft="#fcf0d8", dot="#23b884")
DARK = dict(bg="#15181c", side="#0f1114", surface="#1d2125", ink="#f0f3f2", sub="#a2acab", line="#31373c", accent="#7fe7b8", main="#7fe7b8", on="#0f1a16", soft="#20392f", hover="#272c31", rec="#ff7a85", warn="#efbd62", warnsoft="#3a301c", dot="#7fe7b8")
# 画面の下の表示・アイコン・トレイは、明るい画面でも暗い画面でも同じ色。黒とミントがこのアプリの色
INK, PAPER, MINT, RED, AMBER, GRAY = "#13161a", "#ffffff", "#7fe7b8", "#ea4a5c", "#f0b34c", "#6d767c"
TEXT, FLUENT = "Yu Gothic UI", ["Segoe Fluent Icons", "Segoe MDL2 Assets"]
GLYPH = dict(copy="\ue8c8", play="\ue768", add="\ue710", search="\ue721", delete="\ue74d", settings="\ue713", history="\ue81c", book="\ue82d", check="\ue73e", folder="\ue8b7", undo="\ue7a7")


def dark(): return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
def colors(): return DARK if dark() else LIGHT


def font(size, weight=QFont.Normal): f = QFont(TEXT); f.setPixelSize(size); f.setWeight(weight); return f
def symbols(size): f = QFont(); f.setFamilies(FLUENT); f.setPixelSize(size); return f


def draw_logo(p, box, k=PAPER, voice=MINT):
    """ロゴ。白い K と、声の3本の棒と、最後の点（koe. の点）。数字は元の絵の位置。"""
    p.save(); p.translate(box.center()); z = box.width() / 272; p.scale(z, z); p.translate(-225, -202); p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(k), 27, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for a, b, c, d in ((103, 125.5, 103, 278.5), (198, 128.5, 112, 209), (112, 210, 196, 280)): p.drawLine(QPointF(a, b), QPointF(c, d))
    p.setPen(QPen(QColor(voice), 20.5, Qt.SolidLine, Qt.RoundCap))
    for x, h in ((229, 10.5), (265.5, 31), (303, 48)): p.drawLine(QPointF(x, 202 - h), QPointF(x, 202 + h))
    p.setPen(Qt.NoPen); p.setBrush(QColor(voice)); p.drawEllipse(QPointF(346.5, 202), 15, 15); p.restore()


# 小さい大きさ用。棒を減らし、線を太くする。(K の線, 棒 (x, 上, 下), 点 (x, y, 半径), K の太さ, 棒の太さ)。目盛りは16か24
TINY = {16: (((3.5, 4.4, 3.5, 11.6), (7.9, 4.4, 4.2, 8.1), (4.6, 7.8, 8.1, 11.6)), ((11, 5, 11),), (13.9, 8, 1.15), 2, 1.9),
        24: (((5, 6.4, 5, 17.6), (11.4, 6.4, 5.8, 12.2), (6.2, 11.8, 11.5, 17.6)), ((14.6, 10.4, 13.6), (17.6, 7.6, 16.4)), (20.7, 12, 1.4), 2.6, 1.9)}


def _tiny(p, size, k, voice):
    unit = 16 if size < 20 else 24; lines, bars, dot, thick, thin = TINY[unit]; p.save(); p.scale(size / unit, size / unit)
    p.setPen(QPen(QColor(k), thick, Qt.SolidLine, Qt.RoundCap))
    for a, b, c, d in lines: p.drawLine(QPointF(a, b), QPointF(c, d))
    p.setPen(QPen(QColor(voice), thin, Qt.SolidLine, Qt.RoundCap))
    for x, a, b in bars: p.drawLine(QPointF(x, a), QPointF(x, b))
    p.setPen(Qt.NoPen); p.setBrush(QColor(voice)); p.drawEllipse(QPointF(dot[0], dot[1]), dot[2], dot[2]); p.restore()


def draw_word(p, box, ink, dot):
    """ロゴと同じ丸い線で書いた「koe.」。縦横は 246 : 110。"""
    p.save(); p.translate(box.topLeft()); z = box.width() / 246; p.scale(z, z); p.translate(4, 5); p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(ink), 17, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for a, b, c, d in ((6, 4, 6, 92), (46, 36, 10, 68), (20, 60, 49, 92)): p.drawLine(QPointF(a, b), QPointF(c, d))
    p.drawEllipse(QPointF(99, 64), 28, 28); e = QPainterPath(QPointF(157, 64)); e.lineTo(208, 64); e.arcTo(QRectF(152, 36, 56, 56), 0, 312); p.drawPath(e)
    p.setPen(Qt.NoPen); p.setBrush(QColor(dot)); p.drawEllipse(QPointF(231, 90), 10, 10); p.restore()


def tile(size, fill=INK):
    """角の丸い四角に入れたロゴ。色の付いた地のときは、ロゴを1色にする。"""
    m = QPixmap(size, size); m.fill(Qt.transparent); p = QPainter(m); p.setRenderHint(QPainter.Antialiasing); r = QRectF(0, 0, size, size)
    p.setPen(Qt.NoPen); p.setBrush(QColor(fill)); p.drawRoundedRect(r, size * .22, size * .22)
    if fill == INK: w = max(1, size / 160); p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(255, 255, 255, 46), w)); p.drawRoundedRect(r.adjusted(w / 2, w / 2, -w / 2, -w / 2), size * .21, size * .21)   # 黒いタスクバーでも形が分かるように
    one = INK if fill in (MINT, AMBER) else PAPER; ink, voice = one, MINT if fill == INK else one
    if size < 40: _tiny(p, size, ink, voice)
    else: e = size * .16; draw_logo(p, r.adjusted(e, e, -e, -e), ink, voice)
    p.end(); return m


def tray_icon(fill=INK):
    out = QIcon()
    for s in (16, 20, 24, 32, 40, 48, 64): out.addPixmap(tile(s, fill))
    return out


def save_ico(path):
    """アプリのアイコンを作り直す。大きさごとの絵を1つのファイルにまとめる。"""
    import struct
    from PySide6.QtCore import QBuffer, QByteArray
    pics = []
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256): a = QByteArray(); b = QBuffer(a); b.open(QBuffer.WriteOnly); tile(size).save(b, "PNG"); pics.append((size, a.data()))
    at = 6 + 16 * len(pics); head = struct.pack("<HHH", 0, 1, len(pics)); body = b""
    for size, d in pics: head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(d), at + len(body)); body += d
    Path(path).write_bytes(head + body)


def app_icon(): f = ASSETS / "koe.ico"; return QIcon(str(f)) if f.exists() else tray_icon()


def glyph_icon(name, color, size=16):
    m = QPixmap(size * 3, size * 3); m.fill(Qt.transparent); p = QPainter(m); p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(symbols(size * 3)); p.setPen(QColor(color)); p.drawText(m.rect(), Qt.AlignCenter, GLYPH[name]); p.end(); m.setDevicePixelRatio(3); return QIcon(m)


class Switch(QAbstractButton):
    """入 / 切。"""
    def __init__(self, name, on=False):
        super().__init__(); self.setCheckable(True); self.setChecked(on); self.setAccessibleName(name); self.setFixedSize(46, 28); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.StrongFocus)
        self.at = float(on); self.move_ = QVariantAnimation(self, duration=120); self.move_.valueChanged.connect(self._to); self.toggled.connect(self._go)

    def _to(self, v): self.at = v; self.update()

    def _go(self, on): self.move_.stop(); self.move_.setStartValue(self.at); self.move_.setEndValue(float(on)); self.move_.start()

    def paintEvent(self, _):
        c, p = colors(), QPainter(self); p.setRenderHint(QPainter.Antialiasing); r = QRectF(3, 4, 40, 20)
        if self.hasFocus(): p.setPen(QPen(QColor(c["accent"]), 1.5)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 12, 12)
        on = self.isChecked(); p.setPen(Qt.NoPen if on else QPen(QColor(c["sub"]), 1.4)); p.setBrush(QColor(c["accent"]) if on else QColor(c["surface"])); p.drawRoundedRect(r, 10, 10)
        p.setPen(Qt.NoPen); p.setBrush(QColor(c["on"] if on else c["sub"])); p.drawEllipse(QPointF(13 + self.at * 20, 14), 6, 6)

    def event(self, e):
        if e.type() in (QEvent.FocusIn, QEvent.FocusOut): self.update()
        return super().event(e)


def sheet():
    c = colors()
    return """
* { font-family: "%(font)s"; font-size: 14px; color: %(ink)s; outline: 0; }
#window, #page, #list { background: %(bg)s; }  #fields { background: transparent; }  #side { background: %(side)s; }
#title { font-size: 22px; font-weight: 600; }  #name { font-size: 18px; font-weight: 600; }
#day { color: %(sub)s; font-weight: 600; font-size: 13px; }  #sub, #time { color: %(sub)s; font-size: 13px; }  #field { font-weight: 600; font-size: 13px; }
#card { background: %(surface)s; border: 1px solid %(line)s; border-radius: 10px; }  #said { font-size: 15px; }
#chip { background: %(soft)s; color: %(accent)s; border-radius: 6px; padding: 2px 8px; font-size: 12px; }
#warnchip { background: %(warnsoft)s; color: %(warn)s; border-radius: 6px; padding: 2px 8px; font-size: 12px; }
#error { color: %(rec)s; font-size: 13px; }  #done { color: %(accent)s; font-size: 13px; }
QPushButton { background: %(surface)s; border: 1px solid %(line)s; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { background: %(hover)s; }  QPushButton:focus { border: 1px solid %(accent)s; }  QPushButton:disabled { color: %(sub)s; }
QPushButton#main { background: %(main)s; color: %(on)s; border: 1px solid %(main)s; font-weight: 600; }
QPushButton#main:disabled { background: %(line)s; border-color: %(line)s; color: %(sub)s; }
QPushButton#nav { background: transparent; border: 1px solid transparent; text-align: left; padding: 9px 12px; }
QPushButton#nav:hover { background: %(hover)s; }  QPushButton#nav:checked { background: %(surface)s; font-weight: 600; }  QPushButton#nav:focus { border-color: %(accent)s; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px; }
QToolButton:hover { background: %(hover)s; }  QToolButton:focus { border-color: %(accent)s; }
QLineEdit, QSpinBox { background: %(surface)s; border: 1px solid %(line)s; border-radius: 8px; padding: 7px 10px; selection-background-color: %(accent)s; selection-color: %(on)s; }
QLineEdit:focus, QSpinBox:focus { border: 1px solid %(accent)s; }
QLabel { background: transparent; selection-background-color: %(accent)s; selection-color: %(on)s; }
QScrollArea, QListWidget { background: transparent; border: 0; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }  QScrollBar::handle:vertical { background: %(line)s; border-radius: 3px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: %(sub)s; }  QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: transparent; height: 0; }
QMenu { background: %(surface)s; border: 1px solid %(line)s; padding: 6px; }  QMenu::item { padding: 7px 22px 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: %(soft)s; }  QMenu::item:disabled { color: %(sub)s; }  QMenu::separator { height: 1px; background: %(line)s; margin: 6px 8px; }
QToolTip { background: %(surface)s; color: %(ink)s; border: 1px solid %(line)s; padding: 4px 8px; }
""" % dict(c, font=TEXT)
