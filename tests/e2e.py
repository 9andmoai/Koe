"""本物のキー操作での通し試験。マイクは開かず、録音ファイルを声として流す。
使い方: python tests/e2e.py [場面の番号...]   キーボードとマウスが5秒使われていないときだけ始める。
先に make_voice.ps1 で声を作り、%USERPROFILE%\\Koe にモデルを入れておく。"""
import ctypes as C
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from koe import paste, win  # noqa: E402
from koe.config import DEFAULT  # noqa: E402
from ui import write_words  # noqa: E402

KOE, PY = Path.home() / "Koe", ROOT / ".venv/Scripts/python.exe"
VOICE = ROOT / "tests/voice"
CTRL, ALT, KEY, ESC = 0x11, 0x12, 0x78, 0x1B   # ふだん動いている Koe とぶつからないよう、試験は Ctrl+Alt+F9 を使う
u = win.u32
u.FindWindowW.restype = win.W.HWND; u.FindWindowW.argtypes = (win.W.LPCWSTR, win.W.LPCWSTR)
u.SetForegroundWindow.argtypes = (win.W.HWND,)


class LASTINPUT(C.Structure): _fields_ = [("cb", C.c_uint), ("t", C.c_uint)]


def idle():
    i = LASTINPUT(8); u.GetLastInputInfo(C.byref(i)); return (win.k32.GetTickCount() - i.t) / 1000


def until(f, sec=8, step=.03):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if v := f(): return v
        time.sleep(step)
    return None


class Window:
    def __init__(self, tmp, title, *opts):
        self.title, self.out = title, tmp / f"{title}.txt"
        self.p = subprocess.Popen([str(PY), str(ROOT / "tests/target.py"), str(self.out), title, *opts], creationflags=subprocess.CREATE_NO_WINDOW)
        self.hwnd = until(lambda: u.FindWindowW(None, title)); assert self.hwnd, "試験用の窓が出ない"

    def front(self):
        for _ in range(8):
            win.send_keys((0xE8, True), (0xE8, False)); u.SetForegroundWindow(self.hwnd)
            if until(lambda: u.GetForegroundWindow() == self.hwnd, .25): time.sleep(.12); return
            win.send_keys((ALT, True), (ALT, False))
        raise SystemExit("試験用の窓を前に出せないので中止")

    def text(self): return self.out.read_text(encoding="utf-8") if self.out.exists() else ""
    def close(self): self.p.terminate()


def press(w, hold=.6, first=CTRL, second=ALT):
    f = u.GetForegroundWindow()
    if f != w.hwnd: b = C.create_unicode_buffer(200); c = C.create_unicode_buffer(200); u.GetWindowTextW(win.W.HWND(f), b, 200); u.GetClassNameW(win.W.HWND(f), c, 200); raise SystemExit(f"別の窓が前にあるので中止: {b.value} / {c.value}")
    win.send_keys((first, True), (second, True), (KEY, True)); time.sleep(hold); win.send_keys((KEY, False), (second, False), (first, False))


class Other(Window):
    """ふだん使うアプリの窓。題名の一部で探す。"""
    def __init__(self, tmp, title, cmd, console=False):
        self.title, self.out = title, tmp / f"{title}.txt"
        self.p = subprocess.Popen(cmd, creationflags=0 if console else subprocess.CREATE_NO_WINDOW)
        self.hwnd = until(self.find, 15); assert self.hwnd, title + " の窓が出ない"

    def caption(self, h): b = C.create_unicode_buffer(600); u.GetWindowTextW(win.W.HWND(h), b, 600); return b.value

    def find(self):
        hit = []
        @C.WINFUNCTYPE(C.c_int, win.W.HWND, win.W.LPARAM)
        def each(h, _):
            if u.IsWindowVisible(win.W.HWND(h)) and self.title in self.caption(h): hit.append(h)
            return 1
        u.EnumWindows(each, 0); return hit[0] if hit else None

    def close(self): u.PostMessageW(win.W.HWND(self.hwnd), 0x10, 0, 0)


def other_apps(tmp, app, wins, check):
    a = app(1, 5, 6); n = 0
    def go(name, w, read, ids, **k):
        nonlocal n; wins.append(w); time.sleep(2); w.hwnd = w.find() or w.hwnd; w.front(); time.sleep(.4); w.front(); n += 1; press(w, **k); h = a.wait(n)
        got = until(lambda: h["text"] in read(w) and read(w), 2) or read(w)
        check(name, h["result"] == "ok" and h["text"] in got, f"{h['result']} 合計{h['total_ms']}ms 窓の中: {got[:60]}")
    page = tmp / "page.html"; page.write_text("<meta charset=utf-8><title>KoeEdge|</title><textarea autofocus style='width:95%;height:90%' oninput=\"document.title='KoeEdge|'+this.value\"></textarea>", encoding="utf-8")
    edge = next(p for p in (Path(os.environ[e]) / "Microsoft/Edge/Application/msedge.exe" for e in ("ProgramFiles(x86)", "ProgramFiles")) if p.exists())
    go("ブラウザー（Edge）", Other(tmp, "KoeEdge", [str(edge), f"--user-data-dir={tmp / 'edge'}", "--no-first-run", "--no-default-browser-check", "--window-size=600,300", f"--app={page.as_uri()}"]), lambda w: w.caption(w.hwnd), 1, first=ALT, second=CTRL)
    echo = tmp / "echo.py"; echo.write_text("import sys,ctypes\nctypes.windll.kernel32.SetConsoleTitleW('KoeConsole')\nimport msvcrt,time\ns='';t=time.time()\nwhile time.time()<t+25:\n    if msvcrt.kbhit(): s+=msvcrt.getwch(); open(sys.argv[1],'w',encoding='utf-8').write(s)\n    else: time.sleep(.01)\n", encoding="utf-8")
    go("コマンド画面（conhost）", Other(tmp, "KoeConsole", ["conhost.exe", str(PY), str(echo), str(tmp / "KoeConsole.txt")], console=True), lambda w: w.text(), 5)
    if subprocess.run(["tasklist", "/FI", "IMAGENAME eq WindowsTerminal.exe", "/NH"], capture_output=True).stdout.count(b"Terminal"): print("    Windows Terminal は使用中なので飛ばす")
    else:
        echo2 = tmp / "echo2.py"; echo2.write_text(echo.read_text(encoding="utf-8").replace("KoeConsole", "KoeWT"), encoding="utf-8")
        go("Windows Terminal", Other(tmp, "KoeWT", ["wt.exe", "-w", "new", str(PY), str(echo2), str(tmp / "KoeWT.txt")]), lambda w: w.text(), 6)
    if subprocess.run(["tasklist", "/FI", "IMAGENAME eq Notepad.exe", "/NH"], capture_output=True).stdout.count(b"otepad"): print("    メモ帳は使用中なので飛ばす"); return
    note = tmp / "KoeNote.txt"; note.write_text("", encoding="utf-8")
    def saved(w):  # 自分のタブだけを保存して読む
        if u.GetForegroundWindow() == w.hwnd and w.caption(w.hwnd).lstrip("*").startswith("KoeNote"): win.send_keys((CTRL, True), (0x53, True), (0x53, False), (CTRL, False)); time.sleep(.4)
        return note.read_text(encoding="utf-8-sig")
    w = Other(tmp, "KoeNote", ["notepad.exe", str(note)]); go("メモ帳", w, saved, 1)
    if u.GetForegroundWindow() == w.hwnd and w.caption(w.hwnd).startswith("KoeNote"): win.send_keys((CTRL, True), (0x57, True), (0x57, False), (CTRL, False)); time.sleep(.4)


class App:
    def __init__(self, home, voice, apps, broken=False):
        self.home = home; home.mkdir(parents=True, exist_ok=True)
        cfg = DEFAULT.replace("'runtime", f"'{KOE}\\runtime").replace("'models", f"'{KOE}\\models")
        assert "ctrl+space" in cfg; cfg = cfg.replace("ctrl+space", "ctrl+alt+f9")
        if broken: cfg = cfg.replace("homophone-scorer", "nai")
        (home / "config.toml").write_text(cfg, encoding="utf-8"); write_words(home)
        self.p = subprocess.Popen([str(PY), "-m", "koe", "--quiet", "--mic-file", str(voice)], cwd=ROOT, env={**os.environ, "KOE_HOME": str(home)},
                                  stderr=open(home / "err.txt", "w", encoding="utf-8"), creationflags=subprocess.CREATE_NO_WINDOW)
        apps.append(self); t = time.monotonic(); assert until(lambda: " ready" in self.log(), 60), self.log(); self.boot = time.monotonic() - t
        assert until(lambda: " context " in self.log(), 30), self.log()

    def log(self): p = self.home / "koe.log"; return p.read_text(encoding="utf-8") if p.exists() else ""
    def history(self): p = self.home / "history.jsonl"; return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    def wait(self, n, sec=10): assert until(lambda: len(self.history()) >= n, sec), "記録が増えない: " + self.log()[-800:]; time.sleep(.35); return self.history()[-1]
    def close(self): self.p.terminate(); self.p.wait(5)


def clip(fmts):
    assert paste._open(None); u.EmptyClipboard()
    for f, d in fmts: assert paste._put(f, d)
    u.CloseClipboard()


def read_clip():
    assert paste._open(None); s = paste._snapshot(); u.CloseClipboard(); return dict(s or [])


def speech(): return subprocess.run(["tasklist", "/FI", "IMAGENAME eq speech.exe", "/NH"], capture_output=True).stdout.count(b"speech.exe")


def main():
    if not until(lambda: idle() > 5, 45): raise SystemExit("PC が使われているので中止した")
    only, results = {int(a) for a in sys.argv[1:]}, []
    tmp = Path(tempfile.mkdtemp(prefix="koe-e2e-")); before = speech()
    saved = None
    if paste._open(None): saved = paste._snapshot(); u.CloseClipboard()
    voice = tmp / "voice"; voice.mkdir()
    def say(*ids):  # 次に話す声を決める（1本だけ置く）
        for f in voice.glob("*.wav"): f.unlink()
        for n, i in enumerate(ids):
            if i: (voice / f"{n}.wav").write_bytes((VOICE / f"{i:02d}.wav").read_bytes()); continue
            with wave.open(str(voice / f"{n}.wav"), "wb") as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(bytes(96000))   # 0 は無音3秒
    apps, wins = [], []
    def app(*ids, broken=False):
        for x in apps: x.close()
        time.sleep(.3); say(*ids); return App(tmp / f"home{len(apps)}", voice, apps, broken)
    def check(name, ok, info=""): results.append(bool(ok)); print("OK  " if ok else "NG  ", name, info, flush=True)
    try:
        w = Window(tmp, "Koe試験A"); wins.append(w); w2 = Window(tmp, "Koe試験B"); wins.append(w2)
        if not only or 1 in only:
            a = app(1, 9, 4, 5, 6); print(f"    起動 {a.boot:.1f}秒")
            clip([(13, "元の中身\0".encode("utf-16-le"))]); w.front(); press(w); h = a.wait(1)
            check("長押し", until(lambda: w.text() == h["text"], 1) and "スライド" in w.text(), f"認識{h['asr_ms']}ms 合計{h['total_ms']}ms {w.text()}")
            check("文字のクリップボードが戻る", read_clip().get(13, b"").decode("utf-16-le").rstrip("\0") == "元の中身")
            dib = (40).to_bytes(4, "little") + (2).to_bytes(4, "little") * 2 + b"\1\0\x20\0" + bytes(24) + bytes(range(16)); mine = u.RegisterClipboardFormatW("KoeTestFormat")
            clip([(8, dib), (mine, b"abc123")]); w.front(); press(w, .1); time.sleep(.5); mid = len(a.history()); press(w, .1); h = a.wait(2)
            check("短押し2回と辞書", mid == 1 and w.text().endswith(h["text"]) and h["text"].startswith("山田研"), h["text"])
            c = read_clip(); check("画像と独自形式のクリップボードが戻る", c.get(8, b"")[:56] == dib and c.get(mine, b"")[:6] == b"abc123")
            t = w.text(); w.front(); press(w, .1); time.sleep(.3); win.send_keys((ESC, True), (ESC, False)); time.sleep(.8)
            check("Esc で取り消し", w.text() == t and len(a.history()) == 2)
            w.front(); press(w, .1); time.sleep(.2); w2.front(); press(w2, .1); h = a.wait(3)
            check("途中で窓を移ったら貼らない", h["result"] == "moved" and w.text() == t and w2.text() == "", h["result"])
            w.front(); press(w); h = a.wait(4); check("その後も使える", h["result"] == "ok" and w.text().endswith(h["text"]), h["text"])
        if not only or 2 in only:
            a = app(0, 28, 1, 2); w.front(); t = w.text(); press(w); h = a.wait(1); check("無音では何も貼らない", h["result"] == "empty" and w.text() == t)
            press(w); h = a.wait(2, 20); check("長い話", h["result"] == "ok" and h["text"].startswith("新しいアプリ") and "進めていきましょう" in h["text"] and w.text().endswith(h["text"]), f"{h['seconds']}秒 認識{h['asr_ms']}ms {len(h['text'])}字")
            ps = f"$all=Get-CimInstance Win32_Process; $k=@({a.p.pid})+@($all|?{{$_.ParentProcessId -eq {a.p.pid}}}|%{{$_.ProcessId}}); ($all|?{{$_.Name -eq 'speech.exe' -and $k -contains $_.ParentProcessId}}).ProcessId"
            pid = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.split(); assert len(pid) == 1, pid
            subprocess.run(["taskkill", "/F", "/PID", pid[0]], capture_output=True); time.sleep(.3); w.front(); press(w); h = a.wait(3, 30)
            check("認識が落ちても自動で立て直す", h["result"] == "ok" and w.text().endswith(h["text"]), f"合計{h['total_ms']}ms")
            wi = Window(tmp, "Koe試験C", "ignore"); wins.append(wi); clip([(13, "元\0".encode("utf-16-le"))]); wi.front(); press(wi); h = a.wait(4)
            check("貼れない窓に気づく", h["result"] == "unread" and read_clip().get(13, b"")[:2] == "元".encode("utf-16-le"), h["result"])
            n = speech(); a.p.kill(); a.p.wait(); check("Koe が落ちたら認識も終わる", bool(until(lambda: speech() == n - 1, 5)))
        if not only or 4 in only:
            a = app(12, 10, 19, 13); w.front()
            for n, want in enumerate(("階数", "ハナセル", "会議の回数", "戸数"), 1): press(w); h = a.wait(n); check("文脈で選ぶ: " + want, h["result"] == "ok" and want in h["text"] and w.text().endswith(h["text"]), f"{h['result']} {'' if w.text().endswith(h['text']) else '窓の中が違う '}{h['raw']} → {h['chosen']} 選び直し{h['context_ms']}ms 合計{h['total_ms']}ms")
            a = app(12, broken=True); w.front(); press(w); h = a.wait(1); check("選ぶモデルがなくても貼れる", h["result"] == "ok" and "回数" in h["text"] and "動いていません" in a.log() and w.text().endswith(h["text"]), h["text"])
        if not only or 5 in only:
            a = app(1); pid = win.W.DWORD(); again = subprocess.run([str(PY), "-m", "koe"], cwd=ROOT, env={**os.environ, "KOE_HOME": str(a.home)}, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
            def own():
                hit = []
                @C.WINFUNCTYPE(C.c_int, win.W.HWND, win.W.LPARAM)
                def each(h, _):
                    u.GetWindowThreadProcessId(win.W.HWND(h), C.byref(pid)); b = C.create_unicode_buffer(50); u.GetWindowTextW(win.W.HWND(h), b, 50)
                    if u.IsWindowVisible(win.W.HWND(h)) and b.value == "Koe" and pid.value in mine: hit.append(h)
                    return 1
                u.EnumWindows(each, 0); return hit[0] if hit else None
            mine = {a.p.pid} | {int(x) for x in subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={a.p.pid}').ProcessId"], capture_output=True, text=True).stdout.split()}
            h = until(own, 5); check("もう一度起動すると画面が出る", again.returncode == 1 and h, a.log()[-200:] if not h else "")
            k = Window.__new__(Window); k.hwnd = h; k.front(); press(k); r = a.wait(1); check("Koe の画面の中にも話して入れられる", r["result"] == "ok", f"{r['result']} 合計{r['total_ms']}ms")
            u.PostMessageW(win.W.HWND(h), 0x10, 0, 0); check("画面を閉じても動き続ける", until(lambda: not own(), 3) and a.p.poll() is None)
        if not only or 3 in only: other_apps(tmp, app, wins, check)
    finally:
        for x in apps + wins:
            try: x.close()
            except Exception: pass
        for k in (KEY, ALT, CTRL): 
            if win.key_down(k): win.send_keys((k, False))
        if saved is not None and paste._open(None):
            u.EmptyClipboard(); [paste._put(f, d) for f, d in saved]; u.CloseClipboard()
        until(lambda: speech() <= before, 5); print("残った speech.exe:", speech() - before, "/ 記録:", tmp)
    print(f"{sum(results)}/{len(results)}"); return 0 if all(results) else 1


if __name__ == "__main__": sys.exit(main())
