import csv
import tomllib

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from ui import Keys, make

from koe.dictionary import check, parse


@pytest.fixture
def koe(tmp_path):
    q, k = make(tmp_path); yield k
    k.window.words.before = None; k.window.hide(); k.window.deleteLater(); k.overlay.hide(); q.processEvents()


def words(k):
    with open(k.config.dictionary, encoding="utf-8-sig", newline="") as f: return {r["word"]: r for r in csv.DictReader(f)}


def test_add_edit_remove(koe):
    w = koe.window; w.teach("都市頃"); d = w.words; n = len(words(koe))
    assert w.pages.currentIndex() == 1 and d.wrong.text() == "都市頃" and d.drop.isHidden()
    QTest.keyClicks(d.word, "Koe"); d.readings.setText("コエ、こえ"); d.confuse.setText("声"); QTest.mouseClick(d.save, Qt.LeftButton)
    assert "1文字" in d.note.text() and len(words(koe)) == n
    d.confuse.setText(""); QTest.mouseClick(d.save, Qt.LeftButton); r = words(koe)["Koe"]
    assert (r["readings"], r["wrong"], r["set"], r["hint"], r["enabled"]) == ("コエ|こえ", "都市頃", "いつも", "1", "1") and len(words(koe)) == n + 1
    assert koe.words.replace("都市頃") == ("Koe", [["都市頃", "Koe"]])   # 保存したら、すぐ効く
    d.on.setChecked(False); d.store(); assert words(koe)["Koe"]["enabled"] == "0" and koe.words.replace("都市頃")[0] == "都市頃"
    d.remove(); assert "Koe" not in words(koe) and not d.undo.isHidden()
    d.restore(); assert words(koe)["Koe"]["wrong"] == "都市頃" and not parse(koe.config.dictionary)[1]


def test_keeps_other_rows(koe):
    before = words(koe); d = koe.window.words; d.load(); d.show_row(next(i for i, r in enumerate(d.rows) if r["word"] == "ハナセル")); assert d.like.text() == "アプリ" and not d.extra.isHidden()
    d.readings.setText("ハナセル、ハナセール"); d.store(); after = words(koe); assert after.pop("ハナセル")["readings"] == "ハナセル|ハナセール"; before.pop("ハナセル"); assert after == before


def test_check():
    r = lambda word, wrong="", confuse="", enabled="1": dict(word=word, readings="", wrong=wrong, confuse=confuse, enabled=enabled)
    assert check(r("山田研", "山田県"), []) == "" and check(r(""), []) and check(r("a=b"), []) and check(r("階数", "", "階数"), []) and check(r("階数", "回数", "回数"), [])
    assert "もう登録" in check(r("ＣＬＡＵＤＥ"), [r("Claude")]) and "山田研" in check(r("山田会", "山田県"), [r("山田研", "山田県")]) and not check(r("山田会", "山田県"), [r("山田研", "山田県", enabled="0")])


def test_history(koe):
    h = koe.window.history; assert h.box.count() == 11   # 日付3・文7・余白1
    h.search.setText("階数"); h.fill(); assert h.box.count() == 3
    h.search.setText("ない語"); h.fill(); assert h.box.count() == 2


def test_settings(koe):
    s, path = koe.window.settings, koe.config.home / "config.toml"; old = path.read_text(encoding="utf-8"); read = lambda: tomllib.loads(path.read_text(encoding="utf-8"))
    Keys.taken = {"ctrl+alt+j"}; s._key("ctrl+alt+j"); assert "ほかのアプリ" in s.note.text() and koe.keys.key == koe.config["hotkey"] == "ctrl+space"
    s._key("ctrl+shift+k"); assert read()["hotkey"] == koe.keys.key == "ctrl+shift+k" and s.key.text() == "Ctrl + Shift + K" and s.note.isHidden()
    s.tidy.click(); assert read()["engines"]["haas"]["options"]["transcript_mode"] == koe.engine.s["options"]["transcript_mode"] == "verbatim"
    s.keep.setValue(0); s._keep(); assert read()["keep_recordings"] == 0 == koe.history.keep
    new = path.read_text(encoding="utf-8"); assert [a for a, b in zip(old.splitlines(), new.splitlines(), strict=True) if a != b] == [l for l in old.splitlines() if l.startswith(("hotkey", "keep_rec", "options"))]
    assert new.count("#") == old.count("#"); Keys.taken = set()


def test_picking_key(koe):
    b = koe.window.settings.key; koe.window.go(2); QTest.mouseClick(b, Qt.LeftButton); assert b.on and koe.keys is None
    b._listen(False); assert koe.keys.key == "ctrl+space"
    def key(kind, qt, vk, mods=Qt.ControlModifier, again=False): QApplication.sendEvent(b, QKeyEvent(kind, qt, mods, 0, vk, 0, "", again))
    QTest.mouseClick(b, Qt.LeftButton); key(QEvent.KeyPress, Qt.Key_Control, 0x11); key(QEvent.KeyPress, Qt.Key_K, 0x4B); key(QEvent.KeyRelease, Qt.Key_K, 0x4B, again=True)
    assert b.on and koe.keys is None and b.text() == "Ctrl + K"   # 押している間は、まだ登録しない
    key(QEvent.KeyRelease, Qt.Key_K, 0x4B); assert not b.on and koe.keys.key == koe.config["hotkey"] == "ctrl+k" and b.text() == "Ctrl + K"


def test_close_keeps_running(koe):
    koe.window.close(); assert not koe.window.isVisible() and koe.state == "idle"; koe.open(); assert koe.window.isVisible()
