# ADR 0010: Scrapy for crawling, Markdown with front matter for the archive, cached OCR with a re-splittable section heuristic

- Status: accepted (retro-documents decisions made 2026-10-16 and 2026-10-17)
- Date: 2026-10-17

## Context

These decisions predate the ADR process and are recorded for completeness.

## Decision

- Crawling uses Scrapy: plain spiders, a filesystem HTTP cache that never
  expires as the raw archive, JSONL feeds as the extraction output, and a
  separate deterministic render step that turns feeds into the Markdown
  tree so it can be re-run at any time.
- The archive layout is `ars/<year>/<session>/title-N/chapter-N/article-N/<section>.md`
  for compilations and `ars/<year>/<session>/session-laws*/{pages,sections}/`
  for scanned volumes. Every file has YAML front matter with full provenance
  (source URL, capture or fetch time, hash, OCR engine and confidence).
- Scanned pages are OCR'd with Tesseract 5 (English fast model, 300 dpi,
  automatic page segmentation) and cached per page outside the archive, so
  the section heuristic can be re-run without re-OCR. The heuristic splits
  acts by sequence-checked chapter and section numbering, carves out
  resolutions, memorials and ballot measures, and keeps page files as the
  faithful record; section files are marked `heuristic: true`.
- The embedded text layer of the 2020 to 2024 volumes is defective and is
  always replaced by Tesseract output; for older volumes Tesseract output is
  preferred when available.

## Consequences

- Any rule change means deleting `sections/` and re-running the ingest from
  the cache.
- Page files are never cleaned or reflowed; only section files are.
