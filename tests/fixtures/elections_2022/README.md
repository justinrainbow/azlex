# 2022 general election sample (test fixtures)

Public records for three legislative districts of the 2022 commission map (1, 2 and 13), for the synthetic test
index (`tests/conftest.py`), so the district, filings and election-result tools answer without the inputs kept
outside git.

- `districts.jsonl`: the commission's figures for the three districts, as `azleg_tools.elections.districts` writes them. Each
  outline is replaced by its bounding box.
- `candidates.jsonl`: the Secretary of State's candidate filings for those districts' 2022 general election, as
  `azleg_tools.elections.sos_candidates` writes them.
- `election-results.md`: the official 2022 general canvass rows for those races, as `azleg_tools.elections.canvass_results`
  writes them. One value is altered on purpose: Jennifer Pawlik's party is printed `DEN` (an OCR misread of `DEM`
  seen in real scans), so the build's `party_code` takes her filing's party instead.
