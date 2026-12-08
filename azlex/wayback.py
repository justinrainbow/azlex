"""The Wayback Machine's two addresses for a capture, built in one place for every spider.

``capture_url`` is the capture's raw bytes (``id_``: no toolbar, no rewritten links), what a spider fetches;
``page_url`` is the capture as the Wayback Machine shows it, what a record cites.
"""

from __future__ import annotations


def capture_url(timestamp: str, original: str) -> str:
    return f"https://web.archive.org/web/{timestamp}id_/{original}"


def page_url(timestamp: str, original: str) -> str:
    return f"https://web.archive.org/web/{timestamp}/{original}"
