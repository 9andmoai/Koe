"""迷う語（回数・階数など）を、前後の文から選び直す。文は書き換えず、辞書にある候補のどれかに替えるだけ。
別のモデルに替えるときは、start と score を持つクラスを書き、KINDS に1行足す。"""
import json
import time
from concurrent.futures import ThreadPoolExecutor


class ModernBert:
    """同音語の専用モデル。語とその前後3トークンを1つずつ隠し、元の文字が出てくる確からしさを足す（モデルの作者の採点方法）。
    モデルのファイルは tools/make_chooser.py で作る。"""
    LEN, NEAR = 32, 3

    def __init__(self, settings, home): self.dir, self.threads = home / settings["model"], settings.get("threads", 6)

    def start(self):
        import numpy
        import onnxruntime as ort
        from tokenizers import Tokenizer
        o = ort.SessionOptions(); o.intra_op_num_threads = self.threads; o.log_severity_level = 3
        o.add_session_config_entry("session.intra_op.allow_spinning", "0")   # 待っている間に CPU を使わない
        self.np, self.net = numpy, ort.InferenceSession(str(self.dir / "chooser.onnx"), o, providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
        names = json.loads((self.dir / "special_tokens_map.json").read_text(encoding="utf-8"))
        self.mask, self.pad = (self.tok.token_to_id(v["content"] if isinstance(v, dict) else v) for v in (names["mask_token"], names["pad_token"]))
        self.score("今日の回数は", 3, 5, ["回数", "階数"])

    def _window(self, text, a, b):
        e = self.tok.encode(text); ids = e.ids
        inside = [i for i, (x, y) in enumerate(e.offsets) if y > x and x < b and a < y]
        if len(ids) > self.LEN:
            body = self.LEN - 2; mid = (inside[0] + inside[-1]) // 2; lo = max(1, min(max(0, mid - body // 2), len(ids) - 1 - body))
            ids = [ids[0]] + ids[lo:lo + body] + [ids[-1]]; inside = [i - lo + 1 for i in inside if i >= lo and i - lo + 1 < self.LEN - 1]
        return ids, range(max(1, inside[0] - self.NEAR), min(inside[-1] + self.NEAR, len(ids) - 2) + 1)

    def score(self, text, a, b, words):
        """text[a:b] を words のそれぞれに替えたときの点。大きいほど自然。"""
        np, wins = self.np, [self._window(text[:a] + w + text[b:], a, a + len(w)) for w in words]
        rows = [(ids, at, k) for k, (ids, ats) in enumerate(wins) for at in ats]
        x = np.full((len(rows), max(len(r[0]) for r in rows)), self.pad, np.int64); seen = np.zeros_like(x)
        for j, (ids, at, _) in enumerate(rows): x[j, :len(ids)] = ids; x[j, at] = self.mask; seen[j, :len(ids)] = 1
        got = self.net.run(None, {"input_ids": x, "attention_mask": seen, "position": np.array([r[1] for r in rows], np.int64), "target": np.array([r[0][r[1]] for r in rows], np.int64)})[0]
        out = [0.0] * len(words)
        for (_, _, k), p in zip(rows, got): out[k] += float(p)
        return out


KINDS = {"modernbert": ModernBert}


class Context:
    """選び直しの窓口。モデルがない・失敗したときは、元の文をそのまま返す。"""
    REACH = 60   # この文字数より離れた語は、選ぶときに見る範囲に入らない

    def __init__(self, config, log=print):
        self.log, self.model, self.error, self.pool = log, None, None, ThreadPoolExecutor(1, "context")
        name = config["context"]; self.settings = config["contexts"].get(name) if name != "none" else None
        if name != "none" and (not self.settings or self.settings.get("kind") not in KINDS): self.error = f"config.toml の [contexts.{name}] が正しくありません"; self.settings = None
        self.home = config.home

    def start(self):
        if not self.settings: return
        try: m = KINDS[self.settings["kind"]](self.settings, self.home); m.start(); self.model = m
        except Exception as e: self.error = f"文脈で語を選ぶ機能が動いていません: {e}"; self.log(self.error)

    def fix(self, text, spots, like):
        """spots: (始まり, 終わり, 今の語, 候補) の一覧。（直した文, 替えた [前, 後]）を返す。"""
        if not self.model or not spots: return text, []
        limit = self.settings.get("timeout_seconds", 2)
        try: return self.pool.submit(self._fix, text, spots, like, limit).result(limit + 1)
        except Exception as e: self.log(f"文脈での選び直しをやめて、元の文を使います: {e!r}"); return text, []

    def _fix(self, text, spots, like, limit):
        """前から順に選び、直した文で次を選ぶ。変わった語の近くだけ、もう一度見直す（迷う語どうしが影響し合うため）。時間が来たら、そこまでの結果を使う。"""
        spots = [list(s) for s in sorted(spots)]; first, n, end = [s[2] for s in spots], len(spots), time.monotonic() + limit
        clock, seen, changed = 0, [-1] * n, [0] * n   # いつ見たか、いつ変わったか。見た後に近くの語が変わっていなければ、見直さない
        for i in [*range(n), *range(n)]:
            a, b, now, words = spots[i]
            if seen[i] >= max([0] + [changed[j] for j in range(n) if j != i and abs(spots[j][0] - a) < self.REACH]): continue
            if time.monotonic() > end: self.log(f"文脈での選び直しが時間切れ（迷う語 {n} か所）。そこまでの結果を使います"); break
            s = self.model.score(text, a, b, [like.get(w, w) for w in words]); new = words[max(range(len(words)), key=s.__getitem__)]; seen[i] = clock
            if new == now: continue
            clock += 1; changed[i] = clock; text = text[:a] + new + text[b:]; spots[i][1:3] = [a + len(new), new]
            for later in spots[i + 1:]: later[0] += len(new) - (b - a); later[1] += len(new) - (b - a)
        return text, [[f, s[2]] for f, s in zip(first, spots) if f != s[2]]


def timed(f, *args): t = time.perf_counter(); r = f(*args); return r, int((time.perf_counter() - t) * 1000)
