// The server writes caveats for an agent calling its tools ("pass offset=200 for the next"). A reader of these
// pages has buttons, not parameters, so each such caveat is reworded here for what the page offers
// (DESIGN.md, principle 4). The caveat's code is untouched; tests/caveats.test.ts holds this to every caveat
// template in azlex_mcp/store.py.
import { datesInWords, sessionName, specialSessionWords, voteDate } from "./format.ts";

/** Why a fiscal year's report is not held, for a reader. */
const whyNotHeld = (w: string) =>
  /cut at/i.test(w) ? "the archived copy is cut off" : /not captured/i.test(w) ? "never archived" : w;
const andList = (xs: string[]) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs[0]);

type Rule = [code: string, pattern: RegExp, reword: (...m: string[]) => string];

const RULES: Rule[] = [
  // coverage
  [
    // the page's own count beside it is "1,321 sections", so the caveat's figures take the same separators
    "partial_title",
    /^The (\d+) compilation holds (\d+) of (\d+) sections of title (\S+?)\.$/,
    (_, year, held, listed, title) =>
      `The ${year} compilation holds ${Number(held).toLocaleString("en-US")} of the ${Number(listed).toLocaleString("en-US")} sections of title ${title}.`,
  ],
  // diff_section: the newer text captured before an act of its year took effect (0f26c1bc); its days in words
  ["snapshot_gap", /^(The \d{4} text of .+ was captured on \d{4}-\d\d-\d\d, before .+)$/, (_, t) => datesInWords(t)],
  [
    "snapshot_gap",
    /^Title\(s\) (.+?) appear in session laws but in no compilation held/,
    (_, titles) => {
      const t = titles.split(/,\s*/);
      const list = t.length > 1 ? `${t.slice(0, -1).join(", ")} and ${t[t.length - 1]}` : t[0];
      return `${t.length > 1 ? "Titles" : "Title"} ${list} ${t.length > 1 ? "appear" : "appears"} in session laws but in no compilation held, so ${t.length > 1 ? "their" : "its"} text is not known.`;
    },
  ],
  [
    "snapshot_gap",
    /^The newest snapshot of (.+?) at or before \d+ is from (\d+)[;.] (.*)$/,
    (_, sec, from, rest) => {
      const r = rest
        .replace(/(\d+) indexed act\(s\) touched it/, (_m, n) =>
          n === "1" ? "one act in the index changed it" : `${n} acts in the index changed it`,
        )
        .replace(/([Nn])o indexed act touched it/, "$1o act in the index changed it")
        .replace(/(\d+) session\(s\) in between have/, (_m, n) =>
          n === "1" ? "one session in between has" : `${n} sessions in between have`,
        )
        .replace(/the act parser read under 95% of (\d+) session\(s\) in between/, (_m, n) =>
          n === "1"
            ? "less than 95% of one session in between could be read for what it changed"
            : `less than 95% of each of ${n} sessions in between could be read for what they changed`,
        )
        .replace(
          /the act parser read nearly all of every session in between/,
          "nearly all of every session in between was read for what it changed",
        );
      return `The newest compilation that holds ${sec} is from ${from}. ${r[0].toUpperCase()}${r.slice(1)}`;
    },
  ],
  // a Wayback capture filed under a year but taken after the next session's acts took effect (2026-11-27)
  [
    "snapshot_gap",
    /^The (\d{4}) snapshot of (.+?) was captured on (\d{4}-\d{2}-\d{2}), after (.+?) took effect and changed it, so its text may already be the (\d{4}) text rather than the \d{4} compilation's\. (.*)$/,
    (_, year, sec, on, act, next, rest) =>
      `The ${year} text of ${sec} was saved on ${voteDate(on)}, after ${act} took effect and changed it, so it may already be the ${next} text. ${rest}`,
  ],
  [
    "no_snapshot",
    /^No snapshot of (.+?) for (\S+?); diff refused rather than guessed\.$/,
    (_, sec, year) => `No compilation held has ${sec} for ${year}, so the two texts cannot be compared.`,
  ],
  [
    "not_found",
    /^No compilation for year (\d+); the years held are listed/,
    (_, y) => `No compilation for ${y}; the Compilations page lists the years held.`,
  ],
  // get_act listing
  [
    "truncated",
    /^Listing (\d+)-(\d+) of (\d+); pass offset=/,
    (_, a, b, n) => `This page lists acts ${a}–${b} of ${n}; Next shows the rest.`,
  ],
  // get_act, one act
  [
    "truncated",
    /^The act has (\d+) units and (\d+) changes; the first (\d+) of each are listed\./,
    (_, u, c, k) =>
      `This act has ${u} sections and ${c} changes; the first ${k} of each are listed here. Under the list of changes, a later section's can be read by its number, and a statute's own page has its full history.`,
  ],
  [
    "ambiguous",
    /^(\d+) other session\(s\) of (\d+) also match: (.*)\. This is (\S+); pass /,
    (_, n, year, others, slug) =>
      `This is the ${sessionName({ slug })}. ${year} also has ${n === "1" ? "another session" : `${n} other sessions`} with this number: the ${others.split(/,\s*/).join(", the ")}.`,
  ],
  [
    "not_found",
    /^(.+?) has no chapter in (.+?): the governor vetoed it/,
    (_, bill, where) => `${bill} has no chapter in ${where}: the governor vetoed it. The veto is linked below.`,
  ],
  [
    "not_found",
    /^No act for (.+?) chapter=(.+?) bill=(.+?)\.$/,
    (_, where, ch, bill) =>
      `No act found for ${ch !== "None" ? `chapter ${ch}` : bill !== "None" ? bill : "that number"} in ${where}.`,
  ],
  // get_appropriations
  [
    "truncated",
    /^(\d+) lines match; (\d+) returned/,
    (_, n, m) =>
      `${Number(m).toLocaleString("en-US")} of the ${Number(n).toLocaleString("en-US")} matching lines are shown.`,
  ],
  // a cited section held nowhere: its history says whether one renumbered it (an older index's words kept too)
  [
    "not_found",
    /^No section (\S+) is held in any compilation(?: or act)?; get_(?:section_history says|citations and get_section_history say)/,
    (_, sec) =>
      `No compilation or act held has a section ${sec}. Its history says whether a section was renumbered to it or from it.`,
  ],
  // an act's section the index lacks, between sections it holds: the split of the volume may have dropped its page
  [
    "not_found",
    /^Section (\S+) falls between sections the index holds, so it may be on a page the split left out or misread, and the act's changes may still hold its change without a section number\.$/,
    (_, n) =>
      `Section ${n} falls between sections the index holds, so its page may have been left out or misread when the volume was divided into sections; the act's list of changes may still hold its change without a section number.`,
  ],
  // the history ends in a repeal, yet later compilations hold the section
  [
    "repealed_but_compiled",
    /^(The history's last change is a repeal \(.+\), but the compilations of .+ hold the section, so it was enacted again .+ or an enactment is missing from the history); the text served is the compilations'\.$/,
    (_, head) => `${head}; the text shown is the compilations'.`,
  ],
  // a cited section held only in an act's text: an act added it, and no compilation holds it yet
  [
    "snapshot_gap",
    /^Section (\S+) was added by an act and is not yet in a compilation/,
    (_, sec) =>
      `Section ${sec} was added by an act and is in no compilation yet, so there is no statute text to show; the acts citing it are listed below.`,
  ],
  // get_section(version=N) for a version not held (976cd285): the versions held, by number
  [
    "not_found",
    /^No version (\S+) of (\S+) in the (\d{4}) compilation; it holds \[([^\]]*)\]\.$/,
    (_, n, sec, year, held) => {
      const nums = held.split(/,\s*/).filter(Boolean);
      return `The ${year} compilation has no version ${n} of § ${sec}; it holds ${nums.length === 1 ? "one version" : `versions ${nums.join(", ")}`}.`;
    },
  ],
  // a chapter number alone (976cd285): the web always sends the year or session with it
  [
    "not_found",
    /^Chapter (\S+) recurs every year: give (?:`year`|a year)/,
    (_, ch) => `Every session has a chapter ${ch}; choose a year or a session to find the act.`,
  ],
  // get_executive_budget with nothing to narrow it (976cd285)
  [
    "not_found",
    /^Give an (?:`agency` \(or `agency_key`\), a `fiscal_year`|agency \(or its agency_key\), a fiscal year)/,
    () => "Choose an agency, a fiscal year or a table of the Governor's budget.",
  ],
  // the FY2008-FY2013 books' performance measures beside the money
  [
    "parser_recall",
    /^The FY(\d+)-FY(\d+) books print each agency's performance measures/,
    (_, a, b) =>
      `${a === b ? `The fiscal ${a} budget book prints` : `The fiscal ${a} to ${b} budget books print`} each agency's performance measures and the Executive's narrative beside its money tables, so some rows read from them are a performance measure (a rating, a count or a percent, not dollars), or carry words or figures from the next column in their name. Check such a row against its page before quoting it as money.`,
  ],
  // get_appropriations by_year and agency_key (b2d95c7)
  [
    "budgetary_basis",
    /^(?:`afr` sums|The AFR figure sums) the AFR's lines/,
    () =>
      "The report's figures sum the agency's lines of the State's Annual Financial Report, in dollars, on the state's budget basis. The budget office's actual is the Governor's budget office's figure for the agency's appropriated funds, printed in thousands. The two count differently and are never added together; for a year the report is not held, only the budget office's figure exists.",
  ],
  [
    "ambiguous",
    /^The lines matched span (\d+) agency keys/,
    (_, n) => `The lines found belong to ${n} agencies; choose one to see it across the years.`,
  ],
  // get_candidate_filings (789e903)
  [
    "parser_recall",
    /^Filings are the Secretary of State's lists as published before the vote/,
    () =>
      "These are the Secretary of State's candidate lists as published before the vote. Each list is as it stood when published, so a candidate removed by a later challenge may still show as filed, and there are none for 1996 and earlier. Who won is in the election results.",
  ],
  [
    "truncated",
    /^(\d+) filings match; (\d+) returned/,
    (_, n, m) =>
      `${Number(m).toLocaleString("en-US")} of the ${Number(n).toLocaleString("en-US")} matching filings are shown.`,
  ],
  // get_executive_budget, an agency word naming several (e45de6d)
  [
    "ambiguous",
    /^(?:`agency`|The agency) "([^"]*)" matches (\d+) agencies \((.*)\): (?:pass|give)/,
    (_, word, n, names) => `“${word}” is in the names of ${n} agencies (${names}); choose one to see only its figures.`,
  ],
  // get_executive_budget
  [
    "truncated",
    /^(\d+) rows match; (\d+) returned/,
    (_, n, m) =>
      `${Number(m).toLocaleString("en-US")} of the ${Number(n).toLocaleString("en-US")} matching rows are shown.`,
  ],
  [
    "budgetary_basis",
    /^The Executive Budget's figures are OSPB's/,
    () =>
      "These are the Governor's budget office's (OSPB's) figures, from its agency books, in thousands of dollars: an agency's spending in the year from its appropriated funds. They are not the Annual Financial Report's lines, and the two are never added together.",
  ],
  // get_appropriations: lines the report lapses whole, the universities' collections funds from fiscal 2019 among them
  [
    "no_expenditure_printed",
    /^(\d+) lines? print no expenditure and lapse their whole net appropriation: the report records none against the line, which is not to say nothing was spent\.( From FY2019 the universities' collections funds)?/,
    (_, n, uni) => {
      const one = n === "1";
      return `${one ? "One line" : `${n} lines`} of the report print${one ? "s" : ""} no expenditure and lapse${one ? "s" : ""} the whole appropriation: the report records none against ${one ? "it" : "them"}, which is not to say nothing was spent.${uni ? " From fiscal 2019 the universities' tuition and fee collections funds (University of Arizona, Arizona State, Northern Arizona) are printed this way every year, so their expended totals fall from fiscal 2018." : ""}`;
    },
  ],
  [
    "missing_years",
    /^The AFR for FY(\d{4}) is not held \(([^)]+)\): this year's spending is OSPB's actual/,
    (_, fy, why) =>
      `The State's Annual Financial Report for fiscal ${fy} is not held (${/cut at/i.test(why) ? "its archived copy is cut off" : "it was never archived"}); this year's spending is the budget office's actual, printed in its book two years on.`,
  ],
  // get_act's own wording of the same two notes (an act page shows them once, in its money section)
  [
    "budgetary_basis",
    /^(?:`appropriations` are|The act's appropriations are) the AFR's lines/,
    () =>
      "These are the figures of the State's Annual Financial Report, kept on the state's budget basis rather than the accounting basis of its audited report: what the act's sections appropriated, then what was spent, lapsed and carried forward that fiscal year.",
  ],
  [
    "appropriation_link",
    /^An AFR line is linked to this act only where/,
    () =>
      "A line of the report is tied to this act where a section of it prints the line's amount and names the agency; where two or more of the session's sections print it, the budget act is taken and the tie is marked inferred. A line not tied may still have been funded by it.",
  ],
  [
    "budgetary_basis",
    /^The AFR is on Arizona's Legal Budgetary Basis/,
    () =>
      "These are the figures of the State's Annual Financial Report, kept on the state's budget basis rather than the accounting basis of its audited report, and they cover only money the Legislature appropriates; funds it does not appropriate are not in them.",
  ],
  [
    "appropriation_link",
    /^A line is linked only where one act section/,
    () =>
      "A line is tied to an act where a section of that session's budget prints its amount and names its agency; where two or more sections print it, the budget act is taken and the tie is marked inferred. A line with no act shown may still have one; supplementals and money carried in from earlier years are not tied.",
  ],
  [
    "missing_years",
    /^Fiscal years not held: (.+)\.$/,
    (_, list) => {
      const groups = new Map<string, string[]>();
      for (const m of list.matchAll(/FY(\d{4}) \(([^)]+)\)/g)) {
        const w = whyNotHeld(m[2]);
        groups.set(w, [...(groups.get(w) ?? []), m[1]]);
      }
      return `The reports for these fiscal years are not held: ${[...groups].map(([w, ys]) => `${andList(ys)} (${w})`).join("; ")}.`;
    },
  ],
  // get_sponsors' page of rows (29f884e4): the web asks for one page and filters it in the page
  [
    "truncated",
    /^(\d+) sponsorships from offset \d+ are returned/,
    (_, n) => `Only the first ${Number(n).toLocaleString("en-US")} sponsorships are listed here, and the rest are not.`,
  ],
  // get_election_results' office group: the page sends only the two it knows
  [
    "not_found",
    /^office_group is 'legislature' or 'congress', not /,
    () => "Choose the Legislature's seats or Congress's.",
  ],
  // get_election_results past 500 rows (976cd285)
  [
    "truncated",
    /^500 candidates listed from \d+;/,
    () => "Only 500 of this election's candidates could be read at once, so some races are missing here.",
  ],
  // get_section, get_act's text, get_governor_message
  ["truncated", /^Body cut at (\d+) characters/, (_, n) => `Only the first ${n} characters of this text are shown.`],
  ["truncated", /^Text continues; call again/, () => "The text continues past what is shown here."],
  ["truncated", /^Diff cut at (\d+) characters/, (_, n) => `The comparison is cut at ${n} characters.`],
  // get_section, get_section_history, diff_section: a capture filed under the year its wording shows
  [
    "refiled_snapshot",
    /^The (\d{4}) snapshot of (.+?) is a Wayback capture of (\d{4}-\d\d-\d\d), which by its date would be filed under (\d{4})\. It already carries (.+?) \((\d+) of the (\d+) four-word runs that act's new wording adds\), so it is given as the \d{4} text\. Its archive file is still under \d{4}\.$/,
    (_, to, sec, on, from, act, found, runs) =>
      `The ${to} text of ${sec} is the Wayback Machine's copy of ${voteDate(on)}, which by its date would count as the ${from} text. It already holds the new wording of ${act} (${found} of the ${runs} four-word phrases the act adds), so it is shown as the ${to} text.`,
  ],
  [
    "refiled_snapshot",
    /^The Wayback capture of (.+?) of (\d{4}-\d\d-\d\d), which by its date would be the (\d{4}) snapshot, already carries (.+?) \((\d+) of the (\d+) four-word runs that act's new wording adds\)\. The (\d{4}) compilation has its own snapshot, so this capture is not used, and \d{4} has no snapshot of .+\.$/,
    (_, sec, on, from, act, found, runs, to) =>
      `The Wayback Machine's copy of ${sec} of ${voteDate(on)}, which by its date would be the ${from} text, already holds the new wording of ${act} (${found} of the ${runs} four-word phrases the act adds). The ${to} compilation's own text is used instead, so no ${from} text of ${sec} is held.`,
  ],
  // get_bill_summaries
  [
    "truncated",
    /^(\d+) fact sheets? cut at (\d+) characters/,
    (_, n, c) =>
      `${n === "1" ? "One fact sheet shows" : `${n} fact sheets show`} only ${n === "1" ? "its" : "their"} first ${Number(c).toLocaleString("en-US")} characters.`,
  ],
  // get_amendments: the list call asks for a short text; a long amendment is read in full when opened
  [
    "truncated",
    /^(\d+) amendments? cut at (\d+) characters; raise (?:`max_chars`|the max_chars limit)\.$/,
    (_, n, chars) =>
      `${n === "1" ? "One amendment is" : `${n} amendments are`} longer than ${chars} characters; one reads in full when opened.`,
  ],
  [
    "truncated",
    /^(\d+) amendments match; (\d+) returned(?: from (\d+) \((\w+) first\): (?:use `offset` or `newest_first`|page on with a higher offset, or reverse the order \(newest_first\)))?\.$/,
    (_, n, shown, from, order) =>
      `${n} amendments match; ${Number(from) ? `${shown} of them from number ${Number(from) + 1} on` : `the first ${shown}`} are shown${order === "newest" ? ", newest first" : order === "oldest" ? ", oldest first" : ""}.`,
  ],
  // get_section, get_section_history
  [
    "number_reused",
    /^(.+?) was repealed or renumbered and later added again: /,
    (_, sec) =>
      `${sec} was repealed or renumbered and later added again; the acts of the earlier sections that held this number are listed apart, at the end of its history.`,
  ],
  // get_opinions (index of 2026-12-05)
  [
    "number_reused",
    /^cites_of_earlier_sections lists the numbers an opinion cites that then held an earlier section: (.+)$/,
    (_, rest) => `Some numbers these opinions cite then held an earlier section, marked where cited: ${rest}`,
  ],
  [
    "number_reused",
    /^(.+? dated before the act that put the section held now under .+?): each cites an earlier section that had this number \(or a misread number\), not the section held now; marked cites_earlier_section\.$/,
    (_, head) =>
      `${head}: each cites an earlier section that had this number (or a misread number), not the section held now; each is marked in the list.`,
  ],
  // get_section_history, builds of 9522e30c only (worded at the source in 7692d9c2): repeals of one version
  [
    "multiple_versions",
    /^(.+ ended that version only); each such event has version_only\.$/,
    (_, head) => `${head}; the history marks each such repeal.`,
  ],
  // get_ballot_measures (builds from 2026-12-06)
  [
    "ocr_text",
    /^(A volume's reprint of a result that reads a figure otherwise than Legislative Council's election results memo) has that figure left out of also_printed \(named under misread\): (.+)$/,
    (_, head, rest) => `${head} has that figure left out, marked misread: ${rest}`,
  ],
  // get_appropriations: lines with no agency
  [
    "agency_not_printed",
    /^(.+) The agency code, where printed, still says which agency \(agency_key\); (.+)$/,
    (_, head, rest) => `${head} The agency code, where printed, still says which agency; ${rest}`,
  ],
  // get_act: an act asked for by its number in the index and also by a year and chapter or bill naming another act
  // (builds from 2026-12-10): the number wins
  [
    "argument_ignored",
    /^act_id \d+ names (Laws [^;]+); the (.+?) given with it name another act and were not used\. .*$/,
    (_, law, given) => {
      const named = [...given.matchAll(/\b(year_or_slug|chapter|bill)=/g)].map((p) =>
        p[1] === "year_or_slug" ? "year" : p[1],
      );
      const what = named.length ? named.join(" and ") : "year and chapter";
      return `The act shown is ${law}, the act the link named by its number in the index; the ${what} given with it name another act and were not used.`;
    },
  ],
  // get_act
  [
    "effective_uncertain",
    /^The act's effective date could not be fixed; see effective_clause\.$/,
    () => "The act's effective date could not be fixed; read its effective-date clause in the text.",
  ],
  // a measure with no result held (builds from 2026-12-05): the note alone says it
  [
    "effective_uncertain",
    /^The act's effective date could not be fixed: ((?:The index holds no result|Referred to the voters).+)$/,
    (_, note) => note,
  ],
  // get_person
  ["not_found", /^No person .+; use find_person\.$/, () => "No such legislator; search People by name."],
  [
    "inferred_link",
    /^The legislatures are joined by matching names and homes/,
    () =>
      "The terms are joined by matching names and homes, not by a record of the person; the note beside each term says what matched. A namesake (a son, a cousin) can be joined in error, and one person can be split where the rosters print the name differently.",
  ],
  // get_election_results
  [
    "not_found",
    /^No candidates match\. Results are read from the Secretary of State's statewide canvasses/,
    () =>
      "No candidates match. Results are read from the Secretary of State's statewide canvasses; the year list shows the elections held.",
  ],
  [
    "winner_inferred",
    /^(\d+) winners? (?:are|is) not marked in the canvass as read/,
    (_, n) =>
      `${n === "1" ? "One winner is" : `${n} winners are`} not marked in the canvass as read and ${n === "1" ? "is" : "are"} filled from other evidence, noted beside each: the roster of the Legislature the election seated, the party's candidate in that year's general, the top candidate of a one-seat race whose figures all add up (for President, the state's plurality, which takes its electoral votes), or in a Corporation Commission race the top candidates, one for each seat, each on the officials list of the next term. A general's top candidate who is not the next term's holder is left unmarked: that race's winner is not read.`,
  ],
  // get_ballot_measures: the layouts without votes, and where candidate races are instead
  [
    "parser_recall",
    /^Some printed table layouts \((.+?)\) give a measure without its votes\. Candidate races are in get_election_results\.$/,
    (_, years) =>
      `Some printed table layouts (${years}) give a measure without its votes. Candidates' races are on the Elections page.`,
  ],
  // get_election_results: the elections whose canvass is read only in part (66a0399)
  [
    "parser_recall",
    /^Read in part: (.+?)\. A race not listed may have been held; (?:`coverage\.election_parts`|the coverage's election parts)/,
    (_, list) =>
      `Read in part: ${list}. A race or a district not listed here may have been held, and not yet read from the canvass.`,
  ],
  // get_floor_votes, get_sponsors: the one line where every row falls in the years held (journals, bill status pages)
  [
    "parser_recall",
    /^Roll calls as the chambers' journals print them, names as printed; (?:`coverage\.floor_vote_gaps`|the coverage's floor vote gaps note)/,
    () =>
      "Roll calls and names as printed: in the chambers' journals from 2007, and on azleg.gov's bill status pages for 1997 to 2002. Every one here falls in a year one of them holds.",
  ],
  [
    "parser_recall",
    /^Sponsors from the journals' histories of bills, names as printed; (?:`coverage\.sponsor_gaps`|the coverage's sponsor gaps note)/,
    () =>
      "Sponsors from the journals' histories of bills, names as printed. Every one here falls in a year those histories hold (2015 on).",
  ],
  // get_amendments: the amendments' source and limits, with the field names left out
  [
    "parser_recall",
    /^The amendments azleg\.gov posted as adopted, and those it posted as proposed \((?:`status`: offered, not necessarily adopted|status 'offered': not necessarily adopted)\), as Wayback captured them, (\d{4}) on \((?:`source_url` links each|each with a link to its page)\)\./,
    (_, year) =>
      `The amendments azleg.gov posted as adopted, and those it posted as proposed (offered, not necessarily adopted), as the Wayback Machine captured them (${year} on); each links to its archived file. Which committee or floor sponsor, and which bill, are read from the file's name and the amendment's heading. One Wayback did not capture, or a scanned file with no text, is missing. Adopted is not enacted: a later amendment or the final vote may undo it.`,
  ],
  // get_fiscal_notes
  [
    "truncated",
    /^(\d+) notes cut at (\d+) characters; raise (?:`max_chars`|the max_chars limit)\.$/,
    (_, n, chars) =>
      `${n === "1" ? "One note is" : `${n} notes are`} cut at ${Number(chars).toLocaleString("en-US")} characters here; the archived file holds the rest.`,
  ],
  [
    "parser_recall",
    /^JLBC's fiscal notes as azleg\.gov posted them \(Wayback's captures(?:; `source_url` links each|, each with a link to its page)\): the staff's estimate of a bill's fiscal impact at one stage \((?:`status`|each note's status)\), not the bill's text and not an appropriation\./,
    () =>
      "The Joint Legislative Budget Committee's fiscal notes as azleg.gov posted them, as the Wayback Machine captured them; each links to its archived file. A note is the staff's estimate of a bill's fiscal impact at one stage of the bill, not the bill's text and not an appropriation. JLBC writes notes for some bills only, and a note the Wayback Machine did not capture is missing.",
  ],
  // get_floor_votes
  [
    "not_found",
    /^No roll call in (\S+) names a member matching '?(.+?)'?\.$/,
    (_, y, name) => `No floor vote in ${y} names a member matching “${name}”.`,
  ],
  [
    "truncated",
    /^Roll calls (\d+)-(\d+) of (\d+): (?:pass |ask for the next page)/,
    (_, a, b, n) => `This page lists roll calls ${a}–${b} of ${n}; Next shows the rest.`,
  ],
  // the canvass rows settled by a looser check: the web marks them in each race's votes by county
  [
    "ocr_text",
    /^(.+? settled from a scanned canvass by a looser check than two readings laid out alike) \((?:each such row's read note|a note on each such row) says which\)(: [\s\S]+)$/,
    (_, a, b) => `${a} (where a race spans counties, each such candidate is marked in its votes by county)${b}`,
  ],
  // a roll call is flagged where its names and counts disagree
  [
    "ocr_text",
    /^(\d+) of these roll calls do not add up \((?:`checks`|each roll call's checks say how)\)\.$/,
    (_, n) =>
      `${n === "1" ? "One of these roll calls does" : `${n} of these roll calls do`} not add up; each is flagged.`,
  ],
  // the bill status roll calls (1997-2002) that no row of the bill's overview dates (8f68491)
  [
    "parser_recall",
    /^(\d+) of these roll calls have no date \(1997-2002/,
    (_, n) =>
      `${n === "1" ? "One of these roll calls has" : `${n} of these roll calls have`} no date: the bill's status page has no row with its counts. ${n === "1" ? "It is" : "They are"} listed last.`,
  ],
  [
    "not_found",
    /^Give a (?:`year_or_slug`|year or session \(year_or_slug\))(?:, or| with)/,
    () => "Choose a session, or a legislator for every term.",
  ],
  // get_citations, find_person
  [
    "truncated",
    /^Only the first (\d+) rows per kind are returned/,
    (_, n) => `Only the first ${n} of each kind are listed.`,
  ],
  [
    "truncated",
    /^Several sessions that year printed a message/,
    () => "Several sessions that year printed a message; open one from its session's page.",
  ],
  [
    "multiple_versions",
    /^(\d+) alternate texts of (.+?) exist in the (\d+) compilation (\(.*?\)); all are returned/,
    (_, n, sec, year, why) => `${n} texts of ${sec} are in the ${year} compilation ${why}; all are shown below.`,
  ],
  [
    "multiple_versions",
    /^(\d+) versions in year (\S+); using version (\d+), pass /,
    (_, n, year, v) => `${n} versions in ${year}; comparing version ${v}.`,
  ],
  [
    // get_bills: the list names a measure only where some source does
    "captured_only",
    /^A measure is listed when a source the index holds names it/,
    () =>
      "A measure is listed only where a source held names it (sponsor lists, archived bill texts, acts, veto letters, roll calls, fiscal notes), so a bill no source names is missing. “None known” means only that no act or veto of the whole bill is known.",
  ],
  ["not_found", /^Give a year or a session slug\.$/, () => "Choose a session or a year."],
  ["truncated", /^(\d+) of (\d+) listed from offset/, (_, n, t) => `${n} of the ${t} measures are listed here.`],
  [
    // civicAPI's terms: name or link it wherever its figures appear; each race links its own count
    "attribution_required",
    /^(\S+) rows are civicAPI's count/,
    (_, n) =>
      `${n === "1" ? "One candidate's figure here is" : `${n} candidates' figures here are`} civicAPI's count (civicapi.org), each race's linked below it. civicAPI's data is free to use, but it asks to be named wherever its figures appear: credit civicAPI when quoting them.`,
  ],
  [
    "item_veto",
    /^The Governor item-vetoed (\S+) of this act's sections/,
    (_, n) =>
      `The Governor vetoed ${n === "1" ? "one of this act's sections" : `${n} of this act's sections`}: what ${n === "1" ? "it" : "they"} printed never became law and is not among the changes listed. Only sections checked so far are listed; the Governor's letter is on the act's veto page.`,
  ],
];

// The notes on what a source covers (the store's *_GAPS) name a field here and there. Only those phrases are
// reworded, so the rest of the note, its years and limits, comes through as the server writes it; a field name
// none of these catches still fails tests/caveats.test.ts.
const PHRASES: [RegExp, string][] = [
  // get_section: a sentence the store adds to the no-snapshot caveat, outside its template
  [/ Acts that cite it are listed by get_section_history\./g, " The acts that cite it are in its history, below."],
  // get_section: where a section none holds came from ("Per get_section_history, 15-817 was added by …")
  [/ Per get_section_history, /g, " Its history shows that "],
  [
    / A repeal can be of one version only: check get_section_history\./g,
    " A repeal can be of one version only; its history, below, says which.",
  ],
  // a clause the scan misread, as two vision readers print it (retroactive_in_part, Laws 1990, ch. 239; builds from
  // 2026-12-13): the page's word for the OCR, as the act page's effective-date notes say it
  [/ where our OCR reads /g, " where the text read from the scan reads "],
  // rosters
  [/ in `note`/g, " in the note beside them"],
  // floor votes
  [/ \(azsenate\.gov, azhouse\.gov\)/g, ""],
  [/`member` links one to/g, "one is linked to"],
  // 1947-1996 journal votes: the check against the seats, and a garbled count's figure kept in the notes
  [/ \(`check` notes a vote that fails\)/g, " (a vote that fails is flagged)"],
  [
    /the misread figure kept in `notes` \("count read"\)/g,
    "the misread figure kept in the vote's notes (\u201ccount read\u201d)",
  ],
  // the 2003-2008 Arizona Memory journals print no emergency mark beside a vote
  [
    /; the 2003-2008 ones print no emergency mark, so `emergency` there comes from the act, for final passage votes only\)/g,
    "; the 2003-2008 ones print no emergency mark, so a final passage vote there is marked an emergency measure when its act is one)",
  ],
  [
    /`outcome_basis` says how the outcome is known: `stated` by a line of the vote's own, `journal` by the sentence before it, `count` from the tally/g,
    "A vote's result is known from a line of its own, from the sentence before it, or from the count",
  ],
  [
    /and for 1997-2002 from azleg\.gov's bill status roll calls of the time \(third and final readings, the Committee of the Whole's votes and its motions to amend, as Wayback captured them(?:; `source_url` links each|, each with a link to its page)\): their outcome is counted \((?:`outcome_basis`:|as its outcome basis says:) a reading against a majority of the chamber, a COW vote or motion ayes against nays\), and a note says why one is undated where the bill's status overview gives no matching row\./g,
    "and for 1997-2002 from azleg.gov's bill status pages of the time (third and final readings, and the Committee of the Whole's votes and motions to amend, as the Wayback Machine saved them; each links its page): their result is worked out from the count (a reading against a majority of the chamber; a Committee of the Whole vote or motion, ayes against nays), and a note says why one has no date where the bill's status overview has no matching row.",
  ],
  [
    /For 1997-2006, azleg\.gov's pages of the time \(as Wayback captured them(, or fetched from azleg\.gov where it never did)?(?:; `source_url` links each|, each with a link to its page|; each row links to the copy read)\): a bill's status overview \(1997-2003\) gives each sponsor's role \(prime, cosponsor\), else its introduced text's "Introduced by" names \(role (?:`sponsor`|'sponsor'): the print does not tell prime from co-sponsor\)/g,
    "For 1997-2006, azleg.gov's pages of the time (as the Wayback Machine saved them$1; each links the copy it was read from): a bill's status overview (1997-2003) gives each sponsor's role (prime or co-sponsor), else its introduced text's \u201cIntroduced by\u201d names its sponsors without saying which is prime",
  ],
  // builds from 2026-12-04: the introduced text's names before its colon are prime, those after it co-sponsors
  [
    /For 1997-2006, azleg\.gov's pages of the time \(as Wayback captured them(, or fetched from azleg\.gov where it never did)?(?:; `source_url` links each|, each with a link to its page|; each row links to the copy read)\): a bill's status overview \(1997-2003\) gives each sponsor's role \(prime, cosponsor\), else its introduced text's "Introduced by" names \(those before its colon prime, those after it co-sponsors\)/g,
    "For 1997-2006, azleg.gov's pages of the time (as the Wayback Machine saved them$1; each links the copy it was read from): a bill's status overview (1997-2003) gives each sponsor's role (prime or co-sponsor), else its introduced text's \u201cIntroduced by\u201d line does (the names before its colon are prime sponsors, those after it co-sponsors)",
  ],
  [
    /`checks` lists a printed count the names disagree with, or counts that do not fill the seats/g,
    "A vote is flagged where the names disagree with a printed count, or the counts do not fill the seats",
  ],
  [
    /A `count` outcome assumes a majority unless a vote on the measure records more: `count: past \.\.\.` or `count: a majority, short of \.\.\.` names the requirement/g,
    "A result worked out from the count assumes a majority unless a vote on the measure records more, and then names the requirement",
  ],
  [/can read `passed` on a majority alone/g, "can show as passed on a majority alone"],
  [/^A roll call with `read_by` has/g, "A roll call marked “re-read” has"],
  [/ \(`checks`\)\.$/g, "; each is flagged."],
  [
    /`read_by` lists any name only one of the two read \("[^"]*"\)/g,
    "the note names any name only one of the two read",
  ],
  // tool texts of 2026-12-05 (neo's caveat pass) that name a field
  [
    / added again by an act after the repeal's date \(added_again names it\): the section may be law again in that act's text\./g,
    " added again by an act after the repeal's date (its row names the act): the section may be law again in that act's text.",
  ],
  [
    /: a last_year of (\d+) \(([^)]*)\) is where the record stops, which may not be where the term ends\./g,
    ": $1 as the last year of $2 is where the record stops, which may not be where the term ends.",
  ],
  [/ \(each row's votes_source says how\)/g, " (each measure says how)"],
  [
    /lists every member's vote \(`votes`; the years are in coverage, each linked to its Wayback page\)/g,
    "lists every member's vote (the years are given at the end, each linked to its Wayback page)",
  ],
  // bill summaries: the enacted bill's Summary of Legislation is on its act's page
  [
    /For an enacted bill, get_act's `summaries` has the Summary of Legislation/g,
    "For an enacted bill, its act's page has the Summary of Legislation",
  ],
  // governor's messages
  [/ \(each page is marked <!-- ?volume\/pNNNN ?-->\)/g, "; each printed page's start is marked in the text"],
  // the item's title and address are in the citation under the text
  [/ as an item of its own \(.*\(https?:\/\/[^)\s]+\)\)/g, " as an item of its own, cited under the text"],
  [/ \(each page is marked <!-- ?item pN ?-->\)/g, "; each page's start is marked in the text"],
  // a message from an Arizona Memory item followed by the Session Laws' other messages marks both kinds of page
  [
    / \(each page is marked <!-- ?item pN ?--> or <!-- ?volume\/pNNNN ?-->\)/g,
    "; each page's start is marked in the text",
  ],
  // sponsors
  [/A senator's `checks` notes where|An index senator's `checks` notes where/g, "A senator is flagged where"],
  [/, `chamber` saying whose\)/g, ", each marked with its chamber)"],
  [/, `member_id` where one roster member fits/g, ", linked where one roster member fits"],
  [/ \(`source` says which\)/g, ""],
  // candidates
  [/ \(`checks` says how\)/g, ", each flagged"],
  [/ \(`read` '[^']*'\)/g, ""],
  [/ \(read as '[^']*'\)/g, ""],
  [
    /^1 checked candidates are read from a scanned canvass by OCR alone: their counties sum/g,
    "1 checked candidate is read from a scanned canvass by OCR alone: the counties sum",
  ],
  [
    /^1 winners are not marked in the canvass as read, and are filled/g,
    "1 winner is not marked in the canvass as read, and is filled",
  ],
  // districts
  [/ \(recounted_on_\d+_lines\)/g, ""],
  [/: for those, use get_election_results\./g, "."],
  [
    /([Tt])he counties are the index's reading of the 2020 census block groups by their centre point\./g,
    "$1he counties are worked out from the 2020 census block groups, each placed by its centre, so a small edge of a county can be missed.",
  ],
  [
    /are the index's reading of the 2020 census block groups by their centre point/g,
    "are worked out from the 2020 census block groups, each placed by its centre",
  ],
  // bill versions
  [/\bsections_cited are read from/g, "The sections cited are read from"],
  // staff fact sheets
  [/ \(Wayback's captures; `source_url` links each\)/g, " (the Wayback Machine's captures, each linked)"],
  [
    / For an enacted bill of 2003 on, get_act's `summaries` has the Summary of Legislation\./g,
    " An enacted bill of 2003 on also has the Summary of Legislation on its act's page.",
  ],
  // committee roll calls
  [/ \(legtext\/<legislature>\/<session>\/comm_min\)/g, ""],
  [/, `nominee` and `office`\)/g, " and the office)"],
  [/`notes` says where/g, "A note says where"],
  [/ \(`votes`; about ([\d,]+), `source_url` its Wayback page\)/g, " (about $1, each linking its archived page)"],
  [
    /Their committee is named where the minutes filed under its code name it \(the same Legislature's, or every Legislature's alike: about three in four\); else it stays the printed code \(([^)]+)\), `notes` saying which;/g,
    "Their committee is named from the minutes filed under its printed code where they name it (about three in four); the rest keep the code as printed ($1), and a note says which;",
  ],
  // acts
  [/ \(get_act gives the evidence\)/g, ""],
  // a never-took-effect note names the event's action; a move's is a field value ("sec. 53 (renumber_in, to take effect …)")
  [/ \(renumber_in([,)])/g, " (renumbered to this number$1"],
  // committees
  [/ \(`as_of` says when\)/g, ", each dated"],
  [/ \(`source` gives how many\)/g, ""],
  [/`chair from ([^`]+)` is a seat held from that day/g, "a seat marked “chair from $1” is held from that day"],
  [
    /`members_without_seats` names the session's members none of these gives a seat\./g,
    "The members none of these gives a seat are listed apart.",
  ],
  // the same notes as the server words them from 2026-11-27, field names in plain words
  [/ in the member's note/g, " in the note beside them"],
  [/ \(a vote that fails is noted in its checks\)/g, " (a vote that fails is flagged)"],
  [
    /the misread figure kept in the vote's notes \("count read"\)/g,
    "the misread figure kept in the vote's notes (“count read”)",
  ],
  [
    /; the 2003-2008 ones print no emergency mark, so the emergency mark there comes from the act, for final passage votes only\)/g,
    "; the 2003-2008 ones print no emergency mark, so a final passage vote there is marked an emergency measure when its act is one)",
  ],
  [
    /A vote's outcome basis says how the outcome is known: 'stated' by a line of the vote's own, 'journal' by the sentence before it, 'count' from the tally/g,
    "A vote's result is known from a line of its own, from the sentence before it, or from the count",
  ],
  [
    /A vote's checks list a printed count the names disagree with, or counts that do not fill the seats/g,
    "A vote is flagged where the names disagree with a printed count, or the counts do not fill the seats",
  ],
  [
    /A 'count' outcome assumes a majority unless a vote on the measure records more: a basis of 'count: past \.\.\.' or 'count: a majority, short of \.\.\.' names the requirement/g,
    "A result worked out from the count assumes a majority unless a vote on the measure records more, and then names the requirement",
  ],
  [/can read 'passed' on a majority alone/g, "can show as passed on a majority alone"],
  [/^A roll call marked as read by vision models has/g, "A roll call marked “re-read” has"],
  [
    /that mark lists any name only one of the two read \("[^"]*"\)/g,
    "the note names any name only one of the two read",
  ],
  [/ \(each (?:one's|roll call's) checks say how\)\.$/g, "; each is flagged."],
  [
    / For an enacted bill, get_act gives the Summary of Legislation/g,
    " An enacted bill also has the Summary of Legislation on its act's page",
  ],
  [/An index senator's checks note where/g, "A senator is flagged where"],
  [/, each row's chamber saying whose\)/g, ", each marked with its chamber)"],
  [/, with a member link where one roster member fits/g, ", linked where one roster member fits"],
  [/ \(each row's source says which\)/g, ""],
  [/ \(each candidate's checks say how\)/g, ", each flagged"],
  [/ \(each one's winner basis says which\)/g, ""],
  [/ \(each row's as-of date says when\)/g, ", each dated"],
  [/ \(each row's source gives how many\)/g, ""],
  [/'chair from ([^']+)' is a seat held from that day/g, "a seat marked “chair from $1” is held from that day"],
  // search: a year range before the act text begins
  [/^(The years|Part of the years) asked (are|is) before/g, "$1 chosen $2 before"],
  [/an empty list here does not mean no act mentions it/g, "finding nothing here does not mean no act mentions it"],
  [
    /Earlier acts are indexed by number, title and the sections they change/g,
    "Earlier acts can be found by number, title and the sections they change",
  ],
  [
    /The list of members without seats names the session's members none of these gives a seat\./g,
    "The members none of these gives a seat are listed apart.",
  ],
];

// "snapshot" is the index's word for a compilation year's text, and "act(s)" an agent's plural; neither is the
// reader's (DESIGN.md, Words). Applied after the phrases above, to every caveat a rule above does not reword.
const LAST: [RegExp, string][] = [
  [/, each a snapshot of its capture date\)/g, ", each as of the day it was captured)"],
  [/\bno snapshot and no indexed act\b/g, "no compilation held and in no act in the index"],
  [/\bthe earlier statute snapshot\b/g, "the earlier compilation"],
  [/\bcompilation snapshots?\b/g, "compilation"],
  [/\bsnapshots\b/g, "compilations"],
  [/\ba snapshot\b/g, "a compilation"],
  [/\bsnapshot\b/g, "compilation"],
  [/\b(\w+)\(s\)/g, "$1s"],
];

const SLUG = /\b\d+(?:st|nd|rd|th)-legislature-[a-z0-9-]+\b/g;

/** The roster caveat names every era's gap at once (1975 from the journals, 1974 partial, districts before 1967,
 * subdistricts 1967-1970, short lists in 2000, 2001, 2007). On one session's page only the sentences that concern its
 * year stay, with the general warning that closes it; a prefix about this session ("Fewer members were read than …")
 * stays too. Without a year the text is left whole. Builds from 2026-12-05 compute it from the data: "Rosters are
 * held for 1912-2026 (…), none for 1950.", then a sentence per year ("1975: …", "1974's roster lists …"). */
export function rosterGaps(text: string, year: number | null | undefined): string {
  if (!year) return text;
  const sentences = text.match(/[^.]+\.(?:\s+|$)/g) ?? [text];
  return sentences
    .filter((s) => {
      // builds before 2026-12-05
      if (/No roster is printed for 1975/.test(s)) return year === 1974 || year === 1975;
      if (/Districts are not given before 1967/.test(s)) return year <= 1970;
      // the span held, kept only where it says this year has none
      const held = /^\s*Rosters are held for \d{4}-\d{4}[^,.]*(?:, none for ([\d, ]+))?\./.exec(s);
      if (held) return !!held[1] && held[1].split(/,\s*/).map(Number).includes(year);
      const own = /^\s*(\d{4})(?::|'s roster\b)/.exec(s);
      if (own) return Number(own[1]) === year;
      return true;
    })
    .join("")
    .trim();
}

/** A count's moment as the index writes it ("as of 2026-11-12 09:06, Arizona time") in the reader's words
 *  ("as of Nov 12, 2026 at 9:06 am, Arizona time"). */
export const momentsInWords = (text: string) =>
  text.replace(/\b(\d{4}-\d\d-\d\d) (\d\d):(\d\d)(?=, Arizona time)/g, (all, day, h, m) => {
    const hour = Number(h);
    const words = voteDate(day);
    if (!words || hour > 23) return all;
    return `${words} at ${hour % 12 || 12}:${m} ${hour < 12 ? "am" : "pm"}`;
  });

/** A caveat's text as a reader of the page should see it. */
export function readerText(code: string, text: string): string {
  for (const [c, pattern, reword] of RULES) {
    const m = c === code && text.match(pattern);
    if (m)
      return specialSessionWords(datesInWords(momentsInWords(reword(...m)))).replace(SLUG, (slug) =>
        sessionName({ slug }),
      );
  }
  // a special session's act written out (builds from 2026-12-13 name it in every citation: "Laws 2000, 4th S.S., ch. 1")
  return specialSessionWords(
    datesInWords(momentsInWords([...PHRASES, ...LAST].reduce((t, [re, to]) => t.replace(re, to), text))),
  ).replace(SLUG, (slug) => sessionName({ slug }));
}
