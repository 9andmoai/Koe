"""PC をつけたとき（サインインしたとき）に Koe を自動で起動するかどうかと、スタートメニューへの登録。どちらも Windows の決まった場所にショートカットを置くだけ。
使い方: python -m koe.autostart on | off | status | menu（スタートメニューに出す）
Claude のアプリの中から動かすと、アプリだけに見える写しに書かれる。普通のターミナルか、Koe の設定画面から動かす。Koe のフォルダを動かしたら、もう一度 on と menu にする。"""
import ctypes as C
import os
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE, ICON = ROOT / ".venv" / "Scripts" / "pythonw.exe", ROOT / "koe" / "assets" / "koe.ico"
PROGRAMS = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs"
LINK, MENU = PROGRAMS / "Startup/Koe.lnk", PROGRAMS / "Koe.lnk"
MAKE = "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:KOE_LINK); $s.TargetPath = $env:KOE_EXE; $s.Arguments = $env:KOE_ARGS; $s.WorkingDirectory = $env:KOE_ROOT; $s.IconLocation = $env:KOE_ICON; $s.Description = 'Koe'; $s.Save()"


def _guid(s): return (C.c_byte * 16)(*uuid.UUID(s).bytes_le)


def _mark(link):
    """ショートカットに、動いている Koe と同じ名札（AppUserModelID）を付ける。ピン留めした印と窓が、タスクバーで1つにまとまる。"""
    class Key(C.Structure): _fields_ = [("id", C.c_byte * 16), ("pid", C.c_uint32)]
    class Value(C.Structure): _fields_ = [("vt", C.c_uint16), ("r", C.c_uint16 * 3), ("text", C.c_wchar_p), ("pad", C.c_void_p)]
    C.windll.ole32.CoInitialize(None); store = C.c_void_p(); make = C.oledll.shell32.SHGetPropertyStoreFromParsingName; make.argtypes = [C.c_wchar_p, C.c_void_p, C.c_int, C.c_void_p, C.c_void_p]
    make(str(link), None, 2, _guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), C.byref(store)); table = C.cast(C.cast(store, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
    call = lambda n, *a: C.WINFUNCTYPE(C.HRESULT, C.c_void_p, *[C.c_void_p] * len(a))(table[n])(store, *a)
    try: call(6, C.byref(Key(_guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 5)), C.byref(Value(31, (0, 0, 0), "Koe"))); call(7)
    finally: C.WINFUNCTYPE(C.c_ulong, C.c_void_p)(table[2])(store)


def _make(link, args):
    """うまくいかなければ、理由の文を返す。"""
    try:
        if not EXE.exists(): return "起動に使うファイルがありません。「Koeを起動する.bat」を1回動かしてください"
        env = {**os.environ, "KOE_LINK": str(link), "KOE_EXE": str(EXE), "KOE_ARGS": args, "KOE_ROOT": str(ROOT), "KOE_ICON": str(ICON)}
        subprocess.run(["powershell", "-NoProfile", "-Command", MAKE], env=env, creationflags=subprocess.CREATE_NO_WINDOW, timeout=30, capture_output=True)
        if not link.exists(): return "ショートカットを置けませんでした"
        _mark(link); return ""
    except (OSError, subprocess.SubprocessError) as e: return f"変えられませんでした: {e}"


def is_on(): return LINK.exists()


def set_on(on):
    if on: return _make(LINK, "-m koe --quiet")
    try: LINK.unlink(missing_ok=True); return ""
    except OSError as e: return f"変えられませんでした: {e}"


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) == 2 else ""
    if what not in ("on", "off", "status", "menu"): sys.exit(__doc__)
    if why := _make(MENU, "-m koe") if what == "menu" else set_on(what == "on") if what != "status" else "": sys.exit(why)
    print("ON " if is_on() else "OFF", LINK); print("スタートメニュー", "あり" if MENU.exists() else "なし", MENU)
