"""キーの監視。押したことは RegisterHotKey で受け取り、離したことは押している間だけキーの状態を見て知る。
全部のキーを横取りするフックは使わない（Python の処理が遅れると、PC 全体のキー入力が遅れるため）。"""
import threading
import time

from . import win

MODS = {"alt": (1, (0x12,)), "ctrl": (2, (0x11,)), "shift": (4, (0x10,)), "win": (8, (0x5B, 0x5C))}
KEYS = {"space": 0x20, "tab": 0x09, "enter": 0x0D, "insert": 0x2D, "pause": 0x13, "capslock": 0x14,
        **{f"f{n}": 0x6F + n for n in range(1, 25)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
WM_HOTKEY, WM_APP, NOREPEAT, ESC = 0x0312, 0x8000, 0x4000, 0x1B


def parse(text):
    """「ctrl+alt+space」を (修飾キー, キー) にする。"""
    mod, vk = 0, None
    for p in text.lower().replace(" ", "").split("+"):
        if p in MODS: mod |= MODS[p][0]
        elif p in KEYS and vk is None: vk = KEYS[p]
        else: raise ValueError(f"キーの指定が読めません: {text}")
    if vk is None: raise ValueError(f"キーの指定が読めません: {text}")
    return mod, vk


class Hotkeys(threading.Thread):
    """on_press / on_release(押していた秒数) / on_cancel を、このスレッドから呼ぶ。"""

    def __init__(self, hotkey, on_press, on_release, on_cancel):
        super().__init__(daemon=True, name="hotkeys")
        self.mod, self.vk = parse(hotkey)
        self.on_press, self.on_release, self.on_cancel = on_press, on_release, on_cancel
        self.tid, self.error, self.ready = 0, None, threading.Event()

    def begin(self):
        """監視を始める。ほかのアプリが同じキーを使っていたら False。"""
        self.start(); self.ready.wait(3)
        return self.error is None

    def watch_cancel(self, on):
        """Esc を取り消しに使うのは、録音中などの間だけ。"""
        win.u32.PostThreadMessageW(self.tid, WM_APP, int(on), 0)

    def stop(self): win.u32.PostThreadMessageW(self.tid, 0x0012, 0, 0)

    def run(self):
        self.tid = win.k32.GetCurrentThreadId()
        win.pump(0)  # メッセージの受け口を作る
        if not win.u32.RegisterHotKey(None, 1, self.mod | NOREPEAT, self.vk): self.error = "used"
        self.ready.set()
        if self.error: return
        down_at, esc = None, False
        while True:
            for msg, w, _ in win.pump(15 if down_at else 1000):
                if msg == 0x0012:
                    win.u32.UnregisterHotKey(None, 1)
                    if esc: win.u32.UnregisterHotKey(None, 2)
                    return
                if msg == WM_HOTKEY and w == 1: down_at = time.monotonic(); self.on_press()
                elif msg == WM_HOTKEY and w == 2: self.on_cancel()
                elif msg == WM_APP and bool(w) != esc:
                    if w: esc = bool(win.u32.RegisterHotKey(None, 2, NOREPEAT, ESC))
                    else: win.u32.UnregisterHotKey(None, 2); esc = False
            if down_at and not win.key_down(self.vk):
                held, down_at = time.monotonic() - down_at, None
                self.on_release(held)
