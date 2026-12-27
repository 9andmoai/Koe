import array
import random
from koe.audio import RATE, split


def test_split_at_quiet():
    r = random.Random(0)
    a = array.array("h", (int(r.gauss(0, 3000)) for _ in range(RATE * 60)))
    for s in (20, 41): a[s * RATE:s * RATE + RATE // 2] = array.array("h", [0] * (RATE // 2))
    parts = split(a.tobytes(), 25)
    assert b"".join(parts) == a.tobytes() and [round(len(p) / 32000) for p in parts] == [20, 21, 19]


def test_short_is_whole(): assert split(b"\0\0" * RATE, 25) == [b"\0\0" * RATE]
