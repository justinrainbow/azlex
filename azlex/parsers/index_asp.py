"""Parse the pre-2016 title listing (ArizonaRevisedStatutes.asp?Title=N).

A single table in document order:
  <tr class="TableHeaderBackground"><td><font><b>Chapter 1</b></font></td><td>...NAME...</td></tr>
  <tr class="GreyBackground"><td><b>Article 1</b></td><td><b>In General</b></td></tr>
  <tr><td><a href="/FormatDocument.asp?inDoc=/ars/1/00101.htm&...">1-101</a></td><td>Designation and citation</td></tr>
  <tr><td><a href="/ars/1/00101.doc">1-101</a></td> ...   (2007-2016 Word-link variant)
"""

from __future__ import annotations

from parsel import Selector

from .common import clean, label_number, normalize_source_path, parse_title_heading, split_label


def parse_asp(html_text: str, url: str | None = None) -> dict:
    sel = Selector(text=html_text)
    title, title_name = parse_title_heading(sel.css("div.ContentPageTitle").xpath("string(.)").get())

    chapters: list[dict] = []
    current_chapter: dict | None = None
    current_article: dict | None = None

    def ensure_chapter() -> dict:
        nonlocal current_chapter
        if current_chapter is None:
            current_chapter = {"number": "", "name": None, "articles": []}
            chapters.append(current_chapter)
        return current_chapter

    def ensure_article() -> dict:
        nonlocal current_article
        if current_article is None:
            ch = ensure_chapter()
            current_article = {"number": "", "name": None, "sections": []}
            ch["articles"].append(current_article)
        return current_article

    for tr in sel.xpath("//tr"):
        cls = tr.attrib.get("class", "")
        first = clean(tr.xpath("string(./td[1])").get())
        second = clean(tr.xpath("string(./td[2])").get()) or None
        if "TableHeaderBackground" in cls and first.lower().startswith("chapter"):
            current_chapter = {"number": label_number(first) or "", "name": second, "articles": []}
            current_article = None
            chapters.append(current_chapter)
            continue
        if "GreyBackground" in cls and first.lower().startswith("article"):
            ch = ensure_chapter()
            current_article = {"number": label_number(first) or "", "name": second, "sections": []}
            ch["articles"].append(current_article)
            continue
        a = tr.xpath("./td[1]/a[contains(@href, '/ars/') or contains(@href, 'inDoc=')]")
        if a:
            path = normalize_source_path(a.attrib.get("href"))
            number, version = split_label(clean(a.xpath("string(.)").get()))
            if path and number:
                ensure_article()["sections"].append(
                    {"number": number, "version": version, "heading": second, "source_path": path}
                )

    return {"title": title, "title_name": title_name, "banner": None, "chapters": chapters, "source_url": url}
