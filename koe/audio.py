"""録音と、長い声の区切り。声は 16kHz・モノラル・16bit で扱う。"""
import array
import itertools
import wave
from pathlib import Path

RATE = 16000


class Microphone:
    def __init__(self): self.stream, self.chunks, self.level = None, [], 0.0

    def start(self):
        import sounddevice as sd
        self.chunks, self.level = [], 0.0
        api = next((a for a in sd.query_hostapis() if "WASAPI" in a["name"]), None)
        if not api or api["default_input_device"] < 0: raise OSError("マイクが見つかりません")
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", device=api["default_input_device"],
                                        extra_settings=sd.WasapiSettings(auto_convert=True), callback=self._take)
        self.stream.start()

    def _take(self, data, frames, time, status):
        b = bytes(data); self.chunks.append(b)
        self.level = max(map(abs, array.array("h", b)[::8]), default=0) / 32768

    def stop(self):
        s, self.stream = self.stream, None
        if s: s.stop(); s.close()
        return b"".join(self.chunks)


class FileMicrophone:
    """試験用。マイクを開かず、WAV を順番に「話した声」として返す。"""
    level = 0.2

    def __init__(self, path):
        p = Path(path); self.files = itertools.cycle(sorted(p.glob("*.wav")) if p.is_dir() else [p])

    def start(self): pass

    def stop(self):
        with wave.open(str(next(self.files))) as w: return w.readframes(w.getnframes())


def split(pcm, over):
    """over 秒より長い声を、静かな所で区切る。"""
    a, frame, parts = array.array("h", pcm), RATE // 50, []
    loud = [sum(map(abs, a[i:i + frame])) for i in range(0, len(a), frame)]
    start, most, wide = 0, int(over * 50), 15  # 0.3秒続けて静かな所を探す
    while len(loud) - start > most:
        cut = min(range(start + most // 2, start + most - wide), key=lambda i: sum(loud[i:i + wide])) + wide // 2
        parts.append(a[start * frame:cut * frame].tobytes()); start = cut
    return parts + [a[start * frame:].tobytes()]
