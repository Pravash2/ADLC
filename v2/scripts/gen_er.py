# ruff: noqa: E501  (long lines of embedded HTML and CSS)
"""Build er-diagram.html from the real tables and models.

Run from v2/:  uv run python scripts/gen_er.py
"""

import html
import inspect
import math
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy.dialects import postgresql

import adlc.core.models as domain
from adlc.db.tables import Base

OUT = Path(__file__).resolve().parents[1] / "er-diagram.html"
# Where each table sits in the overview picture: (x, y)
POS = {
    "users": (40, 50), "work_items": (300, 50), "approvals": (560, 50),
    "agents": (40, 210), "runs": (300, 210), "artifacts": (560, 210),
    "events": (300, 370), "orgs": (560, 370),
}  # fmt: skip
W, H = 170, 54
e = html.escape


def table_cards() -> str:
    out = []
    for table in Base.metadata.sorted_tables:
        rows = []
        for col in table.columns:
            kind = col.type.compile(dialect=postgresql.dialect())
            notes = []
            if col.primary_key:
                notes.append("PK")
            notes += [f"FK → {fk.column.table.name}" for fk in col.foreign_keys]
            if col.unique:
                notes.append("unique")
            if not col.nullable and not col.primary_key:
                notes.append("required")
            default = getattr(col.server_default, "arg", None)  # Identity has no .arg
            if default is not None:
                notes.append(f"default {default}")
            rows.append(
                f"<tr><td>{e(col.name)}</td><td>{e(kind)}</td><td>{e(', '.join(notes))}</td></tr>"
            )
        rules = [f"index {i.name}{' (unique)' if i.unique else ''}" for i in table.indexes]
        for c in table.constraints:
            if c.name and c.__class__.__name__ in ("UniqueConstraint", "CheckConstraint"):
                rules.append(f"{c.__class__.__name__.replace('Constraint', '').lower()} {c.name}")
        rule_html = f"<p class='rules'>{e('; '.join(rules))}</p>" if rules else ""
        out.append(
            f"<section class='card' id='t-{table.name}'><h3>{e(table.name)}</h3>"
            f"<div class='scroll'><table><thead><tr><th>column</th><th>type</th><th>notes</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>{rule_html}</section>"
        )
    return "\n".join(out)


def edges() -> list[tuple[str, str, str]]:
    found = []
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            for fk in col.foreign_keys:
                if col.name != "org_id":
                    found.append((table.name, fk.column.table.name, col.name))
    return found


def clip(src: str, dst: str) -> tuple[float, float, float, float]:
    """A line between two boxes, trimmed to their borders."""
    (x1, y1), (x2, y2) = POS[src], POS[dst]
    cx1, cy1, cx2, cy2 = x1 + W / 2, y1 + H / 2, x2 + W / 2, y2 + H / 2
    dx, dy = cx2 - cx1, cy2 - cy1

    def edge(cx: float, cy: float, sx: float) -> tuple[float, float]:
        t = min((W / 2) / abs(dx) if dx else math.inf, (H / 2) / abs(dy) if dy else math.inf)
        return cx + sx * dx * t, cy + sx * dy * t

    ax, ay = edge(cx1, cy1, 1)
    bx, by = edge(cx2, cy2, -1)
    return ax, ay, bx, by


def overview() -> str:
    parts = []
    for i, (a, b, col) in enumerate(edges()):
        x1, y1, x2, y2 = clip(a, b)
        # spread parallel lines a little so they do not sit on top of each other
        off = (i % 3 - 1) * 6
        parts.append(
            f"<line x1='{x1 + off:.0f}' y1='{y1 + off:.0f}' x2='{x2 + off:.0f}' y2='{y2 + off:.0f}' "
            f"class='edge' marker-end='url(#arrow)'><title>{e(a)}.{e(col)} → {e(b)}</title></line>"
        )
    for name, (x, y) in POS.items():
        cols = len(Base.metadata.tables[name].columns)
        parts.append(
            f"<a href='#t-{name}'><rect x='{x}' y='{y}' width='{W}' height='{H}' rx='8' class='box'/>"
            f"<text x='{x + W / 2}' y='{y + 24}' class='name'>{name}</text>"
            f"<text x='{x + W / 2}' y='{y + 42}' class='sub'>{cols} columns</text></a>"
        )
    return (
        "<svg viewBox='0 0 780 450' role='img' aria-label='Table relationships'>"
        "<defs><marker id='arrow' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' markerHeight='7' "
        "orient='auto-start-reverse'><path d='M0 0L10 5L0 10z' class='head'/></marker></defs>"
        + "".join(parts)
        + "</svg>"
    )


def domain_cards() -> str:
    out = []
    for name, cls in inspect.getmembers(domain, inspect.isclass):
        if not issubclass(cls, BaseModel) or cls.__module__ != domain.__name__ or name == "Model":
            continue
        rows = []
        for fname, field in cls.model_fields.items():
            kind = (
                str(field.annotation)
                .replace("typing.", "")
                .replace("<class '", "")
                .replace("'>", "")
            )
            note = "required" if field.is_required() else "optional"
            rows.append(f"<tr><td>{e(fname)}</td><td>{e(kind)}</td><td>{note}</td></tr>")
        doc = f"<p class='rules'>{e(inspect.getdoc(cls) or '')}</p>"
        out.append(
            f"<section class='card'><h3>{e(name)}</h3><div class='scroll'><table>"
            f"<thead><tr><th>field</th><th>type</th><th>notes</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>{doc}</section>"
        )
    return "\n".join(out)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ADLC v2 Data Models</title>
<style>
:root{--bg:#fbfaf7;--surface:#fff;--text:#1d1d1b;--muted:#6b6962;--line:#d9d6ce;--accent:#2f5bd3;--soft:#e9eefc;--code:#f3f1ec}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#161614;--surface:#1f1f1c;--text:#ecebe6;--muted:#a09d95;--line:#34332f;--accent:#8aa6ff;--soft:#232b44;--code:#2a2925}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:960px;margin:0 auto;padding:28px 16px 70px}h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 8px}h3{margin:0 0 8px;font-size:16px;font-family:ui-monospace,Menlo,monospace}
.sub{color:var(--muted);margin:0 0 16px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,430px),1fr));gap:14px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:600}td:first-child{font-family:ui-monospace,Menlo,monospace}
.rules{color:var(--muted);font-size:12.5px;margin:8px 0 0}.pic{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:8px}
svg{width:100%;height:auto;display:block}.box{fill:var(--soft);stroke:var(--accent);stroke-width:1.5}.name{text-anchor:middle;font:600 15px ui-monospace,Menlo,monospace;fill:var(--text)}
.sub,svg .sub{fill:var(--muted)}svg .sub{text-anchor:middle;font-size:12px}.edge{stroke:var(--muted);stroke-width:1.5;fill:none}.head{fill:var(--muted)}a{cursor:pointer}
</style></head><body><main>
<h1>ADLC v2 data models</h1>
<p class="sub">Generated from the real code by <code>scripts/gen_er.py</code>: the tables in <code>src/adlc/db/tables.py</code> and the models in <code>src/adlc/core/models.py</code>. Re-run the script after a change.</p>
<h2>How the tables connect</h2>
<p class="sub">An arrow points to the table it refers to. Every table also has <code>org_id</code> pointing to <code>orgs</code>, left out to keep the picture readable. Click a box to jump to its columns.</p>
<div class="pic">@@OVERVIEW@@</div>
<h2>Tables (Postgres)</h2><div class="grid">@@TABLES@@</div>
<h2>Domain models (Pydantic, validated in code)</h2><div class="grid">@@DOMAIN@@</div>
</main></body></html>
"""


# ---- the full-screen diagram: every table as a box with its columns -------------------------

OUT_FULL = Path(__file__).resolve().parents[1] / "er-full.html"
BOX_W, HEAD_H, ROW_H = 330, 32, 21
FULL_POS = {
    "orgs": (0, 0), "users": (0, 190), "agents": (0, 470),
    "work_items": (520, 0), "events": (520, 540),
    "runs": (1040, 0), "artifacts": (1560, 0), "approvals": (1560, 330),
}  # fmt: skip


def short_type(kind: str) -> str:
    k = kind.lower().replace("timestamp with time zone", "timestamptz")
    return k.replace("character varying", "varchar")


def box_height(name: str) -> int:
    return HEAD_H + ROW_H * len(Base.metadata.tables[name].columns) + 8


def row_y(table: str, column: str) -> float:
    names = [c.name for c in Base.metadata.tables[table].columns]
    return FULL_POS[table][1] + HEAD_H + ROW_H * names.index(column) + ROW_H / 2


def full_boxes() -> str:
    parts = []
    for table in Base.metadata.sorted_tables:
        x, y = FULL_POS[table.name]
        parts.append(f"<g class='tbl' data-t='{table.name}'>")
        parts.append(
            f"<rect x='{x}' y='{y}' width='{BOX_W}' height='{box_height(table.name)}' rx='10' class='fbox'/>"
            f"<path d='M{x} {y + HEAD_H}V{y + 10}a10 10 0 0 1 10 -10H{x + BOX_W - 10}a10 10 0 0 1 10 10V{y + HEAD_H}Z' class='fhead'/>"
            f"<text x='{x + 14}' y='{y + 21}' class='ftitle'>{e(table.name)}</text>"
        )
        for i, col in enumerate(table.columns):
            cy = y + HEAD_H + ROW_H * i + 15
            tag = "PK" if col.primary_key else ("FK" if col.foreign_keys else "")
            kind = short_type(col.type.compile(dialect=postgresql.dialect()))
            req = "" if col.nullable or col.primary_key else " *"
            parts.append(
                f"<text x='{x + 12}' y='{cy}' class='ftag'>{tag}</text>"
                f"<text x='{x + 40}' y='{cy}' class='fcol'>{e(col.name)}{req}</text>"
                f"<text x='{x + BOX_W - 12}' y='{cy}' class='ftype'>{e(kind)}</text>"
            )
        parts.append("</g>")
    return "".join(parts)


def full_edges() -> str:
    parts = []
    for src, dst, col in edges():
        sx, _ = FULL_POS[src]
        dx, _ = FULL_POS[dst]
        ys, yd = row_y(src, col), row_y(dst, "id")
        if sx == dx:  # same column: loop out on the left side
            x1 = x2 = sx
            c1, c2 = x1 - 70, x2 - 70
        elif dx > sx:  # target is to the right
            x1, x2 = sx + BOX_W, dx
            c1, c2 = x1 + 90, x2 - 90
        else:
            x1, x2 = sx, dx + BOX_W
            c1, c2 = x1 - 90, x2 + 90
        parts.append(
            f"<path d='M{x1} {ys}C{c1} {ys} {c2} {yd} {x2} {yd}' class='fedge' "
            f"data-a='{src}' data-b='{dst}' marker-end='url(#farrow)'>"
            f"<title>{e(src)}.{e(col)} → {e(dst)}.id</title></path>"
        )
    return "".join(parts)


FULL_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ADLC v2 ER Diagram</title>
<style>
:root{--bg:#fbfaf7;--surface:#fff;--text:#1d1d1b;--muted:#6b6962;--line:#c9c5bb;--accent:#2f5bd3;--soft:#e9eefc}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#161614;--surface:#1f1f1c;--text:#ecebe6;--muted:#a09d95;--line:#4a4944;--accent:#8aa6ff;--soft:#232b44}}
*{box-sizing:border-box}html,body{height:100%;margin:0;overflow:hidden;background:var(--bg);color:var(--text);font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
#bar{position:fixed;top:10px;left:10px;right:10px;z-index:2;display:flex;gap:8px;align-items:center;flex-wrap:wrap;pointer-events:none}
#bar>*{pointer-events:auto}button{font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer}
button:hover{border-color:var(--accent)}#hint{color:var(--muted);background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:6px 12px}
svg{width:100vw;height:100vh;display:block;cursor:grab;touch-action:none}svg.drag{cursor:grabbing}
.fbox{fill:var(--surface);stroke:var(--line);stroke-width:1.5}.fhead{fill:var(--soft);stroke:var(--accent);stroke-width:1}
.ftitle{font:700 15px ui-monospace,Menlo,monospace;fill:var(--text)}.fcol{font:13px ui-monospace,Menlo,monospace;fill:var(--text)}
.ftype{font:12px ui-monospace,Menlo,monospace;fill:var(--muted);text-anchor:end}.ftag{font:700 10px -apple-system,sans-serif;fill:var(--accent)}
.fedge{fill:none;stroke:var(--muted);stroke-width:1.4;opacity:.55}.fedge.on{stroke:var(--accent);stroke-width:2.4;opacity:1}
.dim{opacity:.25}.tbl{cursor:pointer}#farrow path{fill:var(--muted)}
</style></head><body>
<div id="bar"><button id="fit">Fit to screen</button><button id="full">Full screen</button><button id="in">+</button><button id="out">&minus;</button>
<span id="hint">Drag to move, scroll to zoom, click a table to highlight its links. * = required. Links to orgs (org_id) are left out.</span></div>
<svg id="s" viewBox="@@VIEW@@" role="img" aria-label="ER diagram">
<defs><marker id="farrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L10 5L0 10z"/></marker></defs>
<g id="edges">@@EDGES@@</g><g id="boxes">@@BOXES@@</g></svg>
<script>
const svg = document.getElementById("s");
const home = svg.getAttribute("viewBox").split(" ").map(Number);
let [vx, vy, vw, vh] = home;
const apply = () => svg.setAttribute("viewBox", [vx, vy, vw, vh].join(" "));
function fit() {
  const r = svg.getBoundingClientRect(), k = Math.max(home[2] / r.width, home[3] / r.height);
  vw = r.width * k; vh = r.height * k; vx = home[0] - (vw - home[2]) / 2; vy = home[1] - (vh - home[3]) / 2; apply();
}
function zoom(f, cx, cy) {
  const r = svg.getBoundingClientRect();
  const px = vx + ((cx ?? r.width / 2) / r.width) * vw, py = vy + ((cy ?? r.height / 2) / r.height) * vh;
  vw *= f; vh *= f; vx = px - ((cx ?? r.width / 2) / r.width) * vw; vy = py - ((cy ?? r.height / 2) / r.height) * vh; apply();
}
svg.addEventListener("wheel", (ev) => { ev.preventDefault(); zoom(ev.deltaY > 0 ? 1.1 : 0.9, ev.clientX, ev.clientY); }, { passive: false });
let drag = null;
svg.addEventListener("pointerdown", (ev) => { drag = { x: ev.clientX, y: ev.clientY, moved: false }; svg.setPointerCapture(ev.pointerId); svg.classList.add("drag"); });
svg.addEventListener("pointermove", (ev) => {
  if (!drag) return;
  const r = svg.getBoundingClientRect(), dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
  if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
  vx -= (dx / r.width) * vw; vy -= (dy / r.height) * vh; drag.x = ev.clientX; drag.y = ev.clientY; apply();
});
svg.addEventListener("pointerup", () => { svg.classList.remove("drag"); setTimeout(() => (drag = null), 0); });
let picked = null;
function highlight(name) {
  picked = picked === name ? null : name;
  document.querySelectorAll(".fedge").forEach((p) => p.classList.toggle("on", !!picked && (p.dataset.a === picked || p.dataset.b === picked)));
  const linked = new Set(picked ? [picked] : []);
  document.querySelectorAll(".fedge.on").forEach((p) => { linked.add(p.dataset.a); linked.add(p.dataset.b); });
  document.querySelectorAll(".tbl").forEach((g) => g.classList.toggle("dim", !!picked && !linked.has(g.dataset.t)));
}
document.querySelectorAll(".tbl").forEach((g) => g.addEventListener("click", () => { if (!drag || !drag.moved) highlight(g.dataset.t); }));
document.getElementById("fit").onclick = fit;
document.getElementById("in").onclick = () => zoom(0.8);
document.getElementById("out").onclick = () => zoom(1.25);
document.getElementById("full").onclick = () => {
  try { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); } catch (err) { /* not allowed here */ }
};
addEventListener("keydown", (ev) => { if (ev.key === "f") document.getElementById("full").click(); if (ev.key === "0") fit(); });
addEventListener("resize", fit);
fit();
</script></body></html>
"""


def write_full() -> None:
    width = max(x for x, _ in FULL_POS.values()) + BOX_W + 40
    height = max(y + box_height(n) for n, (_, y) in FULL_POS.items()) + 40
    page = FULL_PAGE.replace("@@VIEW@@", f"-20 -20 {width} {height}")
    page = page.replace("@@EDGES@@", full_edges()).replace("@@BOXES@@", full_boxes())
    OUT_FULL.write_text(page, encoding="utf-8")
    print(f"wrote {OUT_FULL}")


def main() -> None:
    page = PAGE.replace("@@OVERVIEW@@", overview()).replace("@@TABLES@@", table_cards())
    OUT.write_text(page.replace("@@DOMAIN@@", domain_cards()), encoding="utf-8")
    print(f"wrote {OUT}")
    write_full()


if __name__ == "__main__":
    main()
