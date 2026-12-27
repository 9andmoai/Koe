"""試験で使う見本と、画面の試験の用意。本物のキー・マイク・モデルは使わず、画面にも出さない。データは見本だけ。"""
import csv
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QSystemTrayIcon  # noqa: E402

from koe import app as koe_app, autostart, look  # noqa: E402
from koe.config import WORDS, Config  # noqa: E402
from koe.dictionary import COLUMNS  # noqa: E402
from koe.overlay import Overlay  # noqa: E402
from koe.window import Window  # noqa: E402

SAMPLES = [("今日の夕方までに、発表のスライドを直しておいてください。", 0, "09:12", {}), ("延べ床面積は、建築面積に階数を掛けて計算します。", 0, "10:03", {"chosen": [["回数", "階数"]]}),
           ("山田研のホームページの写真を入れ替えたい。", 0, "10:41", {"used": [["山田県", "山田研"]]}), ("エラーが出て動かないんだけど、原因を調べてもらえる？", 0, "13:20", {"result": "moved"}),
           ("新しいアプリについて考えていることを話します。キーを押して話すと、その場で文字になるのが基本で、辞書に登録した語は、いつも同じ字で出てほしい。あとからモデルを替えられることも大事です。", 1, "18:05", {}),
           ("", 1, "18:30", {"result": "error"}), ("会議の回数を、月に一度だけに減らしたい。", 3, "11:15", {})]

SAMPLE_WORDS = [*WORDS, ["山田研", "ヤマダケン", "山田県", "", "", "いつも", 1, 1], ["ハナセル", "ハナセル", "", "話せる", "アプリ", "いつも", 1, 1]]   # ハナセルは、珍しい名前の見本（架空のアプリ）


def write_words(home):
    with open(home / "dictionary.csv", "w", encoding="utf-8-sig", newline="") as f: w = csv.writer(f); w.writerow(COLUMNS); w.writerows(SAMPLE_WORDS)


class Engine:
    def __init__(self, *a): self.s = {"model": "models/Haas-629M-ja-v1.5-Q8_0.gguf", "options": {"transcript_mode": "intended"}}
    def start(self): pass
    def stop(self): pass


class Keys:
    taken = set()   # ほかのアプリが使っているキー
    def __init__(self, key, *a): self.key = key
    def begin(self): return self.key not in Keys.taken
    def stop(self): pass
    def join(self, *a): pass
    def watch_cancel(self, on): pass


def make(home, samples=True):
    q = QApplication.instance() or QApplication([]); q.setStyle("Fusion"); q.setStyleSheet(look.sheet()); q.setQuitOnLastWindowClosed(False)
    koe_app.create, koe_app.Hotkeys, QSystemTrayIcon.show = Engine, Keys, lambda self: None
    for cls in (Window, Overlay):
        if not hasattr(cls, "_real"): cls._real = cls.__init__; cls.__init__ = lambda self, *a, _r=cls._real, **k: (_r(self, *a, **k), self.setAttribute(Qt.WA_DontShowOnScreen))[0]
    autostart.is_on = lambda: make.auto; autostart.set_on = lambda on: setattr(make, "auto", on) or ""
    write_words(home); config = Config(home); config.data["context"] = "none"
    if samples:
        with open(home / "history.jsonl", "w", encoding="utf-8") as f:
            for text, ago, at, more in sorted(SAMPLES, key=lambda s: (-s[1], s[2])): f.write(json.dumps({"at": time.strftime("%Y-%m-%d ", time.localtime(time.time() - ago * 86400)) + at + ":00", "text": text, "result": "ok", **more}, ensure_ascii=False) + "\n")
    k = koe_app.Koe(config, None); k.open()
    for _ in range(40):
        q.processEvents(); time.sleep(.01)
        if k.state == "idle": break
    return q, k


make.auto = True
