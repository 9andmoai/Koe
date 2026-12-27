"""文字の貼り付け。クリップボードを借りて Ctrl+V を送り、相手が読んだのを確かめてから元に戻す。

文字は「求められたら渡す」形で置く。相手が貼り付けると、このスレッドに WM_RENDERFORMAT が届くので、
本当に読まれたかが分かる（この考え方は Handy の公開ソースを参考にした）。

クリップボードが変わるたびに読みに来るアプリ（QGIS など）もある。Ctrl+V を送る前に読みに来たものは
貼り付け相手ではないので、中身を渡さずに待つ。渡すと、相手が読む前に「読まれた」と思い、元に戻してしまう。"""
import ctypes as C
import time
from dataclasses import dataclass

from . import win
from .win import k32, u32

CF_UNICODETEXT = 13
WM_RENDERFORMAT, WM_RENDERALLFORMATS, WM_DESTROYCLIPBOARD = 0x0305, 0x0306, 0x0307
SKIP = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}         # そのまま写せない形式。同じ中身の別の形式が一緒に入っている
SKIP_NAMES = {"DataObject", "Ole Private Data"}      # コピー元のアプリの内部用
LIMIT = 64 * 1024 * 1024


@dataclass(frozen=True)
class Target:
    window: int
    pid: int
    focus: int


def current_target():
    """今、文字を入れようとしている場所。"""
    hwnd = u32.GetForegroundWindow()
    if not hwnd: return None
    pid = win.W.DWORD(); tid = u32.GetWindowThreadProcessId(hwnd, C.byref(pid))
    info = win.GUITHREADINFO(cbSize=C.sizeof(win.GUITHREADINFO))
    u32.GetGUIThreadInfo(tid, C.byref(info))
    return Target(hwnd, pid.value, info.hwndFocus or 0)


def _alloc(data):
    h = k32.GlobalAlloc(2, max(len(data), 1))
    if not h: raise MemoryError
    p = k32.GlobalLock(h); C.memmove(p, data, len(data)); k32.GlobalUnlock(h)
    return h


def _put(fmt, data):
    h = _alloc(data)
    if not u32.SetClipboardData(fmt, h): k32.GlobalFree(h); return False
    return True


def _open(hwnd, tries=25):
    for _ in range(tries):
        if u32.OpenClipboard(hwnd): return True
        time.sleep(0.02)
    return False


def _name(fmt):
    b = C.create_unicode_buffer(100); u32.GetClipboardFormatNameW(fmt, b, 100); return b.value


def _snapshot():
    """クリップボードの中身を写す。写しきれなければ None。開いた状態で呼ぶ。"""
    out, fmt, total, skipped = [], 0, 0, False
    while fmt := u32.EnumClipboardFormats(fmt):
        if fmt in SKIP or 0x200 <= fmt <= 0x3FF or (fmt >= 0xC000 and _name(fmt) in SKIP_NAMES): skipped = True; continue
        h = u32.GetClipboardData(fmt)
        if not h: skipped = True; continue
        size = k32.GlobalSize(h); total += size
        if total > LIMIT: return None
        p = k32.GlobalLock(h)
        if not p: skipped = True; continue
        out.append((fmt, C.string_at(p, size))); k32.GlobalUnlock(h)
    return None if skipped and not out else out


def _private(cloud_only=False):
    """クリップボード履歴とクラウド同期に残さない印。"""
    if not cloud_only: _put(u32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0\0\0\0")
    for n in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"): _put(u32.RegisterClipboardFormatW(n), b"\0\0\0\0")


def set_text(text):
    """履歴からのコピー用。ふつうにクリップボードへ入れる。"""
    if not _open(None): return False
    try: u32.EmptyClipboard(); return _put(CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0")
    finally: u32.CloseClipboard()


class _Window:
    """クリップボードの持ち主になる、見えない窓。作ったスレッドで使う。"""
    eager = set()   # 貼り付けと関係なく読みに来るアプリ（プロセス番号）

    def __init__(self, text, pid):
        self.data, self.pid, self.sent, self.read_at, self.early, self.lost = text.encode("utf-16-le") + b"\0\0", pid, False, None, False, False
        self.proc = win.WNDPROC(self._proc)
        cls = win.WNDCLASS(lpfnWndProc=self.proc, hInstance=k32.GetModuleHandleW(None), lpszClassName=f"KoePaste{id(self)}")
        u32.RegisterClassW(C.byref(cls))
        self.hwnd = u32.CreateWindowExW(0, cls.lpszClassName, None, 0, 0, 0, 0, 0, win.W.HWND(-3), None, cls.hInstance, None)
        if not self.hwnd: raise OSError("貼り付け用の窓を作れません")

    def _proc(self, hwnd, msg, w, l):
        if msg == WM_RENDERFORMAT and w == CF_UNICODETEXT:
            pid = win.W.DWORD(); reader = u32.GetOpenClipboardWindow()
            if reader: u32.GetWindowThreadProcessId(reader, C.byref(pid))
            if pid.value != self.pid and (not self.sent or pid.value in self.eager):
                if pid.value: self.eager.add(pid.value)
                return 0
            if self.sent: self.read_at = time.monotonic()
            else: self.early = True   # 相手自身が先に読んだ。貼り付けで読んだかは、もう分からない
            _put(CF_UNICODETEXT, self.data); return 0
        if msg == WM_DESTROYCLIPBOARD: self.lost = True; return 0
        if msg == WM_RENDERALLFORMATS: return 0
        return u32.DefWindowProcW(hwnd, msg, w, l)


def paste(text, target, cancelled=lambda: False, read_timeout=1.5, settle=0.25):
    """target に text を貼る。（結果, 相手が読んだ時刻）を返す。結果: ok / moved（入力先が変わった）/ busy・keep（クリップボードを使えない）/ unread（相手が読まなかった）/ cancelled"""
    end = time.monotonic() + 2
    while any(win.key_down(k) for k in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        if time.monotonic() > end: return "busy", None
        if cancelled(): return "cancelled", None
        time.sleep(0.01)
    if cancelled(): return "cancelled", None
    if target is None or current_target() != target: return "moved", None
    w = _Window(text, target.pid)
    try:
        if not _open(w.hwnd): return "busy", None
        try:
            saved = _snapshot()
            if saved is None: return "keep", None
            u32.EmptyClipboard(); w.lost = False
            u32.SetClipboardData(CF_UNICODETEXT, None); _private()
        finally: u32.CloseClipboard()
        end = time.monotonic() + 0.06
        while time.monotonic() < end: win.pump(10)
        result = "moved"
        if current_target() == target:
            result, w.sent = "unread", True
            if win.send_keys((0x11, True), (0x56, True), (0x56, False), (0x11, False)):
                end = time.monotonic() + read_timeout
                while time.monotonic() < end and not w.lost:
                    win.pump(10)
                    if w.read_at: end = min(end, w.read_at + settle)
                if w.read_at or w.early: result = "ok"
        if not w.lost and u32.GetClipboardOwner() == w.hwnd and _open(w.hwnd, 100):
            try:
                u32.EmptyClipboard()
                for fmt, data in saved: _put(fmt, data)
                if saved: _private(cloud_only=True)
            finally: u32.CloseClipboard()
        return result, w.read_at
    finally: u32.DestroyWindow(w.hwnd)
