#!/usr/bin/env python3
"""Build the newspaper-style AI Briefing website ("The AI Labs Gazette") from the
archive artifact HTML.

Usage: python3 tools/build.py [source/archive.html] [output_dir]

The archive (the "AI Briefing Archive" artifact) is the single source of truth.
Each <article class="day" id="d-YYYY-MM-DD"> becomes one issue page; the newest
issue is also the front page (index.html), and archive.html lists every issue.
Generated pages are fully rebuilt on every run; never edit them by hand.
"""
import html
import re
import sys
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "source" / "archive.html"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT
PAPER = "The AI Labs Gazette"
MOTTO = "What the frontier labs shipped, and why it matters to a London quant"


# ---------------------------------------------------------------- helpers
def text(el):
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el else ""


def inner(el):
    return "".join(str(c) for c in el.contents) if el else ""


def plain(fragment):
    return BeautifulSoup(fragment, "html.parser").get_text(" ", strip=True)


def iso_from_id(day_id):
    return day_id[2:]


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')}"


def short_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "desk"


def split_headline(li):
    """Top-3 items are '<strong>Headline</strong>: standfirst'."""
    li = BeautifulSoup(str(li), "html.parser").li
    tags = "".join(str(t) for t in li.find_all("span", class_="tag", recursive=False))
    for t in li.find_all("span", class_="tag", recursive=False):
        t.decompose()
    strong = li.find("strong")
    if not strong:
        return tags, inner(li), ""
    head = inner(strong)
    strong.decompose()
    rest = inner(li).strip()
    rest = re.sub(r"^\s*[:–—-]\s*", "", rest)
    if rest[:1].islower():
        rest = rest[0].upper() + rest[1:]
    return tags, head, rest


# ---------------------------------------------------------------- parsing
def parse_day(day):
    """Turn one archive <article class="day"> into a plain structure."""
    header = day.find("header")
    info = {
        "iso": iso_from_id(day["id"]),
        "window": text(header.find(class_="window")) if header else "",
        "tops": [],      # list of (label, [(tags, head, standfirst)])
        "desks": [],     # list of dict(name, id, stories=[...])
        "brief": [],     # list of li inner html
        "quiet": "",
        "leaders": [],   # list of (label, paras_html)
        "notes": "",
    }
    n = 0
    for child in day.find_all(recursive=False):
        cls = child.get("class") or []
        if "top3" in cls:
            label = text(child.find(class_="eyebrow")) or "Top stories"
            info["tops"].append((label, [split_headline(li) for li in child.find_all("li")]))
        elif "lab" in cls:
            name = text(child.find("h3"))
            cards = child.find_all("article", class_="card")
            ul = child.find("ul", recursive=False)
            if ul is not None and not cards:
                info["brief"] += [inner(li) for li in ul.find_all("li", recursive=False)]
                continue
            stories = []
            for c in cards:
                n += 1
                stories.append(parse_card(c, f"s{n}"))
            if stories:
                info["desks"].append({"name": name, "id": "desk-" + slug(name), "stories": stories})
        elif "quiet" in cls:
            q = BeautifulSoup(inner(child), "html.parser")
            s = q.find("strong")
            if s:
                s.decompose()
            info["quiet"] = inner(q).strip()
        elif "why" in cls:
            label = text(child.find(class_="eyebrow")) or "Why it matters"
            info["leaders"].append((label, "".join(str(p) for p in child.find_all("p"))))
        elif child.name == "footer":
            info["notes"] = inner(child)
    return info


def parse_card(card, sid):
    h4 = card.find("h4")
    kicker = "".join(str(t) for t in h4.find_all("span", class_="tag")) if h4 else ""
    if h4:
        for t in h4.find_all("span", class_="tag"):
            t.decompose()
    head = inner(h4).strip() if h4 else ""
    rows, sources = [], ""
    dl = card.find("dl")
    if dl:
        for dt in dl.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            label = text(dt)
            if label.lower().startswith("source"):
                sources = inner(dd)
            else:
                rows.append((label, inner(dd)))
    extra = []
    for el in card.find_all(["p", "ul"], recursive=False):
        extra.append(f'<ul class="list">{inner(el)}</ul>' if el.name == "ul" else f"<p>{inner(el)}</p>")
    return {"id": sid, "kicker": kicker, "head": head, "rows": rows, "sources": sources, "extra": extra}


# ---------------------------------------------------------------- rendering
def render_story(s, lead=False):
    body = []
    for i, (label, val) in enumerate(s["rows"]):
        cls = "what" if i == 0 else ""
        body.append(f'<p class="{cls}"><b class="lbl">{html.escape(label)}</b> {val}</p>')
    body += s["extra"]
    src = f'<p class="src"><b class="lbl">Sources</b> {s["sources"]}</p>' if s["sources"] else ""
    return (
        f'<article class="story{" first" if lead else ""}" id="{s["id"]}">'
        f'<div class="kicker">{s["kicker"] or "&nbsp;"}</div>'
        f'<h4><a class="hl" href="#{s["id"]}">{s["head"]}</a></h4>'
        f'<div class="copy">{"".join(body)}</div>{src}</article>'
    )


def render_issue(info, prefix, prev_link, next_link):
    out = []
    stories = [s for d in info["desks"] for s in d["stories"]]

    # ticker of every headline
    ticks = "".join(
        f'<a href="#{s["id"]}">{plain(s["head"])}</a><span class="dot" aria-hidden="true">◆</span>'
        for s in stories
    )
    if ticks:
        out.append(
            '<div class="ticker" aria-label="Today\'s headlines"><span class="tk-label">Latest</span>'
            f'<div class="tk-viewport"><div class="tk-track">{ticks}<span class="tk-dup" aria-hidden="true">{ticks}</span></div></div></div>'
        )

    out.append(f'<p class="window"><span class="lbl">Coverage</span> {html.escape(info["window"])}</p>')

    tops = list(info["tops"])
    if tops and tops[0][1]:
        _, items = tops.pop(0)
        tg, h, s = items[0]
        seconds = "".join(
            f'<article class="second"><div class="kicker">{t or "Top story"}</div><h3>{hh}</h3><p>{ss}</p></article>'
            for t, hh, ss in items[1:]
        )
        index = "".join(
            f'<li><a href="#{d["id"]}" class="ix-desk">{html.escape(d["name"])}</a>'
            + "".join(f'<a href="#{st["id"]}" class="ix-story">{plain(st["head"])}</a>' for st in d["stories"])
            + "</li>"
            for d in info["desks"]
        )
        quiet = (
            f'<aside class="quiet"><h3 class="box-h">Quiet desks</h3><p>{info["quiet"]}</p></aside>'
            if info["quiet"] else ""
        )
        out.append(
            '<section class="front">'
            f'<div class="lead"><div class="kicker">{tg or "Lead story"}</div>'
            f'<h2 class="lead-h">{h}</h2><p class="standfirst">{s}</p>'
            f'<nav class="inside" aria-label="Inside today"><h3 class="box-h">Inside today</h3><ol>{index}</ol></nav></div>'
            f'<div class="rail">{seconds}{quiet}</div></section>'
        )
        info = dict(info, quiet="")

    for label, items in tops:  # e.g. a morning edition inside the same day
        lis = "".join(f"<li><b>{h}</b> {s}</li>" for _, h, s in items)
        out.append(f'<section class="desk"><header class="desk-h"><h3>{html.escape(label)}</h3></header><ol class="list">{lis}</ol></section>')

    for d in info["desks"]:
        n = len(d["stories"])
        body = "".join(render_story(s, lead=(i == 0)) for i, s in enumerate(d["stories"]))
        out.append(
            f'<section class="desk" id="{d["id"]}"><header class="desk-h"><h3>{html.escape(d["name"])}</h3>'
            f'<span class="count">{n} {"story" if n == 1 else "stories"}</span></header>'
            f'<div class="cols">{body}</div></section>'
        )

    if info["brief"]:
        lis = "".join(f"<li>{b}</li>" for b in info["brief"])
        out.append(
            '<section class="desk inbrief" id="in-brief"><header class="desk-h"><h3>In brief</h3>'
            f'<span class="count">{len(info["brief"])} items</span></header><ol class="briefs">{lis}</ol></section>'
        )
    if info["quiet"]:
        out.append(f'<aside class="quiet wide"><h3 class="box-h">Quiet desks</h3><p>{info["quiet"]}</p></aside>')

    for label, paras in info["leaders"]:
        sub = re.sub(r"(?i)^why it matters\s*·?\s*", "", label)
        out.append(
            '<section class="leader" id="leader"><div class="leader-h"><span class="box-h">The leader</span>'
            f'<h3>Why it matters{(" · " + html.escape(sub)) if sub else ""}</h3></div>'
            f'<div class="leader-body">{paras}</div></section>'
        )
    if info["notes"]:
        out.append(f'<p class="notes"><span class="lbl">Correspondents\' note</span> {info["notes"]}</p>')

    def pcard(link, label, cls):
        if not link:
            return '<span></span>'
        return f'<a class="pg {cls}" href="{prefix}{link[0]}"><span class="lbl">{label}</span><b>{link[1]}</b></a>'

    out.append(
        '<nav class="pager" aria-label="Issues">'
        + pcard(prev_link, "&larr; Previous issue", "prev")
        + pcard(next_link, "Next issue &rarr;", "next")
        + "</nav>"
    )
    return "".join(out), len(stories), len(info["desks"])


CSS = r"""
/* Layout: broadsheet. Masthead with ears and edition bar, headline ticker, front page (lead + index | rail), desks in flowing columns with a lead story each, in-brief grid, leader box, issue pager; back issues as a grid of issue cards */
:root{
  --paper:#f3f2ed; --sheet:#fcfcfa; --ink:#121416; --muted:#5d6268; --rule:#cfd0c9;
  --accent:#b3261e; --accent-ink:#ffffff; --accent-soft:#f6e3e0; --blue:#1e4f8f;
  --warn:#8a5300; --warn-soft:#f5e8cd; --noise:.05;
  --mast:"UnifrakturMaguntia","Old English Text MT",Georgia,serif;
  --head:"Playfair Display","Bodoni 72",Didot,Georgia,serif;
  --body:"Newsreader",Georgia,"Times New Roman",serif;
  --mono:"IBM Plex Mono",ui-monospace,Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --paper:#0d0f11; --sheet:#15181b; --ink:#ebe9e3; --muted:#9ea3a8; --rule:#2f3438;
  --accent:#ff6b5e; --accent-ink:#15181b; --accent-soft:#2e1a18; --blue:#8db4ea;
  --warn:#e8b866; --warn-soft:#352915; --noise:.035; color-scheme:dark}}
:root[data-theme="dark"]{
  --paper:#0d0f11; --sheet:#15181b; --ink:#ebe9e3; --muted:#9ea3a8; --rule:#2f3438;
  --accent:#ff6b5e; --accent-ink:#15181b; --accent-soft:#2e1a18; --blue:#8db4ea;
  --warn:#e8b866; --warn-soft:#352915; --noise:.035; color-scheme:dark}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:56px}
html,body{margin:0}
body{background:var(--paper);color:var(--ink);font:17px/1.6 var(--body);
  padding-left:max(10px,env(safe-area-inset-left,0px));padding-right:max(10px,env(safe-area-inset-right,0px));padding-block:18px 48px}
body::before{content:"";position:fixed;inset:0;pointer-events:none;opacity:var(--noise);z-index:0;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")}
.progress{position:fixed;top:0;left:0;height:3px;width:0;background:var(--accent);z-index:20}
.sheet{position:relative;z-index:1;max-width:1240px;margin:0 auto;background:var(--sheet);
  border:1px solid var(--rule);box-shadow:0 1px 0 var(--rule),0 18px 40px -24px rgba(0,0,0,.35);
  padding:18px clamp(14px,3.2vw,44px) 36px}
a{color:var(--blue);text-underline-offset:2px;overflow-wrap:anywhere}
a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}

/* masthead */
.mast{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:16px;padding-bottom:6px}
.ear{border:1px solid var(--ink);padding:7px 10px;font:500 11px/1.45 var(--mono);letter-spacing:.06em;text-transform:uppercase;max-width:220px}
.ear b{display:block;font:700 22px/1.1 var(--head);letter-spacing:0;text-transform:none}
.ear.r{justify-self:end;text-align:right}
.title{text-align:center;min-width:0}
.title h1{font:400 clamp(40px,8.4vw,96px)/.95 var(--mast);margin:0;letter-spacing:.005em}
.title h1 a{color:var(--ink);text-decoration:none}
.motto{font:italic 15px var(--body);color:var(--muted);margin:6px 0 0}
.edbar{display:grid;grid-template-columns:1fr auto 1fr;gap:10px;border-top:3px solid var(--ink);border-bottom:1px solid var(--ink);
  outline:1px solid var(--ink);outline-offset:3px;margin:10px 0 0;padding:6px 2px;font:600 12px var(--mono);letter-spacing:.08em;text-transform:uppercase}
.edbar span:nth-child(2){text-align:center}
.edbar span:last-child{text-align:right}
.topnav{position:sticky;top:0;z-index:10;background:var(--sheet);display:flex;gap:4px 20px;overflow-x:auto;scrollbar-width:none;
  border-bottom:1px solid var(--rule);margin-top:12px;padding:9px 0;font:600 11.5px var(--mono);letter-spacing:.08em;text-transform:uppercase;white-space:nowrap}
.topnav::-webkit-scrollbar{display:none}
.topnav a{color:var(--ink);text-decoration:none;padding-bottom:2px;border-bottom:2px solid transparent}
.topnav a:hover,.topnav a[aria-current="page"]{border-bottom-color:var(--accent)}
.topnav .sep{color:var(--rule)}

/* ticker */
.ticker{display:flex;align-items:stretch;border-bottom:1px solid var(--ink);margin:0;min-width:0}
.tk-label{background:var(--accent);color:var(--accent-ink);font:700 11px var(--mono);letter-spacing:.12em;text-transform:uppercase;padding:9px 12px;flex:none;display:flex;align-items:center}
.tk-viewport{overflow:hidden;flex:1;min-width:0;mask-image:linear-gradient(90deg,transparent,#000 3%,#000 97%,transparent)}
.tk-track{display:inline-flex;white-space:nowrap;animation:tick 70s linear infinite;padding:8px 0}
.tk-track:hover{animation-play-state:paused}
.tk-track a,.tk-dup a{color:var(--ink);text-decoration:none;font:600 15px var(--head);padding:0 4px}
.tk-track a:hover{color:var(--accent)}
.tk-dup{display:inline-flex}
.dot{color:var(--accent);font-size:9px;padding:0 14px;align-self:center}
@keyframes tick{from{transform:translateX(0)}to{transform:translateX(-50%)}}
@media (prefers-reduced-motion:reduce){.tk-track{animation:none}.tk-viewport{overflow-x:auto}.tk-dup{display:none}html{scroll-behavior:auto}}

.window{color:var(--muted);font-size:14px;font-style:italic;margin:12px 0 20px;max-width:95ch}
.lbl{font:600 10.5px var(--mono);font-style:normal;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);margin-right:5px}
.kicker{font:600 11px var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--accent);margin-bottom:6px}
.kicker .tag,.second .tag,.lead .tag{background:none;padding:0;color:inherit;margin:0 6px 0 0}
.tag{font:500 10.5px var(--mono);letter-spacing:.06em;text-transform:uppercase;padding:1px 6px;border-radius:2px;background:var(--accent-soft);color:var(--accent);margin-right:6px}
.tag.warn{background:var(--warn-soft);color:var(--warn)}
.kicker .tag.warn{color:var(--warn)}
.box-h{display:block;font:700 11px var(--mono);letter-spacing:.12em;text-transform:uppercase;margin:0 0 8px}

/* front page */
.front{display:grid;grid-template-columns:minmax(0,1.85fr) minmax(0,1fr);gap:0 32px;border-bottom:3px double var(--ink);padding-bottom:24px;margin-bottom:26px}
.lead{border-right:1px solid var(--rule);padding-right:32px;min-width:0}
.lead-h{font:900 clamp(34px,5.4vw,68px)/1.02 var(--head);margin:0 0 14px;text-wrap:balance;letter-spacing:-.015em}
.standfirst{font-size:21px;line-height:1.5;margin:0 0 22px}
.standfirst::first-letter{float:left;font:900 4.1em/.8 var(--head);padding:.08em .1em 0 0;color:var(--accent)}
.inside{border-top:1px solid var(--ink);padding-top:12px}
.inside ol{list-style:none;margin:0;padding:0;columns:2 250px;column-gap:28px;counter-reset:ix}
.inside li{break-inside:avoid;margin:0 0 12px;counter-increment:ix}
.ix-desk{display:block;font:700 11px var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--accent);text-decoration:none}
.ix-desk::before{content:counter(ix,decimal-leading-zero) "  ";color:var(--muted)}
.ix-story{display:block;color:var(--ink);text-decoration:none;font-size:15px;line-height:1.35;margin-top:3px}
.ix-story:hover{color:var(--accent)}
.rail{display:flex;flex-direction:column;gap:18px;min-width:0}
.second{border-bottom:1px solid var(--rule);padding-bottom:16px}
.second h3{font:800 25px/1.12 var(--head);margin:0 0 8px;text-wrap:balance}
.second p{margin:0;font-size:16px}
.quiet{background:var(--paper);border:1px solid var(--rule);padding:12px 14px;font-size:14.5px;color:var(--muted)}
.quiet .box-h{color:var(--ink)}
.quiet p{margin:0}
.quiet.wide{margin:0 0 26px}

/* desks */
.desk{margin:0 0 30px}
.desk-h{display:flex;align-items:baseline;justify-content:space-between;gap:12px;border-top:4px solid var(--ink);border-bottom:1px solid var(--ink);padding:6px 0 5px;margin:0 0 16px}
.desk-h h3{font:800 clamp(22px,2.6vw,30px)/1.1 var(--head);margin:0;letter-spacing:-.005em}
.desk-h .count{font:600 11px var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
.cols{column-width:330px;column-gap:32px;column-rule:1px solid var(--rule)}
.story{break-inside:avoid-column;margin:0 0 22px;padding-bottom:18px;border-bottom:1px solid var(--rule)}
.story h4{font:800 23px/1.15 var(--head);margin:0 0 10px;text-wrap:balance}
.story.first h4{font-size:clamp(26px,2.9vw,34px);line-height:1.08}
.hl{color:inherit;text-decoration:none;background:linear-gradient(var(--accent),var(--accent)) 0 100%/0 2px no-repeat;transition:background-size .25s}
.hl:hover{background-size:100% 2px}
.copy p{margin:0 0 9px;font-size:16px;hyphens:auto}
.copy .list{margin:0;padding-left:18px;font-size:15.5px}
.copy .list li{margin-bottom:8px}
.src{margin:8px 0 0;font-size:13px;border-top:1px dotted var(--rule);padding-top:7px}
.src a{margin-right:10px}

/* in brief */
.briefs{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,330px),1fr));gap:0 32px;counter-reset:b}
.briefs li{counter-increment:b;position:relative;padding:10px 0 12px 44px;border-bottom:1px solid var(--rule);font-size:15.5px}
.briefs li::before{content:counter(b,decimal-leading-zero);position:absolute;left:0;top:8px;font:800 24px/1 var(--head);color:var(--accent)}

/* leader */
.leader{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2.4fr);gap:24px;border:2px solid var(--ink);padding:20px 24px;margin:6px 0 26px;background:var(--sheet);position:relative}
.leader::after{content:"";position:absolute;inset:5px;border:1px solid var(--ink);pointer-events:none}
.leader-h .box-h{color:var(--accent)}
.leader-h h3{font:italic 800 clamp(26px,3vw,36px)/1.08 var(--head);margin:0}
.leader-body p{margin:0;font-size:18.5px;line-height:1.6;column-width:300px;column-gap:28px}
.leader-body p::first-letter{font:900 3.2em/.8 var(--head);float:left;padding:.06em .08em 0 0;color:var(--accent)}

.notes{font-size:13px;color:var(--muted);border-top:1px solid var(--rule);padding-top:10px;margin:0 0 18px}
.pager{display:grid;grid-template-columns:1fr 1fr;gap:12px;border-top:4px double var(--ink);padding-top:14px}
.pg{display:flex;flex-direction:column;gap:2px;border:1px solid var(--rule);padding:10px 14px;text-decoration:none;color:var(--ink);transition:border-color .2s}
.pg:hover{border-color:var(--accent)}
.pg b{font:800 20px var(--head)}
.pg.next{text-align:right}
code{font-family:var(--mono);font-size:.86em}
.num{font-variant-numeric:tabular-nums}

/* back issues */
.month{font:800 28px var(--head);border-top:4px solid var(--ink);border-bottom:1px solid var(--ink);padding:6px 0;margin:26px 0 16px}
.month:first-of-type{margin-top:8px}
.issues{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,280px),1fr));gap:16px}
.issue{display:flex;flex-direction:column;gap:8px;border:1px solid var(--rule);padding:14px 16px 16px;text-decoration:none;color:var(--ink);background:var(--sheet);height:100%;transition:transform .2s,border-color .2s,box-shadow .2s}
.issue:hover{transform:translateY(-2px);border-color:var(--ink);box-shadow:0 10px 24px -18px rgba(0,0,0,.6)}
.issue .no{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid var(--rule);padding-bottom:6px}
.issue .no b{font:900 30px/1 var(--head);color:var(--accent)}
.issue .no span{font:600 11px var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.issue .h{font:800 20px/1.2 var(--head);text-wrap:balance}
.issue .meta{margin-top:auto;font:500 11px var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.issue.latest{border:2px solid var(--ink)}
.colophon{text-align:center;color:var(--muted);font-size:13px;margin-top:22px;border-top:1px solid var(--rule);padding-top:12px}

@media (max-width:860px){
  .mast{grid-template-columns:1fr}
  .ear{display:none}
  .front{grid-template-columns:1fr}
  .lead{border-right:0;padding-right:0;border-bottom:1px solid var(--rule);padding-bottom:18px;margin-bottom:18px}
  .leader{grid-template-columns:1fr}
  .edbar{grid-template-columns:1fr 1fr}
  .edbar span:nth-child(2){display:none}
}
@media (max-width:520px){
  body{font-size:16.5px}
  .pager{grid-template-columns:1fr}
  .pg.next{text-align:left}
}
"""

FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,600;1,6..72,400&family=Playfair+Display:ital,wght@0,700;0,800;0,900;1,800&family=IBM+Plex+Mono:wght@500;600;700&family=UnifrakturMaguntia&display=swap">'
)

PROGRESS_JS = (
    "<script>(function(){var p=document.querySelector('.progress');if(!p)return;"
    "function u(){var h=document.documentElement;var m=h.scrollHeight-h.clientHeight;"
    "p.style.width=(m>0?h.scrollTop/m*100:0)+'%';}"
    "addEventListener('scroll',u,{passive:true});u();})();</script>"
)


def page(title, desc, body, css_href, current, home_href, archive_href, ears, edbar, desk_links=""):
    nav = (
        f'<nav class="topnav" aria-label="Sections">'
        f'<a href="{home_href}"{" aria-current=page" if current == "front" else ""}>Front page</a>'
        f'<a href="{archive_href}"{" aria-current=page" if current == "archive" else ""}>Back issues</a>'
        + (f'<span class="sep">|</span>{desk_links}' if desk_links else "")
        + "</nav>"
    )
    left, right = ears
    return (
        "<!doctype html><html lang=\"en-GB\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
        f"<title>{html.escape(title)}</title><meta name=\"description\" content=\"{html.escape(desc)}\">"
        f"<meta property=\"og:title\" content=\"{html.escape(title)}\"><meta property=\"og:description\" content=\"{html.escape(desc)}\">"
        "<link rel=\"icon\" href=\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' fill='%23121416'/%3E%3Ctext x='32' y='46' font-family='Georgia' font-size='40' font-weight='700' text-anchor='middle' fill='%23fcfcfa'%3EG%3C/text%3E%3C/svg%3E\">"
        f"{FONTS}<link rel=\"stylesheet\" href=\"{css_href}\"></head><body><div class=\"progress\" aria-hidden=\"true\"></div>"
        f'<div class="sheet"><header>'
        f'<div class="mast"><div class="ear">{left}</div><div class="title"><h1><a href="{home_href}">{PAPER}</a></h1>'
        f'<p class="motto">{MOTTO}</p></div><div class="ear r">{right}</div></div>'
        f'<div class="edbar">{edbar}</div></header>{nav}<main>{body}</main>'
        f'<p class="colophon">Compiled daily from official lab posts and reputable press · Items marked "Reported" or "Rumour" are unconfirmed · Not investment advice</p>'
        f"</div>{PROGRESS_JS}</body></html>"
    )


def main():
    soup = BeautifulSoup(SRC.read_text(encoding="utf-8"), "html.parser")
    days = [d for d in soup.find_all("article", class_="day") if re.fullmatch(r"d-\d{4}-\d{2}-\d{2}", d.get("id", ""))]
    days.sort(key=lambda d: d["id"], reverse=True)
    n = len(days)
    infos = [parse_day(d) for d in days]
    (OUT / "issues").mkdir(parents=True, exist_ok=True)
    (OUT / "style.css").write_text(CSS.strip() + "\n", encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    def link(i):
        if 0 <= i < n:
            iso = infos[i]["iso"]
            return (f"issues/{iso}.html", short_date(iso))
        return None

    cards = []
    for i, info in enumerate(infos):
        iso = info["iso"]
        issue_no = n - i
        lead = info["tops"][0][1][0][1] if info["tops"] and info["tops"][0][1] else long_date(iso)
        lead_txt = plain(lead)
        desk_links = "".join(f'<a href="#{d["id"]}">{html.escape(d["name"])}</a>' for d in info["desks"])
        if info["brief"]:
            desk_links += '<a href="#in-brief">In brief</a>'
        if info["leaders"]:
            desk_links += '<a href="#leader">Leader</a>'

        def build(prefix, current, css, home, arch):
            body, n_st, n_desk = render_issue(info, prefix, link(i + 1), link(i - 1))
            ears = (
                f"Issue<b>No. {issue_no}</b>{short_date(iso)} · London",
                f"Today<b>{n_st} stories</b>{n_desk} desks · {len(info['brief'])} in brief",
            )
            edbar = f"<span>London edition</span><span>{long_date(iso)}</span><span>Price: zero tokens</span>"
            return page(
                f"{PAPER} · {long_date(iso)}", lead_txt, body, css, current, home, arch, ears, edbar, desk_links
            ), n_st

        html_issue, n_st = build("../", "issue", "../style.css", "../index.html", "../archive.html")
        (OUT / "issues" / f"{iso}.html").write_text(html_issue, encoding="utf-8")
        if i == 0:
            html_front, _ = build("", "front", "style.css", "index.html", "archive.html")
            (OUT / "index.html").write_text(html_front, encoding="utf-8")
        d = date.fromisoformat(iso)
        cards.append((
            d.strftime("%B %Y"),
            f'<li><a class="issue{" latest" if i == 0 else ""}" href="issues/{iso}.html">'
            f'<span class="no"><b>No. {issue_no}</b><span>{short_date(iso)}{" · latest" if i == 0 else ""}</span></span>'
            f'<span class="h">{html.escape(lead_txt)}</span>'
            f'<span class="meta">{n_st} stories · {len(info["desks"])} desks</span></a></li>',
        ))

    groups, order = {}, []
    for m, c in cards:
        if m not in groups:
            groups[m] = []
            order.append(m)
        groups[m].append(c)
    archive_body = (
        '<p class="window"><span class="lbl">Back issues</span> Every daily edition, newest first. Gaps are days when no briefing ran.</p>'
        + "".join(f'<h2 class="month">{m}</h2><ul class="issues">{"".join(groups[m])}</ul>' for m in order)
    )
    latest = infos[0]["iso"]
    (OUT / "archive.html").write_text(
        page(
            f"{PAPER} · Back issues", f"All {n} issues of {PAPER}", archive_body, "style.css", "archive",
            "index.html", "archive.html",
            (f"Archive<b>{n} issues</b>Since 26 Oct 2026", f"Latest<b>No. {n}</b>{short_date(latest)}"),
            f"<span>Back issues</span><span>{n} editions</span><span>Newest first</span>",
        ),
        encoding="utf-8",
    )
    print(f"Built {n} issues; latest {latest}")


if __name__ == "__main__":
    main()
