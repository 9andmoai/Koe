"""speech.cpp（別のプログラム）に認識を任せる。このPCの中（127.0.0.1）だけで通信する。"""
import ctypes as C
import http.client
import json
import os
import re
import subprocess
import threading
import time
import uuid

from .. import win
from . import EngineError, Result

HIDDEN = subprocess.CREATE_NO_WINDOW


def _job():
    """Koe が落ちたとき、speech.cpp も一緒に終わらせるための入れ物。"""
    class Basic(C.Structure):
        _fields_ = [("a", C.c_int64), ("b", C.c_int64), ("LimitFlags", C.c_uint32), ("c", C.c_size_t), ("d", C.c_size_t),
                    ("e", C.c_uint32), ("f", C.c_size_t), ("g", C.c_uint32), ("h", C.c_uint32)]

    class Extended(C.Structure):
        _fields_ = [("basic", Basic), ("io", C.c_uint64 * 6), ("m", C.c_size_t * 4)]
    job, info = win.k32.CreateJobObjectW(None, None), Extended()
    info.basic.LimitFlags = 0x2000
    win.k32.SetInformationJobObject(job, 9, C.byref(info), C.sizeof(info))
    return job


class SpeechCpp:
    def __init__(self, name, settings, home):
        self.name, self.s = name, settings
        self.exe, self.model = home / settings["exe"], settings["model"]
        if (home / self.model).exists(): self.model = str(home / self.model)
        elif self.model.endswith(".gguf"): raise EngineError(f"モデルがありません: {home / self.model}")
        if not self.exe.exists(): raise EngineError(f"speech.cpp がありません: {self.exe}")
        self.proc, self.port, self.job, self.log = None, 0, _job(), []
        self.env = {**os.environ, "SPEECH_NO_UPDATE_CHECK": "1"}

    def _device(self):
        """専用のGPUを選ぶ。指定しないと、遅い内蔵GPUが選ばれることがあるため。"""
        if self.s.get("device"): return self.s["device"]
        out = subprocess.run([str(self.exe), "devices"], capture_output=True, env=self.env, creationflags=HIDDEN, timeout=30).stdout.decode("utf-8", "replace")
        found = {kind: dev for dev, kind in reversed(re.findall(r"^(\S+)\s+(gpu|igpu|cpu)\s", out, re.M))}
        return found.get("gpu") or found.get("igpu") or found.get("cpu")

    def start(self, timeout=120):
        """モデルを読み込み、使えるようになるまで待つ。"""
        self.stop(); self.log, ready = [], threading.Event()
        cmd = [str(self.exe), "serve", self.model, "--host", "127.0.0.1", "--port", "0"]
        if dev := self._device(): cmd += ["--device", dev]
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=self.env, creationflags=HIDDEN)
        win.k32.AssignProcessToJobObject(self.job, int(p._handle))

        def read():
            for line in p.stderr:
                t = line.decode("utf-8", "replace").rstrip()
                self.log = (self.log + [t])[-50:]
                if m := re.search(r"Ready at http://127\.0\.0\.1:(\d+)", t): self.port = int(m[1]); ready.set()
            ready.set()
        threading.Thread(target=read, daemon=True, name="speech-log").start()
        self.proc = p
        if not ready.wait(timeout) or p.poll() is not None:
            why = " / ".join(x for x in self.log[-3:] if x.strip()); self.stop()
            raise EngineError(f"speech.cpp を起動できません: {why}", retry=True)

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try: p.wait(5)
            except subprocess.TimeoutExpired: p.kill()

    def _fields(self, hints):
        kind = self.s.get("hint", "none")
        if kind == "keywords": yield from (("keywords[]", h.word + ("=" + ",".join(h.heard) if h.heard else "")) for h in hints)
        elif kind == "prompt" and hints: yield "prompt", "、".join(h.word for h in hints)
        yield from ((k, str(v)) for k, v in self.s.get("options", {}).items())

    def transcribe(self, wav, hints):
        if not self.proc or self.proc.poll() is not None: raise EngineError("speech.cpp が動いていません", retry=True)
        b = uuid.uuid4().hex
        body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in self._fields(hints))
        body += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="voice.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + wav + f"\r\n--{b}--\r\n".encode()
        t, con = time.perf_counter(), http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            con.request("POST", "/v1/audio/transcriptions", body, {"Content-Type": f"multipart/form-data; boundary={b}"})
            r = con.getresponse(); data = r.read()
        except (OSError, http.client.HTTPException) as e: raise EngineError(f"speech.cpp の返事がありません: {e}", retry=True) from e
        finally: con.close()
        if r.status != 200: raise EngineError(f"speech.cpp が断りました（{r.status}）: {data.decode('utf-8', 'replace')[:300]}", retry=r.status >= 500)
        return Result(json.loads(data)["text"].strip(), r.getheader("X-Speech-Stop", "complete") == "complete", int((time.perf_counter() - t) * 1000))
