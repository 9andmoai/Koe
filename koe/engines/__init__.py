"""認識エンジンの差し替え口。アプリ本体は start / transcribe / stop だけを使う。
別の実行ソフトを足すときは、このフォルダに同じ3つを持つクラスを書き、KINDS に1行足す。"""
from dataclasses import dataclass


@dataclass
class Result:
    text: str
    complete: bool = True   # False なら途中で切れた文
    elapsed_ms: int = 0


class EngineError(Exception):
    """認識できなかった。retry が True なら、起動し直せば直るかもしれない。"""
    def __init__(self, message, retry=False): super().__init__(message); self.retry = retry


def create(name, settings, home):
    from .speech_cpp import SpeechCpp
    KINDS = {"speech_cpp": SpeechCpp}
    if settings.get("kind") not in KINDS: raise EngineError(f"[engines.{name}] の kind が正しくありません")
    return KINDS[settings["kind"]](name, settings, home)
