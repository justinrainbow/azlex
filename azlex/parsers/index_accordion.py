"""Parse the modern title listing (azleg.gov/arsDetail/?title=N, 2016-present).

<h1 class="topTitle">Title 1 - General Provision</h1>
<div id="chapter1" class="accordion">
  <h5><a>Chapter 1</a><div class="two-thirds">ARIZONA REVISED STATUTES</div>...</h5>
  <div><div class="article"><a>Article 1</a><span>In General</span>
    <div><ul><li class="colleft"><a class="stat" href="/viewdocument/?docName=...00101.htm">1-101</a></li>
             <li class="colright"> Designation and citation</li></ul> ...
"""

from __future__ import annotations

from parsel import Selector

from .common import clean, label_number, normalize_source_path, parse_title_heading, split_label


def _sections_in(node) -> list[dict]:
    out = []
    for ul in node.xpath("./ul | ./div/ul | ./div/div/ul"):
        a = ul.css("li.colleft a")
        if not a:
            continue
        path = normalize_source_path(a.attrib.get("href"))
        number, version = split_label(clean(a.xpath("string(.)").get()))
        if not path or not number:
            continue
        out.append(
            {
                "number": number,
                "version": version,
                "heading": clean(ul.xpath("string(./li[contains(@class,'colright')])").get()) or None,
                "source_path": path,
            }
        )
    return out


def parse_accordion(html_text: str, url: str | None = None) -> dict:
    sel = Selector(text=html_text)
    title, title_name = parse_title_heading(sel.css("h1.topTitle").xpath("string(.)").get())
    banner = None
    for p in sel.xpath("//p"):
        text = clean(p.xpath("string(.)").get())
        if "have been updated to include" in text:
            banner = text
            break

    chapters = []
    for ch in sel.css("div.accordion"):
        h5 = ch.css("h5")
        ch_number = label_number(clean(h5.xpath("string(./a)").get()))
        # live markup: <div class="two-thirds">NAME</div><div class="one-sixth">Sec: …</div>
        # 2017 markup: <div class="five-sixth">NAME</div>  -> the first div is always the name
        ch_name = clean(h5.xpath("string(./div[1])").get()) or None
        articles = []
        for art in ch.css("div.article"):
            art_number = label_number(clean(art.xpath("string(./a)").get()))
            art_name = clean(art.xpath("string(./span)").get()) or None
            articles.append(
                {
                    "number": art_number or "",
                    "name": art_name,
                    "sections": _sections_in(art),
                }
            )
        # Sections that sit directly under the chapter (no article wrapper).
        loose = _sections_in(ch.xpath("./div[not(contains(@class,'article'))]")) if ch.xpath("./div") else []
        loose = [s for s in loose if s not in [x for a in articles for x in a["sections"]]]
        if loose:
            articles.append({"number": "", "name": None, "sections": loose})
        chapters.append({"number": ch_number or "", "name": ch_name, "articles": articles})

    return {"title": title, "title_name": title_name, "banner": banner, "chapters": chapters, "source_url": url}
