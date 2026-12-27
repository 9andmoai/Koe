"""設定とデータの置き場所。ふだんは C:\\Users\\<名前>\\Koe。試験では環境変数 KOE_HOME で変える。"""
import csv
import os
import re
import tomllib
from pathlib import Path

from .dictionary import COLUMNS

DEFAULT = """# Koe の設定。書き換えたら、Koe を終了して起動し直す。

hotkey = "ctrl+space"   # 長押しは離すと終わり。短く押すと、もう一度押すまで録音
hold_seconds = 0.3          # これより長く押したら「長押し」
max_minutes = 5             # 録音の最長
keep_recordings = 50        # 残す録音の数。0 なら残さない
active = "haas"             # 聞き取りのモデル。下の [engines.○○] の名前
context = "homophone"       # 迷う語を前後の文から選ぶモデル。[contexts.○○] の名前。"none" なら使わない

[engines.haas]
kind = "speech_cpp"
exe = 'runtime\\speech-0.20.3\\speech.exe'
model = 'models\\Haas-629M-ja-v1.5-Q8_0.gguf'
hint = "keywords"           # 辞書の渡し方: keywords / prompt / none
split_over_seconds = 25     # これより長い声は、静かな所で区切って渡す
options = { transcript_mode = "intended" }   # 「えーと」などを省く。そのまま書くなら "verbatim"

[contexts.homophone]
kind = "modernbert"
model = 'models\\homophone-scorer'
timeout_seconds = 2         # これより遅いときは、選び直さずに貼る
"""

WORDS = [  # 最初の辞書の見本。書いてほしい形, 読み, 必ず直す間違い, 迷う語, 代わりの語, 場面, ヒント, 使う
    ["Claude Code", "クロードコード", "", "", "", "いつも", 1, 1], ["Claude", "クロード", "", "", "", "いつも", 1, 1], ["Codex", "コーデックス", "", "", "", "いつも", 1, 1],
    ["GitHub", "ギットハブ", "", "", "", "いつも", 1, 1], ["Google", "グーグル", "", "", "", "いつも", 1, 1],
    ["階数", "カイスウ", "", "回数", "", "いつも", 1, 1], ["戸数", "コスウ", "", "個数", "", "いつも", 1, 1],
    ["一戸あたり", "イッコアタリ", "", "1個あたり|一個あたり|1個当たり|一個当たり", "", "いつも", 1, 1],
]


class Config:
    def __init__(self, home=None):
        self.home = Path(home or os.environ.get("KOE_HOME") or Path.home() / "Koe")
        self.recordings = self.home / "recordings"
        self.recordings.mkdir(parents=True, exist_ok=True)
        path = self.home / "config.toml"
        if not path.exists(): path.write_text(DEFAULT, encoding="utf-8")
        self.data = {**tomllib.loads(DEFAULT), **tomllib.loads(path.read_text(encoding="utf-8-sig"))}
        self.dictionary = self.home / "dictionary.csv"
        if not self.dictionary.exists():
            with open(self.dictionary, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f); w.writerow(COLUMNS); w.writerows(WORDS)

    def __getitem__(self, key): return self.data[key]

    def save(self, key, value, inside=""):
        """config.toml の1か所だけを書き替える。注釈や並びは変えない。inside は [ ] の中の名前。"""
        path = self.home / "config.toml"; text = path.read_text(encoding="utf-8-sig"); literal = f'"{value}"' if isinstance(value, str) else str(value)
        start = 0 if not inside else text.index(f"[{inside}]") + len(inside) + 2; m = re.search(r"^\[", text[start:], re.M); end = start + m.start() if m else len(text)
        part, n = re.subn(rf'(?m)^((?:.*[{{,\s])?{key}\s*=\s*)("[^"]*"|[\d.]+)', lambda m: m[1] + literal, text[start:end], count=1)
        if not n:
            if inside: raise ValueError(f"config.toml の [{inside}] に {key} がありません")
            part = f"{key} = {literal}\n" + part
        new = text[:start] + part + text[end:]; tomllib.loads(new); tmp = path.with_suffix(".tmp"); tmp.write_text(new, encoding="utf-8"); os.replace(tmp, path)
        if not inside: self.data[key] = value

    def engine(self):
        name = self["active"]
        if name not in self["engines"]: raise ValueError(f"config.toml に [engines.{name}] がありません")
        return name, self["engines"][name]
