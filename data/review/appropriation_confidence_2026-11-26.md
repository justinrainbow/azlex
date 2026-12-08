# Appropriation links: confidence after the fiscal-year guard (task #30)

Measured 2026-11-26 on the bench copy of the index (built 2026-11-22), read only: every AFR line linked by
`azlex_tools.finance.appropriations.Linker` as it stood before the guard (273be35^), with the guard (main), and
with this branch. The bench copy's acts predate the 2025 ch. 233 re-split, so FY2026 is under-counted on every side.

| | links | high | medium | low |
|---|---:|---:|---:|---:|
| before the guard | 9688 | 9340 | 348 | 0 |
| main (the guard) | 9478 | 9173 | 305 | 0 |
| this branch | 9500 | 8963 | 500 | 37 |

The two rules:

- **(a) A rival set aside.** Where the fiscal-year guard (a section headed for another fiscal year) or the transfer rule
  takes a candidate out, the section left is medium at most, unless its own heading names the line's agency and fiscal
  year ("DEPARTMENT OF ECONOMIC SECURITY 2008-09" for an FY2009 DES line). Its basis says how many were set aside.
  Without the heading test, 348 links dropped to medium, nearly all FY2009 budget sections that head themselves with the
  year; with it, 171 drop, among them the DOT line linked to Laws 2022, ch. 313, s. 44 (DEPARTMENT OF HEALTH SERVICES
  2022-23), which mentions "transportation" only in a footnote. The set-aside rival there (Laws 2022, ch. 33, s. 1) prints
  $700,000 for a State Route 88 study, so neither section made that line.
- **(b) Fund transfers.** A section whose heading names a transfer and no appropriation ("Fund balance transfers; fiscal
  year 2015-2016", "Transfer of fund monies to the state general fund", or such a heading quoted by an amending
  section) yields to any other candidate. Where it is the only one, the link is kept as low ("only a fund-transfer
  section prints it"). A line that is itself a transfer ("CASH TRANS TO AUTOMATION PROJECT FUND", "General Fund
  Transfer ...") is made by the transfer section and is unaffected. Of main's links, 54 are of a non-transfer line into a
  transfer section (more than the ~15 first counted): nearly all a round amount in a long list beside an agency's name.

## What changes

| change | links |
|---|---:|
| added (high) | 13 |
| added (medium) | 22 |
| high to low | 35 |
| high to medium | 171 |
| linked to another section | 6 |
| removed | 13 |

"Added": a line main left unlinked because a transfer section made the amount ambiguous, now linked to the other
section. "Removed": main linked the line to a transfer section, and with it out no single section is left.

### added (high) (13; the first 10)

| FY | agency / line | amount | main | this branch |
|---|---|---:|---|---|
| 2004 | Department Of Public Safety / Operating Lump Sum Appropriation | 80,000 | unlinked | high: Laws 2003, ch. 262, s. 81 (Sec. 81. DEPARTMENT OF PUBLIC SAFETY 2003-04 FTE positions 1...) |
| 2009 | Department Of Economic Security / DCYF Children Support Svcs - Cap | 750,000 | unlinked | high: Laws 2008, ch. 285, s. 6 (Sec. 6. DEPARTMENT OF ECONOMIC SECURITY 2008-09 Administrati...) |
| 2009 | Department Of Health Services / Community Health Centers | 4,500,000 | unlinked | high: Laws 2008, ch. 285, s. 9 (Sec. 9. DEPARTMENT OF HEALTH SERVICES 2008-09 Administration...) |
| 2009 | Department Of Health Services / Attorney General Legal Services | 50,000 | unlinked | high: Laws 2008, ch. 285, s. 9 (Sec. 9. DEPARTMENT OF HEALTH SERVICES 2008-09 Administration...) |
| 2009 | Department Of Health Services / High Risk Perinatal Services | 450,000 | unlinked | high: Laws 2008, ch. 285, s. 9 (Sec. 9. DEPARTMENT OF HEALTH SERVICES 2008-09 Administration...) |
| 2009 | Arizona Game And Fish Department / Watercraft Grant Program | 250,000 | unlinked | high: Laws 2008, ch. 289, s. 6 (Sec. 6. Capital outlay appropriations; major capital project...) |
| 2009 | Department Of Corrections / Private Prison Per Diem | 1,000,000 | unlinked | high: Laws 2008, ch. 285, s. 5 (Sec. 5. DEPARTMENT OF CORRECTIONS FTE positions Correctional...) |
| 2011 | Department Of Environmental Quality / OPERATING LUMP SUM APPROPRIATION | 5,000,000 | unlinked | high: Laws 2010, ch. 1, s. 33 (Sec. 33. DEPARTMENT OF ENVIRONMENTAL QUALITY 2010-11 FTE pos...) |
| 2011 | Arizona Game And Fish Department / PERFORMANCE INCENTIVE PAY FY10-11 | 300,000 | unlinked | high: Laws 2010, ch. 1, s. 42 (Sec. 42. GAME AND FISH DEPARTMENT 2010-11 FTE positions 273....) |
| 2012 | Arizona Game And Fish Department / PERFORMANCE INCENTIVE PAY FY11-12 | 300,000 | unlinked | high: Laws 2011, ch. 24, s. 40 (Sec. 40. GAME AND FISH DEPARTMENT 2011-12 FTE positions 273....) |

### added (medium) (22; the first 10)

| FY | agency / line | amount | main | this branch |
|---|---|---:|---|---|
| 2009 | Government Information Technology Agency / E-Health Initiative | 1,500,000 | unlinked | medium: Laws 2008, ch. 285, s. 2 (Sec. 2. DEPARTMENT OF ADMINISTRATION 2008-09 State general f...) |
| 2009 | Commission For Postsecondary Education / Case Managers | 100,000 | unlinked | medium: Laws 2008, ch. 285, s. 19 (Sec. 19. Appropriation reductions; fiscal year 2008-2009 Not...) |
| 2009 | Department Of Emergency And Military Affairs / Uniform and Equipment Allowances | 250,000 | unlinked | medium: Laws 2008, ch. 285, s. 19 (Sec. 19. Appropriation reductions; fiscal year 2008-2009 Not...) |
| 2009 | Arizona State Parks Board / Arizona Trail | 125,000 | unlinked | medium: Laws 2009, ch. 11, s. 73 (Sec. 73. STATE PARKS BOARD FTE positions Operating lump sum...) |
| 2009 | Department Of Commerce / National Law Center/Free Trade | 200,000 | unlinked | medium: Laws 2008, ch. 285, s. 19 (Sec. 19. Appropriation reductions; fiscal year 2008-2009 Not...) |
| 2009 | Commission For Postsecondary Education / As Minority Ed Policy Analysis Center | 100,000 | unlinked | medium: Laws 2008, ch. 285, s. 19 (Sec. 19. Appropriation reductions; fiscal year 2008-2009 Not...) |
| 2009 | Department Of Transportation / Vehicle @ Heavy Equipment Fuel Surcharge | 1,000,000 | unlinked | medium: Laws 2008, ch. 53, s. 29 (Sec. 29. Laws 2006, chapter 345, section 7 is amended to rea...) |
| 2009 | Department Of Transportation / Vehicle and Heavy Equipment Fuel Surcharge | 1,000,000 | unlinked | medium: Laws 2008, ch. 53, s. 29 (Sec. 29. Laws 2006, chapter 345, section 7 is amended to rea...) |
| 2010 | Supreme Court / SPECIAL WATER MASTER | 20,000 | unlinked | medium: Laws 2009, ch. 11, s. 54 (Sec. 54. ARIZONA JUDICIARY Supreme court FTE positions Opera...) |
| 2010 | Supreme Court / OPERATING LUMP SUM APPROPRIATION | 484,600 | unlinked | medium: Laws 2009, ch. 11, s. 54 (Sec. 54. ARIZONA JUDICIARY Supreme court FTE positions Opera...) |

### high to low (35; the first 10)

| FY | agency / line | amount | main | this branch |
|---|---|---:|---|---|
| 2003 | Department Of Revenue / School Accountability Fund | 38,274,100 | high: Laws 2002, ch. 330, s. 45 (Sec. 45. State treasurer; building renewal transfer Notwiths...) | low: Laws 2002, ch. 330, s. 45 (Sec. 45. State treasurer; building renewal transfer Notwiths...) |
| 2005 | Department Of Education / Vocational Education Extended Year | 600,000 | high: Laws 2004, ch. 278, s. 15 (Sec. 15. Fund transfer; allocation The sum of $600,000 is tr...) | low: Laws 2004, ch. 278, s. 15 (Sec. 15. Fund transfer; allocation The sum of $600,000 is tr...) |
| 2008 | System / DES Eligibility System Upgrade | 1,300,000 | high: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2008 | Arizona Health Care Cost Containment System / DES Eligibility System Upgrade | 1,300,000 | high: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2008 | Embalmers / Problem Gambling | 300,000 | high: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2008 | Arizona Criminal Justice Commission / Victim Compensation and Assistance | 4,100,000 | high: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2008 | Department Of Transportation / New Third Party Funding | 75,000 | high: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2008, ch. 53, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2010 | Supreme Court / COURT APPOINTED SPECIAL ADVOCATE | 102,000 | high: Laws 2009, ch. 1, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2009, ch. 1, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2010 | Department Of Environmental Quality / DRINKING WATER REGULATION PROGRAM | 125,700 | high: Laws 2009, ch. 1, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) | low: Laws 2009, ch. 1, s. 2 (Sec. 2. Transfer of fund monies to the state general fund; f...) |
| 2010 | Arizona Game And Fish Department / OPERATING LUMP SUM APPROPRIATION | 2,630,800 | high: Laws 2009, ch. 12, s. 44 (Sec. 44, Senate Bill 1188, section 110, forty-ninth legislat...) | low: Laws 2009, ch. 12, s. 44 (Sec. 44, Senate Bill 1188, section 110, forty-ninth legislat...) |

### high to medium (171; the first 10)

| FY | agency / line | amount | main | this branch |
|---|---|---:|---|---|
| 2002 | Government Information Technology Agency / Public Employee Retirement Information System | 9,000,000 | high: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) | medium: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) |
| 2002 | Arizona Health Care Cost Containment System / Indian Advisory Council | 110,900 | high: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) | medium: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) |
| 2002 | Arizona Health Care Cost Containment System / DBME Arizona Works Incentive | 1,292,800 | high: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) | medium: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) |
| 2002 | Arizona Health Care Cost Containment System / DBME Food Stamp Outreach and Education FY01 - 02 | 200,000 | high: Laws 2001, ch. 236, s. 30 (Sec. 30. DEPARTMENT OF ECONOMIC SECURITY 2002-03 316.9 $ 38,...) | medium: Laws 2001, ch. 236, s. 30 (Sec. 30. DEPARTMENT OF ECONOMIC SECURITY 2002-03 316.9 $ 38,...) |
| 2002 | Arizona Health Care Cost Containment System / DACS Community and Emergency Services | 5,996,000 | high: Laws 2002, ch. 1, s. 15 (Sec. 15. Laws 2002, chapter 327, section 19 is amended to re...) | medium: Laws 2002, ch. 1, s. 15 (Sec. 15. Laws 2002, chapter 327, section 19 is amended to re...) |
| 2002 | Arizona Health Care Cost Containment System / DCYF Family Builders | 6,200,000 | high: Laws 2002, ch. 1, s. 15 (Sec. 15. Laws 2002, chapter 327, section 19 is amended to re...) | medium: Laws 2002, ch. 1, s. 15 (Sec. 15. Laws 2002, chapter 327, section 19 is amended to re...) |
| 2002 | Arizona Health Care Cost Containment System / DCYF Homeless Youth Intervention FY01 - 02 | 400,000 | high: Laws 2001, ch. 5, s. 21 (Sec. 21. DEPARTMENT OF ECONOMIC SECURITY Administration FTE...) | medium: Laws 2001, ch. 5, s. 21 (Sec. 21. DEPARTMENT OF ECONOMIC SECURITY Administration FTE...) |
| 2002 | Arizona Health Care Cost Containment System / DERS Enhanced Quality Reimbursement | 500,000 | high: Laws 2001, ch. 236, s. 30 (Sec. 30. DEPARTMENT OF ECONOMIC SECURITY 2002-03 316.9 $ 38,...) | medium: Laws 2001, ch. 236, s. 30 (Sec. 30. DEPARTMENT OF ECONOMIC SECURITY 2002-03 316.9 $ 38,...) |
| 2002 | Department Of Economic Security / DACS Coordinated Hunger Program | 1,286,600 | high: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) | medium: Laws 2002, ch. 329, s. 18 (Sec. 18. Laws 1999, first special session, chapter 1, sectio...) |
| 2002 | Department Of Health Services / Adult Cystic Fibrosis | 223,600 | high: Laws 2001, ch. 5, s. 33 (Sec. 33. DEPARTMENT OF HEALTH SERVICES Administration FTE po...) | medium: Laws 2001, ch. 5, s. 33 (Sec. 33. DEPARTMENT OF HEALTH SERVICES Administration FTE po...) |

### linked to another section (6; the first 10)

| FY | agency / line | amount | main | this branch |
|---|---|---:|---|---|
| 2009 | Department Of Commerce / Greater Arizona Development Authority | 2,000,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | low: Laws 2009, ch. 11, s. 1 (Section 1. Laws 2008, chapter 285, section 24, as amended by...) |
| 2009 | Department Of Water Resources / Arizona Water Protection Fund Deposit | 2,000,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | low: Laws 2009, ch. 11, s. 1 (Section 1. Laws 2008, chapter 285, section 24, as amended by...) |
| 2009 | Department Of Commerce / Arizona Sonora Trade Office | 25,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | medium: Laws 2009, ch. 11, s. 20 (Sec. 20. DEPARTMENT OF COMMERCE FTE positions Operating lump...) |
| 2009 | Department Of Environmental Quality / Clean Water Revolving Fund Supplemental | 5,000,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | high: Laws 2008, ch. 285, s. 40 (Sec. 40. Supplemental appropriations; department of environm...) |
| 2009 | Department Of Environmental Quality / Indirect Cost Recovery Fund Supplemental | 2,000,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | high: Laws 2008, ch. 285, s. 40 (Sec. 40. Supplemental appropriations; department of environm...) |
| 2009 | Arizona State Lottery Commission / Sales Incentive Program | 50,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | medium: Laws 2009, ch. 11, s. 60 (Sec. 60. ARIZONA STATE LOTTERY COMMISSION FTE positions Oper...) |

### removed (13; the first 10)

| FY | agency / line | amount | main | this branch |
|---|---|---:|---|---|
| 2009 | Arizona Health Care Cost Containment System / DES Eligibility System Upgrade | 1,300,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Arizona Health Care Cost Containment System / Healthcare Group Admin | 5,000,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Department Of Education / Math and Science Initiatives | 2,500,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Arizona Criminal Justice Commission / Methamphetamine Interdiction | 2,000,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Department Of Water Resources / Automated Groundwater Monitoring | 500,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Department Of Environmental Quality / Underground Storage Tank Technical Appeals | 10,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Department Of Environmental Quality / Underground Storage Tank Policy Commission | 10,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Arizona Department Of Racing / Operating Lump Sum Appropriation | 450,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Commission For Postsecondary Education / Family College Savings Program | 150,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
| 2009 | Arizona Game And Fish Department / Shooting Range Dev/Grants Program FY09 | 100,000 | high: Laws 2008, ch. 285, s. 24 (Sec. 24. Transfer of fund monies to the state general fund;...) | unlinked |
