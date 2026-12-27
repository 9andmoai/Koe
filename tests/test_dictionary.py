import csv
import pytest
from koe.context import Context
from koe.dictionary import COLUMNS, Dictionary


def make(tmp_path, *rows, columns=("word", "readings", "wrong", "set", "hint", "enabled")):
    p = tmp_path / "dictionary.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(columns); w.writerows(rows)
    return Dictionary(p)


@pytest.mark.parametrize("wrong,word,text,want", [
    ("山田県", "山田研", "山田県のサイト", "山田研のサイト"),
    ("ハース", "Haas", "ハースト社とハース", "ハースト社とHaas"),
    ("ハース", "Haas", "ﾊｰｽを使う", "Haasを使う"),
    ("ブレンダー", "Blender", "ﾌﾞﾚﾝﾀﾞｰで作る", "Blenderで作る"),
    ("google", "Google", "ＧＯＯＧＬＥと googles", "Googleと googles"),
    ("㌔グラム", "kg", "3㌔グラム", "3kg"),
])
def test_replace(tmp_path, wrong, word, text, want):
    assert make(tmp_path, [word, "", wrong, "", 1, 1]).replace(text)[0] == want


def test_longest_once(tmp_path):
    d = make(tmp_path, ["B", "", "ああ", "", 1, 1], ["ああ", "", "あああ|いい", "", 1, 1])
    assert d.replace("あああいい") == ("ああああ", [["あああ", "ああ"], ["いい", "ああ"]])


def test_sets(tmp_path):
    d = make(tmp_path, ["階数", "カイスウ", "回数", "建築", 1, 1], ["山田研", "ヤマダケン", "", "", 1, 1], ["休み", "ヤスミ", "", "", 1, 0])
    assert d.sets == ["建築"] and d.replace("回数")[0] == "回数" and d.replace("回数", {"建築"})[0] == "階数"
    assert [h.word for h in d.hints()] == ["山田研"] and d.hints({"建築"})[0].heard == ("カイスウ", "回数")


def test_notes_and_backup(tmp_path):
    d = make(tmp_path, ["A", "", "間違い|x", "", 1, 1], ["B", "", "間違い", "", 1, 1], ["C=", "", "", "", 1, 1])
    assert len(d.notes) == 3 and d.replace("間違い")[0] == "A"
    d.path.write_bytes(b"\xff\xfe\x00broken"); d._stamp = 0
    assert d.reload() and d.replace("間違い")[0] == "A"
    assert Dictionary(d.path).replace("間違い")[0] == "A"


def confusing(tmp_path):
    return make(tmp_path, ["階数", "カイスウ", "", "回数", "", "", 1, 1], ["補償", "", "", "保証|保障", "", "", 1, 1], ["ハナセル", "", "", "話せる", "アプリ", "", 1, 1], ["山田研", "", "山田県", "", "", "", 1, 1], columns=COLUMNS)


def test_confusions(tmp_path):
    d = confusing(tmp_path)
    assert d.confusions("建物の回数と保証") == [(3, 5, "回数", ["回数", "階数"]), (6, 8, "保証", ["保証", "補償"])]
    assert d.confusions("補償の階数") == [(0, 2, "補償", ["補償", "保証", "保障"]), (3, 5, "階数", ["階数", "回数"])]
    assert [h.word for h in d.hints()] == ["山田研"] and d.like() == {"ハナセル": "アプリ"}


def test_part_of_a_longer_word(tmp_path):
    d = make(tmp_path, ["仙人", "", "", "千人", "", "", 1, 1], ["AI仙人", "", "AI1000人", "", "", "", 1, 1], columns=COLUMNS)
    t = d.replace("AI1000人と千人")[0]; assert t == "AI仙人と千人" and d.confusions(t) == [(5, 7, "千人", ["千人", "仙人"])]   # 直した「AI仙人」は、選び直さない


class Fake:
    def __init__(self, want=None, wait=0): self.want, self.wait, self.asked = want, wait, []
    def score(self, text, a, b, words):
        import time
        time.sleep(self.wait); self.asked.append((text[a:b], words))
        if self.want is None: raise RuntimeError("壊れた")
        return [float(w in self.want) for w in words]


def context(model):
    c = Context(type("C", (dict,), {"home": None})(context="x", contexts={"x": {"kind": "modernbert", "timeout_seconds": .2}}), lambda t: None); c.model = model; return c


def test_context(tmp_path):
    d = confusing(tmp_path); t = "話せるの回数と回数"
    fix = lambda m: context(m).fix(t, d.confusions(t), d.like())
    m = Fake({"アプリ", "階数"}); assert fix(m) == ("ハナセルの階数と階数", [["話せる", "ハナセル"], ["回数", "階数"], ["回数", "階数"]])
    assert ("話せる", ["話せる", "アプリ"]) in m.asked
    assert fix(Fake({"回数", "話せる"})) == (t, []) and fix(Fake()) == (t, []) and fix(Fake({"階数"}, .5)) == (t, []) and fix(None) == (t, [])


def test_context_keeps_what_it_did_in_time(tmp_path):
    d = confusing(tmp_path); t = "回数と回数と回数"; got, chosen = context(Fake({"階数"}, .15)).fix(t, d.confusions(t), d.like())
    assert got == "階数と階数と回数" and chosen == [["回数", "階数"]] * 2   # 0.2秒で時間切れ。そこまでの2つは使う


def test_context_looks_again(tmp_path):
    class Later(Fake):   # 1つ目は、2つ目が「階数」になった後の文でだけ「補償」が自然。そのとき3つ目も変わる
        def score(self, text, a, b, words):
            self.asked.append(a); want = "階数" if a == 3 else ("補償" if "階数" in text else "保証") if a == 0 else ("ハナセル" if "補償" in text else "話せる")
            return [float(w == want or (want == "ハナセル" and w == "アプリ")) for w in words]
    d = confusing(tmp_path); t = "保証と回数と話せる"; m = Later(); assert context(m).fix(t, d.confusions(t), d.like())[0] == "補償と階数とハナセル"
    far = "保証と回数" + "あ" * 80 + "話せる"; m = Later(); context(m).fix(far, d.confusions(far), d.like()); assert m.asked.count(len(far) - 3) == 1   # 離れた語は見直さない
