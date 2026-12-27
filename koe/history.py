"""話した記録。1行に1回分の JSON を history.jsonl に足し、録音は新しいものだけ残す。"""
import json
import time
import wave


class History:
    def __init__(self, home, keep):
        self.path, self.dir, self.keep = home / "history.jsonl", home / "recordings", keep

    def save_audio(self, pcm):
        """録音を残し、古いものを消す。ファイル名を返す。"""
        if self.keep <= 0: return None
        name = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() // 1_000_000 % 1000:03d}.wav"
        (self.dir / name).write_bytes(to_wav(pcm))
        for old in sorted(self.dir.glob("*.wav"))[:-self.keep]: old.unlink(missing_ok=True)
        return name

    def add(self, **record):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), **record}, ensure_ascii=False) + "\n")

    def entries(self, n):
        """新しい順に n 件。声が入っていなかったものは除く。壊れた行は飛ばす。"""
        out = []
        if self.path.exists():
            for line in reversed(self.path.read_text(encoding="utf-8").splitlines()[-n * 2:]):
                try: r = json.loads(line)
                except ValueError: continue
                if r.get("text") or r.get("result") == "error": out.append(r)
        return out[:n]

    def recent(self, n): return [r for r in self.entries(100) if r.get("text")][:n]


def to_wav(pcm):
    import io
    b = io.BytesIO()
    with wave.open(b, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
    return b.getvalue()
