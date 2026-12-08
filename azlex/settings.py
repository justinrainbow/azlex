"""Scrapy settings for the azlex project.

Fetching policy in one place:
- azleg.gov asks for a 120 s crawl delay in robots.txt. Scrapy's robots
  middleware does not apply Crawl-delay, so the live spider sets it
  explicitly in its custom_settings.
- The HTTP cache (data/raw/httpcache) keeps every response that does not
  change, forever: it is the raw-bytes archive, so a section or a capture is
  not fetched twice. Not kept: a 404 (a page may appear later), and the
  listings (robots.txt, the Wayback Machine's CDX, azleg.gov's title index and
  listings), fetched fresh each run (``middlewares.FreshListingsMiddleware``).
  A refresh of pages that do change runs with ``-s HTTPCACHE_ENABLED=False``.
- Items go to append-only JSONL feeds; `azlex-render` builds the Markdown
  tree from them at any time.
"""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]

BOT_NAME = "azlex"
SPIDER_MODULES = ["azlex.spiders"]
NEWSPIDER_MODULE = "azlex.spiders"

# The project's contact address, so a site's operator can reach whoever is pulling its pages (a role address,
# never a person's own).
AZLEX_CONTACT = "bot@azlex.ai"
USER_AGENT = f"azlex-archive/0.1 (statute archival; +{AZLEX_CONTACT})"

ROBOTSTXT_OBEY = True
CONCURRENT_REQUESTS = 4
CONCURRENT_REQUESTS_PER_DOMAIN = 1
DOWNLOAD_DELAY = 3  # the Wayback Machine's pace (ADR 0004); azleg.gov's spiders set its 120 s themselves
DOWNLOAD_DELAY_JITTER = 0
AUTOTHROTTLE_ENABLED = False
COOKIES_ENABLED = False
TELNETCONSOLE_ENABLED = False

RETRY_ENABLED = True
RETRY_TIMES = 5
RETRY_HTTP_CODES = [408, 500, 502, 503, 504, 522, 524]  # not 429: a server asking us to slow down is not retried

HTTPCACHE_ENABLED = True
HTTPCACHE_DIR = str(PROJECT_DIR / "data" / "raw" / "httpcache")
HTTPCACHE_EXPIRATION_SECS = 0  # never expire
HTTPCACHE_POLICY = "azlex.middlewares.IgnoredStatusPolicy"  # DummyPolicy, but an ignored status stored earlier is fetched again
HTTPCACHE_STORAGE = "scrapy.extensions.httpcache.FilesystemCacheStorage"
HTTPCACHE_IGNORE_HTTP_CODES = [403, 404, 408, 429, 500, 502, 503, 504, 522, 524]  # 404: a page may appear later
# before the cache (900): the listings are never served from it nor stored
DOWNLOADER_MIDDLEWARES = {"azlex.middlewares.FreshListingsMiddleware": 50}
HTTPCACHE_GZIP = True

FEEDS = {
    str(PROJECT_DIR / "data" / "feeds" / "%(name)s.jsonl"): {
        "format": "jsonlines",
        "encoding": "utf8",
        "overwrite": False,
    }
}
FEED_EXPORT_ENCODING = "utf-8"

ITEM_PIPELINES = {
    "azlex.pipelines.ValidateSectionPipeline": 100,
}

LOG_LEVEL = "INFO"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
