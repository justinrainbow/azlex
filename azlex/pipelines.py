from __future__ import annotations

from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem


class ValidateSectionPipeline:
    """Drop sections that did not parse; warn when the number differs from
    what the title listing promised (usually a renumbered section)."""

    def __init__(self, crawler):
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def process_item(self, item):
        spider = self.crawler.spider
        adapter = ItemAdapter(item)
        if adapter.get("kind") != "section":
            return item
        if not adapter.get("section"):
            spider.crawler.stats.inc_value("azlex/sections_dropped_no_number")
            raise DropItem(f"no section number parsed from {adapter.get('source_url')}")
        if not adapter.get("paragraphs"):
            spider.crawler.stats.inc_value("azlex/sections_dropped_empty")
            raise DropItem(f"empty body for {adapter.get('section')} at {adapter.get('source_url')}")
        expected = adapter.get("expected_section")
        if expected and expected != adapter["section"]:
            spider.crawler.stats.inc_value("azlex/sections_number_mismatch")
            spider.logger.warning(
                "section number mismatch: listing says %s, page says %s (%s)",
                expected,
                adapter["section"],
                adapter.get("source_url"),
            )
        return item
