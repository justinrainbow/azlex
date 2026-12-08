# Persons and rosters: cases left for a human reviewer, 2026-11-30

The accuracy pass before the release made several changes:
- person keys are now kept from published builds;
- change records match a legislature's other spellings of a person;
- Maurice and Mary Francis are split into two persons;
- the 27th Legislature footnote row ("Appointed to replace B. C. Rhodes") is dropped;
- 12 names misread by OCR are corrected.

The cases below were left alone, because the evidence doesn't settle them.

## Names no roster row prints the way the State Library spells them

The State Library's spelling is in `full_name`. `name` stays as the rosters print it.

M. G. Cunniiff; D. A. Adam / Adams; Christy (D. / G.); Robert L. / E. Lee Moore; Studley (F. / H.); Marie S. Earl;
Newberry / Newbury; Rachael / Rachel Berry; W. G. Henderson; Matthews / Mattheus; Snyder / Schneider;
Jesse J. / A. Udall; Ulm ("(C.)" parse); "J John Phillips"; "Co J. Morris Riehards"; "DBridgie M. Porter" (no tie id).

## 1975 Senate, District 10: Sam Lena and Thomas Moore

The 1975 Senate roster lists both men for District 10, which makes 31 senators. The journal's footnotes (p. 13) were not read. They say:
- Lena: "*Resigned January 20, 1975";
- Moore: "**Appointed to replace Sam Lena".

The State Library page says instead that Lena declined to take the oath. There is no change record yet. To settle it, read the journal footnote and decide which source to follow.

## 1974 (31st Legislature, 2nd Regular Session): a partial roster

The volume gives 23 senators and 46 representatives:
- The Senate journal (251914) reads a full 30.
- The House journal (38695) reads none, so its front pages need a fresh reading.

The 2026-11-25 fill-only merge was rejected, so nothing was built here.

## Person keys from the 11-29 builds

Seven keys that appeared only in the builds of 2026-11-29 changed back to the earlier published form (e.g. `taylor-leah-44-house` became `landrum-leah-44-house`). None of the 7 is in a `data/person_keys` file. If the 11-29 builds count as published, a `pre-2026-11-29.tsv` key file would redirect them. With that file, though, those keys would become the kept keys again.
