"""Parse one ARS section page (any era) into number, heading, paragraphs.

Modern pages (2010+):
    <p><font color=GREEN>13-105.</font> <font color=PURPLE><u>Definitions</u></font></p>
    <p>In this title, unless the context otherwise requires:</p> ...
Old pages (1997-2010) have the same shape but are indented, hard-wrapped and
sometimes lack a charset declaration. Only <p>, <font> and <u> occur.
"""

from __future__ import annotations

import re

from parsel import Selector

# 13-105, 13-101.01, 47-2A101 (UCC article/section style)
_HEADING_RE = re.compile(r"^\s*(\d{1,2}-\d+[A-Za-z]?\d*(?:\.\d{1,3})*)\s*\.?\s*(.*?)\s*$", re.S)
_TITLE_TAG_RE = re.compile(r"^\s*(\d{1,2}-\d+[A-Za-z]?\d*(?:\.\d{1,3})*)\s*-\s*(.*?)\s*$")
_CREATION_RE = re.compile(r"<!\s*Creation Date:\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\s*>", re.I)
_WS_RE = re.compile(r"\s+")


def _inline_markdown(el) -> str:
    """Flatten an lxml <p> element to text, rendering <u> as _underline_.

    Underline markers hug the underlined text; whitespace stays outside them
    and an empty <u> produces no markers at all.
    """
    out: list[str] = []

    def text_of(node) -> str:
        parts = [node.text or ""]
        for child in node:
            parts.append(text_of(child))
            parts.append(child.tail or "")
        return "".join(parts)

    def walk(node, is_root: bool) -> None:
        tag = node.tag if isinstance(node.tag, str) else ""
        if tag == "u":
            inner = text_of(node)
            core = _WS_RE.sub(" ", inner).strip()
            if core:
                lead = " " if inner[:1].isspace() else ""
                trail = " " if inner[-1:].isspace() else ""
                out.append(f"{lead}_{core}_{trail}")
        else:
            if node.text:
                out.append(node.text)
            for child in node:
                walk(child, False)
        if not is_root and node.tail:
            out.append(node.tail)

    walk(el, True)
    return _WS_RE.sub(" ", "".join(out)).strip()


def parse_creation_date(html_text: str) -> str | None:
    m = _CREATION_RE.search(html_text)
    if not m:
        return None
    month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if year < 100:
        year += 1900 if year >= 80 else 2000
    if not (1 <= month <= 12 and 1 <= day <= 31 and 1980 <= year <= 2100):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def parse_section(html_text: str) -> dict:
    sel = Selector(text=html_text)
    paragraphs = [_inline_markdown(p.root) for p in sel.xpath("//p")]
    paragraphs = [p for p in paragraphs if p]

    number = heading = None
    body = paragraphs
    if paragraphs:
        first = paragraphs[0].replace("_", "")
        m = _HEADING_RE.match(first)
        if m:
            number, heading = m.group(1), m.group(2).strip()
            body = paragraphs[1:]
    if number is None:
        title_tag = sel.xpath("//title/text()").get() or ""
        m = _TITLE_TAG_RE.match(title_tag)
        if m:
            number, heading = m.group(1), m.group(2).strip()

    return {
        "section": number,
        "heading": heading or None,
        "paragraphs": body,
        "creation_date": parse_creation_date(html_text),
    }
