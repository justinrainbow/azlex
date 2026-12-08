"""The Arizona Independent Redistricting Commission's approved 2022-2030 maps, from the ArcGIS feature services
behind its district lookups (irc-az.maps.arcgis.com, "Arizona Official Legislative District Lookup" and
"... Congressional District Lookup"): each district's outline and the commission's figures for it (population and
deviation, its competitiveness measure, past statewide results, demographics). Also the 2020 census block groups of
Arizona (Esri's Living Atlas layer the same maps use), as centre points with their county and population, for
working out which counties each district covers (``azlex_tools.elections.districts``).

The services have no robots.txt and no challenge; requests are 3 s apart. Files go to
``data/research/districts/irc-2022/``: ``legislative.geojson``, ``congressional.geojson`` and
``block_groups_<offset>.json``, each logged with its URL and sha256 in ``fetch.jsonl``.

    uv run scrapy runspider scripts/spiders/irc_districts.py -o data/research/districts/irc-2022/fetch.jsonl
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from urllib.parse import urlencode

import scrapy
from scrapy import Request

ROOT = Path("data/research/districts/irc-2022")
MAPS = {
    "legislative": "https://services8.arcgis.com/x0l81el0LN7X67MM/arcgis/rest/services/Approved%20Official%20Legislative%20Map/FeatureServer/0",
    "congressional": "https://services8.arcgis.com/x0l81el0LN7X67MM/arcgis/rest/services/Approved%20Official%20Congressional%20Map/FeatureServer/0",
}
BLOCK_GROUPS = (
    "https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services/USA_Census_2020_Redistricting_Block_Groups/FeatureServer/0"
)
PAGE = 2000  # the block-group layer's maxRecordCount
N_BLOCK_GROUPS = 4773  # Arizona's, by the layer's count query


class IrcDistrictsSpider(scrapy.Spider):
    name = "irc_districts"
    allowed_domains = ["services8.arcgis.com", "services.arcgis.com"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_TIMEOUT": 300,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 3,
        "ITEM_PIPELINES": {},
    }

    def __init__(self, root: str = str(ROOT), **kw):
        super().__init__(**kw)
        self.root = Path(root)

    async def start(self):
        for name, layer in MAPS.items():
            q = {"where": "1=1", "outFields": "*", "outSR": 4326, "f": "geojson"}
            yield Request(f"{layer}/query?{urlencode(q)}", callback=self.save, cb_kwargs={"name": f"{name}.geojson"})
        for offset in range(0, N_BLOCK_GROUPS, PAGE):
            q = {"where": "STATE='04'", "outFields": "GEOID,County_Name,P0010001", "returnGeometry": "false",
                 "returnCentroid": "true", "outSR": 4326, "orderByFields": "OBJECTID", "resultOffset": offset,
                 "resultRecordCount": PAGE, "f": "json"}  # fmt: skip
            yield Request(
                f"{BLOCK_GROUPS}/query?{urlencode(q)}", callback=self.save, cb_kwargs={"name": f"block_groups_{offset}.json"}
            )

    def save(self, response, name: str):
        if b'"error"' in response.body[:200]:
            self.logger.warning("an error, not data: %s %s", response.url, response.body[:200])
            return
        out = self.root / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        yield {"url": response.url, "file": name, "path": str(out), "bytes": len(response.body),
               "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip
