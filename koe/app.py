"""全体のつなぎ。キー → 録音 → 認識 → 辞書 → 貼り付け。"""
import argparse
import ctypes
import sys
import threading
import time
import traceback

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import look, paste, win
from .audio import FileMicrophone, Microphone, split
from .config import Config
from .context import Context, timed
from .dictionary import Dictionary
from .engines import EngineError, create
from .history import History, to_wav
from .hotkeys import Hotkeys
from .overlay import Overlay
from .window import Window, pretty

MESSAGES = {"moved": "入力先が変わったので貼っていません。トレイの Koe からコピーできます", "unread": "このアプリには貼れませんでした。トレイの Koe からコピーできます",
            "busy": "今は貼れませんでした。トレイの Koe からコピーできます", "keep": "クリップボードの中身を守るため貼っていません。トレイの Koe からコピーできます"}


TRAY = {"starting": look.GRAY, "idle": look.INK, "recording": look.RED, "working": look.MINT, "broken": look.AMBER}


class Koe(QObject):
    pressed, released, cancelled = Signal(), Signal(float), Signal()
    engine_ready, finished = Signal(str), Signal(int, str, str)
    changed, wanted = Signal(), Signal()   # 状態が変わった / 画面を出してほしい

    def __init__(self, config, mic):
        super().__init__()
        self.config, self.mic = config, mic
        self.state, self.job, self.toggled, self.target, self.began = "starting", 0, False, None, 0.0
        self.sets = set()
        self.words, self.history = Dictionary(config.dictionary), History(config.home, config["keep_recordings"])
        self.name, settings = config.engine()
        self.over = settings.get("split_over_seconds", 25)
        self.engine, self.context = create(self.name, settings, config.home), Context(config, log)
        self.overlay = Overlay(lambda: self.mic.level)
        self.icons = {k: look.tray_icon(c) for k, c in TRAY.items()}; self.window = None
        self.tray = QSystemTrayIcon(self.icons["starting"]); self.menu = QMenu(); self.menu.aboutToShow.connect(self.fill_menu)
        self.tray.setContextMenu(self.menu); self.tray.setToolTip("Koe 準備中"); self.fill_menu(); self.tray.show()
        self.tray.activated.connect(lambda why: self.open() if why in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None); self.wanted.connect(self.open)
        self.limit = QTimer(self, singleShot=True, timeout=self.stop_recording)
        self.pressed.connect(self.on_press); self.released.connect(self.on_release); self.cancelled.connect(self.on_cancel)
        self.engine_ready.connect(self.on_ready); self.finished.connect(self.on_finished)
        self.keys = self._keys(config["hotkey"])
        if not self.keys: self.overlay.say("warn", f"{pretty(config['hotkey'])} はほかのアプリが使っています。設定でキーを変えてください", 8); QTimer.singleShot(0, lambda: self.open(2))
        else: self.overlay.say("work", "Koe を準備しています（初回だけ30秒ほど）")
        threading.Thread(target=self._start_engine, daemon=True).start()

    # --- 起動 ---
    def _start_engine(self):
        try: self.engine.start(); self.engine_ready.emit("")
        except Exception as e: self.engine_ready.emit(str(e) or repr(e)); return
        self.context.start(); self.changed.emit(); log("context " + (self.context.error or ("ready" if self.context.model else "off")))

    def on_ready(self, error):
        if error: self.turn("broken"); self.overlay.say("warn", error[:90], 10); log(error); return
        self.turn("idle"); log("ready")
        if self.keys: self.overlay.say("ok", f"{pretty(self.config['hotkey'])} で話せます", 2.5)

    def turn(self, state):
        """状態を変え、トレイと画面にも出す。"""
        self.state = state; self.tray.setIcon(self.icons[state]); self.changed.emit()
        self.tray.setToolTip({"starting": "Koe 準備中", "broken": "Koe 使えません"}.get(state) or f"Koe（{pretty(self.config['hotkey'])}）")

    # --- 画面と設定 ---
    def open(self, page=None):
        if not self.window: self.window = Window(self)
        self.window.open(page)

    def teach(self): self.open(1); self.window.words.start()

    def restyle(self):
        """Windows の明るい・暗いが変わったとき。"""
        QApplication.instance().setStyleSheet(look.sheet())
        if self.window: self.window.restyle()

    def _keys(self, key):
        k = Hotkeys(key, self.pressed.emit, self.released.emit, self.cancelled.emit); return k if k.begin() else None

    def pause_keys(self, on):
        """設定でキーを選んでいる間は、話すキーを止める。"""
        if on and self.keys: self.keys.stop(); self.keys.join(2); self.keys = None
        elif not on and not self.keys: self.keys = self._keys(self.config["hotkey"])

    def set_hotkey(self, key):
        """話すキーを変える。だめなら理由を返し、元のキーに戻す。"""
        if self.state not in ("idle", "starting", "broken"): return "話し終わってから変えてください"
        old = self.config["hotkey"]; self.pause_keys(True); self.keys = self._keys(key)
        if not self.keys: self.keys = self._keys(old); return f"{pretty(key)} はほかのアプリが使っています。別のキーを選んでください"
        if why := self.save_setting("hotkey", key): self.pause_keys(True); self.keys = self._keys(old); return why
        self.turn(self.state); return ""

    def save_setting(self, key, value, inside=""):
        try: self.config.save(key, value, inside); return ""
        except (OSError, ValueError) as e: log(repr(e)); return f"設定を保存できませんでした: {e}"

    def set_tidy(self, on):
        mode = "intended" if on else "verbatim"; self.engine.s.setdefault("options", {})["transcript_mode"] = mode
        return self.save_setting("transcript_mode", mode, f"engines.{self.name}")

    # --- 操作 ---
    def on_press(self):
        if self.state == "recording": self.stop_recording(); return
        if self.state == "starting": self.overlay.say("work", "まだ準備中です", 2); return
        if self.state == "broken": self.overlay.say("warn", "認識エンジンが動いていません。Koe を起動し直してください", 5); return
        if self.state != "idle": return
        self.target = paste.current_target()
        try: self.mic.start()
        except Exception as e: self.overlay.say("warn", f"マイクを使えません: {e}"[:90], 5); log(repr(e)); return
        self.toggled, self.began = False, time.monotonic(); self.turn("recording")
        self.keys.watch_cancel(True); self.limit.start(int(self.config["max_minutes"] * 60000))
        self.overlay.say("rec")

    def on_release(self, held):
        if self.state != "recording": return
        if not self.toggled and held >= self.config["hold_seconds"]: self.stop_recording()
        else: self.toggled = True

    def on_cancel(self):
        if self.state == "recording": self.limit.stop(); self.mic.stop()
        elif self.state != "working": return
        self.job += 1; self.idle(); self.overlay.say("warn", "取り消しました", 1.2)

    def stop_recording(self):
        if self.state != "recording": return
        self.limit.stop(); pcm = self.mic.stop(); self.turn("working"); self.job += 1
        self.overlay.say("work")
        self.words.reload()
        for n in self.words.notes: log("辞書: " + n)
        threading.Thread(target=self._work, args=(self.job, pcm, self.target, set(self.sets), time.monotonic()), daemon=True).start()

    def idle(self):
        self.turn("idle")
        if self.keys: self.keys.watch_cancel(False)

    # --- 認識と貼り付け（別スレッド） ---
    def _recognize(self, pcm, hints):
        wav = to_wav(pcm)
        try: return self.engine.transcribe(wav, hints)
        except EngineError as e:
            log(str(e))
            if not e.retry: raise
            self.engine.start(); return self.engine.transcribe(wav, hints)

    def _work(self, job, pcm, target, sets, stopped):
        record = {"model": self.name, "seconds": round(len(pcm) / 32000, 1)}
        gone = lambda: self.job != job
        try:
            if len(pcm) < 32000 * 0.25: self.finished.emit(job, "empty", ""); return
            record["audio"] = self.history.save_audio(pcm)
            hints = self.words.hints(sets)
            parts = [self._recognize(p, hints) for p in split(pcm, self.over)]
            raw = "".join(r.text for r in parts)
            text, used = self.words.replace(raw, sets)
            (text, chosen), context_ms = timed(self.context.fix, text, self.words.confusions(text, sets), self.words.like())
            record.update(raw=raw, text=text, used=used, chosen=chosen, context_ms=context_ms, asr_ms=sum(r.elapsed_ms for r in parts))
            read_at = None
            if gone(): result = "cancelled"
            elif not text: result = "empty"
            elif not all(r.complete for r in parts): result = "cut"
            else: result, read_at = paste.paste(text, target, gone)
            record.update(result=result, total_ms=int(((read_at or time.monotonic()) - stopped) * 1000)); self.history.add(**record)
            self.finished.emit(job, result, text)
        except Exception as e:
            log(traceback.format_exc()); self.history.add(**record, text="", result="error", error=str(e)); self.finished.emit(job, "error", str(e))

    def on_finished(self, job, result, text):
        if job != self.job or self.state != "working": return
        self.idle()
        if result == "ok": self.overlay.leave()   # 入った文は目の前に出るので、知らせない
        elif result == "empty": self.overlay.say("warn", "声が入っていませんでした", 1.8)
        elif result == "cut": self.overlay.say("warn", "文が途中で切れました。トレイの Koe からコピーできます", 5)
        elif result == "error": self.overlay.say("warn", "文字にできませんでした。録音は残っています", 5)
        else: self.overlay.say("warn", MESSAGES.get(result, result), 5)

    # --- トレイ ---
    def fill_menu(self):
        m = self.menu; m.clear()
        def add(menu, label, f=None, check=None):
            a = QAction(label.replace("&", "&&"), menu)
            if check is not None: a.setCheckable(True); a.setChecked(check)
            if f: a.triggered.connect(f)
            else: a.setEnabled(False)
            menu.addAction(a)
        self.words.reload(); recent = self.history.recent(5)
        add(m, "Koe を開く", lambda: self.open()); add(m, "辞書に語を足す", self.teach); m.addSeparator()
        add(m, "最近の文（押すとコピー）" if recent else "まだ何も話していません")
        for r in recent: add(m, (r["text"][:36] + ("…" if len(r["text"]) > 36 else "")), lambda _=0, t=r["text"]: self.copy(t))
        m.addSeparator()
        if self.words.sets:
            add(m, "場面")
            for s in self.words.sets: add(m, s, lambda on, s=s: (self.sets.add if on else self.sets.discard)(s), s in self.sets)
            m.addSeparator()
        if self.words.notes: add(m, f"⚠ 辞書の注意 {len(self.words.notes)} 件", lambda: self.overlay.say("warn", self.words.notes[0][:90], 6))
        if self.context.error: add(m, "⚠ 文脈で語を選ぶ機能が動いていません", lambda: self.overlay.say("warn", self.context.error[:90], 6))
        add(m, "設定", lambda: self.open(2)); add(m, "終了", QApplication.quit)

    def copy(self, text): self.overlay.say("ok", "コピーしました" if paste.set_text(text) else "コピーできませんでした", 1.5)

    def close(self):
        if self.keys: self.keys.stop()
        self.engine.stop(); self.tray.hide()


LOG = None


def log(text):
    line = time.strftime("%m-%d %H:%M:%S ") + text
    if sys.stderr: print(line, file=sys.stderr, flush=True)
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")


def main():
    global LOG
    ap = argparse.ArgumentParser(); ap.add_argument("--mic-file", help="試験用: マイクの代わりに使う WAV かフォルダ")
    ap.add_argument("--quiet", action="store_true", help="画面を出さず、トレイだけで始める（自動起動用）")
    args = ap.parse_args()
    config = Config(); LOG = config.home / "koe.log"
    if LOG.exists() and LOG.stat().st_size > 500_000: LOG.replace(LOG.with_suffix(".old.log"))
    sys.excepthook = lambda *e: log("".join(traceback.format_exception(*e)))   # 画面のない起動でも、失敗を記録に残す
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Koe")   # タスクバーで Python ではなく Koe として出す
    app = QApplication(sys.argv[:1]); app.setQuitOnLastWindowClosed(False); app.setStyle("Fusion"); app.setStyleSheet(look.sheet()); app.setWindowIcon(look.app_icon())
    name = f"Koe-{str(config.home).lower().replace(chr(92), '/')}"; call = win.k32.CreateEventW(None, False, False, name + "-open"); mutex = win.k32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == 183: win.k32.SetEvent(call); print("Koe はもう動いているので、その画面を出します", file=sys.stderr); return 1
    try: koe = Koe(config, FileMicrophone(args.mic_file) if args.mic_file else Microphone())
    except (EngineError, ValueError) as e:
        log(str(e)); o = Overlay(lambda: 0); o.say("warn", str(e)[:90], 8); QTimer.singleShot(8200, app.quit); app.exec(); return 1
    app.aboutToQuit.connect(koe.close); app.styleHints().colorSchemeChanged.connect(lambda _: koe.restyle())
    def listen():
        while win.k32.WaitForSingleObject(call, 0xFFFFFFFF) == 0: koe.wanted.emit()
    threading.Thread(target=listen, daemon=True, name="open").start()
    if not args.quiet: koe.open()
    code = app.exec(); del mutex
    return code
