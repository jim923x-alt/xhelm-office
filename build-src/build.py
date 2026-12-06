"""Assemble app.html from app.tpl.html + blocks ported verbatim from the classic index.html."""
import sys
from pathlib import Path
SRC = Path(sys.argv[1]); TPL = Path(__file__).with_name("app.tpl.html")
L = (SRC / "index.html").read_text().splitlines()
def block(start, stop):
    i = next(n for n, l in enumerate(L) if l.startswith(start)); j = next(n for n in range(i + 1, len(L)) if L[n].startswith(stop))
    return "\n".join(L[i:j])
icons = block("const ICONS={", "const CHIPS=")
tasklist = block("const TASKLIST={", "let openOwner")
modeljs = block("// ---------- Model settings ----------", "function renderAll")
modelcss = "\n".join(l for l in L if l.startswith(".mp"))
pref = (".breathe", "@keyframes breathe", ".blink", "@keyframes blink", ".antenna", "@keyframes ant", ".wrench", ".typing .wrench", "@keyframes spin",
        ".clip", "@keyframes bob", ".zz", "@keyframes zz", ".helm", ".typing .helm", ".sweep", ".blip")
iconcss = "\n".join(l for l in L if l.startswith(pref))
t = TPL.read_text()
for k, v in (("/*ICONS*/", icons), ("/*TASKLIST*/", tasklist), ("/*MODELJS*/", modeljs), ("/*MODELCSS*/", modelcss), ("/*ICONCSS*/", iconcss)):
    assert t.count(k) == 1, k; t = t.replace(k, v)
(SRC / "app.html").write_text(t); print("app.html", len(t))
