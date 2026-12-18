"""Build the static GitHub Pages site in docs/ from the dashboard pages.

    python src/build_site.py

The dashboard pages are written as page bodies. This wraps each one in a full HTML
document (charset, viewport, base styles and a favicon), adds the site navigation bar,
and copies its data files.
Links between pages are relative, so the same files work in docs/ and when previewing
dashboard/ locally. GitHub Pages serves docs/ from the main branch.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.parse import quote

from grain_data import GRAINS, SPECIAL_CROPS

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dashboard"
OUT = ROOT / "docs"

# Page folders, relative to dashboard/ and docs/ ("" is the all-crops page), in nav order.
# A list entry is a dropdown menu: (menu label, [page folders]).
NAV = ["", "production", "exports", "margins", "feed", "canola", "wheat", "durum", "barley", "peas", "oats", "lentils", "soybeans", "corn",
       ("Special Crops", SPECIAL_CROPS), "methods"]
LABELS = {"": "Overview", "production": "Production", "exports": "Exports vs StatCan", "margins": "Producer Margins", "feed": "Feed Grains", "methods": "Methods",
          **{slug: cfg["title"].removesuffix(" Pipeline") for slug, cfg in GRAINS.items()}}
PAGES = [p for entry in NAV for p in (entry[1] if isinstance(entry, tuple) else [entry])]
assert set(GRAINS) <= set(PAGES), "every crop page needs a place in NAV"
DATA_FILES = ["data.json", "forecast.json"]
NO_CGC_WEEKLY = {"feed", "methods", "production"}  # pages that don't use CGC's weekly data get no stale-data notice
STALE_DAYS = 11  # same threshold as src/ingest.py: CGC publishes Thursday for the week ending the Sunday before

# Bar-chart favicons, embedded so every page has one without a separate file
# The all-crops page uses multicoloured bars on dark; each crop page gets its own colour.
CROP_COLORS = {
    "canola": "#f2c200", "wheat": "#c89b3c", "durum": "#e0662a", "barley": "#4e9a3a", "feed": "#7c5cc4", "margins": "#2a78d6", "production": "#1baf7a", "exports": "#3987e5",
    "peas": "#7cb342", "oats": "#cbb68a", "lentils": "#b5651d", "soybeans": "#a8a23c", "corn": "#e8a317",
    "flaxseed": "#5b7fb8", "rye": "#8d6e63", "beans": "#a0522d", "canaryseed": "#d4c05a", "chickpeas": "#d9a066",
    "mustard": "#c9a90a",
}


def favicon(page: str) -> str:
    """An inline SVG bar-chart favicon: the crop's colour on crop pages, multicoloured elsewhere."""
    if page in CROP_COLORS:
        bg, bars = CROP_COLORS[page], ["#101311"] * 3
    else:
        bg, bars = "#101311", ["#1baf7a", "#eb6834", "#3987e5"]
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        f"<rect width='32' height='32' rx='7' fill='{bg}'/>"
        f"<rect x='7' y='17' width='4' height='8' rx='1.5' fill='{bars[0]}'/>"
        f"<rect x='14' y='11' width='4' height='14' rx='1.5' fill='{bars[1]}'/>"
        f"<rect x='21' y='6' width='4' height='19' rx='1.5' fill='{bars[2]}'/>"
        "</svg>"
    )
    return "data:image/svg+xml," + quote(svg)


HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<link rel="icon" type="image/svg+xml" href="__FAVICON__">
<style>
  :root { color-scheme: light; padding-top: env(safe-area-inset-top, 0px); padding-bottom: env(safe-area-inset-bottom, 0px); }
  body { margin: 0; font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; background: #f9f9f7; }
  img { max-width: 100%; }
  [hidden] { display: none !important; }

  /* titles in title case: page and chart titles and the notes heading. Section headings (h2) are
     questions and stay in sentence case; generated card headlines are sentences too */
  h1, .panel-head h3, .notes > h3 { text-transform: capitalize; }

  /* sections spaced apart, each opened by a thin rule (hidden sections take no space) */
  .wrap > section, .wrap > footer { padding-top: 72px; border-top: 1px solid var(--border); }
  .wrap > section { margin-top: 24px; }
  .wrap > section > .section-head:first-child { margin-top: 0; }
  @media (max-width: 640px) { .wrap > section, .wrap > footer { padding-top: 48px; } .wrap > section { margin-top: 8px; } }

  /* the answer under a section's question: one line computed from the data each build */
  .answer { margin: 4px 0 0; font-size: 15px; line-height: 1.45; font-weight: 500; color: var(--ink); max-width: 95ch; }
  .answer:empty { display: none; }

  /* site navigation: sticks to the top, full width, uses each page's own theme tokens */
  .site-nav {
    position: sticky; top: 0; z-index: 5;
    margin: -28px -16px 24px;
    padding-top: env(safe-area-inset-top, 0px);
    background: var(--surface); border-bottom: 1px solid var(--border);
  }
  .site-nav-inner {
    max-width: 1240px; margin: 0 auto; padding: 0 16px;
    display: flex; align-items: center; gap: 4px 20px;
    overflow-x: auto; scrollbar-width: none;
  }
  .site-nav-inner::-webkit-scrollbar { display: none; }
  .site-nav .site-name {
    font: 500 11px/1 var(--mono, ui-monospace, monospace); letter-spacing: 0.08em; text-transform: uppercase;
    color: var(--muted); white-space: nowrap; margin-right: auto; padding: 14px 0;
  }
  .site-nav ul { list-style: none; margin: 0; padding: 0; display: flex; gap: 2px; }
  .site-nav a {
    display: block; padding: 13px 10px 11px; white-space: nowrap;
    font: 500 13px/1 var(--sans, system-ui, sans-serif); color: var(--ink-2); text-decoration: none;
    border-bottom: 2px solid transparent;
  }
  .site-nav a:hover { color: var(--ink); }
  .site-nav a[aria-current="page"] { color: var(--ink); font-weight: 600; border-bottom-color: var(--ink); }
  .site-nav a:focus-visible { outline: 2px solid var(--ink); outline-offset: -2px; }

  /* dropdown: opens below its label on wide screens; on narrow screens the bar scrolls sideways, so the menu
     opens as a full-width panel under the bar (fixed, so the scrolling bar doesn't clip it) */
  .site-nav details { display: flex; }
  .site-nav summary {
    list-style: none; cursor: pointer; padding: 13px 10px 11px; white-space: nowrap;
    font: 500 13px/1 var(--sans, system-ui, sans-serif); color: var(--ink-2); border-bottom: 2px solid transparent;
  }
  .site-nav summary::-webkit-details-marker { display: none; }
  .site-nav summary::after { content: " ▾"; font-size: 10px; }
  .site-nav details[open] summary::after { content: " ▴"; }
  .site-nav summary:hover { color: var(--ink); }
  .site-nav summary:focus-visible { outline: 2px solid var(--ink); outline-offset: -2px; }
  .site-nav summary.current { color: var(--ink); font-weight: 600; border-bottom-color: var(--ink); }
  .site-nav .menu { display: flex; gap: 2px; }
  @media (min-width: 1180px) {
    .site-nav-inner { overflow: visible; }
    .site-nav details { position: relative; }
    .site-nav .menu {
      position: absolute; top: 100%; left: 0; z-index: 6; flex-direction: column; min-width: 150px; padding: 4px;
      background: var(--surface); border: 1px solid var(--border); border-radius: 8px; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.14);
    }
    .site-nav .menu a { padding: 9px 10px; border-bottom: 0; border-radius: 4px; }
    .site-nav .menu a:hover { background: var(--hover); }
    .site-nav .menu a[aria-current="page"] { background: var(--chip); }
  }
  @media (max-width: 1179px) {
    .site-nav .menu {
      position: fixed; left: 0; right: 0; top: var(--menu-top, 42px); z-index: 6;
      display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 2px; padding: 6px 12px 10px;
      background: var(--surface); border-bottom: 1px solid var(--border); box-shadow: 0 8px 16px rgba(0, 0, 0, 0.12);
    }
    .site-nav .menu a { padding: 12px 10px; border-bottom: 0; border-radius: 4px; }
    .site-nav .menu a:hover { background: var(--hover); }
    .site-nav .menu a[aria-current="page"] { background: var(--chip); }
  }
  @media (max-width: 1320px) { .site-nav .site-name { display: none; } }
  .stale-notice {
    max-width: 1240px; margin: -8px auto 24px; padding: 10px 14px; border-radius: 8px; font-size: 13px;
    background: var(--surface); color: var(--ink); border: 1px solid var(--border); border-left: 4px solid #d99a00;
  }
</style>
"""


# closes an open dropdown on an outside click or Escape; places the narrow-screen panel under the bar
NAV_SCRIPT = """<script>
(function () {
  const menus = document.querySelectorAll(".site-nav details");
  const nav = document.querySelector(".site-nav");
  const place = () => nav && nav.style.setProperty("--menu-top", nav.getBoundingClientRect().bottom + "px");
  for (const d of menus) d.addEventListener("toggle", place);
  addEventListener("scroll", place, { passive: true });
  addEventListener("resize", place);
  document.addEventListener("click", (e) => { for (const d of menus) if (!d.contains(e.target)) d.open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") for (const d of menus) if (d.open) { d.open = false; d.querySelector("summary").focus(); } });
})();
</script>
"""


def stale_notice() -> str:
    """A notice under the navigation bar that appears, by the viewer's clock, once the CGC week shown is
    more than STALE_DAYS old, i.e. a weekly refresh was missed. The week comes from the overview's data."""
    meta = json.loads((SRC / "data.json").read_text())["meta"]
    week, ending = meta["latest_week"], meta["week_ending"]
    return f"""<div class="stale-notice" hidden>CGC data on this page ends at week {week} (week ending
<span class="stale-date"></span>). A newer week should have been published, so these numbers may be out of date.</div>
<script>
(function () {{
  const end = new Date("{ending}T00:00:00"), days = (Date.now() - end) / 864e5;
  if (days <= {STALE_DAYS}) return;
  const el = document.querySelector(".stale-notice");
  el.querySelector(".stale-date").textContent = end.toLocaleDateString("en-CA", {{ month: "short", day: "numeric", year: "numeric" }});
  el.hidden = false;
}})();
</script>
"""


def nav(page: str) -> str:
    """Navigation bar for `page`, with links relative to its folder."""
    up = "../" if page else ""

    def link(target: str) -> str:
        return (f'<a href="{up + (target + "/" if target else "") or "./"}"'
                + (' aria-current="page"' if target == page else "") + f">{LABELS[target]}</a>")

    items = []
    for entry in NAV:
        if isinstance(entry, tuple):
            label, targets = entry
            current = ' class="current"' if page in targets else ""
            items.append(f"<li><details><summary{current}>{label}</summary>"
                         f'<div class="menu">{"".join(link(t) for t in targets)}</div></details></li>')
        else:
            items.append(f"<li>{link(entry)}</li>")
    return (f'<nav class="site-nav" aria-label="Dashboards"><div class="site-nav-inner">'
            f'<span class="site-name">CGC grain dashboards</span><ul>{"".join(items)}</ul></div></nav>\n' + NAV_SCRIPT)


def main() -> None:
    """Rebuild docs/ from scratch: every page in NAV with its navigation bar and data files."""
    if OUT.exists():
        shutil.rmtree(OUT)
    for page in PAGES:
        src_dir, out_dir = SRC / page, OUT / page
        out_dir.mkdir(parents=True, exist_ok=True)
        body = (src_dir / "index.html").read_text()
        assert body.count('<div class="wrap">') == 1, f"{page or 'overview'}: expected one content wrapper"
        notice = "" if page in NO_CGC_WEEKLY else stale_notice()
        body = body.replace('<div class="wrap">', nav(page) + notice + '<div class="wrap">')
        (out_dir / "index.html").write_text(HEAD.replace("__FAVICON__", favicon(page)) + body + "\n</html>\n")
        for name in DATA_FILES:
            if (src_dir / name).exists():
                shutil.copyfile(src_dir / name, out_dir / name)
        print(f"docs/{page + '/' if page else ''}index.html")
    (OUT / ".nojekyll").write_text("")  # serve files as-is, no Jekyll processing


if __name__ == "__main__":
    main()
