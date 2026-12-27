"""自動試験用の、文字を入れる窓。中身をファイルに書き出す。使い方: python target.py <出力> <題名> [ignore]"""
import sys
import tkinter as tk
from pathlib import Path

out, title = Path(sys.argv[1]), sys.argv[2]
root = tk.Tk(); root.title(title); root.geometry("560x160+80+80"); root.attributes("-topmost", True)
t = tk.Text(root, font=("Yu Gothic UI", 13)); t.pack(fill="both", expand=True); t.focus_set()
if "ignore" in sys.argv: t.bind("<<Paste>>", lambda e: "break"); t.bind("<Control-v>", lambda e: "break")
def dump():
    tmp = out.with_suffix(".tmp"); tmp.write_text(t.get("1.0", "end-1c"), encoding="utf-8")
    try: tmp.replace(out)
    except PermissionError: pass
    root.after(60, dump)
dump(); root.mainloop()
