# Audit histories, seed 1211: protocol amendment 2, two human items replaced (proposed, for approval)

This amends the protocol of the seed-1211 history audit. Nothing in it
applies until it is approved.

## What happened

On 2026-12-12, before any human reading was saved for the audit, two human items, A136 and B039, were opened on the
review server for a trial run of the pages. That reading was discarded and coached. A coached reading is not a blind
one, so neither item can be read blind again by the same person.

## What changes

1. **The two items are withdrawn** from the human subsample. Their trial pages are kept as a coached run and reported
   on their own, outside every count and rate.
2. **Each is replaced by the next undrawn item of its stratum, in a seeded order** (scripts/verify/audit_replace.py):
   - The human subsample was drawn from one stream, `random.Random("1211-H")`, a few items from each part A cell and
     each part B decade in turn (draw_histories_audit.mark_human).
   - A stratum's replacement order is that stream as it stood right after the stratum's own draw, copied:
     `copy.sample(undrawn, len(undrawn))`, with the stratum's undrawn items in draw order. The first item of that
     order not withdrawn and not already taken is the replacement.
   - Why a copy, not one more draw: a sample of k+1 is not a sample of k with one more (`random.sample` changes
     method with k), and drawing more from the stream itself would move every later stratum's draw.
   - The rule reads the draw's rows only (item, stratum, human mark). Before it gives a replacement it replays the
     human draw and requires it to give exactly the 44 recorded human marks.
   - It gives A169 for A136, and B040 for B039.
3. **A replacement takes the withdrawn item's place** among the 34 required items, whatever its length. The optional
   ten are unchanged.
4. **The replacements' pages** are built from the frozen packet by the same builder and rules as every human item.
   The machine readers' verdicts on them were recorded with all items, before this amendment, and are compared with
   the person's as for any human item.

## What it does not change

The draw, the item ids, the strata, the 34-and-10 split and the machine readers' records
are unchanged. No replacement was chosen with regard to anything recorded on any item.
