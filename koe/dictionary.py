"""辞書。CSV の読み込み、認識前のヒント作り、認識後の置き換え。"""
import csv
import os
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

ALWAYS = "いつも"
COLUMNS = ["word", "readings", "wrong", "confuse", "like", "set", "hint", "enabled"]


@dataclass
class Entry:
    word: str
    readings: list[str] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)     # 必ず word に直す
    confuse: list[str] = field(default_factory=list)   # 音が似た別の語。どちらにするかは前後の文で決める
    like: str = ""                                     # モデルが知らない名前のとき、採点に使う同じ種類の普通の語
    set: str = ALWAYS
    hint: bool = True
    enabled: bool = True


@dataclass(frozen=True)
class Hint:
    word: str
    heard: tuple[str, ...]


def _fold(text):
    """全角・半角・大文字小文字をそろえる。何文字目だったかも返す。"""
    out, pos = [], []
    i = 0
    while i < len(text):
        n = 2 if i + 1 < len(text) and text[i + 1] in "ﾞﾟ" else 1  # 半角の濁点は前の字と合わせる
        for c in unicodedata.normalize("NFKC", text[i:i + n]).lower(): out.append(c); pos.append(i)
        i += n
    return "".join(out), pos + [len(text)]


def _kind(c):
    if "ァ" <= c <= "ヺ" or c == "ー": return "kata"
    if c.isascii() and c.isalnum(): return "latin"
    return None


def _scan(text, table):
    """table の（探す語, 値）を左から1回だけ探す。同じ場所では長い語を選ぶ。（始まり, 終わり, 値）の一覧を返す。"""
    table = sorted(((_fold(k)[0], v) for k, v in table), key=lambda t: -len(t[0]))
    src, pos = _fold(text); found, i = [], 0
    while i < len(src):
        for key, value in table:
            j = i + len(key)
            if not src.startswith(key, i) or (i and pos[i] == pos[i - 1]) or pos[j] == pos[j - 1]: continue
            if i and _kind(key[0]) and _kind(src[i - 1]) == _kind(key[0]): continue
            if j < len(src) and _kind(key[-1]) and _kind(src[j]) == _kind(key[-1]): continue
            found.append((pos[i], pos[j], value)); i = j; break
        else: i += 1
    return found


def parse(path):
    """CSV を読む。(語の一覧, 注意の一覧) を返す。使えない行は飛ばして注意に入れる。"""
    entries, notes, wrongs, readings = [], [], {}, {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if not rows.fieldnames or "word" not in rows.fieldnames: raise ValueError("1行目に列の名前（word など）がありません")
        for n, r in enumerate(rows, 2):
            get = lambda k, d="": (r.get(k) or d).strip()
            many = lambda k: [x.strip() for x in get(k).split("|") if x.strip()]
            e = Entry(get("word"), many("readings"), many("wrong"), many("confuse"), get("like"), get("set") or ALWAYS, get("hint", "1") != "0", get("enabled", "1") != "0")
            if not e.word: continue
            if any(c in x for x in (e.word, *e.readings, *e.wrong, *e.confuse) for c in "=,\n＝"): notes.append(f"{n}行目「{e.word}」: = , 改行は使えません"); continue
            if not e.enabled: continue
            short = [w for w in e.wrong if len(w) < 2]
            if short: notes.append(f"{n}行目「{e.word}」: 1文字の間違いは使えません"); e.wrong = [w for w in e.wrong if len(w) >= 2]
            short = [w for w in e.confuse if len(w) < 2]
            if short: notes.append(f"{n}行目「{e.word}」: 1文字の迷う語は使えません"); e.confuse = [w for w in e.confuse if len(w) >= 2]
            for w in list(e.wrong):
                other = wrongs.setdefault(_fold(w)[0], e.word)
                if other != e.word: notes.append(f"{n}行目「{e.word}」: 間違い「{w}」は「{other}」と重なるので使いません"); e.wrong.remove(w)
            for y in e.readings:
                other = readings.setdefault(_fold(y)[0], e.word)
                if other != e.word: notes.append(f"{n}行目「{e.word}」: 読み「{y}」は「{other}」と同じです")
            entries.append(e)
    return entries, notes


def read_rows(path):
    """画面で直すために、休ませた語も使えない行もそのまま読む。知らない列も残す。"""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if not rows.fieldnames or "word" not in rows.fieldnames: raise ValueError("1行目に列の名前（word など）がありません")
        return [{**dict.fromkeys(COLUMNS, ""), **{k: v or "" for k, v in r.items() if k}} for r in rows if (r.get("word") or "").strip()]


def write_rows(path, rows):
    """書きかけで壊れないよう、別の名前で書いてから入れ替える。"""
    path = Path(path); tmp = path.with_suffix(".tmp"); names = COLUMNS + sorted({k for r in rows for k in r} - set(COLUMNS))
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f: w = csv.DictWriter(f, names, restval=""); w.writeheader(); w.writerows(rows)
    try: os.replace(tmp, path)
    except OSError: tmp.unlink(missing_ok=True); raise


def check(r, others):
    """画面で入れた1語が使えるかを見る。だめなら理由を返す。"""
    many = lambda x, k: [w.strip() for w in x[k].split("|") if w.strip()]; word, wrong, confuse = r["word"], many(r, "wrong"), many(r, "confuse")
    if not word: return "「書いてほしい形」を入れてください"
    if any(c in x for x in (word, *many(r, "readings"), *wrong, *confuse) for c in "=＝,|\n"): return "＝ , | は使えません"
    if short := [w for w in wrong + confuse if len(w) < 2]: return f"「{short[0]}」は1文字なので使えません。前後の字も入れてください（関係のない所まで直ってしまうため）"
    if word in wrong + confuse: return f"「{word}」は「書いてほしい形」と同じです"
    if both := [w for w in wrong if w in confuse]: return f"「{both[0]}」が「いつも直す間違い」と「音が似た別の語」の両方にあります。どちらか一方にしてください"
    for o in others:
        if _fold(o["word"])[0] == _fold(word)[0]: return f"「{word}」はもう登録してあります"
        if o["enabled"] == "0": continue
        if same := [w for w in wrong if _fold(w)[0] in {_fold(x)[0] for x in many(o, "wrong")}]: return f"「{same[0]}」は、もう「{o['word']}」に直すことになっています"
    return ""


class Dictionary:
    def __init__(self, path):
        self.path, self.entries, self.notes, self._stamp = Path(path), [], [], None
        self.reload()

    def reload(self):
        """ファイルが変わっていれば読み直す。読めなければ、前に読めた版を使う。"""
        backup = self.path.with_suffix(".bak.csv")
        try:
            stamp = self.path.stat().st_mtime_ns
            if stamp == self._stamp: return False
            self.entries, self.notes = parse(self.path)
            self._stamp = stamp; shutil.copy2(self.path, backup)
        except (OSError, ValueError, UnicodeDecodeError, csv.Error) as e:
            if self._stamp is None and backup.exists():
                try: self.entries, _ = parse(backup)
                except (OSError, ValueError, UnicodeDecodeError, csv.Error): pass
            self.notes = [f"辞書を読めないので、前の版を使います: {e}"]
        return True

    @property
    def sets(self): return sorted({e.set for e in self.entries} - {ALWAYS})

    def _active(self, chosen): return [e for e in self.entries if e.set == ALWAYS or e.set in chosen]

    def hints(self, chosen=()):
        """認識の前に渡す語。迷う語は渡さない（渡すと、別の語まで引っぱられる）。"""
        return [Hint(e.word, tuple(e.readings + e.wrong)) for e in self._active(chosen) if e.hint and not e.confuse]

    def like(self): return {e.word: e.like for e in self.entries if e.like}

    def confusions(self, text, chosen=()):
        """文の中の迷う語。（始まり, 終わり, 今の語, 候補）の一覧。"""
        options = {}
        for e in self._active(chosen):
            for w in e.confuse: options.setdefault(w, [w]).append(e.word)
            if e.confuse: options.setdefault(e.word, [e.word]).extend(e.confuse)
        whole = {e.word for e in self._active(chosen)} - options.keys()   # 登録した長い語の一部は、迷う語とみなさない（「AI仙人」の「仙人」など）
        return [(a, b, now, list(dict.fromkeys(options[now]))) for a, b, now in _scan(text, [(w, w) for w in [*options, *whole]]) if now in options]

    def replace(self, text, chosen=()):
        """決まった間違いを直す。(直した文, 働いた [間違い, 語]) を返す。"""
        out, used, done = [], [], 0
        for a, b, word in _scan(text, [(w, e.word) for e in self._active(chosen) for w in e.wrong]):
            out += [text[done:a], word]; used.append([text[a:b], word]); done = b
        return "".join(out) + text[done:], used
