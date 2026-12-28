"""Build the SQLite index from the ``ars/`` tree (ADR 0005).

The tree is the source of truth; this rebuilds the database from scratch
every run. Bodies are stored once, zlib-compressed, in ``section_versions``
and ``act_units``; two standalone FTS5 tables carry searchable text for the
newest version of each ARS section and for act units of sessions from
``--fts-acts-from`` (1997) on.

    uv run azlex-index [--root ars] [--db dist/azlex.sqlite]
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import difflib
import json
import os
import re
import sqlite3
import sys
import time
import zlib
from pathlib import Path
from typing import cast

from azlex.sessions import legislature_for_year
from azlex_tools import downloads, frontmatter, sessions_data
from azlex_tools.elections import council_elections, elections
from azlex_tools.governor import governor_message, message_pdf, vetoes
from azlex_tools.journals import (
    bill_histories,
    committee_minutes,
    emergency,
    journal_chapters,
    journal_members,
    journal_rosters,
    journal_sponsors,
    journal_tallies,
    journal_votes,
    member_changes,
)
from azlex_tools.ocr import vlm
from azlex_tools.people import azlibrary, committees, member_roster, officials, parties, party_flips, persons, rosters
from azlex_tools.session_laws import (
    act_bills,
    act_tables,
    acts,
    amended_dates,
    bill_conditions,
    bill_tables,
    chaptered_witness,
    clause_readings,
    conditions,
    date_settlements,
    delayed_repeals,
    governor_signatures,
    journal_bills,
    measure_notes,
    prop105,
    retro_part,
    reviewed,
    signed_dates,
    summaries,
    tosa,
)
from azlex_tools.textkeys import fold, unz  # noqa: F401  (re-exported: index.fold, index.unz)

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE compilations (
    year INTEGER PRIMARY KEY, session TEXT, slug TEXT, path TEXT, sources TEXT,
    section_files INTEGER, titles INTEGER);
CREATE TABLE coverage (
    compilation_year INTEGER, title INTEGER, title_name TEXT, archived INTEGER, listed INTEGER,
    PRIMARY KEY (compilation_year, title));
CREATE TABLE section_versions (
    id INTEGER PRIMARY KEY, section TEXT NOT NULL, title INTEGER, chapter TEXT, article TEXT, heading TEXT,
    compilation_year INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1, path TEXT UNIQUE NOT NULL,
    source TEXT, source_url TEXT, wayback_timestamp TEXT, creation_date TEXT, fetched_at TEXT,
    structure_source TEXT, sha256 TEXT, chars INTEGER, body_z BLOB);
CREATE TABLE headings (
    compilation_year INTEGER NOT NULL, title INTEGER NOT NULL, chapter TEXT NOT NULL, article TEXT NOT NULL, name TEXT,
    PRIMARY KEY (compilation_year, title, chapter, article));
CREATE INDEX ix_sv_section ON section_versions(section, compilation_year, version);
CREATE TABLE session_recesses (  -- a session's long recesses (data/sessions.yaml `recesses`)
    session_slug TEXT NOT NULL, began TEXT NOT NULL, ended TEXT NOT NULL, note TEXT);
CREATE TABLE sessions (
    slug TEXT PRIMARY KEY, year INTEGER, legislature INTEGER, session TEXT, convened TEXT, sine_die TEXT,
    general_effective_date TEXT, general_effective_date_source TEXT, source_note TEXT, acts_indexed INTEGER DEFAULT 0,
    council_effective_date TEXT, council_note TEXT,  -- Legislative Council's General Effective Dates page (1989 on)
    convened_source TEXT, sine_die_source TEXT);  -- how each date is known: volume, journal, news or unverified
CREATE TABLE acts (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, kind TEXT NOT NULL,
    chapter TEXT, chapter_raw TEXT, chapter_inferred INTEGER DEFAULT 0, bill TEXT, bill_raw TEXT, bill_source TEXT, title_text TEXT,
    path TEXT UNIQUE NOT NULL, node_id TEXT, source_url TEXT, page_first INTEGER, page_last INTEGER,
    signed_date TEXT, signed_date_printed TEXT, effective_kind TEXT, effective_date TEXT, effective_clause TEXT, effective_uncertain INTEGER,
    applies_from TEXT, units_total INTEGER, units_classified INTEGER,
    reprint_of INTEGER, measure_year INTEGER, measure_number INTEGER, measure_link TEXT,
    without_signature INTEGER DEFAULT 0, title_source TEXT, signed_source TEXT,
    effective_note TEXT,  -- why the effective date is not the print's (fix_failed_emergencies)
    signed_note TEXT,  -- why the approval date may be misread as printed (signed_dates.settle)
    -- passed over the Governor's veto (acts.parse_over_veto): never signed, so signed_date is empty. The day he
    -- disapproved it and the day the veto was overridden (the last override vote, else the filing), as printed
    over_veto INTEGER DEFAULT 0, vetoed_date TEXT, overridden_date TEXT,
    -- a measure's election as the Secretary of State's note printed after it gives it (index_measure_notes): the
    -- election ("1927 Special") and its day, each question's numbers (JSON: number, yes, no, label), the Governor's
    -- proclamation, and the page the note is on
    note_election TEXT, note_election_date TEXT, note_votes TEXT, note_proclaimed TEXT, note_page TEXT,
    -- the linked proposition's election: 1 a special, 0 a general (one number can be on both in one year, as
    -- 1950's Prop 102 was), NULL where the row names no election
    measure_special INTEGER,
    -- the vote the act's effective clause requires for enactment, where that clause is Ariz. Const. art. IX, sec. 22's
    -- two-thirds of each house (a measure raising state revenue, Proposition 108, 1993 on), not an emergency clause:
    -- effective_kind stays 'emergency' (on signature, as an emergency act), NULL elsewhere (note_enactment_requirements)
    enactment_requirement TEXT);
CREATE TABLE volumes (
    session_slug TEXT NOT NULL, dir TEXT NOT NULL, year INTEGER, node_id TEXT, title TEXT, source_url TEXT, page_count INTEGER,
    PRIMARY KEY (session_slug, dir));
CREATE TABLE persons (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, name TEXT NOT NULL, first_year INTEGER, last_year INTEGER, legislatures INTEGER,
    full_name TEXT, full_name_key TEXT,  -- the State Library's form of the name, where the session matcher ties the person
    name_printed TEXT);  -- the roster's form of name where it differs (name is shown given name first)
CREATE TABLE person_members (
    member_id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL, legislature INTEGER, linked_by TEXT,
    library_id INTEGER, match_level TEXT);  -- the session matcher's tie (azlex_tools.people.name_match), where the pages are on disk
CREATE INDEX ix_person_members_person ON person_members(person_id);
CREATE TABLE journals (
    node_id TEXT PRIMARY KEY, session_slug TEXT NOT NULL, title TEXT, source_url TEXT);
-- a governor's message the Arizona Memory Project holds as an item of its own, a session's message was read from
-- (azlex_tools.governor.message_pdf): cited by the item's title in the manifest and its URL
CREATE TABLE message_items (
    node_id TEXT PRIMARY KEY, session_slug TEXT NOT NULL, title TEXT, source_url TEXT);
-- the Wayback Machine's captures of azleg.gov's member roster a session's roster was read from (azlex_tools.people.member_roster)
CREATE TABLE roster_captures (session_slug TEXT NOT NULL, chamber TEXT, captured TEXT, wayback_url TEXT NOT NULL);
-- a member's role the session's roster lacks, from a journal's leadership page (journal_members.LEADERSHIP_NAME)
CREATE TABLE role_sources (member_id INTEGER NOT NULL, session_slug TEXT NOT NULL, source_page TEXT NOT NULL);
CREATE INDEX ix_acts_session ON acts(session_slug, chapter);
CREATE INDEX ix_acts_bill ON acts(year, bill);
CREATE TABLE act_units (
    id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL REFERENCES acts(id), number TEXT, kind TEXT, heading TEXT,
    path TEXT, page_first INTEGER, chars INTEGER, body_z BLOB);
CREATE INDEX ix_units_act ON act_units(act_id);
CREATE TABLE act_sections (
    id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL REFERENCES acts(id), act_section TEXT, action TEXT NOT NULL,
    section TEXT, new_number TEXT, scope_title TEXT, scope_chapter TEXT, scope_article TEXT, basis TEXT,
    target_kind TEXT, confidence TEXT, eff_kind TEXT, eff_date TEXT, eff_clause TEXT, eff_uncertain INTEGER DEFAULT 0,
    target_year INTEGER, target_session TEXT, target_chapter TEXT, target_section TEXT, target_act_id INTEGER,
    applies_from TEXT);  -- a retroactive date, kept apart from the date the change took effect (separate_retroactive)
CREATE INDEX ix_as_section ON act_sections(section);
CREATE INDEX ix_as_target_act ON act_sections(target_act_id);
CREATE TABLE item_vetoes (  -- changes an act section printed that the Governor item-vetoed: never law, so not in
    -- act_sections (azlex_tools.session_laws.reviewed, rows settled "item vetoed")
    id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL REFERENCES acts(id), act_section TEXT, action TEXT, section TEXT,
    basis TEXT);
CREATE INDEX ix_item_vetoes ON item_vetoes(act_id);
CREATE TABLE voter_protected (
    id INTEGER PRIMARY KEY, number TEXT, section TEXT, action TEXT, election TEXT, fund TEXT, type TEXT, prop TEXT,
    later_action TEXT, source TEXT, source_url TEXT);
CREATE INDEX ix_voter_protected ON voter_protected(number);
CREATE TABLE voter_protected_actions (  -- Council's later legislative action on a protected section, one part a row
    -- (azlex_tools.session_laws.prop105.later_actions): the act (or later measure) that acted, and what it did
    voter_protected_id INTEGER NOT NULL, ord INTEGER NOT NULL, text TEXT NOT NULL, year INTEGER,
    latest_year INTEGER,  -- the citation's year, and the newest year the entry names (an "as amended by" act's)
    kind TEXT,
    special INTEGER, chapter INTEGER, prop INTEGER, act_section TEXT, action TEXT, action_date TEXT, act_id INTEGER,
    as_amended_by TEXT);
CREATE INDEX ix_voter_protected_actions ON voter_protected_actions(voter_protected_id);
CREATE TABLE restated_readings (  -- a restated session-law section's repeal sentence as two vision readers print it
    act_id INTEGER NOT NULL REFERENCES acts(id),  -- the amending act
    target_year TEXT NOT NULL,  -- the session law restated: year, chapter, section
    target_chapter TEXT NOT NULL,
    target_section TEXT NOT NULL,
    text TEXT NOT NULL,  -- struck words in ~~ ~~
    pages TEXT  -- node:page of the readings
);
CREATE TABLE delayed_repeals (
    id INTEGER PRIMARY KEY, number TEXT, kind TEXT, citation TEXT, et_seq INTEGER, date TEXT, condition TEXT,
    act_citation TEXT, subject TEXT, edition INTEGER, source TEXT, source_url TEXT);
CREATE INDEX ix_delayed_repeals ON delayed_repeals(number);
CREATE TABLE act_summaries (
    id INTEGER PRIMARY KEY, act_id INTEGER NOT NULL REFERENCES acts(id), chamber TEXT, bills TEXT, title TEXT,
    text TEXT, effective TEXT, page INTEGER, source_url TEXT, matched_by TEXT);
CREATE INDEX ix_act_summaries ON act_summaries(act_id);
CREATE TABLE veto_summaries (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, bill TEXT, chamber TEXT, title TEXT, text TEXT, page INTEGER,
    source_url TEXT);
CREATE INDEX ix_veto_summaries ON veto_summaries(session_slug, bill);
CREATE TABLE council_sections (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER, section TEXT NOT NULL, action TEXT, chapter TEXT,
    act_section TEXT, effective TEXT, note TEXT, page INTEGER, act_id INTEGER, matched TEXT);
CREATE INDEX ix_council_section ON council_sections(section);
CREATE INDEX ix_as_new ON act_sections(new_number);
CREATE INDEX ix_as_act ON act_sections(act_id);
CREATE TABLE sections (
    section TEXT PRIMARY KEY, title INTEGER, snapshot_years TEXT, first_act_id INTEGER, last_act_id INTEGER);
CREATE TABLE cites (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, source_id INTEGER NOT NULL, act_id INTEGER, year INTEGER,
    section TEXT NOT NULL, form TEXT NOT NULL, context TEXT);
CREATE INDEX ix_cites_section ON cites(section);
CREATE INDEX ix_cites_source ON cites(kind, source_id);
CREATE VIEW events AS
    SELECT s.section AS section, a.id AS act_id, a.session_slug, a.year, a.kind AS act_kind, a.chapter, a.bill,
           s.act_section, s.action, s.new_number, s.basis, s.confidence,
           COALESCE(s.eff_date, a.effective_date) AS effective,
           COALESCE(s.eff_kind, a.effective_kind) AS effective_kind,
           (s.eff_uncertain OR a.effective_uncertain) AS uncertain,
           COALESCE(s.eff_clause, a.effective_clause) AS clause,
           COALESCE(s.applies_from, a.applies_from) AS applies_from
      FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.section IS NOT NULL
    UNION ALL
    SELECT s.new_number, a.id, a.session_slug, a.year, a.kind, a.chapter, a.bill, s.act_section, 'renumber_in',
           s.section, s.basis, s.confidence, COALESCE(s.eff_date, a.effective_date),
           COALESCE(s.eff_kind, a.effective_kind), (s.eff_uncertain OR a.effective_uncertain),
           COALESCE(s.eff_clause, a.effective_clause), COALESCE(s.applies_from, a.applies_from)
      FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.action = 'renumber' AND s.new_number IS NOT NULL;
-- a Wayback snapshot filed under one compilation year that holds the next year's text (refile_late_snapshots): moved
-- to the next year, or dropped where that year has its own snapshot. file is the archive's file; the evidence is the
-- amending act's new four-word runs the earlier text lacks (new_runs) and how many of them the snapshot holds (found)
CREATE TABLE refiled_snapshots (
    section TEXT NOT NULL, from_year INTEGER NOT NULL, to_year INTEGER NOT NULL, action TEXT NOT NULL, versions INTEGER,
    file TEXT, wayback_timestamp TEXT, act_id INTEGER, act TEXT, earlier_year INTEGER, new_runs INTEGER, found INTEGER,
    identical_to_next INTEGER);
CREATE INDEX ix_refiled_snapshots ON refiled_snapshots(section);
CREATE TABLE members (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, chamber TEXT NOT NULL, name TEXT NOT NULL,
    surname_key TEXT, name_key TEXT, party TEXT, district INTEGER, counties TEXT, home TEXT, note TEXT, role TEXT,
    node_id TEXT, page INTEGER,
    party_code TEXT);  -- party as one code (azlex_tools.people.parties); party stays as printed
CREATE INDEX ix_members_session ON members(session_slug, chamber, district);
-- a member who left a seat mid-legislature and who succeeded, 1912-1996 (azlex_tools.journals.member_changes: the
-- journals' facts, data/member_changes/journals.tsv, and Richards' History's, richards.tsv), one row a change
CREATE TABLE member_changes (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, legislature INTEGER, chamber TEXT, county TEXT, district TEXT,
    left_member_id INTEGER, left_name TEXT, how TEXT, left_date TEXT,
    successor_member_id INTEGER, successor_name TEXT, appointed_date TEXT, seated_date TEXT,
    source TEXT, refs TEXT, disagree TEXT, certainty TEXT);
CREATE INDEX ix_member_changes_legislature ON member_changes(legislature, chamber);
CREATE INDEX ix_members_surname ON members(surname_key);
CREATE TABLE officials (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, body TEXT, office TEXT NOT NULL,
    name TEXT NOT NULL, surname_key TEXT, name_key TEXT, party TEXT, district INTEGER, note TEXT, source_pages TEXT,
    party_code TEXT);  -- azlex_tools.people.parties
CREATE INDEX ix_officials_session ON officials(session_slug);
CREATE INDEX ix_officials_surname ON officials(surname_key);
CREATE TABLE governor_messages (
    session_slug TEXT PRIMARY KEY, year INTEGER NOT NULL, title TEXT, governor TEXT, governor_from TEXT, date TEXT,
    messages INTEGER, session_named TEXT, source_pages TEXT, chars INTEGER, body_z BLOB);
CREATE TABLE vetoes (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, kind TEXT NOT NULL, bill TEXT, date TEXT,
    addressee TEXT, line_item INTEGER DEFAULT 0, unnamed INTEGER DEFAULT 0, subject TEXT, pages TEXT, body_z BLOB,
    signer TEXT);  -- the governor who signed the letter, as read under it (azlex_tools.governor.vetoes.signed_by)
CREATE INDEX ix_vetoes_bill ON vetoes(year, bill);
CREATE TABLE ballot_measures (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, number INTEGER NOT NULL, election TEXT,
    yes INTEGER, no INTEGER, passed INTEGER, description TEXT, pages TEXT, votes_source TEXT,
    subject TEXT,  -- the measure's subject as Legislative Council's election results memo lists it
    same_as INTEGER,  -- a volume's printing of a contest Council's memo also lists, or one under a misread number:
    -- the contest's row (ballot_measures.id)
    kind TEXT,  -- the memo's section: constitutional amendment / initiative / referendum (by whom), salary commission
    kind_source TEXT,  -- where the kind was read: 'council memo', or 'ballot wording' (the results site's text)
    -- a measure numbered for the ballot but not put to the voters (no votes): why, as its source prints it ("Ruled off
    -- ballot", Council's memo, or "This proposition was removed from the ballot", a publicity pamphlet)
    not_on_ballot TEXT);
CREATE INDEX ix_measures_number ON ballot_measures(number, year);
CREATE TABLE governor_signatures (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER, name TEXT NOT NULL, pages TEXT, proclaims INTEGER DEFAULT 0);
CREATE TABLE committees (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, chamber TEXT NOT NULL, committee TEXT NOT NULL,
    role TEXT, name TEXT NOT NULL, surname_key TEXT, name_key TEXT, source TEXT, as_of TEXT,
    carried_from TEXT);  -- a seat of the legislature's first session given to its second (committees.carry_over)
CREATE INDEX ix_committees_session ON committees(session_slug, chamber, committee);
CREATE INDEX ix_committees_surname ON committees(surname_key);
CREATE TABLE committee_votes (  -- the committee minutes' roll calls (azlex_tools.journals.committee_minutes): counts, no names
    id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, date TEXT, chamber TEXT, committee TEXT, bill TEXT,
    act_id INTEGER, recommendation TEXT, outcome TEXT, ayes INTEGER, nays INTEGER, counts TEXT, mover TEXT, nominee TEXT,
    office TEXT, motion TEXT, notes TEXT, source_url TEXT, wayback_url TEXT);
CREATE TABLE committee_vote_members (  -- each member's vote in a committee roll call (1997-2002: azleg.gov's bill status pages)
    vote_id INTEGER NOT NULL, vote TEXT NOT NULL, printed TEXT NOT NULL, member_id INTEGER);
CREATE INDEX ix_committee_vote_members_vote ON committee_vote_members(vote_id);
CREATE INDEX ix_committee_vote_members_member ON committee_vote_members(member_id);
CREATE INDEX ix_committee_votes_bill ON committee_votes(session_slug, bill);
CREATE TABLE floor_votes (  -- the journals' floor roll calls (azlex_tools.journals.journal_votes)
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, chamber TEXT NOT NULL, date TEXT,
    measure TEXT, act_id INTEGER, motion TEXT, outcome TEXT, outcome_basis TEXT,
    emergency INTEGER DEFAULT 0,  -- 1: the vote carried the emergency clause (the journal's "(Emergency)", or for 2003-2008 the act's, fill_unmarked_emergencies), else 0, a vote "Without Emergency" too (its note keeps the words)
    title TEXT, context TEXT, yes INTEGER, no INTEGER, not_voting INTEGER, excused INTEGER, absent INTEGER,
    vacant INTEGER, checks TEXT, notes TEXT, page INTEGER, source TEXT, source_url TEXT,
    read_by TEXT,  -- the vision-model readers whose agreement mended a tally the journal's text misreads
    question TEXT, amendment_by TEXT,  -- what the roll call decided (journal_votes.question), the floor amendment's author (else its mover)
    history_check TEXT);  -- the journal's history of bills on the vote's counts, 1962-1996 (journal_tallies.note)
CREATE INDEX ix_floor_votes_measure ON floor_votes(session_slug, measure);
CREATE INDEX ix_floor_votes_act ON floor_votes(act_id);
CREATE TABLE floor_vote_members (
    vote_id INTEGER NOT NULL, vote TEXT NOT NULL, printed TEXT NOT NULL, member_id INTEGER);
CREATE INDEX ix_floor_vote_members_vote ON floor_vote_members(vote_id);
CREATE INDEX ix_floor_vote_members_member ON floor_vote_members(member_id);
CREATE TABLE sponsors (  -- each measure's sponsors: the journals' histories of bills (azlex_tools.journals.bill_histories), else
    -- the Senate journal's index of senators (azlex_tools.journals.journal_sponsors)
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, measure TEXT NOT NULL, act_id INTEGER,
    name TEXT NOT NULL, district INTEGER, member_id INTEGER, role TEXT NOT NULL, chapter INTEGER, vetoed INTEGER DEFAULT 0,
    title TEXT, checks TEXT, source_url TEXT, chamber TEXT, source TEXT, page INTEGER);
CREATE INDEX ix_sponsors_measure ON sponsors(session_slug, measure);
CREATE INDEX ix_sponsors_member ON sponsors(member_id);
CREATE TABLE election_results (  -- every race's votes by candidate from the official statewide canvasses
    -- (azlex_tools.elections.canvass_results), beside the session the election chose. Until an election is canvassed, the
    -- Secretary of State's unofficial count (azlex_tools.elections.unofficial_results), status 'unofficial', no winner marked
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, election TEXT NOT NULL,
    election_year INTEGER NOT NULL, office TEXT NOT NULL, district INTEGER, party TEXT, candidate TEXT NOT NULL,
    write_in INTEGER DEFAULT 0, winner INTEGER DEFAULT 0, votes INTEGER, counties TEXT, checked INTEGER DEFAULT 0,
    checks TEXT, page INTEGER, read TEXT, source_url TEXT, member_id INTEGER, winner_by TEXT,
    candidate_printed TEXT,  -- the name as read, where the roster's spelling replaced a misread one
    person_id INTEGER,  -- persons.id: through the roster member, or a non-legislative race by the person's full name
    status TEXT,  -- 'unofficial': a count not yet canvassed (NULL: the canvass)
    as_of TEXT,  -- when an unofficial count was current (Arizona time)
    party_code TEXT,  -- party as one code (azlex_tools.people.parties), the filing's where the canvass's is misread
    race_note TEXT  -- on every row of a general race left with no winner, why, in plain words (index._fill_winners)
);
CREATE TABLE election_race_gaps (  -- a race the index knows was held but holds no rows of, and why (index.RACE_GAPS)
    election_year INTEGER NOT NULL, election TEXT NOT NULL, office TEXT NOT NULL, note TEXT NOT NULL
);
CREATE INDEX ix_election_results_race ON election_results(election_year, office, district);
CREATE INDEX ix_election_results_member ON election_results(member_id);
CREATE TABLE candidate_filings (  -- who filed to run, wrote in or withdrew (the Secretary of State's files, azlex_tools.elections.sos_candidates)
    id INTEGER PRIMARY KEY, year INTEGER NOT NULL, election TEXT NOT NULL, office TEXT, district INTEGER,
    office_printed TEXT, party TEXT, candidate TEXT NOT NULL, name_printed TEXT, kind TEXT, status TEXT,
    status_date TEXT, filed TEXT, source_url TEXT, person_id INTEGER,
    party_code TEXT);  -- the party the free text names, as one code (azlex_tools.people.parties)
CREATE INDEX ix_candidate_filings_race ON candidate_filings(year, office, district);
CREATE INDEX ix_candidate_filings_person ON candidate_filings(person_id);
CREATE TABLE districts (  -- the redistricting maps' legislative and congressional districts (azlex_tools.elections.districts)
    id INTEGER PRIMARY KEY, map TEXT NOT NULL, kind TEXT NOT NULL, district INTEGER NOT NULL, name TEXT,
    first_year INTEGER, last_year INTEGER, population INTEGER, figures TEXT, counties TEXT, geometry TEXT, source TEXT);
CREATE INDEX ix_districts ON districts(kind, district);
CREATE TABLE places (  -- the Census Bureau's 2020 places: cities, towns and CDPs (azlex_tools.elections.districts.places)
    geoid TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT, namelsad TEXT, kind TEXT, incorporated INTEGER,
    population INTEGER, block_groups INTEGER, counties TEXT, source TEXT,
    point_districts TEXT);  -- the districts holding the place's internal point, [{map, kind, district}]
CREATE INDEX ix_places_name ON places(name_key);
CREATE TABLE district_places (  -- a place's population inside each district, by the block groups' centre points
    map TEXT NOT NULL, kind TEXT NOT NULL, district INTEGER NOT NULL, geoid TEXT NOT NULL, population INTEGER,
    block_groups INTEGER);
CREATE INDEX ix_district_places ON district_places(map, kind, district);
CREATE INDEX ix_district_places_geoid ON district_places(geoid);
CREATE TABLE appropriations (  -- the AFR's appropriation lines, as printed (azlex_tools.finance.afr, ADR 0013)
    id INTEGER PRIMARY KEY, fiscal_year INTEGER NOT NULL, statement TEXT NOT NULL, function TEXT, agency TEXT,
    division TEXT, agency_code TEXT, agency_key TEXT, bfy INTEGER, code TEXT, name TEXT NOT NULL, carry_in INTEGER, general INTEGER, capital INTEGER,
    supplemental INTEGER, net INTEGER, expended INTEGER, lapsed INTEGER, carry_out INTEGER, checked INTEGER,
    checks TEXT, page INTEGER, source_url TEXT, wayback_url TEXT, fund TEXT);
CREATE INDEX ix_appropriations ON appropriations(fiscal_year, agency_code);
CREATE INDEX ix_appropriations_key ON appropriations(agency_key, fiscal_year);
CREATE TABLE appropriation_acts (  -- an AFR line linked to the act section that printed its amount (azlex_tools.finance.appropriations)
    appropriation_id INTEGER NOT NULL, column_name TEXT NOT NULL, act_id INTEGER NOT NULL, unit TEXT, amount INTEGER,
    basis TEXT, confidence TEXT);
CREATE INDEX ix_appropriation_acts_act ON appropriation_acts(act_id);
CREATE INDEX ix_appropriation_acts_line ON appropriation_acts(appropriation_id);
CREATE TABLE executive_budget (  -- the Executive Budget books' agency tables, one row per printed figure (azlex_tools.finance.exec_budget, ADR 0014)
    id INTEGER PRIMARY KEY, book_year INTEGER NOT NULL, agency TEXT, agency_key TEXT, table_name TEXT, name TEXT NOT NULL,
    fiscal_year INTEGER, kind TEXT, label TEXT NOT NULL, thousands REAL, page INTEGER, source_url TEXT,
    wayback_url TEXT);
CREATE INDEX ix_executive_budget ON executive_budget(fiscal_year, kind, agency);
CREATE TABLE bill_summaries (  -- the staff's fact sheets of 1999-2006's bills, a stage each (azlex_tools.bill_status.bill_status_summaries)
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, bill TEXT NOT NULL, act_id INTEGER,
    chamber TEXT, stage TEXT, date TEXT, title TEXT, body_z BLOB, chars INTEGER, file TEXT, source_url TEXT);
CREATE INDEX ix_bill_summaries_bill ON bill_summaries(bill, session_slug);
CREATE TABLE bill_amendments (  -- the amendments azleg.gov posted as adopted, 1997 on (azlex_tools.bill_status.bill_status_amendments)
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, bill TEXT NOT NULL, act_id INTEGER,
    chamber TEXT, committee TEXT, floor_sponsor TEXT, strike_everything INTEGER, cites TEXT, body_z BLOB, chars INTEGER,
    file TEXT, source_url TEXT, status TEXT,
    member_id INTEGER,  -- the floor amendment's sponsor in members, where the roster has exactly one
    committee_name TEXT,  -- the committee as an amendment's heading prints it (this one's, else one of the session's)
    text_from TEXT);  -- "ocr" where the text is Tesseract's reading of a scan with no text layer (may have slips)
CREATE INDEX ix_bill_amendments_bill ON bill_amendments(bill, session_slug);
CREATE TABLE fiscal_notes (  -- JLBC's fiscal notes azleg.gov posted, 1999 on (azlex_tools.bill_status.bill_status_fiscal_notes)
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, bill TEXT NOT NULL, act_id INTEGER,
    title TEXT, sponsor TEXT, status TEXT, requested_by TEXT, prepared_by TEXT, revised INTEGER, body_z BLOB,
    chars INTEGER, file TEXT, source_url TEXT);
CREATE INDEX ix_fiscal_notes_bill ON fiscal_notes(bill, session_slug);
CREATE TABLE bill_versions (  -- every version of a bill azleg.gov posted, as Wayback holds it (azlex_tools.bill_status.bill_texts)
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, bill TEXT NOT NULL, version TEXT,
    version_name TEXT, label TEXT, title TEXT, act_head TEXT, sections_cited TEXT, chars INTEGER, url TEXT,
    wayback_url TEXT, timestamp TEXT, sha256 TEXT, act_id INTEGER);
CREATE INDEX ix_bill_versions_bill ON bill_versions(bill, session_slug);
CREATE TABLE bill_version_sections (version_id INTEGER NOT NULL, section TEXT NOT NULL);
-- each measure a chamber kept a file of, 1969-1996: Arizona Memory's Legislative Bill Files read by
-- azlex_tools.bill_files.facts (bill-files.md). Each fact keeps its confidence (high, medium, low) and where it was
-- read. act_check is how the file's outcome, chapter and signed date compare with the act (acts), a finding, never
-- written back
CREATE TABLE bill_files (
    id INTEGER PRIMARY KEY, session_slug TEXT NOT NULL, year INTEGER NOT NULL, bill TEXT NOT NULL, chamber TEXT,
    title TEXT, title_confidence TEXT, title_source TEXT, title_now TEXT,
    outcome TEXT, outcome_printed TEXT, outcome_confidence TEXT, outcome_source TEXT, last_event TEXT,
    chapter INTEGER, chapter_confidence TEXT, chapter_source TEXT,
    signed_date TEXT, signed_confidence TEXT, signed_source TEXT,
    act_id INTEGER, act_check TEXT, act_note TEXT, signed_check TEXT, journal_check TEXT, files TEXT, notes TEXT);
CREATE INDEX ix_bill_files ON bill_files(session_slug, bill);
CREATE TABLE bill_file_sponsors (
    id INTEGER PRIMARY KEY, bill_file_id INTEGER NOT NULL, session_slug TEXT NOT NULL, year INTEGER NOT NULL,
    bill TEXT NOT NULL, name TEXT NOT NULL, role TEXT, position INTEGER, chamber TEXT, member_id INTEGER,
    confidence TEXT, source TEXT);
CREATE INDEX ix_bill_file_sponsors ON bill_file_sponsors(session_slug, bill);
CREATE INDEX ix_bill_file_sponsors_member ON bill_file_sponsors(member_id);
CREATE INDEX ix_bill_file_sponsors_file ON bill_file_sponsors(bill_file_id);
CREATE TABLE bill_file_events (  -- a file's history of the measure (referred, committee reports, floor votes, ...)
    id INTEGER PRIMARY KEY, bill_file_id INTEGER NOT NULL, session_slug TEXT NOT NULL, year INTEGER NOT NULL,
    bill TEXT NOT NULL, date TEXT, chamber TEXT, event TEXT NOT NULL, committee TEXT, action TEXT,
    yes INTEGER, no INTEGER, not_voting INTEGER, excused INTEGER, counts TEXT, counts_confidence TEXT,
    confidence TEXT, source TEXT,
    floor_vote_id INTEGER, floor_vote_check TEXT);  -- the journal's roll call of the day, where the index has one
CREATE INDEX ix_bill_file_events ON bill_file_events(bill_file_id);
CREATE TABLE opinions (  -- the Attorney General's opinions, one row each (azlex_tools.ag_opinions): azag.gov's, joined with
    -- Arizona Memory's node 41 items of the same number from 1991, and the items of node 41 before. `source` is where the
    -- text comes from, `text_from` how it was read (pdf text layer, ocr, page), `confidence` the mean OCR word confidence
    -- (Arizona Memory's Tesseract), `low_pages` the pages read under 70 (a JSON list), `rights` the source's own rights
    -- label, `rights_basis` why the text ships all the same (ADR 0004, 2026-11-30), `reviewed_pages` the pages whose
    -- text is a human reviewer's reading (data/review/opinions, a JSON list), body_z the text, zlib-compressed
    id INTEGER PRIMARY KEY, number TEXT, number_printed TEXT, request_number TEXT, date TEXT, year INTEGER,
    years_from INTEGER, years_to INTEGER, attorney_general TEXT, title TEXT, status TEXT, variant TEXT, amended INTEGER,
    source TEXT, url TEXT, wayback_url TEXT, node_id TEXT, azmemory_url TEXT, citation TEXT, pages INTEGER,
    text_from TEXT, confidence REAL, rights TEXT, sha256 TEXT, chars INTEGER, body_z BLOB, low_pages TEXT,
    rights_basis TEXT, reviewed_pages TEXT,
    also_at TEXT);  -- the links of other Arizona Memory items that are the same letter (a JSON list, by fold_copies)
CREATE INDEX ix_opinions_number ON opinions(number);
CREATE INDEX ix_opinions_year ON opinions(year);
CREATE TABLE opinion_cites (  -- the sections an opinion cites: its text read with the spiders' pattern, and azag.gov's own
    -- records' (`found_in`), before 1956 the 1939 Code's numbers (`code` code1939), not the A.R.S.'s. An A.R.S. cite of
    -- an opinion dated before the act that put today's section under the number (an add, a renumbering into it, or
    -- the act that replaced its whole title) names an earlier section that had the number: `earlier_act_id` is that
    -- act, `earlier_reason` added / renumbered / title replaced (tag_earlier_sections)
    opinion_id INTEGER NOT NULL, section TEXT NOT NULL, code TEXT NOT NULL, found_in TEXT,
    earlier_act_id INTEGER, earlier_reason TEXT);
CREATE INDEX ix_opinion_cites ON opinion_cites(section, code);
CREATE INDEX ix_opinion_cites_opinion ON opinion_cites(opinion_id);
CREATE VIRTUAL TABLE fts_opinions USING fts5(title, text, content='', tokenize='porter unicode61');
CREATE TABLE pamphlets (  -- the Secretary of State's initiative and referendum publicity pamphlets, Arizona Memory node
    -- 255744 (azlex_tools.elections.pamphlets): the election (year, kind general/special), language (en, es), role
    -- (pamphlet, large print, sample ballot, index), pages and where their text was read (`text_from`: pdf text layer,
    -- ocr, vision model, mixed), the source's own `rights` label and whether any of its text is in this index
    -- (`text_released`: the measure text alone where the rest is held back, pamphlet_parts.released_as)
    id INTEGER PRIMARY KEY, node_id TEXT NOT NULL, title TEXT, year INTEGER, kind TEXT, election TEXT, language TEXT,
    role TEXT, url TEXT, pages INTEGER, text_from TEXT, page_sources TEXT, rights TEXT, text_released INTEGER,
    measures INTEGER);
CREATE TABLE pamphlet_measures (  -- each measure a pamphlet presents: its number, titles, pages, the number of
    -- arguments each side, the parts found (pamphlet_parts), and the ballot measure and act it is (by election year,
    -- kind and number: `ballot_measure_year` is that row's volume year, `act_link` 'as printed' (the volume's PROP-N)
    -- or 'referred by'), and `is_primary` marks the one printing the tools use where an election has two
    id INTEGER PRIMARY KEY, pamphlet_id INTEGER NOT NULL, node_id TEXT, year INTEGER, kind TEXT, election TEXT,
    language TEXT, number INTEGER NOT NULL, found_by TEXT, is_primary INTEGER, title TEXT, official_title TEXT,
    descriptive_title TEXT, page_first INTEGER, page_last INTEGER, arguments_for INTEGER, arguments_against INTEGER,
    ballot_measure_year INTEGER, ballot_session_slug TEXT, act_id INTEGER, act_link TEXT, act_changes INTEGER,
    analysis_summary TEXT);  -- the analysis's first paragraph, null where the text is held back
CREATE INDEX ix_pamphlet_measures ON pamphlet_measures(year, number);
CREATE TABLE pamphlet_parts (  -- a measure's parts as the pamphlet prints them: official_title, descriptive_title,
    -- text, analysis, fiscal_impact, council_arguments_for/against, arguments_for/against, ballot_format, with body_z
    -- only where `released_as` says why: 'enacted text' (the English printing's measure text, the law put to the
    -- voters, kept though the pamphlet is in copyright, only where verified as the measure's own and cut where
    -- commentary run into it begins), 'rights allow' or 'local build' (AZLEX_PAMPHLET_TEXT=all), or "held: not verified
    -- as the measure's text", with no body_z, for a measure text the index could not verify
    pamphlet_measure_id INTEGER NOT NULL, part TEXT NOT NULL, page_first INTEGER, page_last INTEGER, chars INTEGER,
    body_z BLOB, released_as TEXT);
CREATE INDEX ix_pamphlet_parts ON pamphlet_parts(pamphlet_measure_id);
CREATE TABLE pamphlet_measure_sections (  -- the A.R.S. sections a measure's printed text adds, amends or repeals,
    -- read from the pamphlet (source 'pamphlet'), not the session laws: `action` add/amend/repeal/renumber, or
    -- 'printed' (a heading no sentence names), with body_z where the measure's text part is kept (its released_as)
    pamphlet_measure_id INTEGER NOT NULL, section TEXT NOT NULL, action TEXT NOT NULL, act_section TEXT, heading TEXT,
    page INTEGER, basis TEXT, source TEXT NOT NULL, chars INTEGER, body_z BLOB);
CREATE INDEX ix_pamphlet_measure_sections ON pamphlet_measure_sections(pamphlet_measure_id);
CREATE INDEX ix_pamphlet_sections_section ON pamphlet_measure_sections(section);
CREATE INDEX ix_bill_version_sections ON bill_version_sections(section);
CREATE VIRTUAL TABLE fts_messages USING fts5(session_slug UNINDEXED, year UNINDEXED, text, tokenize='porter unicode61');
CREATE VIRTUAL TABLE fts_sections USING fts5(section UNINDEXED, compilation_year UNINDEXED, heading, body, tokenize='porter unicode61');
CREATE VIRTUAL TABLE fts_acts USING fts5(act_id UNINDEXED, unit_id UNINDEXED, year UNINDEXED, text, tokenize='porter unicode61');
-- every bill title the bill search reads (versions, fact sheets, sponsor lists), trigram-indexed so its LIKE '%term%'
-- is answered from the index, not a scan of three tables (index_bill_titles)
CREATE VIRTUAL TABLE fts_bill_titles USING fts5(title, session_slug UNINDEXED, year UNINDEXED, bill UNINDEXED,
    act_id UNINDEXED, src UNINDEXED, tokenize='trigram');
"""

_COVERAGE_ROW = re.compile(r"^\|\s*\[?(\d{1,2})\]?[^|]*\|\s*([^|]*?)\s*\|\s*(\d+)\s*\|\s*(\d+|n/a)\s*\|")
_RESOLUTION_DIR = re.compile(r"^(?:[hs][cj]?[mr]-\d+|ballot-[\d-]+)", re.I)


def z(text: str) -> bytes:
    return zlib.compress(text.encode("utf-8"), 6)


def _with_year(d, year: int):
    try:
        return d.replace(year=year)
    except ValueError:  # February 29
        return None


def _reprinted_year(printed: int, volume_year: int) -> bool:
    """A measure printed with the election results reprints the act the legislature passed up to four years before
    (Laws 1927, 2nd s.s., prints 1925's HB 226, "Approved by the Governor March 24, 1925"): an earlier year on it is
    the act's own, not a misread of the volume's."""
    return 0 < volume_year - printed <= 4


def _iso(d: dt.date | None) -> str | None:
    return d.isoformat() if d else None


def _year_dirs(root: Path):
    for y in sorted(root.iterdir()):
        if y.is_dir() and y.name.isdigit():
            yield int(y.name), y


# --- compilations -----------------------------------------------------------


def _cites_job(job: tuple[str, str]) -> list:
    body, sec = job
    return acts.cites_in(body, exclude={sec}, ocr=False)  # the compiled statutes: digital text, not OCR


def index_compilations(con: sqlite3.Connection, root: Path, log, pool=None) -> dict[str, dict]:
    """Returns {section: {"title": int, "years": set}} for the sections table. With a process ``pool`` the
    citations in each compilation's sections are found in its workers, in the same order."""
    sections: dict[str, dict] = {}
    for year, ydir in _year_dirs(root):
        for sdir in sorted(ydir.iterdir()):
            titles = sorted(p for p in sdir.glob("title-*") if p.is_dir())
            if not titles:
                continue
            session = None
            readme = sdir / "README.md"
            if readme.exists():
                text = readme.read_text(encoding="utf-8")
                m = re.search(r"^# Arizona Revised Statutes - (.+)$", text, re.M)
                session = m.group(1).strip() if m else None
                for line in text.splitlines():
                    cm = _COVERAGE_ROW.match(line)
                    if cm:
                        con.execute(
                            "INSERT OR REPLACE INTO coverage VALUES (?,?,?,?,?)",
                            (
                                year,
                                int(cm.group(1)),
                                cm.group(2) or None,
                                int(cm.group(3)),
                                None if cm.group(4) == "n/a" else int(cm.group(4)),
                            ),
                        )
            n_files = 0
            sources: set[str] = set()
            newest: dict[str, tuple[int, int, str, str, int]] = {}
            files = []
            for tdir in titles:
                for p in sorted(tdir.rglob("*.md")):  # file order, not the filesystem's: the ids and first headings follow it
                    if p.name == "README.md":
                        continue
                    fields, body = frontmatter.read(p)
                    if fields.get("section"):
                        files.append((p, *_split_number_repaired(fields, body.strip())))
            # a section the render left in _unplaced/ and placed later, the same text twice: the placed copy only (render
            # writes and never removes, 10 of 2024 doubled)
            placed = {(str(f["section"]), f.get("sha256")) for q, f, _ in files if "_unplaced" not in q.parts}
            files = [x for x in files if not ("_unplaced" in x[0].parts and (str(x[1]["section"]), x[1].get("sha256")) in placed)]
            jobs = [(body, str(fields["section"])) for _, fields, body in files]
            found = pool.map(_cites_job, jobs, chunksize=64) if pool else map(_cites_job, jobs)
            heads: dict[tuple, str] = {}  # (title, chapter, article or "") -> the name the compilation prints
            for (p, fields, body), cited in zip(files, found, strict=True):
                if fields.get("title") is not None and fields.get("chapter"):
                    ch = str(fields["chapter"])
                    if fields.get("chapter_name"):
                        heads.setdefault((fields["title"], ch, ""), str(fields["chapter_name"]))
                    if fields.get("article") and fields.get("article_name"):
                        heads.setdefault((fields["title"], ch, str(fields["article"])), str(fields["article_name"]))
                sec = str(fields["section"])
                version = int(fields.get("version") or 1)
                rel = str(p.relative_to(root))
                scur = con.execute(
                    "INSERT INTO section_versions (section, title, chapter, article, heading, compilation_year, version, path,"
                    " source, source_url, wayback_timestamp, creation_date, fetched_at, structure_source, sha256, chars, body_z)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        sec,
                        fields.get("title"),
                        fields.get("chapter"),
                        fields.get("article"),
                        fields.get("heading"),
                        year,
                        version,
                        rel,
                        fields.get("source"),
                        fields.get("source_url"),
                        fields.get("wayback_timestamp"),
                        fields.get("creation_date"),
                        fields.get("fetched_at"),
                        fields.get("structure_source"),
                        fields.get("sha256"),
                        len(body),
                        z(body),
                    ),
                )
                con.executemany(
                    "INSERT INTO cites (kind, source_id, act_id, year, section, form, context) VALUES ('section_version',?,NULL,?,?,?,?)",
                    [(scur.lastrowid, year, c.section, c.form, c.context) for c in cited],
                )
                n_files += 1
                sources.add(str(fields.get("source")))
                info = sections.setdefault(sec, {"title": fields.get("title"), "years": set()})
                info["years"].add(year)
                # newest text per section: higher year wins, then version 1 over alternates
                key = (year, -version)
                cur = newest.get(sec)
                if cur is None or key > (cur[0], -cur[1]):
                    newest[sec] = (year, version, fields.get("heading") or "", body, fields.get("title") or 0)
            con.executemany(
                "INSERT OR IGNORE INTO headings VALUES (?,?,?,?,?)", [(year, t, c, a, n) for (t, c, a), n in heads.items()]
            )
            con.execute(
                "INSERT INTO compilations VALUES (?,?,?,?,?,?,?)",
                (year, session, sdir.name, str(sdir.relative_to(root)), ",".join(sorted(sources)), n_files, len(titles)),
            )
            # FTS over the newest text of each section seen in this compilation only if it is the newest overall:
            # done after all years below, so stash per year
            con.execute(
                "CREATE TEMP TABLE IF NOT EXISTS newest (section TEXT PRIMARY KEY, year INTEGER, version INTEGER, heading TEXT, body TEXT)"
            )
            for sec, (yr, ver, heading, body, _t) in newest.items():
                row = con.execute("SELECT year, version FROM newest WHERE section = ?", (sec,)).fetchone()
                if row is None or (yr, -ver) > (row[0], -row[1]):
                    con.execute("INSERT OR REPLACE INTO newest VALUES (?,?,?,?,?)", (sec, yr, ver, heading, body))
            log(f"compilation {year} {sdir.name}: {n_files} section files, {len(titles)} titles")
    con.execute(
        "INSERT INTO fts_sections (section, compilation_year, heading, body) SELECT section, year, heading, body FROM newest"
    )
    con.execute("DROP TABLE IF EXISTS newest")
    return sections


# --- acts -----------------------------------------------------------------------


def fix_collapsed_structures(con: sqlite3.Connection, log) -> dict:
    """A title a year's listing put whole under one chapter (Title 13 of 1998-2002: 825 of 825 sections under chapter
    38, "Miscellaneous", from one capture of 2003), where other years spread it over its chapters: each section takes
    the chapter and article of the nearest year (a later one first) whose listing knows it, else none; the year's
    headings of the title are that year's. No act moved these sections, so a comparison of years shows no move."""
    spread: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
    for y, t, ch in con.execute("SELECT compilation_year, title, chapter FROM section_versions WHERE title IS NOT NULL"):
        spread[(y, t)][ch] += 1

    def whole(k) -> bool:
        return sum(spread[k].values()) >= 100 and max(spread[k].values()) / sum(spread[k].values()) >= 0.9

    def good(k) -> bool:
        return len([c for c in spread[k] if c]) >= 5 and max(spread[k].values()) / sum(spread[k].values()) < 0.6

    counts: dict = {}
    for year, title in sorted(k for k in spread if whole(k)):
        donors = sorted((y for (y, t) in spread if t == title and good((y, t))), key=lambda y: (y < year, abs(y - year)))
        if not donors:
            continue
        placed = {}
        for y in reversed(donors):  # the nearest year last, so it wins
            for sec, ch, art in con.execute(
                "SELECT section, chapter, article FROM section_versions WHERE compilation_year = ? AND title = ?"
                " AND chapter IS NOT NULL",
                (y, title),
            ):
                placed[sec] = (ch, art, y)
        n = 0
        for rowid, sec in con.execute(
            "SELECT id, section FROM section_versions WHERE compilation_year = ? AND title = ?", (year, title)
        ).fetchall():
            ch, art, y = placed.get(sec, (None, None, None))
            note = (
                f"the {y} compilation's listing (the {year} listing put the whole title under one chapter)"
                if y
                else f"none (the {year} listing put the whole title under one chapter)"
            )
            con.execute(
                "UPDATE section_versions SET chapter = ?, article = ?, structure_source = ? WHERE id = ?", (ch, art, note, rowid)
            )
            n += 1
        con.execute("DELETE FROM headings WHERE compilation_year = ? AND title = ?", (year, title))
        con.execute(
            "INSERT OR IGNORE INTO headings SELECT ?, title, chapter, article, name FROM headings"
            " WHERE compilation_year = ? AND title = ?",
            (year, donors[0], title),
        )
        counts[f"{year} title {title}"] = n
    if counts:
        log(f"titles a listing put under one chapter, placed from another year: {counts}")
    return counts


def _act_kind(dirname: str) -> str | None:
    if dirname.startswith("chapter-"):
        return "act"
    if dirname.startswith(("ballot-", "prop-", "measure-")):
        return "measure"
    if _RESOLUTION_DIR.match(dirname):
        return "resolution"
    return None


def _delete_act(con: sqlite3.Connection, act_id: int) -> None:
    for table in ("cites", "act_sections", "fts_acts", "act_units", "acts"):
        con.execute(f"DELETE FROM {table} WHERE {'id' if table == 'acts' else 'act_id'} = ?", (act_id,))


# a ballot measure's own title, where the volume prints one ("OFFICIAL TITLE / AN INITIATIVE MEASURE AMENDING ...
# RELATING TO ...") before its text
_MEASURE_TITLE = re.compile(
    r"PROPOSITION\s+\d+\s+(?:OFFICIAL\s+TITLE\s+)?(.+?)\s*(?:TEXT\s+OF\s+(?:THE\s+)?PROPOSED|BE\s+IT\s+"
    r"(?:ENACTED|RESOLVED)|WHEREAS\b|$)",
    re.S | re.I,
)


# what runs into the title from the page: the running head, a clipped "OFFICIAL TITLE", the year, stray marks
_RUNNING_HEAD = re.compile(r"^(?:\W|\d{4}\s+ELECTION\s+RESULTS|O?FFICIAL\s+TITLE|\d{4}\b)+\s*", re.I)
_MEASURE_KIND = re.compile(
    r"INITIATIVE|REFERENDUM|REFERRED|CONCURRENT\s+RESOLUTION|CONSTITUTIONAL\s+AMENDMENT|PROPOSING|"
    r"RECOMMENDATION\s+OF\s+THE\s+COMMISSION",
    re.I,
)


def measure_title(chapter_text: str) -> str | None:
    """The title a measure's page prints under its number, or None where it prints only the canvass ("WHEREAS,
    the returns ...") or nothing."""
    m = _MEASURE_TITLE.search(acts.strip_struck(chapter_text))
    title = re.sub(r"\s+", " ", m.group(1)).strip(" .;") if m else ""
    title = _RUNNING_HEAD.sub("", title)
    # a title says what kind of measure it is in its first words; anything else is the canvass table run on
    # (2003's Proposition 303 page starts with another measure's description)
    if len(title) < 30 or not _MEASURE_KIND.search(title[:120]):
        return None
    return title


# a resolution's title: "A CONCURRENT RESOLUTION APPROVING THE APPOINTMENT OF ... AS AUDITOR GENERAL" (2000), or the
# words after the heading in the older form ("HOUSE CONCURRENT RESOLUTION NO. 2 / CONVEYING REGRETS AT THE PASSING ...",
# 1933), up to the preamble, the resolving words or the address ("WHEREAS", "Be it resolved", "To the Senate ...")
# a resolution's or memorial's own number: concurrent, joint or simple, of either house
_RESOLUTION_BILL = re.compile(r"[HS](?:C|J)?[RM]\d+")
_RESOLUTION_KIND = re.compile(r"\bAN?\s+(?:CONCURRENT\s+|JOINT\s+)?(?:RESOLUTION|MEMORIAL)\b", re.I)
_RESOLUTION_HEAD = re.compile(
    r"^\W*(?:HOUSE|SENATE)\s+(?:JOINT\s+|CONCURRENT\s+)?(?:RESOLUTION|MEMORIAL)\s+(?:NO\.?\s*)?\d{1,4}\b\W*", re.I | re.M
)
_RESOLUTION_STOP = re.compile(
    r"\b(?:Whereas|Be\s+it\s+(?:resolved|enacted)|To\s+the\s+(?:Senate|House|Congress|President|Honorable|Secretary)"
    r"|Now,?\s+therefore|Therefore,?\s+be\s+it)\b",
    re.I,
)


def resolution_title(chapter_text: str) -> str | None:
    """A resolution's or memorial's title as its heading prints it ("A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT
    ..."), or None where the heading has none (it opens on "WHEREAS" or "To the Senate ...")."""
    t = acts.strip_struck(chapter_text)[:2000]
    stop = _RESOLUTION_STOP.search(t)
    end = stop.start() if stop else len(t)
    kind = _RESOLUTION_KIND.search(t, 0, min(end, 600))
    head = _RESOLUTION_HEAD.search(t, 0, 300)
    start = kind.start() if kind else head.end() if head else None
    if start is None or start >= end:
        return None
    title = re.sub(r"\s+", " ", t[start:end]).strip(" .;:,")
    # an upper-case title runs on into the text where there is no preamble ("... JOHNSON. The sudden death of",
    # "... MATSON. 1 ~The Honorable")
    for cut in re.finditer(r"\.\s+[\W\d]{0,4}\s*(?=[A-Z][a-z]{2,})", title):
        head = title[: cut.start()]
        if sum(c.isupper() for c in head) > sum(c.islower() for c in head):
            title = head
            break
    title = re.split(r"\.?\s+MEMORIALS\s+AND\s+RESOLUTIONS\b", title)[0]  # the page's running head (2001 SCR 1004)
    address = re.search(r"\.\s+TO\s+(?:THE\s+)?[A-Z]", title, re.I)  # "... MEXICO. TO THE HON. CORDELL HULL" (1937)
    title = (title[: address.start()] if address else title)[:600].strip(" .;:,")
    return title if len(title) >= 20 else None


_HELD = re.compile(
    r"^\W*(?:CHAPTER\s+\d+\s+)?(HOUSE|SENATE)\s+(JOINT|CONCURRENT)\s+(RESOLUTION|MEMORIAL)\s+(?:NO\.?\s*)?(\d{1,4})\b",
    re.I | re.M,
)


def _held_resolution(adir: Path) -> str | None:
    """A chapter whose heading is a resolution's ("CHAPTER 203 / HOUSE JOINT RESOLUTION 2001", Laws 2021): "HJR2001"."""
    p = adir / "chapter.md"
    if not p.exists():
        return None
    head = "\n".join(frontmatter.read(p)[1].strip().splitlines()[:4])
    m = _HELD.search(head)
    return f"{m.group(1)[0]}{m.group(2)[0]}{m.group(3)[0]}{m.group(4)}".upper() if m else None


# Approval dates read from the page image where the OCR lost the "Approved by the Governor" line (checked 2026-10-25)
def _numbered(bill: str) -> bool:
    """A bill number of the four-digit series (about 1960 on): Senate bills from 1001, House bills from 2001."""
    m = re.fullmatch(r"([SH])B(\d{4})", bill)
    return bool(m) and m.group(2)[0] == ("1" if m.group(1) == "S" else "2")


SIGNED_FROM_PAGE = {
    ("54th-legislature-1st-regular-session", "269"): dt.date(2019, 5, 31),  # node 21037, PDF p. 658
    ("56th-legislature-1st-regular-session", "124"): dt.date(2023, 5, 8),  # node 293252, PDF p. 642
}
# an approval date the session laws' OCR misread (April read as May, a day's digit), replaced by the Governor's
# approval on the signing page of the chapter the Secretary of State filed (Legislative Filings, Wayback copies),
# read by eye 2026-11-17 and approved by the maintainer; data/research/sos/legislative_filings/settled_2026-11-17.tsv
SIGNED_FILED_COPY = {
    ("42nd-legislature-2nd-regular-session", "332"): dt.date(1996, 5, 1),  # OCR May 11
    ("45th-legislature-1st-regular-session", "374"): dt.date(2001, 5, 7),  # OCR May 8
    ("45th-legislature-2nd-regular-session", "110"): dt.date(2002, 4, 30),  # OCR May 30
    ("45th-legislature-2nd-regular-session", "112"): dt.date(2002, 4, 30),  # OCR May 30
    ("50th-legislature-1st-regular-session", "8"): dt.date(2011, 3, 15),  # OCR March 9
    ("51st-legislature-2nd-regular-session", "255"): dt.date(2014, 4, 30),  # OCR May 30
}
SIGNED_FILED_SOURCE = "the Governor's approval on the Secretary of State's filed copy, read by hand"
# an approval date azleg.gov's chaptered page prints a day late, where the Governor's action on apps.azleg.gov,
# LegiScan, Open States and the Secretary of State's filings all agree (no filed copy yet); the maintainer's
# decision, 2026-11-19
SIGNED_AGREED = {
    ("57th-legislature-2nd-regular-session", "4"): dt.date(2026, 3, 12),  # HB2312; the chaptered page: March 13
    ("57th-legislature-2nd-regular-session", "5"): dt.date(2026, 3, 12),  # HB2938, an emergency measure
}
SIGNED_AGREED_SOURCE = (
    "the Governor's action as apps.azleg.gov, LegiScan, Open States and the Secretary of State's filings agree on it "
    "(the chaptered page prints a day later)"
)


def _parse_job(job: tuple[Path, dt.date | None]) -> tuple[acts.ParsedAct, list[list]]:
    """An act parsed, with the citations in each of its units (``acts.cites_in``)."""
    parsed = acts.parse_act_dir(*job)
    return parsed, [acts.cites_in(u.text) for u in parsed.units]


SESSIONS_NOT_IN_YAML: list[str] = []  # the sessions index_acts found with no data/sessions.yaml entry, for the stats
# what index_acts did with each row of data/review/act_bills.tsv ("session ch N": applied, already, stale), for the stats
ACT_BILLS_STATUS: dict[str, str] = {}


def _resolution_bill(chapter: str, bill: str | None, source: str | None) -> tuple[str | None, str | None]:
    """A resolution's bill: its own number ("HCM-2003": House Concurrent Memorial 2003), the measure the journals'
    votes and sponsors name. A bill its heading names is another document's (1917's SCR 2 amends SB 104; 1948's HCR 9
    requests the return of HB 4), not its own, whose votes, sponsors and veto it would take: it gives way to the
    resolution's own number, or to none."""
    if bill and _RESOLUTION_BILL.fullmatch(bill):
        return bill, source
    if own := re.fullmatch(r"([HS][A-Z]{1,3})-(\d+)", chapter):
        if _RESOLUTION_BILL.fullmatch(own[1] + own[2]):
            return own[1] + own[2], "the resolution's number"
    return None, None


def index_acts(
    con: sqlite3.Connection,
    root: Path,
    sessions: dict[str, sessions_data.Session],
    fts_from: int,
    log,
    pool=None,
) -> int:
    """Index every act under ``root``; returns how many acts were skipped or
    replaced because another scan of the same book already supplied them. With a process ``pool`` each session's
    acts are parsed in its workers and indexed here in the same order, so the index is the same."""
    n_dupes = 0
    settled_bills = act_bills.load()
    ACT_BILLS_STATUS.clear()
    ACT_BILLS_STATUS.update({f"{k[0]} ch {k[1]}": "no act" for k in settled_bills})
    for slug, s in sessions.items():
        for began, ended, note in s.recesses:
            con.execute("INSERT INTO session_recesses VALUES (?,?,?,?)", (slug, began.isoformat(), ended.isoformat(), note))
        con.execute(
            "INSERT OR IGNORE INTO sessions VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?)",
            (
                slug,
                s.year,
                s.legislature,
                s.session,
                s.convened.isoformat(),
                s.sine_die.isoformat() if s.sine_die else None,  # NULL: the session has not adjourned
                s.general_effective_date.isoformat() if s.general_effective_date else None,
                s.general_effective_date_source,
                s.source_note,
                s.council_effective_date.isoformat() if s.council_effective_date else None,
                s.council_note,
                s.convened_source,
                s.sine_die_source,
            ),
        )
    for year, ydir in _year_dirs(root):
        for sdir in sorted(ydir.iterdir()):
            if not sdir.is_dir():
                continue
            slug = sdir.name
            vols = sorted(p for p in sdir.glob("session-laws*") if (p / "sections").is_dir())
            if not vols:
                continue
            session = sessions.get(slug)
            if session is None:
                con.execute("INSERT OR IGNORE INTO sessions (slug, year) VALUES (?, ?)", (slug, year))
                # its acts take no dates (no sine die, no general effective date): said, not silent
                # on stderr too: build_dist's --quiet drops the log; the build's stats list them
                print(f"warning: {slug} is not in data/sessions.yaml: its acts get no effective dates", file=sys.stderr)
                log(f"  {slug}: not in data/sessions.yaml: its acts get no effective dates")
                SESSIONS_NOT_IN_YAML.append(slug)
            ged = session.general_effective_date if session else None
            # the bills the printed Chapter-Bill tables give, where two readings overrule or fill the heading's
            table = bill_tables.load_session(sdir / bill_tables.OUT_NAME) if (sdir / bill_tables.OUT_NAME).exists() else {}
            # the approval dates the table of acts at the front of the volume gives (about 1972-1980)
            listing = act_tables.load_session(sdir / act_tables.OUT_NAME) if (sdir / act_tables.OUT_NAME).exists() else {}
            # the bills the governor's messages in the journal name, where the volume prints none (1912)
            journal_bill = journal_bills.load(sdir)
            # the bill each chapter's entry in the journals' histories of bills gives (1962-96), where they agree
            jpath = sdir / journal_chapters.OUT_NAME
            journaled = journal_chapters.load_session(jpath) if jpath.exists() else {}
            n_acts = 0
            parsed_by_dir = {}
            if pool:  # the session's acts parsed in the worker processes, one session at a time to bound memory
                jobs = [
                    (adir, ged)
                    for vol in vols
                    for adir in sorted((vol / "sections").iterdir())
                    if adir.is_dir() and _act_kind(adir.name)
                ]
                parsed_by_dir = dict(zip((j[0] for j in jobs), pool.map(_parse_job, jobs, chunksize=4), strict=True))
            for vol in vols:
                vfields = frontmatter.read(vol / "README.md")[0] if (vol / "README.md").exists() else {}
                node_id, source_url = vfields.get("node_id"), vfields.get("source_url")
                # the volume's own title and address, for citations (page references are "<dir>/pNNNN")
                con.execute(
                    "INSERT OR REPLACE INTO volumes (session_slug, dir, year, node_id, title, source_url, page_count)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (slug, vol.name, year, node_id, vfields.get("volume_title"), source_url, vfields.get("page_count")),
                )
                # each heading's bill, for a loosely read one that another act of the volume also has (1933's "(SENATE
                # BILL NO, 18)" for ch. 39, where ch. 13 prints "SENATE BILL NO. 18"): one of the two is misread
                vol_bills = collections.Counter(
                    acts.parse_heading(frontmatter.read(a / "chapter.md")[1]).bill
                    for a in (vol / "sections").iterdir()
                    if (a / "chapter.md").exists() and _act_kind(a.name) == "act"
                )
                for adir in sorted((vol / "sections").iterdir()):
                    kind = _act_kind(adir.name) if adir.is_dir() else None
                    if not kind:
                        continue
                    parsed, unit_cites = parsed_by_dir.pop(adir) if adir in parsed_by_dir else _parse_job((adir, ged))
                    cfields = frontmatter.read(adir / "chapter.md")[0] if (adir / "chapter.md").exists() else {}
                    chapter = adir.name.split("-", 1)[1] if kind == "act" else adir.name.upper()
                    pages = [pg for u in parsed.units for pg in u.pages] + list(cfields.get("pages") or [])
                    eff = parsed.effective
                    signed_printed = None  # the date as printed, where its year was misread and is corrected
                    before = (
                        kind == "act"
                        and parsed.signed
                        and session
                        and session.convened
                        and parsed.signed.year == year - 1
                        and parsed.signed < session.convened - dt.timedelta(days=5)
                    )
                    if (
                        parsed.signed
                        and (abs(parsed.signed.year - year) > 1 or before)
                        and sum(a != b for a, b in zip(str(parsed.signed.year), str(year))) <= 2
                        and not (kind == "measure" and _reprinted_year(parsed.signed.year, year))
                    ):
                        # an act signed before its session convened ("May 22, 1971" in the 1972 volume) has its year misread
                        # "Approved January 26, 1938." (or "1988") in the 1933 volume: the year misread
                        signed_printed = _iso(parsed.signed)
                        fixed = _with_year(parsed.signed, year)
                        if fixed and eff.date == parsed.signed:
                            eff.date = fixed
                        parsed.signed = fixed
                    if kind == "act" and (slug, chapter) in SIGNED_FILED_COPY:
                        parsed.signed, parsed.signed_source = SIGNED_FILED_COPY[(slug, chapter)], SIGNED_FILED_SOURCE
                    if kind == "act" and (slug, chapter) in SIGNED_AGREED:
                        if eff.kind == "emergency" and eff.date == parsed.signed:  # effective on signature: moves with it
                            eff.date = SIGNED_AGREED[(slug, chapter)]
                        parsed.signed, parsed.signed_source = SIGNED_AGREED[(slug, chapter)], SIGNED_AGREED_SOURCE
                    if kind != "act":
                        parsed.over_veto = None  # a referred measure quoting the act's override (1928 Referendum 306-307)
                    if parsed.signed is None and kind == "act" and not parsed.over_veto:
                        parsed.signed = SIGNED_FROM_PAGE.get((slug, chapter))
                        parsed.signed_source = "read from the page image by hand" if parsed.signed else None
                    bill, bill_source = parsed.heading.bill, "heading" if parsed.heading.bill else None
                    if parsed.heading.bill_loose and vol_bills[bill] > 1:
                        bill = bill_source = None
                    read = None
                    if kind == "act" and (cfields.get("node_id") or node_id) and cfields.get("pages"):
                        # the bill both readers give the heading page: where the OCR has none, or another (where both
                        # read the page they agree with the OCR's 1,305 times and differ 14, the OCR's digits misread:
                        # "SENATE BILL NO. 28" for 23, Laws 1945 1st s.s. ch. 24, "SB 1388" in 1959 for 138)
                        read = acts.reading_bill(cast(str, cfields.get("node_id") or node_id), min(cfields["pages"]), chapter)
                        if read and read != bill:
                            bill, bill_source = read, "read by glm-ocr+deepseek-ocr-2"
                    title_text = parsed.heading.title_text
                    if kind == "measure" and not title_text and (adir / "chapter.md").exists():
                        title_text = measure_title(frontmatter.read(adir / "chapter.md")[1])
                    if kind == "resolution" and not title_text and (adir / "chapter.md").exists():
                        title_text = resolution_title(frontmatter.read(adir / "chapter.md")[1])
                    printed = table.get(int(chapter)) if kind == "act" and chapter.isdigit() else None
                    if printed and printed[1] in ("tables", "table+reread") and printed[0] != bill:
                        bill, bill_source = printed[0], printed[1]
                    elif printed and not bill and (printed[0] or printed[2]) and not listing:
                        # no heading read (the act's first page is missing from the scan, or a misread running head
                        # opened the chapter a page early): the bill the printed tables give it (before 1981 the one
                        # printed reading is the table of acts, whose row the approval date below must show is the act's)
                        bill, bill_source = printed[0] or printed[2], "table"
                    held = _held_resolution(adir) if kind == "act" else None
                    if held:  # "CHAPTER 203 / HOUSE JOINT RESOLUTION 2001": a chaptered resolution, not HB 2001
                        bill, bill_source = held, "heading"
                    listed = listing.get(int(chapter)) if kind == "act" and chapter.isdigit() else None
                    if (
                        listed
                        and listed[0] != bill
                        and parsed.signed == listed[1]
                        and _numbered(listed[0])
                        and not (bill and _numbered(bill))
                    ):
                        # no heading bill, or one no bill could have ("SB 3139", "HB 292"): the table's, where its approval
                        # date shows the row is this act's
                        bill, bill_source = listed[0], "table of acts"
                    if kind == "act" and chapter.isdigit() and not held:
                        # the journals' histories of bills and one other reading agree against the bill chosen above:
                        # theirs; the journals alone overrule nothing, and journals that disagree decide nothing
                        won = journal_chapters.vote(
                            journaled.get(int(chapter)), bill, printed[2] if printed else None, parsed.heading.bill, read
                        )
                        if won:
                            bill, bill_source = won
                    if kind == "act":
                        # a bill settled against another record (data/review/act_bills.tsv): a human reviewer's
                        # reading, or the bill file's two readings, while the index still reads the bill it corrects
                        bill, bill_source, settled = act_bills.apply(settled_bills, slug, chapter, bill, bill_source)
                        if settled:
                            ACT_BILLS_STATUS[f"{slug} ch {chapter}"] = settled
                            if settled == "stale":
                                print(
                                    f"warning: data/review/act_bills.tsv {slug} ch {chapter}: the index reads {bill}",
                                    file=sys.stderr,
                                )
                    if not bill and kind == "act" and chapter in journal_bill:
                        bill, bill_source = journal_bill[chapter], journal_bills.SOURCE
                    if kind == "resolution":
                        bill, bill_source = _resolution_bill(chapter, bill, bill_source)
                    if listed and listed[0] == bill and parsed.signed is None and not parsed.over_veto:
                        # the approval line the act's last page lost (italic, with a rule through it: Laws 1976, ch. 11);
                        # a date the act reads is kept, as both have misreadings
                        if eff.kind == "emergency" and eff.date == parsed.signed:
                            eff.date, eff.uncertain = listed[1], False
                        parsed.signed, parsed.signed_source = listed[1], act_tables.SOURCE
                    other = con.execute(
                        "SELECT id, units_classified, units_total FROM acts WHERE session_slug = ? AND year = ?"
                        " AND kind = ? AND chapter = ? AND node_id IS NOT ?",
                        (slug, year, kind, chapter, node_id),
                    ).fetchone()
                    if other is not None:
                        # The library holds a second scan of this book (1933: nodes 20952 and 20987; 1944: 20978
                        # and 20985). One act per chapter: keep the scan whose parser read it better. Same
                        # year only: a mis-catalogued title can put two sessions under one slug.
                        n_dupes += 1
                        if (parsed.units_classified, parsed.units_total) <= (other[1], other[2]):
                            continue
                        _delete_act(con, other[0])
                        n_acts -= 1
                    cur = con.execute(
                        "INSERT INTO acts (session_slug, year, kind, chapter, chapter_raw, chapter_inferred, bill, bill_raw, bill_source, title_text,"
                        " path, node_id, source_url, page_first, page_last, signed_date, signed_date_printed, effective_kind, effective_date, effective_clause,"
                        " effective_uncertain, applies_from, units_total, units_classified, without_signature, title_source, signed_source,"
                        " over_veto, vetoed_date, overridden_date)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            slug,
                            year,
                            kind,
                            chapter,
                            cfields.get("chapter_raw"),
                            1 if cfields.get("chapter_inferred") else 0,
                            bill,
                            parsed.heading.bill_raw,
                            bill_source,
                            title_text,
                            str(adir.relative_to(root)),
                            node_id,
                            cfields.get("source_url") or source_url,
                            min(pages) if pages else None,
                            max(pages) if pages else None,
                            _iso(parsed.signed),
                            signed_printed,
                            eff.kind,
                            _iso(eff.date),
                            eff.clause,
                            1 if eff.uncertain else 0,
                            _iso(eff.applies_from),
                            parsed.units_total,
                            parsed.units_classified,
                            1 if parsed.unsigned else 0,
                            parsed.heading.title_source,
                            parsed.signed_source,
                            1 if parsed.over_veto else 0,
                            _iso(parsed.over_veto.vetoed) if parsed.over_veto else None,
                            _iso(parsed.over_veto.overridden) if parsed.over_veto else None,
                        ),
                    )
                    act_id = cur.lastrowid
                    for u, cited in zip(parsed.units, unit_cites, strict=True):
                        shown = _trim_trailer(
                            u.marked or u.text
                        )  # the body keeps struck wording as ~~deleted~~; search and cites never see it
                        ucur = con.execute(
                            "INSERT INTO act_units (act_id, number, kind, heading, path, page_first, chars, body_z) VALUES (?,?,?,?,?,?,?,?)",
                            (
                                act_id,
                                u.number,
                                u.kind,
                                u.heading,
                                str(Path(u.path).relative_to(root)) if u.path else None,
                                u.pages[0] if u.pages else None,
                                len(shown),
                                z(shown),
                            ),
                        )
                        if year >= fts_from and u.text.strip():
                            con.execute(
                                "INSERT INTO fts_acts (act_id, unit_id, year, text) VALUES (?,?,?,?)",
                                (act_id, ucur.lastrowid, year, _trim_trailer(u.text)),
                            )
                        con.executemany(
                            "INSERT INTO cites (kind, source_id, act_id, year, section, form, context) VALUES ('act_unit',?,?,?,?,?,?)",
                            [(ucur.lastrowid, act_id, year, c.section, c.form, c.context) for c in cited],
                        )
                    if year >= fts_from:
                        chapter_text = (
                            acts.strip_struck(frontmatter.read(adir / "chapter.md")[1]) if (adir / "chapter.md").exists() else ""
                        )
                        if chapter_text.strip():
                            con.execute(
                                "INSERT INTO fts_acts (act_id, unit_id, year, text) VALUES (?,?,?,?)",
                                (act_id, None, year, chapter_text),
                            )
                    for c in parsed.changes:
                        con.execute(
                            "INSERT INTO act_sections (act_id, act_section, action, section, new_number, scope_title, scope_chapter,"
                            " scope_article, basis, target_kind, confidence, eff_kind, eff_date, eff_clause, eff_uncertain,"
                            " target_year, target_session, target_chapter, target_section, applies_from)"
                            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                act_id,
                                c.act_section,
                                c.action,
                                c.section,
                                c.new_number,
                                c.scope_title,
                                c.scope_chapter,
                                c.scope_article,
                                c.basis,
                                c.target_kind,
                                c.confidence,
                                c.eff_kind,
                                _iso(c.eff_date),
                                c.eff_clause,
                                1 if c.eff_uncertain else 0,
                                c.target_year,
                                c.target_session,
                                c.target_chapter,
                                c.target_section,
                                _iso(c.applies_from),
                            ),
                        )
                    n_acts += 1
            con.execute("UPDATE sessions SET acts_indexed = COALESCE(acts_indexed, 0) + ? WHERE slug = ?", (n_acts, slug))
            log(f"session {slug}: {n_acts} acts/resolutions/measures")
    if n_dupes:
        log(f"{n_dupes} acts supplied by a second scan of the same book were skipped or replaced")
    return n_dupes


def index_sections_table(con: sqlite3.Connection, snapshot: dict[str, dict]) -> None:
    acts_by_section: dict[str, list[tuple[int, str, int]]] = {}
    for sec, act_id, year, eff in con.execute(
        "SELECT s.section, a.id, a.year, a.effective_date FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.section IS NOT NULL"
    ):
        acts_by_section.setdefault(sec, []).append((year, eff or "", act_id))
    for sec, act_id, year, eff in con.execute(
        "SELECT s.new_number, a.id, a.year, a.effective_date FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.new_number IS NOT NULL"
    ):
        acts_by_section.setdefault(sec, []).append((year, eff or "", act_id))
    # sorted, so a section's rowid is the same in every build of the same inputs (a set's order changes with the
    # process's string hashing)
    for sec in sorted(set(snapshot) | set(acts_by_section)):
        info = snapshot.get(sec, {})
        years = sorted(info.get("years", set()))
        title = info.get("title") or (int(sec.split("-")[0]) if sec.split("-")[0].isdigit() else None)
        acts_list = sorted(acts_by_section.get(sec, []))
        con.execute(
            "INSERT INTO sections VALUES (?,?,?,?,?)",
            (sec, title, json.dumps(years), acts_list[0][2] if acts_list else None, acts_list[-1][2] if acts_list else None),
        )


def _lead_text(con: sqlite3.Connection, act_id: int, title: str | None) -> str:
    """What the resolution proposes: its title, or where the heading lost it (most volumes before 1997) the
    opening of its text."""
    if title and len(title) > 30:
        return title
    row = con.execute("SELECT body_z FROM act_units WHERE act_id = ? ORDER BY id LIMIT 1", (act_id,)).fetchone()
    return unz(row[0])[:800] if row else ""


_WORD = re.compile(r"[a-z]+|\d+(?:[-.]\d+)*")
# words every referred measure's title shares; matching on them pairs unrelated amendments
_GENERIC = set(
    """a an the and or of to by in on for as with from that this its is be at
section sections arizona revised statutes relating title chapter article articles part parts amending amend amended
adding add added repealing repeal repealed concurrent resolution act proposing proposed proposition amendment
amendments constitution constitutional state new enacting ordering submission people text measure""".split()
)
_BILL = re.compile(r"\b([HS])\.?\s*C\.?\s*R\.?\s*(\d{1,4})\b", re.I)
_CR_NAMED = re.compile(r"\b(HOUSE|SENATE)\s+CONCURRENT\s+RESOLUTION\s+(?:NO\.?\s*)?(\d{1,4})\b", re.I)


def _words(text: str) -> set[str]:
    text = re.sub(r"(\d)-\s+(\d)", r"\1-\2", (text or "").lower()).split("text of the proposed")[0]
    return {w for w in _WORD.findall(text) if w not in _GENERIC and len(w) > 2 or w[:1].isdigit()}


def _similar(a: str, b: str) -> float:
    """Overlap of the distinctive words over the smaller set (a ballot description is cut short; a title can run
    on into the text). Under four words ("13-901.01", "probation") only the same words count."""
    wa, wb = _words(a), _words(b)
    if min(len(wa), len(wb)) < 4:
        # few words: the same ones, or three or more all in the other ("1 initiative measures" in a title run on
        # into "TEXT OF PROPOS...", 2023's Prop 129)
        small, big = sorted((wa, wb), key=len)
        return 1.0 if small and (wa == wb or (len(small) >= 3 and small <= big)) else 0.0
    return len(wa & wb) / min(len(wa), len(wb))


# a referred measure's ballot description reads as the resolution's title; an initiative's does not
_REFERRED_DESC = re.compile(r"concurrent\s+resolution|referred|legislature|proposing\s+an?\s+amendment|HCR|SCR", re.I)
_PROP_LINE = re.compile(r"^\s*(?:[_\-–]\s*)?PROPOSITION\s+(\d{3})[^\w(]{0,3}$", re.M)


def _proposition_above(root: Path, vols: list, page: int, chapter: str) -> int | None:
    """The proposition number printed last above the resolution's heading on its page, or on the page before."""
    kind = {"H": "HOUSE", "S": "SENATE"}[chapter[0]]
    num = chapter.split("-")[1]
    for y, slug, d in vols:
        texts = []
        for n in (page - 1, page):
            p = root / str(y) / slug / d / "pages" / f"p{n:04d}.md"
            texts.append(frontmatter.read(p)[1] if p.exists() else "")
        text = "\n".join(texts)
        head = re.search(rf"{kind}\s+CONCURRENT\s+RESOLUTION\s+(?:NO\.?\s*)?{num}\b", text, re.I)
        props = [int(m.group(1)) for m in _PROP_LINE.finditer(text[: head.start()] if head else "")]
        if props:
            return props[-1]
    return None


# the marks of a page printing the election's results: also the vote a measure's copy ends on (Laws 1973, vol. 2, p.
# 1025: "104 YES—325,965 104 NO—173,642", after the 1972 S.C.R. 1006 and before H.C.R. 2003, both reprints)
_REPRINT_MARK = re.compile(
    r"TEXT\s+OF\s+(?:THE\s+)?PROPOSED|PROPOSITION\s+\d{3}\b|OFFICIAL\s+TITLE|\b\d{3}\s+YES\s*[—–-]+\s*\d{1,3},\d{3}", re.I
)


def _special(election) -> int | None:
    """1 for a special election ("1950 Special"), 0 for a general ("1950", "1980 General"), None for none named."""
    key = elections.election_key(election)
    return None if key is None else int(key[1])


# a referred act or resolution's ballot_measures row: its volume year, number and election kind (a number can be on a
# general and a special ballot in one year: 1950's Prop 102 passed at the special and failed at the general)
MEASURE_JOIN = (
    "b.year = a.measure_year AND b.number = a.measure_number"
    " AND (a.measure_special IS NULL OR (COALESCE(b.election, '') LIKE '%Special%') = a.measure_special)"
)


def link_referred_measures(con: sqlite3.Connection, log, root: Path | None = None) -> dict:
    """A concurrent resolution the legislature refers to the voters is printed twice: in its own session's volume, and
    again, as "TEXT OF THE PROPOSED AMENDMENT", among the election results of a later volume. The second copy is a
    reprint: its changes are the first copy's, so they are dropped (``reprint_of`` keeps the link). The first copy is
    linked to the proposition the voters saw (``measure_year``, ``measure_number``): by the resolution number when
    the ballot description prints it ("HCR 2024— A concurrent resolution ..."), else by the description, which for a
    referred measure is the resolution's title."""
    stats = {"linked_by_number": 0, "linked_by_title": 0, "linked_by_place": 0, "reprints": 0, "events_dropped": 0}
    # (volume year, number, description, special): a number on two ballots of one year is two measures
    measures = [
        (y, n, d, _special(e))
        for y, n, d, e in con.execute(
            "SELECT year, number, description, election FROM ballot_measures WHERE description IS NOT NULL"
            " ORDER BY year, number, id"
        )
    ]
    first_measure_page = {
        r[0]: r[1] for r in con.execute("SELECT node_id, MIN(page_first) FROM acts WHERE kind = 'measure' GROUP BY node_id")
    }
    # concurrent resolutions only (HCR, SCR): the legislature refers amendments to the voters by them, not by HJR/SJR
    resolutions = con.execute(
        "SELECT id, year, chapter, title_text, node_id, page_first FROM acts WHERE kind = 'resolution' AND chapter LIKE '_CR-%'"
    ).fetchall()
    by_chapter: dict[str, list] = {}
    titles = {r[0]: bool(r[3] and len(r[3]) > 30) for r in resolutions}  # the heading's own title, not the text's start
    resolutions = [(r[0], r[1], r[2], _lead_text(con, r[0], r[3]), r[4], r[5]) for r in resolutions]
    for r in resolutions:
        by_chapter.setdefault(r[2], []).append(r)
    reprinted_in: dict[int, int] = {}  # the original's id -> the year of the volume that reprints it
    reprint_at: dict[int, tuple[str, int]] = {}  # ... and the reprint's volume and page
    # the measures each volume prints, by page: a reprint follows its proposition's heading
    measure_pages = con.execute(
        "SELECT node_id, page_first, year, chapter FROM acts WHERE kind = 'measure'"
        " AND chapter LIKE 'PROP-%' AND page_first IS NOT NULL"
    ).fetchall()
    heads: dict[str, list[int]] = collections.defaultdict(list)
    for node, pf in con.execute("SELECT node_id, page_first FROM acts WHERE kind = 'measure' AND page_first IS NOT NULL"):
        heads[node].append(pf)
    vdirs = collections.defaultdict(list)
    for node, y, slug, d in con.execute("SELECT node_id, year, session_slug, dir FROM volumes"):
        vdirs[node].append((y, slug, d))

    def among_results(node_id, page) -> bool:
        """The copy is printed with a proposition: within three pages after a measure's heading, or on a page (or
        just after one) that reads "TEXT OF THE PROPOSED AMENDMENT" / "PROPOSITION 105" / "OFFICIAL TITLE". A
        same-numbered resolution of the next legislature, printed among its own session's resolutions, is neither."""
        if any(0 <= page - pf <= 3 for pf in heads.get(node_id, [])):
            return True
        for y, slug, d in vdirs.get(node_id, []) if root is not None else []:
            assert root is not None  # the loop runs only when root is given
            for n in (page, page - 1):
                p = root / str(y) / slug / d / "pages" / f"p{n:04d}.md"
                if p.exists() and _REPRINT_MARK.search(frontmatter.read(p)[1]):
                    return True
        return False

    for rid, year, chapter, title, node_id, page in resolutions:
        # a reprint: a namesake up to two years older, and this copy printed among the volume's election results
        # alike in title, or where the OCR damaged a title ("ARTICLE ANI" for XXI, 2022 HCR 2015) in the text's opening
        older = [
            o
            for o in by_chapter[chapter]
            if year - 2 <= o[1] < year
            and (_similar(o[3], title) >= 0.8 or _similar(_lead_text(con, o[0], None), _lead_text(con, rid, None)) >= 0.8)
        ]
        if (
            older
            and page is not None
            and node_id in first_measure_page
            and page >= first_measure_page[node_id]
            and among_results(node_id, page)
        ):
            orig = max(older, key=lambda o: o[1])
            n = con.execute("DELETE FROM act_sections WHERE act_id = ?", (rid,)).rowcount
            con.execute("DELETE FROM cites WHERE act_id = ?", (rid,))
            # the reprint prints the first copy's signing date: not a misread year to correct to the volume's
            con.execute(
                "UPDATE acts SET reprint_of = ?, signed_date = COALESCE(signed_date_printed, signed_date) WHERE id = ?",
                (orig[0], rid),
            )
            reprinted_in[orig[0]] = year
            reprint_at[orig[0]] = (node_id, page)
            stats["reprints"] += 1
            stats["events_dropped"] += n
    # by number, from the measure's side: the latest resolution with the printed number before the volume that
    # prints the result. Numbers restart with each legislature (1973's SCR 1010 and 1975's are different measures),
    # and within one a resolution can be printed in both sessions' volumes; the later one is the one the voters saw.
    reprint_ids = {r[0] for r in con.execute("SELECT id FROM acts WHERE reprint_of IS NOT NULL")}
    slugs = dict(con.execute("SELECT id, session_slug FROM acts WHERE kind = 'resolution'").fetchall())
    by_number: dict[int, tuple] = {}
    # the measure's own title names its resolution where the volume prints it ("PROPOSITION 303 / OFFICIAL TITLE /
    # HOUSE CONCURRENT RESOLUTION 2047 ..."): read it there too
    titled = {
        (r[0], int(r[1][5:])): r[2]
        for r in con.execute(
            "SELECT year, chapter, title_text FROM acts WHERE kind = 'measure' AND chapter GLOB 'PROP-[0-9]*' AND title_text IS NOT NULL"
        )
    }
    for my, mn, desc, sp in measures:
        named = _BILL.findall(desc[:40]) or [
            (m.group(1)[0], m.group(2)) for m in _CR_NAMED.finditer((titled.get((my, mn)) or "")[:200])
        ]
        for b, n in named:
            cands = [r for r in by_chapter.get(f"{b.upper()}CR-{int(n)}", []) if my - 3 <= r[1] < my and r[0] not in reprint_ids]
            if cands:
                # several sessions of a legislature can print a resolution of that number (a special session's
                # HCR 2001 is not the regular session's): the one whose text the measure describes, else the latest
                # the description and the measure's title, each on its own: joined, a short description's few
                # distinctive words no longer equal the resolution's (2005's Prop 100 is word for word 2003's SCR 1012)
                # (the title less its own "SENATE CONCURRENT RESOLUTION 1042", whose number is no word of the text)
                abouts = [
                    x
                    for x in (
                        desc if not desc.lstrip().upper().startswith("WHEREAS") else "",
                        _CR_NAMED.sub(" ", titled.get((my, mn)) or ""),
                    )
                    if x.strip()
                ]
                scored = sorted(
                    ((max((_similar(r[3], a) for a in abouts), default=0.0), r[1], r[0], r) for r in cands), reverse=True
                )
                clear = scored[0][0] >= 0.25 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.1)
                # without a clear match, the latest of a regular session (1985's Prop 101 is 1983's HCR 2001, not the
                # 1984 special session's); but not a resolution whose own title says it is about something else
                # (2000's SCR 1001 approves an auditor general's appointment; 2001's Prop 100 is about state lands)
                fallback = [
                    r for r in cands if not (abouts and titles.get(r[0]) and max(_similar(r[3], a) for a in abouts) < 0.1)
                ]
                best = (
                    scored[0][3]
                    if clear
                    else max(fallback, key=lambda r: (slugs[r[0]].endswith("-regular-session"), r[1], r[0]), default=None)
                )
                if best is not None:
                    by_number.setdefault(best[0], (my, mn, sp))
    taken: set[tuple] = set()
    for rid, year, chapter, title, node_id, page in sorted(resolutions, key=lambda r: r[1]):
        if con.execute("SELECT reprint_of FROM acts WHERE id = ?", (rid,)).fetchone()[0] is not None:
            continue
        # the proposition: in the volume that reprints the resolution, else one printed up to three years after
        # the session (an election that November, or at the next general election), the nearest first
        years = [reprinted_in[rid]] if rid in reprinted_in else list(range(year + 1, year + 4))
        later = [m for m in measures if m[0] in years and (m[0], m[1], m[3]) not in taken]
        hit = [m for m in later if (m[0], m[1], m[3]) == by_number.get(rid)]
        how = "linked_by_number"
        if len(hit) != 1:
            # the nearest election first: the same title can go to the voters again (2000 and 2002, Article IX);
            # not a measure whose printed title names another resolution (2011's Prop 113 is 2010's SCR 1001, of the
            # 9th special session, not 2009's SCR 1026 of the same words)
            claimed = {m for r_, m in by_number.items() if r_ != rid}
            scored = sorted(
                ((sc, m) for m in later if (m[0], m[1], m[3]) not in claimed and (sc := _similar(title, m[2])) >= 0.8),
                key=lambda t: (t[1][0], -t[0]),
            )
            ok = bool(scored)
            # a tie at the same score in the same volume is two lookalike measures: leave it unlinked
            tie = ok and len(scored) > 1 and scored[1][0] == scored[0][0] and scored[1][1][0] == scored[0][1][0]
            hit = [scored[0][1]] if ok and not tie else []
            how = "linked_by_title"
        if not hit and rid in reprint_at:
            # the proposition the reprint's own page names above it ("PROPOSITION 100 ' / OFFICIAL TITLE / HOUSE
            # CONCURRENT RESOLUTION 2003", 1997): not the nearest measure unit, which can be another proposition's
            # (1995 HCR 2003 was Prop 100, which failed, not the initiative Prop 200)
            node, page = reprint_at[rid]
            num = _proposition_above(root, vdirs.get(node, []), page, chapter) if root is not None else None
            myears = {m[2] for m in measure_pages if m[0] == node}
            # an initiative's description never reads as a resolution's; a canvass preamble ("WHEREAS, the returns")
            # says nothing either way, so the measure's own title is asked too
            hit = (
                [
                    m
                    for m in measures
                    if m[1] == num
                    and m[0] in myears
                    and (m[0], m[1], m[3]) not in taken
                    and (
                        _REFERRED_DESC.search(m[2] or "")
                        or _REFERRED_DESC.search(titled.get((m[0], m[1])) or "")
                        or (m[2] or "").lstrip().upper().startswith("WHEREAS")
                    )
                ][:1]
                if num
                else []
            )
            how = "linked_by_place"
        if hit:
            m = hit[0]
            taken.add((m[0], m[1], m[3]))
            con.execute(
                "UPDATE acts SET measure_year = ?, measure_number = ?, measure_link = ?, measure_special = ? WHERE id = ?",
                (m[0], m[1], how[len("linked_by_") :], m[3], rid),
            )
            stats[how] += 1
    # a resolution still unlinked whose changes a proposition of the next three years repeats is the one the voters saw
    # (2006 SCR 1031 is 2007's Prop 300: its description names no resolution, its title is the canvass's)
    props = con.execute("SELECT id, year, chapter FROM acts WHERE kind = 'measure' AND chapter GLOB 'PROP-[0-9]*'").fetchall()
    pairs = lambda aid: {
        tuple(x)
        for x in con.execute(
            "SELECT section, action FROM act_sections WHERE act_id = ? AND section IS NOT NULL AND action <> 'mention'", (aid,)
        )
    }
    prop_pairs = {pid: pairs(pid) for pid, _, _ in props}
    for rid, year, chapter, title, node_id, page in resolutions:
        if con.execute("SELECT measure_number IS NOT NULL OR reprint_of IS NOT NULL FROM acts WHERE id = ?", (rid,)).fetchone()[
            0
        ]:
            continue
        mine = pairs(rid)
        if not mine:
            continue
        # the measure of each (year, number) the volume prints: of one election, else neither election said
        fits = [
            (
                py,
                int(pc[5:]),
                sps.pop() if len(sps := {m[3] for m in measures if (m[0], m[1]) == (py, int(pc[5:]))}) == 1 else None,
            )
            for pid, py, pc in props
            if year < py <= year + 3 and len(mine & prop_pairs[pid]) >= max(1, len(mine) / 2)
        ]
        fits = [f for f in fits if f not in taken and any((m[0], m[1]) == f[:2] for m in measures)]
        if len(fits) == 1:
            taken.add(fits[0])
            con.execute(
                "UPDATE acts SET measure_year = ?, measure_number = ?, measure_special = ?, measure_link = 'changes'"
                " WHERE id = ?",
                (*fits[0], rid),
            )
            stats["linked_by_changes"] = stats.get("linked_by_changes", 0) + 1
    # the measure as the results print it repeats the resolution's changes: they are the resolution's, listed once
    # Only for a link by number, or where most of the resolution's changes are the measure's too: a wrong link to an
    # initiative must not cost the initiative its own changes.
    for rid, my, mn, link in con.execute(
        "SELECT id, measure_year, measure_number, measure_link FROM acts WHERE measure_number IS NOT NULL"
    ).fetchall():
        m = con.execute("SELECT id FROM acts WHERE kind = 'measure' AND year = ? AND chapter = ?", (my, f"PROP-{mn}")).fetchone()
        mine = {tuple(x) for x in con.execute("SELECT section, action FROM act_sections WHERE act_id = ?", (rid,))}
        theirs = (
            {tuple(x) for x in con.execute("SELECT section, action FROM act_sections WHERE act_id = ?", (m[0],))} if m else set()
        )
        if m and mine and (link in ("number", "changes") or len(mine & theirs) >= len(mine) / 2):
            # a reading a human reviewer checked on the measure's printed page is the resolution's too: it goes over before
            # the repeat is dropped (Prop. 301 of 1984: the repeals "from and after April 14, 1986")
            # (a reading the review raised keeps the parser's basis, but its date names the review row)
            for sec, action, basis, kind, date, clause in con.execute(
                "SELECT section, action, basis, eff_kind, eff_date, eff_clause FROM act_sections WHERE act_id = ?"
                " AND confidence = 'high' AND (basis LIKE ? OR eff_clause LIKE '%(review row %')",
                (m[0], reviewed.BASIS + "%"),
            ).fetchall():
                checked = (basis or "").startswith(reviewed.BASIS)
                con.execute(
                    "UPDATE act_sections SET confidence = 'high', basis = CASE WHEN ? THEN ? ELSE basis END, eff_kind = ?,"
                    " eff_date = ?, eff_clause = ? WHERE act_id = ? AND section IS ? AND action = ?",
                    (checked, f"{basis} (on the measure as printed, Proposition {mn})", kind, date, clause, rid, sec, action),
                )
            n = con.execute(
                "DELETE FROM act_sections WHERE act_id = ? AND EXISTS (SELECT 1 FROM act_sections r WHERE r.act_id = ?"
                " AND r.section = act_sections.section AND r.action = act_sections.action)",
                (m[0], rid),
            ).rowcount
            stats["events_dropped"] += n
            stats["measure_repeats_dropped"] = stats.get("measure_repeats_dropped", 0) + n
    log(
        f"referred measures: {stats['linked_by_number'] + stats['linked_by_title'] + stats['linked_by_place']} resolutions"
        f" linked to a proposition ({stats['linked_by_number']} by number, {stats['linked_by_place']} by place), {stats['reprints']} reprints ({stats['events_dropped']} duplicate"
        " changes dropped)"
    )
    return stats


_REFERRED_ACT = re.compile(r"submission to the people of an act|referendum ordered by petition", re.I)
_ARS_NUMBER = re.compile(r"\b\d{1,2}[A-Z]?-\d{3,4}(?:\.\d{1,2})?\b")


def _referred_by_changes(con: sqlite3.Connection, year: int, number: int, election) -> bool:
    """A referred act whose description prints its text, not its title (2018's Prop 305: "Be it enacted ... Section
    1. Section 15-2401 ..."): linked by the changes the volume's printing of the measure makes (``PROP-<number>``),
    to the one act of the two years before the election whose changed sections are those (at least two of them,
    four in five alike)."""
    m = con.execute(
        "SELECT id FROM acts WHERE kind = 'measure' AND year = ? AND chapter = ?", (year, f"PROP-{number}")
    ).fetchone()
    if not m:
        return False
    theirs = {r[0] for r in con.execute("SELECT DISTINCT section FROM act_sections WHERE act_id = ?", (m[0],))}
    if len(theirs) < 2:
        return False
    ey = int(str(election)[:4]) if election and str(election)[:4].isdigit() else year - 1
    fits = []
    for aid, secs in con.execute(
        "SELECT a.id, GROUP_CONCAT(DISTINCT x.section) FROM acts a JOIN sessions s ON s.slug = a.session_slug"
        " JOIN act_sections x ON x.act_id = a.id WHERE s.year BETWEEN ? AND ? AND a.kind = 'act'"
        " AND a.measure_number IS NULL GROUP BY a.id",
        (ey - 2, ey),
    ):
        if not secs:
            continue
        mine = set(secs.split(","))
        if len(mine & theirs) / len(mine | theirs) >= 0.8:
            fits.append(aid)
    if len(fits) != 1:
        return False
    con.execute(
        "UPDATE acts SET measure_year = ?, measure_number = ?, measure_special = ?, measure_link = 'referendum' WHERE id = ?",
        (year, number, _special(election), fits[0]),
    )
    return True


def fix_resolution_effective(con: sqlite3.Connection, log) -> int:
    """A resolution or memorial with no units (a memorial resolution, S.C.R. 1001 of 2003's 2nd special session, on
    the death of C.E. Cooney) changes no law, so it takes no effective date: the general date it was given by default
    is cleared. One that prints an effective clause of its own (emergency, conditional) keeps it."""
    n = con.execute(
        "UPDATE acts SET effective_kind = NULL, effective_date = NULL, effective_uncertain = 0 WHERE kind = 'resolution'"
        " AND COALESCE(units_total, 0) = 0 AND effective_kind = 'general'"
    ).rowcount
    log(f"resolutions and memorials with no units: {n} given no effective date")
    return n


def fix_referred_resolution_effective(con: sqlite3.Connection, log) -> dict:
    """A concurrent resolution the legislature referred to the voters (``link_referred_measures``) is law only once
    they approve it, on the governor's proclamation of the canvass, not on its session's general effective date (S.C.R.
    1044 of 2021, repealing 15-1825, was Proposition 308 of the 2022 general election). Approved: kind "proclamation",
    uncertain, dated the election's day, the earliest it can be: the day the Secretary of State's note on the measure
    prints for that election, else a general election's day (A.R.S. 16-211) where the measure is on that general
    ballot; a special election's day the index does not hold (2016 H.C.R. 2001, Proposition 123 of the 2016 special
    election), or an election named by its year alone, leaves no date, as does a day before the resolution passed.
    Rejected: kind "rejected", no date, its sections' own dates cleared. A resolution's own clause (conditional,
    emergency) is kept; one not linked to a held result is left as it is."""
    stats = {"proclamation": 0, "proclamation_undated": 0, "rejected": 0}
    # a volume's reprint of a result (same_as) answers with the contest's own row, Council's memo: the reprint's page
    # can misread a figure (1973 S.C.R. 1022, Proposition 101: 242,959 yes for the memo's 242,952)
    rows = con.execute(
        "SELECT a.id, COALESCE(t.election, b.election), COALESCE(t.passed, b.passed),"
        " CASE WHEN t.id IS NULL THEN b.yes ELSE t.yes END, CASE WHEN t.id IS NULL THEN b.no ELSE t.no END,"
        " b.number, a.measure_year, a.signed_date, s.convened"
        f" FROM acts a JOIN ballot_measures b ON {MEASURE_JOIN}"
        " LEFT JOIN ballot_measures t ON t.id = b.same_as"
        " LEFT JOIN sessions s ON s.slug = a.session_slug"
        # and a referred bill the pamphlet's title links (1998's HB 2158, Prop 304): a referred act's own rejection is
        # _clear_rejected_act_dates'
        " WHERE (a.kind = 'resolution' OR (a.kind = 'act' AND a.measure_link LIKE 'pamphlet%'))"
        " AND a.effective_kind = 'general' AND b.passed IS NOT NULL"
    ).fetchall()
    for aid, election, passed, yes, no, number, measure_year, signed, convened in rows:
        votes = f", {yes:,} yes, {no:,} no" if yes is not None and no is not None else ""
        at = f"at the {election} election" if election else "at its election"
        if not passed:
            con.execute("UPDATE act_sections SET eff_kind = NULL, eff_date = NULL, eff_uncertain = 0 WHERE act_id = ?", (aid,))
            con.execute(
                "UPDATE acts SET effective_kind = 'rejected', effective_date = NULL, effective_uncertain = 0,"
                " effective_note = ? WHERE id = ?",
                (f"Referred to the voters and rejected {at} (Proposition {number}{votes}): it never took effect.", aid),
            )
            stats["rejected"] += 1
            continue
        m = re.match(r"(\d{4})\s+(\w+)", election or "")
        noted = (
            con.execute(
                "SELECT note_election_date FROM acts WHERE kind = 'measure' AND year = ? AND note_election = ?"
                " AND note_election_date IS NOT NULL AND (chapter = ? OR chapter LIKE 'BALLOT-%')",
                (measure_year, election, f"PROP-{number}"),
            ).fetchone()
            if election
            else None
        )
        if noted:
            day, why = noted[0], " (the election's day, as the Secretary of State's note gives it)."
        elif m and m[2].lower() == "general":
            day, why = _general_election_day(int(m[1])), " (the election's day)."
        else:
            day, why = None, None
        if day and day < (signed or convened or ""):
            day = None  # never before the resolution itself passed
        note = (
            f"Referred to the voters and approved {at} (Proposition {number}{votes}): in effect on the governor's proclamation of the canvass; the volume does not print the date, so "
            + (
                f"the date given is the earliest it can be{why}"
                if day
                else "no date is given: the index holds neither the proclamation's day nor the election's."
            )
        )
        con.execute(
            "UPDATE acts SET effective_kind = 'proclamation', effective_date = ?, effective_uncertain = 1,"
            " effective_note = ? WHERE id = ?",
            (day, note, aid),
        )
        stats["proclamation" if day else "proclamation_undated"] += 1
    # an act of its own effect (emergency) that proposed an amendment the voters rejected keeps its date, the
    # rejection said in words: 1946 3rd S.S. ch. 30 (H.B. 39) called the special election and proposed Proposition
    # 108 of it, rejected; the act took effect, the amendment it proposed never did
    rows = con.execute(
        "SELECT a.id, COALESCE(t.election, b.election), CASE WHEN t.id IS NULL THEN b.yes ELSE t.yes END,"
        " CASE WHEN t.id IS NULL THEN b.no ELSE t.no END, b.number, a.title_text"
        f" FROM acts a JOIN ballot_measures b ON {MEASURE_JOIN}"
        " LEFT JOIN ballot_measures t ON t.id = b.same_as"
        " WHERE (a.kind = 'resolution' OR (a.kind = 'act' AND a.measure_link LIKE 'pamphlet%'))"
        " AND a.effective_kind NOT IN ('general', 'proclamation', 'rejected') AND a.effective_note IS NULL"
        " AND COALESCE(t.passed, b.passed) = 0"
    ).fetchall()
    for aid, election, yes, no, number, title in rows:
        votes = f", {yes:,} yes, {no:,} no" if yes is not None and no is not None else ""
        at = f"at the {election} election" if election else "at its election"
        what = (
            "the amendment to the constitution it proposed never took effect; the act's own date is its calling of the election."
            if re.search(r"\bPROPOSING\s+AN\s+AMENDMENT\s+TO\s+THE\s+CONSTITUTION\b", title or "", re.I)
            else "what it submitted never took effect."
        )
        con.execute(
            "UPDATE acts SET effective_note = ? WHERE id = ?",
            (f"Its measure was referred to the voters and rejected {at} (Proposition {number}{votes}): {what}", aid),
        )
        stats["rejected_noted"] = stats.get("rejected_noted", 0) + 1
    log(f"referred resolutions: {stats}")
    return stats


def date_referred_resolutions_by_pamphlet(con: sqlite3.Connection, log) -> int:
    """An approved referred resolution left undated by ``fix_referred_resolution_effective`` because its result names
    the election by its year alone, or not at all (1948 H.C.R. 6, Proposition 102 of "1948"), takes that general
    election's day where the Secretary of State's publicity pamphlet for the year's general election presents it
    (``index_pamphlets``' "referred by" link): the measure was on that ballot. Never a day before the resolution
    passed."""
    n = 0
    for aid, election, number, signed, convened, pyear, note in con.execute(
        "SELECT a.id, b.election, b.number, a.signed_date, s.convened, MIN(p.year), a.effective_note FROM acts a"
        f" JOIN ballot_measures b ON {MEASURE_JOIN}"
        " JOIN pamphlet_measures p ON p.act_id = a.id AND p.act_link = 'referred by' AND p.kind = 'general'"
        " AND p.number = a.measure_number LEFT JOIN sessions s ON s.slug = a.session_slug"
        " WHERE a.kind = 'resolution' AND a.effective_kind = 'proclamation' AND a.effective_date IS NULL AND b.passed = 1"
        " GROUP BY a.id HAVING COUNT(DISTINCT p.year) = 1"
    ).fetchall():
        if election and not (str(election).isdigit() and int(election) == pyear):
            continue  # a special election, or another year's: not this ballot
        day = _general_election_day(pyear)
        if day < (signed or convened or ""):
            continue
        cut = (note or "").split("; the volume does not print the date, so ")[0]
        con.execute(
            "UPDATE acts SET effective_date = ?, effective_note = ? WHERE id = ?",
            (
                day,
                f"{cut}; the volume does not print the date, so the date given is the earliest it can be (the day of the"
                f" {pyear} general election, whose publicity pamphlet presents Proposition {number}).",
                aid,
            ),
        )
        n += 1
    log(f"referred resolutions dated by their general election's pamphlet: {n}")
    return n


def _clear_rejected_act_dates(con: sqlite3.Connection) -> int:
    """An act referred to the voters and rejected never took effect: no date, kind "rejected", as a rejected measure has
    (fix_measure_effective). Laws 2017 ch. 139 (SB1431, Proposition 305 of 2018) had kept 2017's general date."""
    rows = con.execute(
        f"SELECT a.id, b.election, b.yes, b.no, b.number FROM acts a JOIN ballot_measures b ON {MEASURE_JOIN}"
        " WHERE a.kind = 'act' AND a.measure_link = 'referendum' AND b.passed = 0"
    ).fetchall()
    for aid, election, yes, no, number in rows:
        # a section's own date (delayed, conditional) never came either: the events read it before the act's
        con.execute("UPDATE act_sections SET eff_kind = NULL, eff_date = NULL, eff_uncertain = 0 WHERE act_id = ?", (aid,))
        votes = f", {yes:,} yes, {no:,} no" if yes is not None and no is not None else ""
        con.execute(
            "UPDATE acts SET effective_kind = 'rejected', effective_date = NULL, effective_uncertain = 0,"
            " effective_note = ? WHERE id = ?",
            (
                f"Referred to the voters and rejected {f'at the {election} election' if election else 'at its election'}"
                f" (Proposition {number}{votes}): it never took effect.",
                aid,
            ),
        )
    return len(rows)


def link_referred_acts(con: sqlite3.Connection, log) -> dict:
    """An act referred to the voters (by the people's petition, or by the legislature), linked to its proposition
    (``measure_year``, ``measure_number``, ``measure_link`` "referendum"), so that one the voters rejected is known
    never to have taken effect. The proposition's description is the act's title: the act is the one of the two
    years before the election whose title names every A.R.S. section the description names (the description may be
    cut short), the title closest to the description where several do or none is named; taken only when that title
    is at least 0.9 alike and 0.1 ahead of the next, or the only act naming two or more sections it names."""
    norm = lambda t: re.sub(r"[^a-z ]", "", (t or "").lower())
    stats = {"referred_acts": 0, "referred_acts_rejected": 0, "referred_unmatched": 0}
    measures = con.execute(
        "SELECT year, number, election, passed, description FROM ballot_measures WHERE description IS NOT NULL"
    ).fetchall()
    for year, number, election, passed, desc in measures:
        if not _REFERRED_ACT.search(desc):
            if 300 <= number < 400 and _referred_by_changes(con, year, number, election):
                stats["referred_acts"] += 1
                stats["referred_acts_rejected"] += passed == 0
                stats["referred_by_changes"] = stats.get("referred_by_changes", 0) + 1
            continue
        ey = int(str(election)[:4]) if election and str(election)[:4].isdigit() else year - 1
        want = set(_ARS_NUMBER.findall(desc))
        m = re.search(r"submission to the people of an act\s+(.*)", desc, re.I | re.S)
        body = norm(m.group(1) if m else desc)[:200]
        cands = con.execute(
            "SELECT a.id, a.title_text FROM acts a JOIN sessions s ON s.slug = a.session_slug WHERE s.year BETWEEN ? AND ?"
            " AND a.kind = 'act' AND a.measure_number IS NULL",
            (ey - 2, ey),
        ).fetchall()
        fits = [(i, t) for i, t in cands if not want or want <= set(_ARS_NUMBER.findall(t or ""))]
        scored = sorted(
            ((difflib.SequenceMatcher(None, body, norm(t)[:200], autojunk=False).ratio(), i) for i, t in fits), reverse=True
        )
        # the one act naming every section the description names (two or more A.R.S. numbers), whatever its title
        only = want and len(want) >= 2 and len(fits) == 1
        if not only and (not scored or scored[0][0] < 0.9 or (len(scored) > 1 and scored[0][0] - scored[1][0] < 0.1)):
            stats["referred_unmatched"] += 1
            continue
        con.execute(
            "UPDATE acts SET measure_year = ?, measure_number = ?, measure_special = ?, measure_link = 'referendum' WHERE id = ?",
            (year, number, _special(election), scored[0][1]),
        )
        stats["referred_acts"] += 1
        stats["referred_acts_rejected"] += passed == 0
    stats["referred_acts_dates_cleared"] = _clear_rejected_act_dates(con)
    log(
        f"referred acts: {stats['referred_acts']} linked to their proposition ({stats['referred_acts_rejected']} rejected), "
        f"{stats['referred_unmatched']} unmatched"
    )
    return stats


# --- validation against the compilations -------------------------------------------------

_CONFUSABLE_DIGITS = {
    ("3", "8"),
    ("8", "3"),
    ("0", "8"),
    ("8", "0"),
    ("5", "6"),
    ("6", "5"),
    ("1", "7"),
    ("7", "1"),
    ("0", "6"),
    ("6", "0"),
    ("1", "4"),
    ("4", "1"),
    ("2", "7"),
    ("7", "2"),
    ("9", "0"),
    ("0", "9"),
}


def number_variants(section: str) -> list[str]:
    """Section numbers one OCR-confusable digit, or one inserted digit, away from ``section``."""
    out = []
    for i, ch in enumerate(section):
        if ch.isdigit():
            for a, b in _CONFUSABLE_DIGITS:
                if ch == a:
                    out.append(section[:i] + b + section[i + 1 :])
            out.append(section[:i] + section[i + 1 :])  # an inserted digit ("138-3109")
    return [v for v in dict.fromkeys(out) if re.match(r"^\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*$", v)]


def _drops_section_digit(read: str, variant: str) -> bool:
    """``variant`` is ``read`` with a digit dropped after the hyphen: most often the longer number cut short or split by
    OCR ("41-3023.| 5", Laws 2023, ch. 172, is 41-3023.15, not 41-323), so never a correction by itself."""
    t1, _, s1 = read.partition("-")
    t2, _, s2 = variant.partition("-")
    return t1 == t2 and len(s2) == len(s1) - 1 and any(s1[:i] + s1[i + 1 :] == s2 for i in range(len(s1)))


_INVALID = re.compile(r"number (\S+) is not a valid section number \(read as (amend|repeal|add)\)")


def invalid_variants(raw: str) -> tuple[list[str], list[str]]:
    """Valid section numbers one OCR slip from a number the parser could not read: a lost hyphen ("3464",
    "4205.01" -> 3-464, 42-05.01 ...), a stray digit in the title ("138-1103" -> 13-1103, 38-1103), or either
    with a confusable digit. (the direct readings, those with a confusable digit too)"""
    raw = raw.strip(".,;:")
    out = []
    if re.fullmatch(r"\d{3,7}(?:\.\d{1,3})?", raw):
        out += [raw[:i] + "-" + raw[i:] for i in (1, 2)]
    if m := re.fullmatch(r"(\d{3})-(\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)", raw):
        t = m.group(1)
        out += [f"{t[:i] + t[i + 1 :]}-{m.group(2)}" for i in range(3)]
    ok = re.compile(r"^\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*$")
    direct = [v for v in dict.fromkeys(out) if ok.match(v)]
    return direct, [v for v in dict.fromkeys(v for o in direct for v in number_variants(o)) if v not in direct]


def label_code1939(con: sqlite3.Connection) -> int:
    """The 1939 Code's numbers have the A.R.S. form: labelled like the older codes' ("RC1928 2158"), Code 1939 § 38-502
    is "AC1939 38-502" and no longer shares A.R.S. § 38-502's key, so neither section's history lists the other's acts."""
    return con.execute(
        "UPDATE act_sections SET section = 'AC1939 ' || section,"
        " new_number = CASE WHEN new_number IS NULL THEN NULL ELSE 'AC1939 ' || new_number END"
        " WHERE target_kind = 'code1939' AND section IS NOT NULL AND section NOT LIKE 'AC1939 %'"
    ).rowcount


def repair_invalid_numbers(con: sqlite3.Connection, log) -> dict:
    """A change whose number the parser could not read ("Section 138-1103 ... is amended") was kept as a mention;
    where exactly one valid number one OCR slip away exists in some compilation, it becomes that change again,
    low confidence, with both readings in ``basis``. A direct match is preferred to a match through a confusable
    digit; several matches stay a mention."""
    universe = {r[0] for r in con.execute("SELECT DISTINCT section FROM section_versions")}
    stats = {"invalid": 0, "repaired": 0}
    for sid, basis in con.execute(
        "SELECT id, basis FROM act_sections WHERE action = 'mention' AND section IS NULL"
        " AND basis LIKE '%is not a valid section number (read as%'"
    ).fetchall():
        m = _INVALID.search(basis)
        if not m:
            continue
        stats["invalid"] += 1
        raw, action = m.groups()
        direct, near = invalid_variants(raw)
        found = [v for v in direct if v in universe] or [v for v in near if v in universe]
        if len(found) == 1:
            con.execute(
                "UPDATE act_sections SET action = ?, section = ?, target_kind = 'ars', confidence = 'low', basis = ?"
                " WHERE id = ?",
                (action, found[0], f"{basis}; {found[0]} is the one valid number the compilations know", sid),
            )
            stats["repaired"] += 1
    log(f"invalid numbers: {stats['invalid']} unreadable, {stats['repaired']} repaired against the compilations")
    return stats


def validate_against_compilations(con: sqlite3.Connection, threshold: float, year_from: int, log) -> dict:
    """ARS numbers cited by acts from ``year_from`` on must exist in some compilation snapshot.
    A number that exists nowhere, but whose single confusable-digit variant does, is corrected to that
    variant; both readings are kept in ``basis``. Only titles whose best snapshot covers at least
    ``threshold`` of the listed sections take part, because absence elsewhere proves nothing. A number
    the act itself confirms (the quoted statute heading, or the act's title, reads it) is kept: it was
    repealed or renumbered before the snapshots began (title 42 before its 1999 recodification: 42-141,
    whose variant 12-141 is a real section)."""
    eligible = {
        int(r[0])
        for r in con.execute(
            "SELECT title FROM coverage WHERE listed > 0 GROUP BY title HAVING MAX(1.0 * archived / listed) >= ?", (threshold,)
        )
    }
    universe = {r[0] for r in con.execute("SELECT DISTINCT section FROM section_versions")}
    stats = {"eligible_titles": sorted(eligible), "checked": 0, "corrected": 0, "unknown": 0, "confirmed": 0}
    rows = con.execute(
        "SELECT s.id, s.section, s.new_number, s.basis, s.act_id, s.act_section, a.title_text"
        " FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE a.year >= ? AND s.target_kind = 'ars' AND s.action <> 'mention'",
        (year_from,),
    ).fetchall()

    def confirmed(value: str, act_id: int, act_section: str | None, title_text: str | None, basis: str | None) -> bool:
        if title_text and re.search(rf"(?<![\d.-]){re.escape(value)}(?![\d.])", title_text):
            return True
        unit = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, act_section)).fetchone()
        text = zlib.decompress(unit[0]).decode("utf-8", "replace") if unit and unit[0] else ""
        # an added section's heading read with a comma ("41-151.24, Museum gift shop revolving fund", 2021 ch. 187)
        # confirms it as one read with its period does; elsewhere a comma follows a citation ("13-291, Arizona")
        stop = "[.,]" if acts.COMMA_HEADING in (basis or "") else "[.,]?" if acts.BARE_HEADING in (basis or "") else r"\."
        return bool(re.search(rf"(?:^|[\s§]){re.escape(value)}{stop}\s+[A-Z]", text, re.M))

    for sid, section, new_number, basis, act_id, act_section, title_text in rows:
        for col, value in (("section", section), ("new_number", new_number)):
            if not value or not value.split("-")[0].isdigit() or int(value.split("-")[0]) not in eligible:
                continue
            stats["checked"] += 1
            if value in universe:
                continue
            # the body and the title read different numbers and the parser took the title's: where only the body's is a
            # section the compilations know, the title was misread ("42-7106" for 42-17106, Laws 1998, ch. 1, sec. 265)
            body = re.search(r"number read as '?(\d{1,2}-[\d.A-Za-z]+?)'? in the body", basis or "") if col == "section" else None
            if body and body.group(1) != value and body.group(1) in universe:
                note = f"{col} read as {value} in the title; {body.group(1)}, as the body reads it, is the number the compilations know"
                con.execute(
                    f"UPDATE act_sections SET {col} = ?, basis = ?, confidence = 'low' WHERE id = ?",
                    (body.group(1), f"{basis}; {note}", sid),
                )
                stats["corrected"] += 1
                continue
            found = [v for v in number_variants(value) if v in universe]
            if len(found) == 1 and _drops_section_digit(value, found[0]):
                stats["unknown"] += 1  # a number cut short is no correction (41-3023 is not 41-323)
            elif len(found) == 1 and confirmed(value, act_id, act_section, title_text, basis):
                stats["confirmed"] += 1
            elif len(found) == 1:
                note = f"{col} read as {value}; {found[0]} is the number the compilations know"
                con.execute(
                    f"UPDATE act_sections SET {col} = ?, basis = ?, confidence = 'low' WHERE id = ?",
                    (found[0], f"{basis + '; ' if basis else ''}{note}", sid),
                )
                stats["corrected"] += 1
            else:
                stats["unknown"] += 1
    log(
        f"validation: {stats['checked']} numbers checked in titles {stats['eligible_titles']}, "
        f"{stats['corrected']} corrected, {stats['confirmed']} kept as the act reads them, "
        f"{stats['unknown']} unknown to every snapshot"
    )
    return stats


# A.R.S. titles run 1 to 49; a section number's own part is never 0
_TITLE_MAX = 49


def _impossible_number(value: str | None) -> bool:
    """A number no A.R.S. section can have: a title above 49 ("83-1205", Laws 1990, ch. 374, sec. 242) or a section part
    of zeros ("10-0", Laws 2002, ch. 88, sec. 15)."""
    m = re.fullmatch(r"(\d{1,2})-(\d+)\S*", value or "")
    return bool(m) and (int(m.group(1)) > _TITLE_MAX or int(m.group(1)) == 0 or not int(m.group(2)))


def _edits(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


_FIRST_HEADING = re.compile(
    r"to\s+read\s*:\s*(?:[\W_]{0,3}\s*)?(?:§\s*)?(\d{1,2})\s*[-—–]+\s*(\d{1,5}[A-Z]?\d*(?:\.\d{1,3})*)\.\s+[A-Z]"
)


_DATE_NOTE = re.compile(
    r"effective date from sec\. [^;]*? of this act(?: \([^)]*\))?(?=;|$)"
    r"|effective date from Legislative Council's table: [^;]*?(?=;|$)"
    r"|clause read by machines, not checked by a person: both vision readers print [^;]*?(?=;|$)"
)


_COUNCIL_DAY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2})")


def council_event_days(con: sqlite3.Connection, log) -> list[str]:
    """A change whose own clause dates it by an event with no calendar day ("Sections 1 through 3 and sections 5 through
    15 of this act are effective from and after the last day for filing a preelection campaign finance report for the
    November 2016 general election as prescribed by section 16-913", 2016 ch. 347 sec. 16), where Legislative
    Council's Table of Sections Affected gives the change a day ("11/5/16"): the change takes Council's day, kind stated,
    and a note in its basis says the clause names the event and Council gives the day."""
    done = []
    for sid, year, chapter, unit, section, basis, effective in con.execute(
        "SELECT s.id, a.year, a.chapter, s.act_section, s.section, s.basis, c.effective FROM act_sections s"
        " JOIN acts a ON a.id = s.act_id JOIN council_sections c ON c.act_id = s.act_id"
        " AND COALESCE(c.act_section, '') = COALESCE(s.act_section, '') AND c.section = s.section"
        " WHERE s.eff_kind = 'stated' AND s.eff_date IS NULL AND s.action <> 'mention' AND s.eff_clause IS NOT NULL"
        " AND s.eff_clause NOT LIKE 'Legislative Council%'"
    ).fetchall():
        m = _COUNCIL_DAY.fullmatch((effective or "").strip())
        if not m:
            continue  # "G", "E (4/1/19)", "C": not a plain day Council gives the change
        y = int(m.group(3))
        try:
            day = dt.date(2000 + y if y < 50 else 1900 + y, int(m.group(1)), int(m.group(2)))
        except ValueError:
            continue
        note = (
            "effective date from Legislative Council's table: the act's clause names an event with no calendar day, and"
            f" Council gives {day.strftime('%B')} {day.day}, {day.year}"
        )
        con.execute(
            "UPDATE act_sections SET eff_date = ?, eff_uncertain = 0, basis = ? WHERE id = ?",
            (day.isoformat(), f"{basis}; {note}" if basis else note, sid),
        )
        done.append(f"Laws {year}, ch. {chapter} sec. {unit} {section}: {day} from Council's {effective.strip()}")
    log(f"changes dated by an event, given Council's day: {len(done)}")
    return done


def date_note_last(con: sqlite3.Connection, log) -> int:
    """The note on where a row's effective date came from ("effective date from sec. 449 B of this act (the remainder of
    the act)") ends its basis, where readers look for it, after any note a later step added ("section read as 83-1205;
    the quoted heading reads 3-1205", 1990 ch. 374 sec. 242)."""
    moved = 0
    for sid, basis in con.execute(
        "SELECT id, basis FROM act_sections WHERE basis LIKE '%effective date from sec.%'"
        " OR basis LIKE '%effective date from Legislative Council''s table:%'"
        " OR basis LIKE '%clause read by machines, not checked by a person: both vision readers print%'"
    ).fetchall():  # fmt: skip
        notes = basis.split("; ")
        dated = [n for n in notes if _DATE_NOTE.fullmatch(n)]
        if not dated or notes[-len(dated) :] == dated:
            continue
        con.execute(
            "UPDATE act_sections SET basis = ? WHERE id = ?", ("; ".join([n for n in notes if n not in dated] + dated), sid)
        )
        moved += 1
    log(f"date notes moved to the end of the basis: {moved}")
    return moved


def repair_impossible_numbers(con: sqlite3.Connection, log) -> dict:
    """A section number no A.R.S. section can have (_impossible_number), read at any confidence. Where the act section
    goes on "to read:" with a quoted heading two edits or fewer from it, whose number a compilation holds or the act's title
    prints ("Section 83-1205, ... as transferred and renumbered, is amended to read: § 3-1205. Control of animal
    diseases", Laws 1990, ch. 374, sec. 242), the heading's number is the section's, both readings kept in ``basis``.
    Otherwise nothing makes the right number certain: an add, amendment or repeal of the number becomes a low-confidence
    mention, and a renumbering to it keeps the section it moved but loses the impossible new number."""
    universe = {r[0] for r in con.execute("SELECT DISTINCT section FROM section_versions")}
    stats = {"repaired": 0, "demoted": 0, "new_number_dropped": 0, "section_dropped": 0}
    rows = con.execute(
        "SELECT s.id, s.act_id, s.act_section, s.action, s.section, s.new_number, s.basis, a.title_text, a.year, a.chapter"
        " FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.target_kind = 'ars' AND s.action <> 'mention'"
    ).fetchall()
    for sid, act_id, unit, action, section, new_number, basis, title_text, year, chapter in rows:
        for col, value in (("section", section), ("new_number", new_number)):
            if not _impossible_number(value):
                continue
            body = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, unit)).fetchone()
            text = re.sub(r"\s+", " ", unz(body[0])) if body and body[0] else ""
            h = _FIRST_HEADING.search(text)
            heading = f"{h.group(1)}-{h.group(2)}" if h else None
            here = f"Laws {year}, ch. {chapter}, sec. {unit}"
            if (
                heading
                and not _impossible_number(heading)
                and (heading in universe or re.search(rf"(?<![\d.-]){re.escape(heading)}(?![\d.])", title_text or ""))
                and (_edits(value, heading) <= 2 or re.fullmatch(r"\d{1,2}-0+(?:\.\d+)?", value))
                # the heading is the section changed: an amendment, or a renumbering's new number "as so renumbered"
                and (action in ("amend", "add") and col == "section" or col == "new_number")
            ):
                con.execute(
                    f"UPDATE act_sections SET {col} = ?, basis = ? WHERE id = ?",
                    (heading, f"{basis + '; ' if basis else ''}{col} read as {value}; the quoted heading reads {heading}", sid),
                )
                stats["repaired"] += 1
                log(f"impossible number: {here} {action} {value} -> {heading}, the quoted heading's")
                continue
            why = f"{col} read as {value}, a number no A.R.S. section has"
            if col == "new_number":
                con.execute(
                    "UPDATE act_sections SET new_number = NULL, confidence = 'low', basis = ? WHERE id = ?",
                    (f"{basis + '; ' if basis else ''}{why}", sid),
                )
                stats["new_number_dropped"] += 1
            elif action == "renumber" and new_number and not _impossible_number(new_number):
                # the new number stands ("Section 65-901.01 ... is renumbered as section 6-902", Laws 1988, ch. 327)
                con.execute(
                    "UPDATE act_sections SET section = NULL, confidence = 'low', basis = ? WHERE id = ?",
                    (f"{basis + '; ' if basis else ''}{why}", sid),
                )
                stats["section_dropped"] += 1
            else:
                con.execute(
                    "UPDATE act_sections SET action = 'mention', new_number = NULL, confidence = 'low', basis = ? WHERE id = ?",
                    (f"{basis + '; ' if basis else ''}read as {action}; {why}", sid),
                )
                stats["demoted"] += 1
            log(f"impossible number: {here} {action} {value} left unrepaired ({col})")
            break
    log(f"impossible numbers: {stats}")
    return stats


def demote_amended_session_law_repeals(con: sqlite3.Connection, log) -> int:
    """A repeal read from the text of a session law the act amends, not from the act: in azleg.gov's chaptered text the
    sentence carries the amendment's struck words, which an act's own repeal never does ("Section 45-118, Arizona
    Revised Statutes, as added by ~~this act~~ LAWS 2019, CHAPTER 1, SECTION 1, is repealed from and after March 31,
    ~~2027~~ 2031", Laws 2026, ch. 131: the delayed repeal of Laws 2019, ch. 1, sec. 2 as the act amends it, its "is
    amended to read:" line split off). It becomes a low-confidence mention."""
    n = 0
    rows = con.execute(
        "SELECT s.id, s.act_id, s.act_section, s.section, s.basis, a.year, a.chapter FROM act_sections s JOIN acts a"
        " ON a.id = s.act_id WHERE s.action = 'repeal' AND s.section IS NOT NULL AND a.path LIKE '%chaptered%'"
    ).fetchall()
    for sid, act_id, unit, section, basis, year, chapter in rows:
        body = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, unit)).fetchone()
        text = re.sub(r"\s+", " ", unz(body[0])) if body and body[0] else ""
        m = re.search(rf"(?<![\d.-]){re.escape(section)}(?![\d.])[^.]*?\brepealed\b[^.]*\.", text)
        if not m or "~~" not in m.group(0):
            continue
        con.execute(
            "UPDATE act_sections SET action = 'mention', confidence = 'low', basis = ? WHERE id = ?",
            (
                f"{basis + '; ' if basis else ''}read as repeal; the sentence carries struck words, so it is the text of a "
                "session law the act amends, not the act's own repeal",
                sid,
            ),
        )
        n += 1
        log(f"amended session-law text: Laws {year}, ch. {chapter}, sec. {unit} repeal {section} made a mention")
    log(f"repeals read from amended session-law text: {n}")
    return n


# "Section 26-343, Arizona Revised Statutes, as amended by Laws 2013, chapter 205, section 1, and as renumbered by Laws
# 2015, chapter 208, section 12, as section 49-123, is amended to read:" (2016 ch. 312, sec. 16); "Section 13-1412, ...,
# is transferred and renumbered foi placement in title 13, chapter 38, article 7, Arizona Revised Statutes, as section
# 13-3892, and as so renumbered, is amended to read:" (1977 ch. 142, sec. 135)
_AMENDED_AS = r"\brenu[mn]bered\b[^:;]{{0,260}}?\bas\s+section\s+(\d{{1,2}}-\d{{1,5}}[A-Za-z]?\d*(?:\.\d{{1,3}})*)(?![\w%$|])[^:;]{{0,60}}?\bamended\b"


def amend_under_new_number(con: sqlite3.Connection, log) -> dict:
    """An amendment read under a section's number before a renumbering its own sentence names, the act section saying
    the section is amended as renumbered (_AMENDED_AS): the amendment is of the new number. Where the act section already
    has that amendment (Council's row, or the act's own reading of "as so renumbered"), the row under the old number is
    deleted; otherwise it takes the new number, both kept in ``basis``. A renumbering the act makes but the parser did not
    read stays unread: only the amendment is put right. Rows a reviewer settled are left alone."""
    stats = {"deleted": 0, "renumbered": 0}
    rows = con.execute(
        "SELECT s.id, s.act_id, s.act_section, s.section, s.basis, a.year, a.chapter FROM act_sections s JOIN acts a"
        " ON a.id = s.act_id WHERE s.action = 'amend' AND s.target_kind = 'ars' AND s.section IS NOT NULL"
        " AND COALESCE(s.act_section, '') <> ''"
    ).fetchall()
    for sid, act_id, unit, section, basis, year, chapter in rows:
        if (basis or "").startswith(("reviewed against the page", "read by machines", "settled by")) or "review row" in (
            basis or ""
        ):
            continue
        body = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, unit)).fetchone()
        text = re.sub(r"\s+", " ", unz(body[0])) if body and body[0] else ""
        m = re.search(r"\bSec\w*\.?\s+" + re.escape(section) + r"(?![\d.])[^:]{0,400}?" + _AMENDED_AS.format(), text[:1500])
        if not m or (new := m.group(1)) == section:
            continue
        here = f"Laws {year}, ch. {chapter}, sec. {unit}"
        if con.execute(
            "SELECT 1 FROM act_sections WHERE act_id = ? AND act_section = ? AND action = 'amend' AND section = ?",
            (act_id, unit, new),
        ).fetchone():
            con.execute("DELETE FROM act_sections WHERE id = ?", (sid,))
            stats["deleted"] += 1
            log(f"amended as renumbered: {here} amend {section} deleted beside its amend {new}")
        else:
            con.execute(
                "UPDATE act_sections SET section = ?, basis = ? WHERE id = ?",
                (new, f"{basis + '; ' if basis else ''}read as {section}; amended as renumbered, as section {new}", sid),
            )
            stats["renumbered"] += 1
            log(f"amended as renumbered: {here} amend {section} -> {new}")
    log(f"amendments under a former number: {stats}")
    return stats


def file_under_printed_section(con: sqlite3.Connection, log) -> int:
    """A change read from inside another unit's text, "printed as sec. N, found inside unit M's text" (acts._EMBEDDED),
    goes under sec. N where the splitter cut no unit N and N falls between unit M and the next unit it cut (Laws 1988,
    ch. 5: "2. Section 41-2373 ..." inside unit 1, units 1 and 3 cut). A row a reviewer settled no longer carries the
    note and is left alone."""
    n = 0
    units: dict[int, set[str]] = {}
    rows = con.execute(
        "SELECT s.id, s.act_id, s.act_section, s.section, s.basis, a.year, a.chapter FROM act_sections s JOIN acts a"
        " ON a.id = s.act_id WHERE s.basis LIKE '%printed as sec. %, found inside unit %'"
    ).fetchall()
    for sid, act_id, unit, section, basis, year, chapter in rows:
        m = re.search(r"printed as sec\. (\d+), found inside unit (\w+)'s text", basis or "")
        if not m or m.group(2) != unit:
            continue
        if act_id not in units:
            units[act_id] = {r[0] for r in con.execute("SELECT number FROM act_units WHERE act_id = ?", (act_id,)) if r[0]}
        if not acts._missing_next(m.group(1), unit, units[act_id]):
            continue
        con.execute("UPDATE act_sections SET act_section = ? WHERE id = ?", (m.group(1), sid))
        n += 1
        log(f"filed under its printed section: Laws {year}, ch. {chapter}, sec. {unit} {section} -> sec. {m.group(1)}")
    log(f"changes filed under the section printed before them: {n}")
    return n


def note_unconfirmed_general_dates(con: sqlite3.Connection, log) -> int:
    """An act taking a general effective date Legislative Council lists more than ninety days after its session
    adjourned (as 1993's sixth special session was until its date was corrected, data/sessions.yaml: adjourned November
    11, 1993, Council's date December 10, 1994, where the ninety-first day was February 10, 1994): the date is kept, as no other source held gives another, and marked
    uncertain, ``effective_note`` saying why (the user's ruling, 2026-12-06)."""
    n = 0
    for aid, general, sine_die in con.execute(
        "SELECT a.id, s.general_effective_date, s.sine_die FROM acts a JOIN sessions s ON s.slug = a.session_slug"
        " WHERE a.effective_kind = 'general' AND a.effective_date = s.general_effective_date"
        " AND s.general_effective_date_source = 'council' AND a.effective_note IS NULL"
        " AND julianday(s.general_effective_date) - julianday(s.sine_die) > 92"
    ).fetchall():
        day91 = dt.date.fromisoformat(sine_die) + dt.timedelta(days=91)
        note = (
            f"Legislative Council lists {_long_day(general)} as the session's general effective date, more than ninety "
            f"days after it adjourned on {_long_day(sine_die)} (the ninety-first day was {_long_day(day91.isoformat())}), "
            "and no other source held confirms it."
        )
        con.execute("UPDATE acts SET effective_uncertain = 1, effective_note = ? WHERE id = ?", (note, aid))
        n += 1
    log(f"general effective dates after the ninety days, unconfirmed: {n} acts")
    return n


# a bill Legislative Council's General Effective Dates page dates as a ballot proposition ("SB#1007---Ballot Proposition
# 11/27/2000", 2000's 5th special session): the day the referred act took effect, the canvass proclaimed
_COUNCIL_BALLOT_BILL = re.compile(r"\b([HS])B#?\s*(\d{4})-+\s*Ballot Proposition\s+(\d{2})/(\d{2})/(\d{4})", re.I)


# general appropriation bills Council names as in effect on signing ("SB1001 and SB1002 were effective immediately
# according to Article 4, Part 1, Subsection 3 of the Arizona Constitution concerning General Appropriations.", 2009's
# 1st special session; HB2001 and HB2008 of 2013's)
_COUNCIL_ON_SIGNING = re.compile(
    r"((?:[HS]B\d{4})(?:\s*(?:,|and)\s*[HS]B\d{4})*)\s+(?:was|were)\s+effective\s+immediately\s+according\s+to\s+"
    r"Article\s+4,\s+Part\s+1,\s+Subsection\s+3\b[^.]*General\s+Appropriations\.?",
    re.I,
)


def apply_council_notes(con: sqlite3.Connection, log) -> dict:
    """The bills a session's ``council_note`` names with their own date: a referred act the voters approved
    (``fix_referred_resolution_effective`` gave it the election's day, uncertain) takes the day Council gives for its
    ballot proposition, the canvass's proclamation ("SB#1007---Ballot Proposition 11/27/2000": Laws 2000, 5th S.S., ch.
    1, Proposition 301). Only an act already known as referred and approved is dated so. A general appropriation bill
    Council names as "effective immediately according to Article 4, Part 1, Subsection 3 of the Arizona Constitution"
    takes the day the Governor signed it, where the act has the general date and a signing day."""
    stats = {"ballot_proposition": 0, "general_appropriation_on_signing": 0}
    for slug, note in con.execute("SELECT slug, council_note FROM sessions WHERE council_note IS NOT NULL").fetchall():
        for m in _COUNCIL_ON_SIGNING.finditer(note):
            for bill in re.findall(r"[HS]B\d{4}", m[1].upper()):
                row = con.execute(
                    "SELECT a.id, a.signed_date, a.effective_date FROM acts a JOIN sessions s ON s.slug = a.session_slug"
                    " WHERE a.session_slug = ? AND a.kind = 'act' AND a.bill = ? AND a.reprint_of IS NULL"
                    " AND a.effective_kind = 'general' AND a.effective_date IS s.general_effective_date"
                    " AND a.signed_date IS NOT NULL",
                    (slug, bill),
                ).fetchall()
                if len(row) != 1:
                    continue
                aid, signed, general = row[0]
                con.execute(
                    "UPDATE acts SET effective_date = ?, effective_uncertain = 0, effective_note = ? WHERE id = ?",
                    (
                        signed,
                        f"In effect on the Governor's signature, {_long_day(signed)}, as a general appropriation act:"
                        f' Legislative Council\'s General Effective Dates page, "{m[0].rstrip(".")}."',
                        aid,
                    ),
                )
                con.execute(
                    "UPDATE act_sections SET eff_date = ? WHERE act_id = ? AND eff_kind = 'general' AND eff_date IS ?",
                    (signed, aid, general),
                )
                stats["general_appropriation_on_signing"] += 1
        for m in _COUNCIL_BALLOT_BILL.finditer(note):
            bill, day = f"{m[1].upper()}B{m[2]}", f"{m[5]}-{m[3]}-{m[4]}"
            row = con.execute(
                "SELECT id, effective_note FROM acts WHERE session_slug = ? AND kind = 'act' AND bill = ?"
                " AND effective_kind = 'proclamation' AND reprint_of IS NULL",
                (slug, bill),
            ).fetchall()
            if len(row) != 1:
                continue
            aid, prior = row[0]
            cut = (prior or "").split("; the volume does not print the date")[0]
            con.execute(
                "UPDATE acts SET effective_date = ?, effective_uncertain = 0, effective_note = ? WHERE id = ?",
                (
                    day,
                    f"{cut}, {_long_day(day)}, the day Legislative Council's General Effective Dates page gives for it"
                    f' ("{m[0]}"); the volume does not print the date.',
                    aid,
                ),
            )
            stats["ballot_proposition"] += 1
    log(f"Council's notes applied: {stats}")
    return stats


_PROCLAIMED_ELECTION = re.compile(r"\b(?:at|of) the (\d{4} [A-Z][a-z]+(?: [A-Z][a-z]+)?) election\b")
_EARLIEST_TAIL = re.compile(r"; the volume does not print the date, so the date given is the earliest it can be \([^)]*\)\.$")


def share_proclamation_dates(con: sqlite3.Connection, log) -> int:
    """The governor proclaims an election's canvass once, for every measure on it: where the index holds that day for
    one measure of an election (a Secretary of State's note, Council's General Effective Dates page) and no other, a
    measure or referred act of the same election dated the election's day, the earliest it could be, takes it (the
    2000 general: Proposition 301 is November 27, 2000 by Council's page, and its own measure row, Propositions 101,
    103-106, 200, 203 and 204 and their resolutions had November 7; the 1933 general: ch. 84, Proposition 304, beside
    its measure's October 28). Still marked uncertain: the day is the canvass's, not read for the measure itself.

    First, a referred act the volume prints again as a measure (``reprint_of``) whose reprint's note gives the
    proclamation's day takes that day, firm: 1927 ch. 75 and 1929 ch. 105 had none, 1933 ch. 84 the election's day.
    Only an act already on the proclamation; one dated as an act (general, emergency) is left as it is."""
    n = 0
    for aid, prior, day, rchapter, ryear in con.execute(
        "SELECT a.id, a.effective_note, r.effective_date, r.chapter, r.year FROM acts a JOIN acts r ON r.reprint_of = a.id"
        " WHERE a.effective_kind = 'proclamation' AND (a.effective_date IS NULL OR a.effective_uncertain = 1)"
        " AND r.effective_kind = 'proclamation' AND r.effective_uncertain = 0 AND r.effective_date IS NOT NULL"
        " AND a.id NOT IN (SELECT reprint_of FROM acts WHERE reprint_of IS NOT NULL AND effective_kind = 'proclamation'"
        " AND effective_uncertain = 0 GROUP BY reprint_of HAVING COUNT(DISTINCT effective_date) > 1)"
    ).fetchall():
        cut = (prior or "").split("; the volume does not print the date")[0]
        con.execute(
            "UPDATE acts SET effective_date = ?, effective_uncertain = 0, effective_note = ? WHERE id = ?",
            (
                day,
                f"{cut}, {_long_day(day)}, as the Secretary of State's note after its reprint as a measure"
                f" ({ryear}, {rchapter}) prints it.",
                aid,
            ),
        )
        n += 1
    firm: dict[str, set[str]] = collections.defaultdict(set)
    label: dict[str, str] = {}
    for chapter, note in con.execute(
        "SELECT chapter, effective_note FROM acts WHERE effective_kind = 'proclamation' AND effective_uncertain = 0"
        " AND effective_date IS NOT NULL"
    ).fetchall():
        if m := _PROCLAIMED_ELECTION.search(note or ""):
            if p := re.search(r"Proposition (\d+)", note or "") or re.match(r"(?:BALLOT|PROP)-(\d+)", chapter or ""):
                label.setdefault(m[1], f"Proposition {p[1]}")
    rows = con.execute(
        "SELECT id, chapter, effective_date, effective_uncertain, effective_note FROM acts"
        " WHERE effective_kind = 'proclamation' AND effective_date IS NOT NULL"
    ).fetchall()
    for aid, chapter, day, uncertain, note in rows:
        if not uncertain and (m := _PROCLAIMED_ELECTION.search(note or "")):
            firm[m[1]].add(day)
    for aid, chapter, day, uncertain, note in rows:
        m = _PROCLAIMED_ELECTION.search(note or "")
        if not uncertain or not m or len(days := firm.get(m[1], set())) != 1:
            continue
        (proclaimed,) = days
        if proclaimed == day or not _EARLIEST_TAIL.search(note or "") or proclaimed < day:
            continue
        held = f" ({label[m[1]]})" if m[1] in label else ""
        con.execute(
            "UPDATE acts SET effective_date = ?, effective_note = ? WHERE id = ?",
            (
                proclaimed,
                _EARLIEST_TAIL.sub(
                    f"; the volume does not print the date: {_long_day(proclaimed)}, the day the index holds for the"
                    f" proclamation of that canvass{held}.",
                    note,
                ),
                aid,
            ),
        )
        n += 1
    log(f"measures given their canvass's proclamation day: {n}")
    return n


# a general appropriation act by its title: "... ALL OF WHICH CONSTITUTE A GENERAL APPROPRIATION BILL" (1917-1943), the
# general appropriations act's own title ("MAKING APPROPRIATIONS [AND BUDGET REDUCTIONS ...] FOR THE DIFFERENT
# DEPARTMENTS OF THE STATE"), and a capital outlay act (decided with the review lead, 2026-12-06: the match kept
# conservative; the full rule is for after the release)
_GENERAL_APPROPRIATION_TITLE = re.compile(
    r"\bgeneral\s+appropriations?\s+(?:act|bill)\b|\bcapital\s+outlay\b"
    r"|\bmaking\s+appropriations(?:\s+and\s+budget\s+reductions[^;]{0,60}?)?\s+for\s+the\s+different\s+departments\s+of"
    r"\s+(?:the\s+)?state\b",
    re.I,
)
GENERAL_APPROPRIATION_NOTE = (
    "As a general appropriation act this may have taken effect on signing (Ariz. Const. art. 4, pt. 1, § 1(3)); the "
    "date shown is the general effective date."
)


def note_general_appropriations(con: sqlite3.Connection, log) -> int:
    """An act whose title makes it a general appropriation or capital outlay act (``_GENERAL_APPROPRIATION_TITLE``)
    and which has its session's general effective date keeps that date, ``effective_note`` adding that it may have
    taken effect on signing: the Constitution's ninety days do not apply to appropriations for the support and
    maintenance of the departments of the state and state institutions. Run after every step that dates an act."""
    n = 0
    for aid, title, note in con.execute(
        "SELECT a.id, a.title_text, a.effective_note FROM acts a JOIN sessions s ON s.slug = a.session_slug"
        " WHERE a.kind = 'act' AND a.reprint_of IS NULL AND a.effective_kind = 'general'"
        " AND a.effective_date = s.general_effective_date"
    ).fetchall():
        if not _GENERAL_APPROPRIATION_TITLE.search(title or ""):
            continue
        con.execute(
            "UPDATE acts SET effective_note = ? WHERE id = ?",
            (f"{note} {GENERAL_APPROPRIATION_NOTE}" if note else GENERAL_APPROPRIATION_NOTE, aid),
        )
        n += 1
    log(f"general appropriation acts noted: {n}")
    return n


def date_unsigned_emergencies_by_council(con: sqlite3.Connection, log) -> int:
    """An emergency act of a special session that prints no approval line and no date of its own (Laws 1998, 6th S.S.,
    ch. 1: "Passed the House December 16, 1998 ... Filed in the Office of the Secretary of State December 22, 1998")
    takes Legislative Council's date for the session where that date is the last day the Governor could act, ten days
    after adjournment, Sundays excepted (Ariz. Const. art. V, sec. 7): a bill left unsigned and not returned becomes
    law that day, as if signed. Only where the act's filing is printed and falls on or before that day."""
    n = 0
    for aid, slug, council, sine_die, body in con.execute(
        "SELECT a.id, a.session_slug, s.council_effective_date, s.sine_die,"
        " (SELECT u.body_z FROM act_units u WHERE u.act_id = a.id ORDER BY u.id DESC LIMIT 1)"
        " FROM acts a JOIN sessions s ON s.slug = a.session_slug WHERE a.kind = 'act' AND a.effective_kind = 'emergency'"
        " AND a.effective_date IS NULL AND a.signed_date IS NULL AND COALESCE(a.without_signature, 0) = 0"
        " AND COALESCE(a.over_veto, 0) = 0 AND a.reprint_of IS NULL AND s.council_effective_date IS NOT NULL"
        " AND s.sine_die IS NOT NULL"  # no Governor's deadline before the session adjourns
        " AND s.session NOT LIKE '%Regular%'"
    ).fetchall():
        last = signed_dates.governor_deadline(dt.date.fromisoformat(sine_die))
        filed = signed_dates.filed_date(unz(body) if body else "")
        if council != last.isoformat() or not filed or filed > last:
            continue
        con.execute(
            "UPDATE acts SET effective_date = ?, effective_uncertain = 0, effective_note = ? WHERE id = ?",
            (
                council,
                f"The volume prints no approval by the Governor; the act was filed with the Secretary of State on "
                f"{_long_day(filed.isoformat())}. Legislative Council's General Effective Dates page gives "
                f"{_long_day(council)} for the session, the tenth day (Sundays excepted) after it adjourned on "
                f"{_long_day(sine_die)}, the day a bill the Governor neither signs nor returns becomes law (Ariz. Const. "
                "art. V, sec. 7): the emergency measure took effect then.",
                aid,
            ),
        )
        n += 1
    log(f"unsigned emergency acts dated by Council: {n}")
    return n


def _long_day(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


_RETRO_WORD = re.compile(r"\bretroactiv", re.I)
_MONTH_NAMES = cast("list[str]", "January February March April May June July August September October November December".split())
_LONG_DAY = re.compile(rf"({'|'.join(_MONTH_NAMES)})\s+(\d{{1,2}}),?\s+(\d{{4}})")


# acts the released index already serves with such a day, kept as served and listed: each is an emergency act whose
# "retroactive" day falls weeks after it took effect, at the start of a fiscal year, which may be a delayed date rather
# than a retroactive one: a question about the act's effective date, for a reading of the act whole, not this step
_RETRO_AFTER_HELD = {
    ("48th-legislature-2nd-regular-session", "233"),  # 2008 ch. 233: "effective retroactively to June 30, 2008"
    ("56th-legislature-1st-regular-session", "102"),  # 2023 ch. 102: "applies retroactively to from and after June 30, 2023"
}


# act sections the released index already serves as "retroactive" to a day after their act took effect (from and
# after the end of a fiscal year, mostly): kept as served and listed, for the same reading
_RETRO_AFTER_ROWS_HELD = {
    ("36th-legislature-2nd-regular-session", "371"),  # 1984 ch. 371 secs. 7, 8, 16
    ("41st-legislature-1st-regular-session", "77"),  # 1993 ch. 77 secs. 8, 24
    ("41st-legislature-2nd-regular-session", "160"),  # 1994 ch. 160 secs. 2, 3
    ("41st-legislature-2nd-regular-session", "342"),  # 1994 ch. 342 secs. 7, 8
    ("43rd-legislature-2nd-regular-session", "14"),  # 1998 ch. 14 sec. 1
    ("43rd-legislature-2nd-regular-session", "235"),  # 1998 ch. 235 secs. 5, 6
    ("44th-legislature-1st-regular-session", "208"),  # 1999 ch. 208 secs. 3, 4
    ("44th-legislature-1st-regular-session", "218"),  # 1999 ch. 218 secs. 15, 16
    ("45th-legislature-1st-regular-session", "321"),  # 2001 ch. 321 secs. 7, 8
    ("49th-legislature-7th-special-session", "6"),  # 2010 7th S.S. ch. 6 secs. 19, 20
    ("52nd-legislature-2nd-regular-session", "107"),  # 2016 ch. 107 secs. 2, 3
    ("52nd-legislature-2nd-regular-session", "4"),  # 2016 ch. 4 sec. 3
    ("52nd-legislature-2nd-regular-session", "219"),  # 2016 ch. 219 secs. 3, 4
    ("55th-legislature-2nd-regular-session", "12"),  # 2022 ch. 12 secs. 1, 2
    ("57th-legislature-1st-regular-session", "249"),  # 2025 ch. 249 secs. 10, 11
}


def retroactive_after_in_force(con: sqlite3.Connection, log) -> list[str]:
    """An act said to apply "retroactively" from a day after its own first day in force reaches back to nothing: "The
    provisions of this act shall apply retroactively from and after February 15, 1981" in an emergency act in force
    February 12, 1981 (1981 ch. 6). It keeps no ``applies_from``; the act and its sentence are listed, as printed. An
    applicability clause naming no retroactivity ("This act applies to taxable periods beginning the first day of the
    month following the general effective date", 2016 ch. 359) keeps its date. An act in ``_RETRO_AFTER_HELD`` keeps
    its date and is listed as held. Run once the acts' dates are settled."""
    out = []
    for aid, year, chapter, slug, start, reach in con.execute(
        "SELECT id, year, chapter, session_slug, effective_date, applies_from FROM acts"
        " WHERE applies_from IS NOT NULL AND effective_date IS NOT NULL AND applies_from > effective_date"
    ).fetchall():
        day = dt.date.fromisoformat(reach)
        said = None
        for (body,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL", (aid,)):
            for sentence in re.split(r"(?<=\.)\s+", re.sub(r"\s+", " ", unz(body))):
                if not _RETRO_WORD.search(sentence):
                    continue
                for m in _LONG_DAY.finditer(sentence):
                    try:
                        d = dt.date(int(m[3]), _MONTH_NAMES.index(m[1]) + 1, int(m[2]))
                    except ValueError:
                        continue
                    if day in (d, d + dt.timedelta(days=1)):
                        said = sentence
        if said is None:
            continue
        held = (slug, str(chapter)) in _RETRO_AFTER_HELD
        if not held:
            con.execute("UPDATE acts SET applies_from = NULL WHERE id = ?", (aid,))
        out.append(
            f"Laws {year}, ch. {chapter} ({slug}): in force {start}, retroactive to {reach} as printed"
            f" ({'kept as served, held for a reading of the act' if held else 'applies_from dropped'}): {said}"
        )
    # an act section "effective retroactively to from and after September 30, 2001" in an act in force September 28,
    # 2001 (2001 1st S.S. ch. 1 sec. 13 B) reaches back to nothing: the day is a plain later date, kind stated
    rows: dict[tuple, list[str]] = {}
    for sid, year, chapter, slug, unit, start, day, clause in con.execute(
        "SELECT s.id, a.year, a.chapter, a.session_slug, s.act_section, COALESCE(a.effective_date, ss.general_effective_date),"
        " s.eff_date, s.eff_clause FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " LEFT JOIN sessions ss ON ss.slug = a.session_slug WHERE s.eff_kind = 'retroactive' AND s.eff_date IS NOT NULL"
        " AND s.action <> 'mention' AND s.eff_date > COALESCE(a.effective_date, ss.general_effective_date)"
    ).fetchall():
        if not _RETRO_WORD.search(clause or ""):
            continue
        held = (slug, str(chapter)) in _RETRO_AFTER_ROWS_HELD
        if not held:
            con.execute("UPDATE act_sections SET eff_kind = 'stated' WHERE id = ?", (sid,))
        key = (year, chapter, slug, start, day, held, clause)
        rows.setdefault(key, []).append(unit or "")
    for (year, chapter, slug, start, day, held, clause), units in rows.items():
        out.append(
            f"Laws {year}, ch. {chapter} ({slug}) sec. {', '.join(sorted(set(units), key=lambda u: (len(u), u)))}:"
            f" act in force {start}, retroactive to {day} as printed"
            f" ({'kept as served, held for a reading of the act' if held else 'kind stated'}): {clause}"
        )
    log(f"acts and act sections said to apply retroactively from a day after they took effect: {len(out)} (listed)")
    return out


def separate_retroactive(con: sqlite3.Connection, log) -> int:
    """A change "effective retroactively to December 31, 1982" (Laws 2001 ch. 314) took effect when its act did: the
    retroactive date goes to ``applies_from`` and ``eff_date`` is cleared, so the events view's ``effective`` is the
    act's own (general or emergency) date and an as-of reading never has the act in force before it was enacted. A
    "retroactive" date on or after the act's own date is really a delayed one ("effective retroactively from and after
    June 30, 1984", Laws 1984 ch. 371) and is kept. Run after every step that writes effective dates."""
    n = con.execute(
        "UPDATE act_sections SET applies_from = eff_date, eff_date = NULL"
        " WHERE eff_kind = 'retroactive' AND eff_date IS NOT NULL AND eff_date < ("
        "  SELECT COALESCE(a.effective_date, s.general_effective_date) FROM acts a"
        "  LEFT JOIN sessions s ON s.slug = a.session_slug WHERE a.id = act_sections.act_id)"
    ).rowcount
    log(f"retroactive dates kept apart from the effective date: {n} act sections")
    return n


# an act's whole-act retroactivity clause in one of two forms, matched on its wording and ending at the date: "This act
# is effective retroactively to from and after June 30, 2004." (2005 ch. 267), "This act applies retroactively to
# September 30, 2009." (2011 ch. 298), "This act applies retroactively to taxable years beginning from and after December
# 31, 2005." (2007 ch. 180). A clause naming what it reaches ("to any districts for which ... has not adopted a boundary
# map by January 1, 2016", 2016 ch. 9; "to refining facilities constructed ... from and after December 31, 2013", 2014 ch.
# 54) does not match, nor does one naming sections of the act
_RETRO_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_WHOLE_ACT_RETRO = re.compile(
    r"\bThis act (?:is effective|applies) retroactively to"
    r"(?P<taxable> tax(?:able)? (?:years|periods) beginning)?"
    r"(?P<after> from and after)? (?P<month>" + _RETRO_MONTHS + r") (?P<day>\d{1,2}), (?P<year>\d{4})\s*[.,]"
)
# a retroactivity clause about the act or a part of it: "retroactive(ly) to" in a sentence naming this act or this section
# ("this section is effective retroactively to from and after April 30, 2016", 2016 ch. 128 sec. 133; "as amended by this
# act, applies retroactively to from and after June 29, 2021", 2021 ch. 413). A statute's own words are not one ("the
# effective date of withdrawal shall be retroactive to the last day of actual attendance", 2009 ch. 2), nor is
# "retroactive application of this act" (2013 ch. 153's refund subsection)
_RETRO_CLAUSE = re.compile(r"\bretroactive(?:ly)?\s+(?:effective\s+)?to\b", re.I)
_THIS_ACT_OR_SECTION = re.compile(r"\bthis (?:act|section)\b", re.I)


def fill_council_retroactive(con: sqlite3.Connection, log) -> int:
    """A section Legislative Council's Table of Sections Affected marks "(RET)" gives no date, so its row has neither an
    effective date nor ``applies_from``. Where the act's text holds one retroactivity clause (``_RETRO_CLAUSE``), a whole-act one in a form
    ``_WHOLE_ACT_RETRO`` matches, and its date is the one retroactive date the act is known by (the act's own
    ``applies_from`` and its parsed clauses'), the row takes that date as ``applies_from``, and ``basis`` names the
    clause. Any other act's rows stay empty: a clause of several dates, of named sections, or of another wording. Run
    after ``separate_retroactive``."""
    rows = con.execute(
        "SELECT s.id, s.act_id FROM act_sections s WHERE s.eff_kind = 'retroactive'"
        " AND (s.eff_date IS NULL OR s.eff_date = '') AND s.applies_from IS NULL"
        " AND s.eff_clause LIKE 'Legislative Council''s Table of Sections Affected:%RET%'"
    ).fetchall()
    by_act: dict[int, list[int]] = collections.defaultdict(list)
    for rid, aid in rows:
        by_act[aid].append(rid)
    n = 0
    for aid, rids in by_act.items():
        hits, words = [], 0
        for number, body in con.execute("SELECT number, body_z FROM act_units WHERE act_id = ?", (aid,)):
            text = re.sub(r"\s+", " ", unz(body)) if body else ""
            words += sum(
                1
                for sentence in re.split(r"(?<=\.)\s+", text)
                if _RETRO_CLAUSE.search(sentence) and _THIS_ACT_OR_SECTION.search(sentence)
            )
            hits += [(number, m) for m in _WHOLE_ACT_RETRO.finditer(text)]
        if words != 1 or len(hits) != 1:
            continue
        number, m = hits[0]
        day = dt.date(int(m["year"]), _RETRO_MONTHS.split("|").index(m["month"]) + 1, int(m["day"]))
        day = (day + dt.timedelta(days=1) if m["after"] else day).isoformat()
        known = {r[0] for r in con.execute(
            "SELECT applies_from FROM act_sections WHERE act_id = ? AND eff_kind = 'retroactive' AND applies_from IS NOT NULL",
            (aid,),
        )} | {r[0] for r in con.execute("SELECT applies_from FROM acts WHERE id = ? AND applies_from IS NOT NULL", (aid,))}  # fmt: skip
        if known != {day}:
            continue
        note = f'applies_from from the act\'s own clause, sec. {number}: "{m[0].rstrip(" .,")}"'
        for rid in rids:
            con.execute(
                "UPDATE act_sections SET applies_from = ?, basis = CASE WHEN basis IS NULL OR basis = '' THEN ?"
                " ELSE basis || '; ' || ? END WHERE id = ?",
                (day, note, note, rid),
            )
            n += 1
    log(f"Council's retroactive sections given the act's own date: {n} act sections")
    return n


# a section page whose number the parser split: the heading begins with the rest of the number ("-201. Requirements for
# criminal liability" under "13-20113", the title's digits run onto 13-201; "-02. Eligibility and application
# requirements" under "49-191", 49-191.02's decimal lost), and the page's own address names the whole number
# (".../ars/13/201.htm", ".../ars/49/00191-02.htm"). 28 pages of the 1999 compilation, and 49-191.02 in 2000 and 2001.
_SPLIT_HEADING = re.compile(r"^-(\d+[A-Za-z]?\d*(?:\.\d+)*)\.\s+(.*)$", re.S)
_URL_NUMBER = re.compile(r"/ars/(\d+)/0*(\d+[A-Za-z]?\d*)((?:-\d+)*)\.htm$", re.I)


def _split_number_repaired(fields: dict, body: str) -> tuple[dict, str]:
    """A section file's fields and body, its number and heading made whole where the parser split them
    (``_SPLIT_HEADING``) and the page's address bears the whole number out; any other file as it is."""
    sec, heading = str(fields.get("section") or ""), str(fields.get("heading") or "")
    m = _SPLIT_HEADING.match(heading)
    u = _URL_NUMBER.search(str(fields.get("original_url") or fields.get("source_url") or ""))
    if not m or not u or "-" not in sec:
        return fields, body
    title = sec.split("-", 1)[0]
    whole = f"{int(u[1])}-{u[2]}" + u[3].replace("-", ".")
    # the title's digits run onto the number (13-201 + 13), or a decimal part lost (49-191 + .02)
    run_on = f"{title}-{m[1]}" if sec == f"{title}-{m[1]}{title}" else None
    lost_decimal = f"{sec}.{m[1]}"
    if whole not in (run_on, lost_decimal):
        return fields, body
    fixed = {**fields, "section": whole, "heading": m[2].strip(), "version": 1}
    first, _, rest = body.partition("\n")
    if first.startswith(f"# {sec}. {heading}"):
        body = f"# {whole}. {m[2].strip()}" + first[len(f"# {sec}. {heading}") :] + ("\n" + rest if rest else "")
    return fixed, body


# --- snapshots captured after the next session's laws took effect ------------------------------------------------

# of the amending act's new four-word runs the snapshot must hold: the shares split cleanly (214 suspects below 10%,
# none from 10% to 39%, the three from 40% to 59% hold the next year's text, missing only OCR junk in the act's)
_REFILE_SHARE = 0.3
_REFILE_MIN_RUNS = 3
_CHAPTER_MARK = r"Ch[.,]\s*\d+\w*\W{0,4}§\s*\d+\w*"  # "Ch. 3, § 17", "Ch, 234, § 4", "Ch. 227,:-§ 1"
# the volume's running heads, run into an act's text by the OCR and read as inserted capitals: "FIRST SPECTAL
# SESSION -- 2013 Ch. 3, § 17" (2013 1st S.S. ch. 3), "Ch. 227,:-§ 1 . 43rd LEGISLATURE" (1997 ch. 227)
_ACT_RUNNING_HEAD = re.compile(
    rf"\b(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\s+(?:REGULAR|SPEC\w\wL)\s+SESSION"
    rf"\s*[-—–_]*\s*\d{{4}}(?:[\s\d_.\-—–]*{_CHAPTER_MARK})?"
    rf"|(?:\b{_CHAPTER_MARK}\W*)?\b\d{{1,2}}(?:st|nd|rd|th|[\"”™])?\s+LEGISLATURE\b"
)
_SECTION_END = re.compile(r"\n\s*\d{1,2}-\d{3,5}(?:\.\d+)?[A-Z]?\.\s+[A-Z][a-z]|Appr[eo]ved\s+by\s+the\s+Governor|\nSec\.\s+\d")
# wording an act adds, printed in capitals ("REQUIRED BY SECTION 4-229 OR 4-244"): words of two letters or more
_INSERTED = re.compile(r"(?<![A-Za-z])[A-Z][A-Z'’\-]+(?:[\s,;:.()\d\-]+[A-Z][A-Z'’\-]+)*(?:[\s\d\-]*\d)?(?![a-z\d])")
_STRUCK_RUN = re.compile(r"~~(.*?)~~", re.S)
_ADDED_RUN = re.compile(r"\+\+(.*?)\+\+", re.S)


def _runs(text: str) -> set[tuple[str, ...]]:
    w = re.findall(r"[a-z0-9]+", text.lower())
    return {tuple(w[i : i + 4]) for i in range(len(w) - 3)}


def _amended_text(con: sqlite3.Connection, act_id: int, act_section: str | None, sec: str) -> str | None:
    """The section as an act amends it, marks kept: from its own heading line in the act's unit to the next section's
    heading, the next unit or the Governor's approval."""
    row = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number IS ?", (act_id, act_section)).fetchone()
    if not row or not row[0]:
        return None
    text = unz(row[0])
    m = re.search(rf"(?:^|\n)\s*{re.escape(sec)}\.\s", text)
    if not m:
        return None
    text = text[m.end() :]
    if end := _SECTION_END.search(text):
        text = text[: end.start()]
    return _ACT_RUNNING_HEAD.sub(" ", text)


def _new_wording(marked: str) -> str:
    return _ADDED_RUN.sub(r"\1", _STRUCK_RUN.sub(" ", marked))


def _old_wording(marked: str) -> str:
    """The text before the act, as the act prints it: struck words kept, added words (capitals, or underlined) left out."""
    return _INSERTED.sub(" ", _ADDED_RUN.sub(" ", _STRUCK_RUN.sub(r" \1 ", marked)))


def _body(con: sqlite3.Connection, version_id: int) -> str:
    return unz(con.execute("SELECT body_z FROM section_versions WHERE id = ?", (version_id,)).fetchone()[0])


def _late_evidence(con: sqlite3.Connection, sec: str, year: int, vid: int, captured: str, earlier, earlier_id) -> dict:
    """How much of the new wording of the act of ``year`` + 1 that amended ``sec`` by ``captured`` the snapshot holds:
    {"outcome": no_earlier_text | no_amended_text | measured, and for measured the act, new_runs, found}."""
    base: set = set()
    if earlier_id is not None:
        base |= _runs(_body(con, earlier_id))
    for aid, num in con.execute(
        "SELECT DISTINCT act_id, act_section FROM events WHERE section = ? AND year > ? AND year <= ? AND action = 'amend'",
        (sec, earlier if earlier is not None else year - 1, year),
    ).fetchall():
        if t := _amended_text(con, aid, num, sec):
            base |= _runs(_new_wording(t))
    if not base:
        return {"outcome": "no_earlier_text"}
    own = _runs(_body(con, vid))
    best: dict | None = None
    for aid, num in con.execute(
        "SELECT DISTINCT act_id, act_section FROM events WHERE section = ? AND year = ? AND action = 'amend'"
        " AND effective IS NOT NULL AND effective <= ? ORDER BY effective, act_id",
        (sec, year + 1, captured),
    ).fetchall():
        if not (t := _amended_text(con, aid, num, sec)):
            continue
        new = _runs(_new_wording(t)) - base - _runs(_old_wording(t))
        if len(new) < _REFILE_MIN_RUNS:
            continue
        found = len(new & own)
        if best is None or found / len(new) > best["found"] / best["new_runs"]:
            best = {"outcome": "measured", "act_id": aid, "new_runs": len(new), "found": found}
    return best or {"outcome": "no_amended_text"}


def _changed_between(con: sqlite3.Connection, sec: str, captured: str, next_ts: str | None) -> bool:
    """Whether a change to ``sec`` took effect after ``captured`` and by the next snapshot's capture (``next_ts``, a
    Wayback timestamp; none known counts as changed)."""
    if not next_ts or not re.fullmatch(r"\d{8}.*", next_ts):
        return True
    return bool(
        con.execute(
            "SELECT 1 FROM events WHERE section = ? AND action != 'mention' AND effective > ? AND effective <= ?",
            (sec, captured, f"{next_ts[:4]}-{next_ts[4:6]}-{next_ts[6:8]}"),
        ).fetchone()
    )


def refile_late_snapshots(con: sqlite3.Connection, snapshot: dict[str, dict], log) -> dict:
    """A Wayback capture is filed under compilation year Y by its date (before October counts as the year before,
    azlex.sessions.compilation_year_from_capture), but one captured after the next regular session's general effective
    date may already hold year Y+1's text: 13-3112's 2010 snapshot, captured 2011-07-29, carries Laws 2011 ch. 85.
    Where an act of Y+1 in effect by the capture amended the section and the snapshot holds at least 30% of that act's
    new four-word runs (its amended text's, less the earlier text's: the newest snapshot before Y, the amended text of
    each act in between, and the act's own old wording; the volume's running heads left out of the act's), the
    snapshot is Y+1's. It is dropped from Y only when Y+1 has its own version 1 and no change to the section took
    effect between the two captures; it moves to Y+1 as its version 1 when Y+1 has none (only a later version, as
    42-5159's 2013 had only 42-5159.v2.md, "Eff. 1/1/15"); and it is kept, with the caution, when a change took effect
    in between (28-1381's 2015 capture holds Laws 2016 ch. 339's text, "Eff. until 1/1/17"; 2016's snapshot, captured
    after, is ch. 57's of 1/1/17). The capture date alone never moves one (1998-2001 captures are mostly filed
    right: azleg.gov updated late then); a suspect without that evidence keeps the store's caution. Each move is
    recorded in refiled_snapshots, and what follows from the filing (the path, cites, coverage, the compilations'
    counts, the search index, ``snapshot``'s years for the sections table) is updated. Run after the effective dates
    are settled (separate_retroactive): an act counts only once in effect by the capture."""
    general = {
        r[0]: r[1]
        for r in con.execute(
            "SELECT year, general_effective_date FROM sessions WHERE session LIKE '%Regular%' ORDER BY slug DESC"
        )
    }
    folders = {r[0]: r[1] for r in con.execute("SELECT year, path FROM compilations")}
    held: dict[str, dict[int, list]] = collections.defaultdict(dict)
    for vid, sec, year, path, title, version, ts in con.execute(
        "SELECT id, section, compilation_year, path, title, version, wayback_timestamp FROM section_versions"
        " ORDER BY compilation_year, version"
    ):
        held[sec].setdefault(year, []).append((vid, path, title, version, ts))
    suspects = []
    for vid, sec, year, ts in con.execute(
        "SELECT id, section, compilation_year, wayback_timestamp FROM section_versions"
        " WHERE source = 'wayback' AND version = 1 AND wayback_timestamp GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]*'"
    ):
        captured = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"
        if captured >= (general.get(year + 1) or f"{year + 1}-09-15"):  # the store's rule (store._general_effective)
            suspects.append((year, sec, vid, ts, captured))
    stats = collections.Counter()
    changed: set[str] = set()
    for year, sec, vid, ts, captured in sorted(suspects, reverse=True):  # latest first: a year left free takes the one before
        if not con.execute(
            "SELECT 1 FROM events WHERE section = ? AND year = ? AND action != 'mention' AND effective IS NOT NULL"
            " AND effective <= ?",
            (sec, year + 1, captured),
        ).fetchone():
            continue
        stats["suspects"] += 1
        earlier = max((y for y in held[sec] if y < year), default=None)
        ev = _late_evidence(con, sec, year, vid, captured, earlier, held[sec][earlier][0][0] if earlier is not None else None)
        if ev["outcome"] != "measured":
            stats[ev["outcome"]] += 1
            continue
        if ev["found"] / ev["new_runs"] < _REFILE_SHARE:
            stats["own_year_text"] += 1
            continue
        to = year + 1
        rows = held[sec][year]
        ids = [v[0] for v in rows]
        marks = ",".join("?" * len(ids))
        moved: list[tuple[int, str]] = []
        first = next((v for v in held[sec].get(to, ()) if v[3] == 1), None)  # Y+1's own version 1
        if first is not None and _changed_between(con, sec, captured, first[4]):
            # a change took effect between the two captures (28-1381: Laws 2016 ch. 339's text, "Eff. until 1/1/17",
            # captured before ch. 57 took effect on 1/1/17; 2016's snapshot is ch. 57's): two versions, both kept
            stats["next_differs"] += 1
            continue
        if first is not None:
            action = "dropped"
            same = con.execute(
                "SELECT a.sha256 IS NOT NULL AND a.sha256 = b.sha256 FROM section_versions a, section_versions b"
                " WHERE a.id = ? AND b.id = ?",
                (vid, first[0]),
            ).fetchone()[0]
        else:  # none, or only a later version (42-5159's 2013: 42-5159.v2.md, "Eff. 1/1/15"): this one is its version 1
            action, same = "moved", None
            prefix = f"{folders.get(year)}/"
            if to in folders and all(v[1].startswith(prefix) for v in rows):
                moved = [(v[0], f"{folders[to]}/{v[1][len(prefix) :]}") for v in rows]
            if (
                not moved
                or con.execute(f"SELECT 1 FROM section_versions WHERE path IN ({marks})", [p for _, p in moved]).fetchone()
            ):
                stats["declined"] += 1  # no compilation of the next year, or its folder already holds the file
                continue
        a = con.execute("SELECT year, session_slug, chapter FROM acts WHERE id = ?", (ev["act_id"],)).fetchone()
        special = re.match(r"\d+\w\w-legislature-(\d+\w\w)-special-session", a[1] or "")
        act = f"Laws {a[0]}{f', {special.group(1)} S.S.' if special else ''}, ch. {a[2]}"  # "Laws 1987, 3rd S.S., ch. 1"
        con.execute(
            "INSERT INTO refiled_snapshots (section, from_year, to_year, action, versions, file, wayback_timestamp, act_id,"
            " act, earlier_year, new_runs, found, identical_to_next) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sec, year, to, action, len(rows), rows[0][1], ts, ev["act_id"], act, earlier, ev["new_runs"], ev["found"],
             None if same is None else int(bool(same))),
        )  # fmt: skip
        title = rows[0][2]
        con.execute(
            "UPDATE coverage SET archived = archived - 1 WHERE compilation_year = ? AND title = ? AND archived > 0", (year, title)
        )
        con.execute("UPDATE compilations SET section_files = section_files - ? WHERE year = ?", (len(rows), year))
        if action == "dropped":
            con.execute(f"DELETE FROM cites WHERE kind = 'section_version' AND source_id IN ({marks})", ids)
            con.execute(f"DELETE FROM section_versions WHERE id IN ({marks})", ids)
        else:
            con.executemany(
                "UPDATE section_versions SET compilation_year = ?, path = ? WHERE id = ?", [(to, p, i) for i, p in moved]
            )
            con.execute(f"UPDATE cites SET year = ? WHERE kind = 'section_version' AND source_id IN ({marks})", [to, *ids])
            con.execute(
                "UPDATE coverage SET archived = MIN(archived + 1, COALESCE(listed, archived + 1))"
                " WHERE compilation_year = ? AND title = ?",
                (to, title),
            )
            con.execute("UPDATE compilations SET section_files = section_files + ? WHERE year = ?", (len(rows), to))
            kept = held[sec].get(to, [])
            held[sec][to] = sorted([(i, p, title, v[3], v[4]) for (i, p), v in zip(moved, rows)] + kept, key=lambda v: v[3])
        stats[action] += 1
        del held[sec][year]
        if sec in snapshot:
            snapshot[sec]["years"] = set(held[sec])
        changed.add(sec)
    for sec in sorted(changed):  # the search index holds each section's newest text: higher year, then version 1
        con.execute("DELETE FROM fts_sections WHERE section = ?", (sec,))
        row = con.execute(
            "SELECT compilation_year, heading, body_z FROM section_versions WHERE section = ?"
            " ORDER BY compilation_year DESC, version LIMIT 1",
            (sec,),
        ).fetchone()
        if row:
            con.execute(
                "INSERT INTO fts_sections (section, compilation_year, heading, body) VALUES (?,?,?,?)",
                (sec, row[0], row[1] or "", unz(row[2])),
            )
    log(
        f"late snapshots: {stats['suspects']} captured after a change of the next session took effect; {stats['moved']} "
        f"moved to the next year, {stats['dropped']} dropped (the next year has its own), {stats['own_year_text']} hold "
        f"their own year's text, {stats['next_differs']} kept (a change took effect before the next year's capture), "
        f"{stats['no_earlier_text'] + stats['no_amended_text']} without text to compare, {stats['declined']} declined"
    )
    return dict(stats)


_COUNCIL_BASIS = "listed by Legislative Council's Table of Sections Affected"
_MONTHS: str = "January|February|March|April|May|June|July|August|September|October|November|December"


def council_effective(effective: str | None) -> tuple[str | None, str | None]:
    """Council's effective column as (eff_kind, eff_date): a date ("7/1/16", "E (5/29/14)") is stated, "(RET)"
    retroactive and "COND" or "C" conditional; "G" (the general effective date) and a bare "E" add nothing to what
    the act's own effective date says."""
    e = (effective or "").strip()
    if m := re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\b", e):
        y = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        return "stated", f"{y:04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    if "RET" in e:
        return "retroactive", None
    if re.match(r"^(?:COND|C)\b", e):
        return "conditional", None
    return None, None


def _acts_by_session_chapter(con: sqlite3.Connection) -> dict[tuple, int]:
    """(year, "regular" | "special-N", chapter) -> the act's id, as session-law citations name an act."""
    by: dict[tuple, int] = {}
    for aid, year, slug, chapter in con.execute(
        "SELECT id, year, session_slug, chapter FROM acts WHERE kind = 'act' AND chapter IS NOT NULL ORDER BY id"
    ):
        m = re.search(r"-(\d+)(?:st|nd|rd|th)-special-session", slug)
        session = f"special-{m.group(1)}" if m else "regular" if "regular-session" in slug else None
        if session:
            by.setdefault((year, session, str(chapter).lstrip("0")), aid)
    return by


def _quotes_section(con: sqlite3.Connection, aid: int, section: str, cache: dict) -> bool:
    """An amending act's own text prints the section a later act cites ("Sec. 23, Chap. 97, Session Laws of 1931" is
    the § 23 of the 1929 code that 1931 ch. 97 printed as amended): the act's units quote "Sec. 23." at a line's start."""
    if aid not in cache:
        heads = set()
        for (b,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ?", (aid,)):
            if b:
                heads.update(re.findall(r"(?m)^\W{0,3}Sec(?:tion|\.)\s*(\d+[a-z]?)\.", zlib.decompress(b).decode()))
        cache[aid] = heads
    return section in cache[aid]


def link_session_laws(con: sqlite3.Connection, log) -> dict:
    """The earlier session law each "Laws 2000, chapter 404, section 12 is amended" change names: the act of that year,
    session and chapter (``target_act_id``). A change whose act is found, and whose section that act has (or that names
    no section), becomes high confidence; one that is not found keeps its reading at low confidence."""
    acts_by = _acts_by_session_chapter(con)
    units = {(a, n) for a, n in con.execute("SELECT act_id, number FROM act_units WHERE number IS NOT NULL")}
    quoted: dict = {}
    stats = {"changes": 0, "act_found": 0, "section_found": 0}
    for rid, year, session, chapter, section in con.execute(
        "SELECT id, target_year, target_session, target_chapter, target_section FROM act_sections"
        " WHERE target_kind = 'session_law' AND target_year IS NOT NULL"
    ).fetchall():
        stats["changes"] += 1
        aid = acts_by.get((year, session, str(chapter).lstrip("0")))
        if not aid:
            continue
        stats["act_found"] += 1
        found = section is None or (aid, section) in units or _quotes_section(con, aid, section, quoted)
        stats["section_found"] += bool(section is not None and found)
        con.execute(
            "UPDATE act_sections SET target_act_id = ?, confidence = ? WHERE id = ?", (aid, "high" if found else "low", rid)
        )
    log(
        f"session-law changes: {stats['changes']}, the law found for {stats['act_found']}, its section for "
        f"{stats['section_found']}"
    )
    return stats


_AFFECTED_BASIS = "listed by Legislative Council's Affected Session Laws"


_LATE_BASES = (f"%{_COUNCIL_BASIS}; not read from the act's text%", "%review row %")


def date_late_rows(con: sqlite3.Connection, log) -> dict:
    """A change added after the act's dates were read (one Council's table adds, one a review row adds, read by machines
    or by a reviewer), which no clause dated, takes the date the act's own clauses give it, read together with the act's
    rows (``reviewed._clause_date``), where the act already gives that date to the same statute in another row, or to
    another row of the same act section ("Sections 3-3491, ... as renumbered and amended by this act, are effective from
    and after June 30, 2016", 2016 ch. 232 sec. 59 D: the renumberings Council lists in sec. 24, whose amendments in
    secs. 25-29 the parser dated). The witness is a row the act's text gave, not another late one. Otherwise it keeps
    the act's date. The note names the clause's unit ("effective date from sec. 59 of this act")."""
    from azlex_tools.session_laws import reviewed

    stats = {"read": 0, "dated": 0, "no_witness": 0}
    late = " OR ".join("COALESCE(basis, '') LIKE ?" for _ in _LATE_BASES)
    added = con.execute(
        "SELECT id, act_id, COALESCE(act_section, ''), action, section, new_number, eff_kind, basis FROM act_sections"
        f" WHERE target_kind = 'ars' AND action <> 'mention' AND ({late}) AND (eff_date IS NULL OR eff_date = '')"
        " AND applies_from IS NULL AND (eff_kind IS NULL OR eff_kind IN ('', 'retroactive'))",
        _LATE_BASES,
    ).fetchall()
    not_late = " AND ".join("COALESCE(basis, '') NOT LIKE ?" for _ in _LATE_BASES)
    for sid, aid, unit, action, section, new_number, kind, basis in added:
        stats["read"] += 1
        cd = reviewed._clause_date(con, aid, unit, action, section, new_number, row_id=sid)
        if not cd or not cd["eff_date"] or (kind and cd["eff_kind"] != kind):
            continue
        witness = con.execute(
            f"SELECT 1 FROM act_sections WHERE act_id = ? AND id <> ? AND target_kind = 'ars' AND {not_late}"
            " AND eff_kind = ? AND eff_date = ? AND (section IN (?, ?) OR COALESCE(act_section, '') = ?) LIMIT 1",
            (aid, sid, *_LATE_BASES, cd["eff_kind"], cd["eff_date"], section, new_number or section, unit),
        ).fetchone()
        if not witness:
            stats["no_witness"] += 1
            continue
        clause = cd["eff_clause"] or ""
        number = next(
            (
                n
                for n, k, b in con.execute(
                    "SELECT number, kind, body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL ORDER BY id", (aid,)
                )
                if clause and clause[:60] in re.sub(r"\s+", " ", unz(b))
            ),
            None,
        )
        own = [n for n in (cd["note"] or "").split("; ") if n.startswith("effective date ")]
        note = (
            own[0]
            if own
            else f"effective date from sec. {number} of this act"
            if number
            else "effective date from the act's clause"
        )
        con.execute(
            "UPDATE act_sections SET eff_kind = ?, eff_date = ?, eff_clause = ?, eff_uncertain = ?, basis = ? WHERE id = ?",
            (cd["eff_kind"], cd["eff_date"], clause, cd["eff_uncertain"], f"{basis}; {note}", sid),
        )
        stats["dated"] += 1
    log(
        f"late-added rows dated by the act's clause: {stats['dated']} of {stats['read']} ({stats['no_witness']} without a"
        " row of the act's text giving that date)"
    )
    return stats


def reconcile_session_laws(con: sqlite3.Connection, root: Path, log) -> dict:
    """Checks the session-law changes against Council's Affected Session Laws (``affected_laws``): a change Council
    lists becomes high confidence; one Council lists and the act's text did not give is added, its basis saying so and
    its act section unknown. A change Council does not list is kept as read."""
    from azlex_tools.session_laws import affected_laws

    path = root / affected_laws.OUT_NAME
    stats = {"rows": 0, "matched": 0, "added": 0, "no_act": 0}
    if not path.exists():
        return stats
    by = _acts_by_session_chapter(con)
    for r in affected_laws.load(path):
        stats["rows"] += 1
        aid = by.get((r["year"], r["session"], r["chapter"]))
        if not aid:
            stats["no_act"] += 1
            continue
        target = by.get((r["target_year"], r["target_session"], r["target_chapter"]))
        have = con.execute(
            "SELECT id FROM act_sections WHERE act_id = ? AND target_kind = 'session_law' AND target_year = ?"
            " AND target_session = ? AND target_chapter = ? AND target_section IS ?",
            (aid, r["target_year"], r["target_session"], r["target_chapter"], r["target_section"]),
        ).fetchall()
        if have:
            stats["matched"] += 1
            con.executemany(
                "UPDATE act_sections SET confidence = 'high', target_act_id = COALESCE(target_act_id, ?) WHERE id = ?",
                [(target, h[0]) for h in have],
            )
            continue
        action = {"amended": "amend", "repealed": "repeal", "added": "add"}.get(r["action"], r["action"])
        label = (
            f"Laws {r['target_year']}"
            + (f", {r['target_session'].replace('special-', 'special session ')}" if r["target_session"] != "regular" else "")
            + f", chapter {r['target_chapter']}"
            + (f", section {r['target_section']}" if r["target_section"] else "")
        )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, basis, target_kind, confidence, target_year,"
            " target_session, target_chapter, target_section, target_act_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                aid,
                None,
                action,
                f"{label} {r['action']}: {_AFFECTED_BASIS}; not read from the act's text"
                + (f" {r['note']}" if r.get("note") else ""),
                "session_law",
                "high",
                r["target_year"],
                r["target_session"],
                r["target_chapter"],
                r["target_section"],
                target,
            ),
        )
        stats["added"] += 1
    log(f"affected session laws: {stats}")
    return stats


_COUNCIL_VERSION_BASIS = "effective date from Legislative Council's Table of Sections Affected, matched to this version"
_COUNCIL_NOTE = re.compile(r"\bL(\d{2}),\s*(?:(\d)SS,\s*)?ch\.?\s*(\d+),\s*secs?\.?\s*(\d+)", re.I)
# a version amending the act's own earlier one ("Section 11-952 ..., as amended by section 2 of this act, is amended to
# read", 2005 ch. 273 sec. 3): the later, delayed version
_OWN_VERSION = re.compile(r"\bas\s+amended\s+by\s+(?:section\s+\d+\s+of\s+)?this\s+act\b", re.I)
_ORDINAL_SS = {"1": "first", "2": "second", "3": "third", "4": "fourth", "5": "fifth", "6": "sixth", "7": "seventh"}


def _council_version_key(note: str, year: int, chapter: str) -> tuple[str, re.Pattern] | None:
    """What a Council note names, as a pattern for the row's amending words: "(L02, ch 161, sec 4)" is "Laws 2002,
    chapter 161, section 4"; one naming the act itself ("(L11, ch 281, sec 1)" in 2011 ch. 281) is "section 1 of this
    act"."""
    m = _COUNCIL_NOTE.search(note or "")
    if not m:
        return None
    y, ss, ch, sec = 2000 + int(m.group(1)), m.group(2), m.group(3), m.group(4)
    if y == year and ch == str(chapter).lstrip("0") and not ss:
        # (or "as amended by this act" alone: 2011 ch. 281 sec. 50 amends 3-108 "as amended by this act", sec. 1's)
        return ("this act", re.compile(rf"\bas\s+(?:amended|added)\s+by\s+(?:section\s+{sec}\s+of\s+)?this\s+act\b", re.I))
    special = rf"{_ORDINAL_SS.get(ss, ss)}\s+special\s+session,\s*" if ss else r"(?:regular\s+session,\s*)?"
    return ("law", re.compile(rf"\bLaws\s+{y},\s*{special}chapter\s+{ch},\s*section\s+{sec}\b", re.I))


def _amending_words(con: sqlite3.Connection, act_id: int, act_section: str | None, basis: str | None) -> str:
    """A row's basis and its unit's opening words: what it amends ("as amended by Laws 2007, chapter 292, section 13")."""
    body = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, act_section)).fetchone()
    head = re.sub(r"\s+", " ", unz(body[0]))[:400] if body and body[0] else ""
    return f"{basis or ''} {head}"


def council_version_dates(con: sqlite3.Connection, log) -> dict:
    """A statute an act amends in more than one version (the current one, and one with a delayed date), each listed by
    Legislative Council with its own effective value: each of the index's rows takes Council's value for its version,
    matched positively, by Council's note against the row's amending words ("(L02, ch 161, sec 4)": "as amended by
    Laws 2002, chapter 161, section 4"; "(L11, ch 281, sec 1)": "as amended by section 1 of this act") or, where the
    actions differ, by action (2008 ch. 290: amend, repeal, add). "G" is the session's general effective date. Only
    where every one of Council's rows matches exactly one of the index's, and the index holds as many; never a row a
    person reviewed. Returns counts; the pairs left unmatched are logged."""
    stats = {"pairs": 0, "matched": 0, "rows_changed": 0, "unmatched": 0}
    groups: dict[tuple[int, str], list] = {}
    for cid, act_id, section, action, effective, note, asec in con.execute(
        "SELECT id, act_id, section, action, effective, note, act_section FROM council_sections WHERE act_id IS NOT NULL"
        " AND section GLOB '[0-9]*-*' ORDER BY id"
    ):
        groups.setdefault((act_id, section), []).append((cid, action, (effective or "").strip(), note or "", asec))
    unmatched = []
    for (act_id, section), rows in groups.items():
        # only "G" and plain dates ("7/1/06"): an emergency, a retroactive or a conditional row is left to the rest
        if len(rows) < 2 or not all(re.fullmatch(r"G|\d{1,2}/\d{1,2}/\d{2,4}", e) for _, _, e, _, _ in rows):
            continue
        if len({e for _, _, e, _, _ in rows}) < 2:
            continue
        stats["pairs"] += 1
        year, chapter, ged = con.execute(
            "SELECT a.year, a.chapter, s.general_effective_date FROM acts a JOIN sessions s ON s.slug = a.session_slug"
            " WHERE a.id = ?",
            (act_id,),
        ).fetchone()
        mine = con.execute(
            "SELECT id, action, act_section, basis, eff_kind, eff_date FROM act_sections WHERE act_id = ? AND section = ?"
            " AND action <> 'mention' ORDER BY id",
            (act_id, section),
        ).fetchall()
        if len(mine) != len(rows):
            unmatched.append((act_id, section, "the index holds a different number of rows"))
            continue

        def words(r) -> str:
            body = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, r[2])).fetchone()
            head = re.sub(r"\s+", " ", unz(body[0]))[:400] if body and body[0] else ""
            return f"{r[3] or ''} {head}"

        pairing: dict[int, tuple] = {}
        # two versions, the general one and a dated one, where exactly one of the act's two rows amends the act's own
        # earlier version: that row is the dated one (2005 ch. 273 11-952; 2011 ch. 281's secs. 50-98)
        own = [r for r in mine if _OWN_VERSION.search(words(r))]
        two = (
            len(rows) == 2 and len(mine) == 2 and sorted(re.fullmatch("G", e) is None for _, _, e, _, _ in rows) == [False, True]
        )
        for cid, action, effective, note, asec in rows:
            key = _council_version_key(note, year, chapter)
            if asec:  # Council names the act section
                cands = [r for r in mine if r[2] == str(asec)]
            elif key:
                cands = [r for r in mine if key[1].search(words(r))]
            elif len({a for _, a, _, _, _ in rows}) == len(rows):
                cands = [r for r in mine if r[1] == action]
            elif two and len(own) == 1:
                cands = own if effective != "G" else [r for r in mine if r is not own[0]]
            else:
                cands = []
            if len(cands) != 1 or cands[0][0] in {p[0] for p in pairing.values()}:
                break
            pairing[cid] = (cands[0][0], effective, cands[0])
        if len(pairing) != len(rows):
            unmatched.append((act_id, section, "a version not matched to exactly one row"))
            continue
        stats["matched"] += 1
        for cid, (sid, effective, r) in pairing.items():
            if (r[3] or "").startswith(("reviewed against the page", "read by machines", "settled by")):
                continue
            kind, day = ("general", ged) if re.match(r"^G\b", effective) else council_effective(effective)
            if (r[4], r[5]) == (kind, day):
                continue
            con.execute(
                "UPDATE act_sections SET eff_kind = ?, eff_date = ?, eff_clause = ?, eff_uncertain = 0, basis = ? WHERE id = ?",
                (
                    kind,
                    day,
                    f"Legislative Council's Table of Sections Affected: {effective}",
                    f"{r[3] + '; ' if r[3] else ''}{_COUNCIL_VERSION_BASIS}",
                    sid,
                ),
            )
            con.execute("UPDATE council_sections SET matched = 'version date' WHERE id = ?", (cid,))
            stats["rows_changed"] += 1
    stats["unmatched"] = len(unmatched)
    for act_id, section, why in unmatched:
        log(f"  council version dates: act {act_id} {section}: {why}")
    log(f"council version dates: {stats}")
    return stats


def reconcile_with_council(con: sqlite3.Connection, root: Path, log) -> dict:
    """Check the act parser against Legislative Council's Table of Sections Affected (``sections-affected.md``,
    ``azlex_tools.session_laws.tosa``; 2005 on). For each of Council's rows, in the act of its chapter:

    - the index has the section: a low-confidence reading becomes high, a title-only mention takes Council's action;
    - the index reads another number for the same act section, a single edit from Council's: Council's number;
    - neither: the change is added, its basis saying it is Council's and not read from the act's text.

    ``council_sections.matched`` records which; a change Council does not list is left as read and counted."""
    stats = {"rows": 0, "matched": 0, "promoted": 0, "corrected": 0, "added": 0, "no_act": 0, "not_listed": 0}
    sessions_with = set()
    for path in sorted(root.glob("*/*/" + tosa.OUT_NAME)):
        slug, year = path.parent.name, int(path.parent.parent.name)
        sessions_with.add(slug)
        for r in tosa.load_session(path):
            con.execute(
                "INSERT INTO council_sections (session_slug, year, section, action, chapter, act_section, effective,"
                " note, page) VALUES (?,?,?,?,?,?,?,?,?)",
                (slug, year, r["section"], r["action"], r["chapter"], r["act_section"], r["effective"], r["note"], r["page"]),
            )
    con.execute(
        "UPDATE council_sections SET act_id = (SELECT a.id FROM acts a WHERE a.session_slug = council_sections.session_slug"
        " AND a.chapter = council_sections.chapter AND a.kind = 'act')"
    )
    rows = con.execute(
        "SELECT id, section, action, act_section, note, act_id, effective, page FROM council_sections"
        " WHERE section GLOB '[0-9]*-*'"
    ).fetchall()
    pending = []
    # Council lists a transfer under both numbers: the old with "(to 3-3601)", the new with "(from 32-2301)" (or
    # "from 8-368", "(from 13-604.01 (L08, ch 219, sec 1))"); the "from" row carries it, and a "to" row stands for it
    # only when its session has no "from" row for the pair
    _from = re.compile(r"\(?from\s+(\d{1,2}-[\d.]+[A-Z]?)\b")
    listed_from = {
        (slug, sec, m.group(1))
        for slug, sec, note in con.execute("SELECT session_slug, section, note FROM council_sections WHERE action = 'transfer'")
        if (m := _from.search(note or ""))
    }
    slug_of = dict(con.execute("SELECT id, session_slug FROM council_sections"))
    for cid, section, action, act_section, note, act_id, effective, page in rows:
        eff_kind, eff_date = council_effective(effective)
        clause = f"Legislative Council's Table of Sections Affected: {effective}" if eff_kind else None
        stats["rows"] += 1
        if act_id is None:
            stats["no_act"] += 1
            con.execute("UPDATE council_sections SET matched = 'no act' WHERE id = ?", (cid,))
            continue
        to = re.search(r"\((?:to|as)\s+(\d{1,2}-[\d.]+[A-Z]?)\)|Renumbered as\s+(\d{1,2}-[\d.]+[A-Z]?)", note or "")
        frm = _from.search(note or "")
        if action == "transfer" and frm:  # Council lists the new number: "3-3601 (from 32-2301) T"
            section, new = frm.group(1), section
        elif action == "transfer" and to and (slug_of[cid], to.group(1), section) in listed_from:
            stats["transfer_other_half"] = stats.get("transfer_other_half", 0) + 1
            con.execute("UPDATE council_sections SET matched = 'transfer listed under its new number' WHERE id = ?", (cid,))
            continue
        elif action == "transfer" and to:  # "41-151.24 (to 41-1307)" with no row for 41-1307 (2022 ch. 211)
            new = to.group(1)
        elif action == "transfer":
            stats["transfer_unpaired"] = stats.get("transfer_unpaired", 0) + 1  # the new number without the old
            con.execute("UPDATE council_sections SET matched = 'transfer without its former number' WHERE id = ?", (cid,))
            continue
        elif (
            action == "renumber"
            and frm
            and con.execute(
                "SELECT 1 FROM council_sections WHERE act_id = ? AND section = ? AND action = 'renumber' AND note LIKE ?",
                (act_id, frm.group(1), f"%to {section})%"),
            ).fetchone()
        ):
            # "43-932 # (from 43-934)" beside "43-934 # (to 43-932)" (2018 ch. 104 sec. 28): one renumbering, which the
            # "to" row carries; this one had been added as a renumbering of 43-932 to nothing
            stats["renumber_other_half"] = stats.get("renumber_other_half", 0) + 1
            con.execute("UPDATE council_sections SET matched = 'renumber listed under its former number' WHERE id = ?", (cid,))
            continue
        else:
            new = to.group(1) if to and action in ("renumber", "transfer") else None
        kind = "renumber" if action in ("renumber", "transfer") else action
        council_no = re.search(r"Renumbered as\s+(\d{1,2}-[\d.]+[A-Z]?)", note or "") if kind == "add" else None
        if council_no:  # two acts added one number and Council renumbered this act's (A.R.S. 41-1304.02)
            enacted, final = section, council_no.group(1)
            why = f"added as {enacted}; Legislative Council renumbered it {final} ({_COUNCIL_BASIS})"
            old = con.execute(
                "SELECT id, basis FROM act_sections WHERE act_id = ? AND section = ? AND action = 'add'", (act_id, enacted)
            ).fetchone()
            if old and not con.execute("SELECT 1 FROM act_sections WHERE act_id = ? AND section = ?", (act_id, final)).fetchone():
                con.execute(
                    "UPDATE act_sections SET section = ?, confidence = 'high', basis = ? WHERE id = ?",
                    (final, f"{old[1] + '; ' if old[1] else ''}{why}", old[0]),
                )
                stats["renumbered_by_council"] = stats.get("renumbered_by_council", 0) + 1
                con.execute("UPDATE council_sections SET matched = 'renumbered by Council' WHERE id = ?", (cid,))
                continue
            section = final  # the act's add is filed under the number the section has
        # the act's row of Council's action, and in Council's own act section, first: an act that adds a section in one
        # and repeals it in another (2022 ch. 387: sec. 7 adds 43-1082, sec. 8 repeals it from and after 2043) has a row,
        # and a date, for each. A repeal is matched only by a repeal (or a mention), a renumbering only by a renumbering
        # (2015 ch. 253 sec. 47 renumbers 25-1341 to 25-1361, sec. 48 adds a new 25-1341), and an add or amendment only
        # by one that is not a repeal: Council's "repeal 10/1/18" of 2008 ch. 128's 15-1650.01 is not its add's date
        have = [
            h
            for h in con.execute(
                "SELECT id, action, confidence, basis, act_section FROM act_sections WHERE act_id = ? AND section = ?"
                " ORDER BY action <> ?, act_section IS NOT ?, action = 'mention'",
                (act_id, section, kind, str(act_section) if act_section is not None else None),
            ).fetchall()
            if h[1] == "mention" or (h[1] == kind if kind in ("repeal", "renumber") else h[1] != "repeal")
        ]
        if (
            act_section is None
            and len(have) > 1
            and (
                key := _council_version_key(
                    note, *con.execute("SELECT year, chapter FROM acts WHERE id = ?", (act_id,)).fetchone()
                )
            )
        ):
            # Council names no act section but the version ("(L07, ch 292, sec 13)"): the row amending that version, not
            # the first (2008 ch. 77: sec. 1 amends sec. 12's version, general; sec. 2 sec. 13's, conditional)
            by_version = [h for h in have if key[1].search(_amending_words(con, act_id, h[4], h[3]))]
            if len(by_version) == 1:
                have = by_version + [h for h in have if h is not by_version[0]]
        same_unit = have and (act_section is None or have[0][4] == str(act_section) or len(have) == 1)
        if have and eff_kind and same_unit:  # a date the act's own reading lacks, on the row Council's date is for
            n = con.execute(
                "UPDATE act_sections SET eff_kind = ?, eff_date = ?, eff_clause = ? WHERE id = ? AND eff_kind IS NULL",
                (eff_kind, eff_date, clause, have[0][0]),
            ).rowcount
            stats["dated"] = stats.get("dated", 0) + n
        if have:
            sid, act, conf, basis, _ = have[0]
            if act == "mention" and kind in ("amend", "add", "repeal", "renumber"):
                con.execute(
                    "UPDATE act_sections SET action = ?, new_number = COALESCE(new_number, ?), confidence = 'high',"
                    " basis = ? WHERE id = ?",
                    (kind, new, f"{basis + '; ' if basis else ''}{_COUNCIL_BASIS}", sid),
                )
                stats["promoted"] += 1
            elif conf != "high":
                con.execute(
                    "UPDATE act_sections SET confidence = 'high', basis = ? WHERE id = ?",
                    (f"{basis + '; ' if basis else ''}{_COUNCIL_BASIS}", sid),
                )
                stats["promoted"] += 1
            else:
                stats["matched"] += 1
            if act == "renumber" and new:
                con.execute("UPDATE act_sections SET new_number = COALESCE(new_number, ?) WHERE id = ?", (new, sid))
            con.execute("UPDATE council_sections SET matched = 'section' WHERE id = ?", (cid,))
            continue
        pending.append((cid, section, act_section, act_id, kind, new, eff_kind, eff_date, clause, note, page))

    # the rows the index lacks: first the misread numbers, each the act section's one reading a single edit from
    # Council's (or cut short: "14-101" for 14-10113), the least ambiguous first so two readings do not block each
    # other; then the rest are added
    def near(row):
        _, section, act_section, act_id = row[:4]
        if not act_section:
            return []
        listed = {r[0] for r in con.execute("SELECT section FROM council_sections WHERE act_id = ?", (act_id,))}
        digits = re.sub(r"\D", "", section)
        return [
            r
            for r in con.execute(
                "SELECT id, section, basis FROM act_sections WHERE act_id = ? AND act_section = ?"
                " AND action <> 'mention' AND section IS NOT NULL",
                (act_id, act_section),
            ).fetchall()
            if r[1] not in listed
            and _COUNCIL_BASIS not in (r[2] or "")
            and (
                acts._edit_le1(r[1], section)
                or (len(re.sub(r"\D", "", r[1])) >= 3 and digits.startswith(re.sub(r"\D", "", r[1])))
            )
        ]

    for row in sorted(pending, key=lambda r: len(near(r)) or 99):
        cid, section, act_section, act_id, kind, new, eff_kind, eff_date, clause, note, page = row
        if kind == "repeal" and _session_law_repeal(con, act_id, section, note):
            # "3-448 repeal (L11, ch 281, sec 64)": the act repeals the session law that was to change the section
            # (2012 ch. 248: "Laws 2011, chapter 281, sections 50 through 99 are repealed"), not the section
            con.execute("UPDATE council_sections SET matched = 'session law repeal' WHERE id = ?", (cid,))
            stats["session_law_repeal"] = stats.get("session_law_repeal", 0) + 1
            continue
        if kind == "repeal" and _scope_repeal_reaches(con, act_id, section):
            # the act repeals the chapter or article that holds the section (2022 ch. 330 sec. 3: "Title 36, chapter 16
            # ..., as added by this act, is repealed from and after December 31, 2026"): that repeal is the section's
            con.execute("UPDATE council_sections SET matched = 'scope repeal' WHERE id = ?", (cid,))
            stats["scope_repeal"] = stats.get("scope_repeal", 0) + 1
            continue
        candidates = near(row)
        if len(candidates) == 1 and _title_names(con, act_id, candidates[0][1]) and not _title_names(con, act_id, section):
            # the act's title names the number read and not Council's (2014 ch. 123: text and title 32-2523, Council
            # 35-2523, a number no compilation holds): the act stands
            con.execute("UPDATE council_sections SET matched = 'the act''s title names the number read' WHERE id = ?", (cid,))
            stats["kept_by_title"] = stats.get("kept_by_title", 0) + 1
            continue
        if len(candidates) == 1:
            sid, old, basis = candidates[0]
            con.execute(
                "UPDATE act_sections SET section = ?, confidence = 'high', basis = ?, eff_kind = COALESCE(eff_kind, ?),"
                " eff_date = COALESCE(eff_date, ?), eff_clause = COALESCE(eff_clause, ?) WHERE id = ?",
                (
                    section,
                    f"{basis + '; ' if basis else ''}read as {old}; {section} as {_COUNCIL_BASIS}",
                    eff_kind,
                    eff_date,
                    clause,
                    sid,
                ),
            )
            con.execute("UPDATE council_sections SET matched = 'corrected' WHERE id = ?", (cid,))
            stats["corrected"] += 1
            continue
        enacted = con.execute("SELECT section FROM council_sections WHERE id = ?", (cid,)).fetchone()[0]
        if page in (None, "") and not _act_prints(con, act_id, section, new, enacted):
            # a row the renumbering memo gave and the table lacks, whose number the act neither prints nor names in its
            # title (2011 ch. 357 sec. 63, a report section, "adding" 41-151 to 41-159): no change of this act
            con.execute("UPDATE council_sections SET matched = 'memo row the act does not print' WHERE id = ?", (cid,))
            stats["memo_unprinted"] = stats.get("memo_unprinted", 0) + 1
            continue
        if not eff_kind and act_section:  # Council gives no date: the act section's own "from and after" date, if any
            unit = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, act_section)).fetchone()
            text = re.sub(r"\s+", " ", unz(unit[0])) if unit and unit[0] else ""
            if m := re.search(r"\bfrom and after (" + _MONTHS + r") (\d{1,2}), (\d{4})", text):
                # the day after the one printed, the first in force, as Council's own dates give it
                day = acts.effective_day(m.group(0))
                eff_kind = "stated"
                eff_date = day.isoformat() if day else None
                clause = m.group(0)
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, new_number, basis, target_kind, confidence,"
            " eff_kind, eff_date, eff_clause, eff_uncertain) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                act_id,
                act_section,
                kind,
                section,
                new,
                f"{_COUNCIL_BASIS}; not read from the act's text",
                "ars",
                "high",
                eff_kind,
                eff_date,
                clause,
                1 if eff_kind == "conditional" else 0,  # Council's "C": on a condition, its day unknown
            ),
        )
        con.execute("UPDATE council_sections SET matched = 'added' WHERE id = ?", (cid,))
        stats["added"] += 1
    # a renumbering left to its "(to ...)" row that did not become one (that row read as the act's add of a new section
    # under the old number) is added from the "(from ...)" row, as Council gives both numbers
    for cid, act_id, act_section, section, note in con.execute(
        "SELECT id, act_id, act_section, section, note FROM council_sections WHERE matched = ?",
        ("renumber listed under its former number",),
    ).fetchall():
        m = _from.search(note or "")
        if not m:
            continue
        old = m.group(1)
        if con.execute(
            "SELECT 1 FROM act_sections WHERE act_id = ? AND action = 'renumber' AND (section = ? AND new_number = ?"
            " OR section IS NULL AND new_number = ?)",
            (act_id, old, section, section),
        ).fetchone():
            continue
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, new_number, basis, target_kind, confidence,"
            " eff_uncertain) VALUES (?, ?, 'renumber', ?, ?, ?, 'ars', 'high', 0)",
            (act_id, act_section, old, section, f"{_COUNCIL_BASIS}; not read from the act's text"),
        )
        con.execute("UPDATE council_sections SET matched = 'added' WHERE id = ?", (cid,))
        stats["renumber_from_half_added"] = stats.get("renumber_from_half_added", 0) + 1
    for k, n in _unlisted_beside_council(con, sessions_with, log).items():
        stats[k] = n
    stats["not_listed"] = (
        con.execute(
            "SELECT COUNT(*) FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE a.session_slug IN (%s) AND a.kind = 'act'"
            " AND s.action IN ('amend', 'add', 'repeal', 'renumber') AND s.section IS NOT NULL AND NOT EXISTS (SELECT 1 FROM"
            " council_sections c WHERE c.act_id = s.act_id AND (c.section = s.section OR c.note LIKE '%%' || s.section || '%%'))"
            % ",".join("?" * len(sessions_with)),
            sorted(sessions_with),
        ).fetchone()[0]
        if sessions_with
        else 0
    )
    log(f"council: {stats}")
    return stats


_UNLISTED_NOTE = "Legislative Council lists {listed} for this act section, not {section}"


def _unlisted_beside_council(con: sqlite3.Connection, sessions: set[str], log, threshold: float = 0.85) -> dict:
    """A change Council does not list, in an act section where Council lists the same action for other numbers, is a
    misreading when its number is:

    - one edit from, or cut short of, a listed number the act section already has (Laws 2023, ch. 160, sec. 1: "41-3023.0"
      beside 41-3023.01 ... 41-3023.08; 2020 ch. 84 sec. 5: "10-2" beside 10-2121; 2019 ch. 79 sec. 9: 41-3936 beside
      41-3956): the duplicate is deleted;
    - unknown to every compilation of a title the compilations cover (2017 ch. 315 sec. 7: 28-6338 beside 28-6356 to
      28-6358): made a low-confidence mention;
    - an add of a number a compilation held before the act, which the act section does not print as a heading (2021 ch. 117
      sec. 17 adds 28-9601 to 28-9608 and cites "section 28-5201" in their text): made a low-confidence mention.

    A row a human reviewer checked, or one Council's own rows put there, is left alone, as is any act section Council
    lists nothing for (Council omits real rows: the UCC's 47-2A and 47-4A sections in 2006 ch. 53, blend amendments)."""
    if not sessions:
        return {}
    eligible = {
        int(r[0])
        for r in con.execute(
            "SELECT title FROM coverage WHERE listed > 0 GROUP BY title HAVING MAX(1.0 * archived / listed) >= ?", (threshold,)
        )
    }
    first_held = dict(con.execute("SELECT section, MIN(compilation_year) FROM section_versions GROUP BY section"))
    council: dict[tuple[int, str, str], set[str]] = {}
    noted: dict[int, list[str]] = {}
    for act_id, section, action, act_section, note in con.execute(
        "SELECT act_id, section, action, act_section, note FROM council_sections WHERE act_id IS NOT NULL"
    ):
        kind = "renumber" if action in ("renumber", "transfer") else action
        noted.setdefault(act_id, []).append(f"{section} {note or ''}")
        if act_section not in (None, ""):
            council.setdefault((act_id, str(act_section), kind), set()).add(section)
    marks = ",".join("?" * len(sessions))
    rows = con.execute(
        "SELECT s.id, s.act_id, s.act_section, s.action, s.section, s.basis, a.year, a.chapter FROM act_sections s"
        f" JOIN acts a ON a.id = s.act_id WHERE a.session_slug IN ({marks}) AND a.kind = 'act'"
        " AND s.action IN ('amend', 'add', 'repeal', 'renumber') AND s.section IS NOT NULL AND COALESCE(s.act_section, '') <> ''",
        sorted(sessions),
    ).fetchall()
    by_unit: dict[tuple[int, str, str], list] = {}
    for r in rows:
        by_unit.setdefault((r[1], r[2], r[3]), []).append(r)
    # a Council row with no act section stands for the act section that has its number (2006 ch. 110: "25-320.02",
    # sec. 1); a row of the act with no act section (cited in the title only) stands beside every act section
    unplaced: dict[tuple[int, str], set[str]] = {}
    units_of: dict[tuple[int, str, str], set[str]] = {}
    for r in rows:
        units_of.setdefault((r[1], r[3], r[4]), set()).add(r[2])
    for act_id, section, action, act_section in con.execute(
        "SELECT act_id, section, action, act_section FROM council_sections WHERE act_id IS NOT NULL AND COALESCE(act_section, '') = ''"
    ):
        kind = "renumber" if action in ("renumber", "transfer") else action
        unplaced.setdefault((act_id, kind), set()).add(section)
        for unit in units_of.get((act_id, kind, section), ()):
            council.setdefault((act_id, unit, kind), set()).add(section)
    title_only: dict[tuple[int, str], set[str]] = {}
    for act_id, action, section in con.execute(
        "SELECT act_id, action, section FROM act_sections WHERE COALESCE(act_section, '') = '' AND section IS NOT NULL"
    ):
        title_only.setdefault((act_id, action), set()).add(section)

    def listed_by_council(act_id: int, section: str, basis: str | None) -> bool:
        return _COUNCIL_BASIS in (basis or "") or any(
            re.search(rf"(?<![\d.-]){re.escape(section)}(?![\d.]|-\d)", n) for n in noted.get(act_id, [])
        )

    stats = {"unlisted_deleted": 0, "unlisted_demoted": 0}
    for (act_id, unit, kind), group in by_unit.items():
        theirs = council.get((act_id, unit, kind))
        if not theirs:
            continue
        # the numbers Council lists here, and the rows of this act section that stand for them (a number Council
        # renumbered: 28-9601 filed as 28-9701)
        here = {r[4] for r in group if listed_by_council(act_id, r[4], r[5])} | theirs
        held = ({r[4] for r in group} | title_only.get((act_id, kind), set())) & (here | unplaced.get((act_id, kind), set()))
        for sid, _, _, action, section, basis, year, chapter in group:
            if section in here or listed_by_council(act_id, section, basis) or "human reviewer" in (basis or ""):
                continue
            if action in ("amend", "add") and _unit_heads(con, act_id, unit, section):
                continue  # the act section prints it as a heading: a change Council left out (2008 ch. 247's 14-10601)
            digits = re.sub(r"\D", "", section)
            twin = sorted(
                h
                for h in held
                if acts._edit_le1(section, h) or (len(digits) >= 3 and re.sub(r"\D", "", h).startswith(digits) and h != section)
            )
            note = _UNLISTED_NOTE.format(listed=", ".join(sorted(here)), section=section)
            title = section.split("-")[0]
            if twin:
                con.execute("DELETE FROM act_sections WHERE id = ?", (sid,))
                stats["unlisted_deleted"] += 1
                log(f"council: Laws {year}, ch. {chapter}, sec. {unit} {action} {section} deleted, a misreading of {twin[0]}")
                continue
            unknown = title.isdigit() and int(title) in eligible and section not in first_held
            cited = action == "add" and first_held.get(section) is not None and first_held[section] < year
            if unknown or cited:
                why = (
                    "unknown to every compilation"
                    if unknown
                    else f"a compilation held it before {year} and the act section prints it only as a citation"
                )
                con.execute(
                    "UPDATE act_sections SET action = 'mention', new_number = NULL, confidence = 'low', basis = ? WHERE id = ?",
                    (f"{basis + '; ' if basis else ''}read as {action}; {note}; {why}", sid),
                )
                stats["unlisted_demoted"] += 1
                log(f"council: Laws {year}, ch. {chapter}, sec. {unit} {action} {section} made a mention ({why})")
    return stats


def _unit_heads(con: sqlite3.Connection, act_id: int, unit: str, section: str) -> bool:
    """The act section prints ``section`` as a statute's heading ("28-9601. Definitions")."""
    row = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, unit)).fetchone()
    text = unz(row[0]) if row and row[0] else ""
    return bool(re.search(rf"^[\W_]{{0,3}}(?:§\s*)?{re.escape(section)}\.\s+[A-Z]", text, re.M))


def _act_prints(con: sqlite3.Connection, act_id: int, *numbers: str | None) -> bool:
    """A unit of the act, or its title, prints one of the A.R.S. ``numbers`` whole."""
    pats = [re.compile(rf"(?<![\d.-]){re.escape(n)}(?!\.?\d)") for n in numbers if n]
    title = con.execute("SELECT title_text FROM acts WHERE id = ?", (act_id,)).fetchone()
    texts = [title[0] if title and title[0] else ""] + [
        unz(b) for (b,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL", (act_id,))
    ]
    return any(p.search(t) for p in pats for t in texts)


def _title_names(con: sqlite3.Connection, act_id: int, number: str) -> bool:
    """The act's title names the A.R.S. number whole."""
    title = con.execute("SELECT title_text FROM acts WHERE id = ?", (act_id,)).fetchone()
    return bool(title and title[0]) and re.search(rf"(?<![\d.-]){re.escape(number)}(?!\.?\d)", title[0]) is not None


def recheck_council_matches(con: sqlite3.Connection, log) -> int:
    """Council's rows ``reconcile_with_council`` found in the index whose change a later step dropped (a reviewed row
    replaced the reading: 2006 ch. 67's 41-3006.16) are no longer matched: ``matched`` says so."""
    n = con.execute(
        "UPDATE council_sections SET matched = 'dropped after matching' WHERE matched IN ('section', 'corrected',"
        " 'added', 'renumbered by Council') AND act_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM act_sections s"
        " WHERE s.act_id = council_sections.act_id AND (s.section = council_sections.section"
        " OR s.new_number = council_sections.section OR council_sections.note LIKE '%' || s.section || '%'"
        " OR council_sections.note LIKE '%' || s.new_number || '%'))"
    ).rowcount
    log(f"council rows matched, then dropped by a later step: {n}")
    return n


def _session_law_repeal(con: sqlite3.Connection, act_id: int, section: str, note: str | None) -> bool:
    """Council's repeal of ``section`` is the act's repeal of a session law: the row's note names the law that changed
    the section ("(L11, ch 281, sec 64)", "(L11, ch 44, sec 1 & ch 281, sec 50)"), the act repeals a law of that
    chapter, and no unit of the act prints the section's number."""
    chapters = re.findall(r"\bch\.?\s*(\d+)", note or "") if re.search(r"\(L\d{2},", note or "") else []
    if not chapters:
        return False
    if not con.execute(
        "SELECT 1 FROM act_sections WHERE act_id = ? AND target_kind = 'session_law' AND action = 'repeal'"
        f" AND CAST(target_chapter AS TEXT) IN ({','.join('?' * len(chapters))})",
        (act_id, *chapters),
    ).fetchone():
        return False
    printed = re.compile(rf"(?<![\d.-]){re.escape(section)}(?!\.?\d)")
    return not any(
        printed.search(unz(b))
        for (b,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL", (act_id,))
    )


def _one_edit(a: str, b: str) -> bool:
    """Two section numbers one character apart (a character changed, added or dropped): an OCR misreading."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


# The restating acts whose restated repeals a second reading of every row confirmed: (year, session, chapter) as
# _acts_by_session_chapter keys them. 1968 4th S.S. ch. 3 (28-231 to 28-256, 41-196), 1978 ch. 201 (13-602, 13-603),
# 2006 ch. 387 (20-224.03).
_RESTATED_CHECKED = ((1968, "special-4", "3"), (1978, "regular", "201"), (2006, "regular", "387"))


def restated_repeals(con: sqlite3.Connection, log) -> dict:
    """The repeals of A.R.S. sections an act states by restating an earlier session-law section ("Laws 1968, chapter
    209, section 10 is amended to read: ... C. Sections 28-231 to 28-234 ... are repealed ..."), as the parser reads
    them with that law's citation (``target_*``). One the restated section already held, as a repeal of the section or
    of a chapter or article holding it, is dropped: that repeal is the law's, and the later act moved or kept its date.
    The rest are the act's own repeals; their citation is cleared, since they change the A.R.S., not the law.

    For now only the acts in ``_RESTATED_CHECKED`` are read, the ones a second reading of every row confirmed; the
    others' rows are dropped (``held_back``) until the drop rules are narrowed and the rest is read again."""
    by = _acts_by_session_chapter(con)
    checked = {by[k] for k in _RESTATED_CHECKED if k in by}
    key_of = {aid: k for k, aid in by.items()}
    stats = {
        "read": 0,
        "held_back": 0,
        "already_held": 0,
        "restated_again": 0,
        "cancelled": 0,
        "already_gone": 0,
        "law_repealed": 0,
        "kept": 0,
    }
    kept: dict[tuple, list[int]] = {}
    rows = con.execute(
        "SELECT id, section, scope_title, scope_chapter, scope_article, target_year, target_session, target_chapter,"
        " target_section FROM act_sections WHERE target_kind = 'ars' AND action = 'repeal' AND target_year IS NOT NULL"
    ).fetchall()
    # the numbers each restated section reads, so a near number the law holds is a misreading only when the text does
    # not name the law's number too (2012 ch. 343 restates 41-1511 and 41-1512 both)
    read: dict[tuple, set[str]] = {}
    for rid, sec, st, sc, sa, ty, ts, tc, tsec in rows:
        if sec:
            act_id, unit = con.execute("SELECT act_id, act_section FROM act_sections WHERE id = ?", (rid,)).fetchone()
            read.setdefault((act_id, unit, ty, ts, tc, tsec), set()).add(sec)
    for rid, sec, st, sc, sa, ty, ts, tc, tsec in rows:
        stats["read"] += 1
        if con.execute("SELECT act_id FROM act_sections WHERE id = ?", (rid,)).fetchone()[0] not in checked:
            con.execute("DELETE FROM act_sections WHERE id = ?", (rid,))
            stats["held_back"] += 1
            continue
        tid = by.get((ty, ts, str(tc).lstrip("0")))
        held = False
        if tid:
            # the law's repeals in the restated section (or in no section, where the index could not place them)
            scopes = con.execute(
                "SELECT section, scope_title, scope_chapter, scope_article FROM act_sections WHERE act_id = ?"
                " AND (act_section = ? OR act_section IS NULL) AND action = 'repeal' AND target_kind = 'ars'",
                (tid, str(tsec)),
            ).fetchall()
            if sec:
                act_id, unit = con.execute("SELECT act_id, act_section FROM act_sections WHERE id = ?", (rid,)).fetchone()
                siblings = read.get((act_id, unit, ty, ts, tc, tsec), set())
                named = {x[0] for x in scopes if x[0]}
                renumbered = {
                    n
                    for (n,) in con.execute(
                        f"SELECT new_number FROM events WHERE action = 'renumber' AND section IN ({','.join('?' * len(named))})",
                        sorted(named),
                    )
                } if named else set()  # fmt: skip
                # the law cited with its chapter misread ("Laws 1988, chapter 194, section 8" for 294, 1993 ch. 133):
                # a law of that year and section, its chapter one digit off, that repeals the section
                misread_law = any(
                    _one_edit(str(ch), str(tc))
                    for (ch,) in con.execute(
                        "SELECT a.chapter FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.section = ?"
                        " AND s.action = 'repeal' AND a.year = ? AND s.act_section = ? AND a.id <> ?",
                        (sec, ty, str(tsec), tid),
                    )
                )
                held = (
                    misread_law
                    or sec in named
                    or sec in renumbered  # "Section ~~38-962~~ 38-672": the repeal followed the section's new number
                    or any(_one_edit(sec, n) and n not in siblings for n in named)  # "48-1026" for the law's 43-1026
                    or any(x[0] is None and x[1] == sec.split("-")[0] for x in scopes)
                    and _scope_repeal_reaches(con, tid, sec)
                )
            else:
                # a chapter or article: held where the law repeals it, the chapter or title holding it, or anything in it
                # (1978 ch. 201 restates 1977 ch. 142's repeal of articles 32 to 36 as "articles 82; 38, 34 ...")
                from azlex_mcp.store import own_scopes

                held = any(
                    x[0] is None
                    and str(x[1]) == str(st)
                    and (x[2] is None or sc is None or str(x[2]) == str(sc) and (x[3] is None or sa is None or x[3] == sa))
                    for x in scopes
                ) or any(
                    x[0]
                    and x[0].split("-")[0] == str(st)
                    and (sc is None or any(o[1] == str(sc) for o in own_scopes(con, tid, x[0])))
                    for x in scopes
                )
        if held:
            con.execute("DELETE FROM act_sections WHERE id = ?", (rid,))
            stats["already_held"] += 1
        else:
            kept.setdefault((sec, st, sc, sa, ty, ts, tsec), []).append(rid)  # a misread chapter too
    for key, ids in list(kept.items()):
        sec, ty, ts, tsec = key[0], key[4], key[5], key[6]
        for rid in list(ids):
            # a later act repealed the restated law's section, or the restating act's own, before the date (before
            # anything, for an undated one): the repeal never took effect (1998 ch. 259 sec. 22 repeals 1988 ch. 294
            # sec. 8 as 1994 ch. 189 sec. 21 restated it; 1991 ch. 8 repeals 1989 ch. 280 sec. 6 as 1990 ch. 166 had)
            aid, unit, tc, date, act_eff = con.execute(
                "SELECT s.act_id, s.act_section, s.target_chapter, s.eff_date,"
                " COALESCE(a.effective_date, a.year || '-12-31') FROM act_sections s JOIN acts a ON a.id = s.act_id"
                " WHERE s.id = ?",
                (rid,),
            ).fetchone()
            own = key_of.get(aid)
            laws = [(ty, ts, tc, tsec)] + ([(own[0], own[1], own[2], unit)] if own and unit else [])
            if any(
                con.execute(
                    "SELECT 1 FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.target_kind = 'session_law'"
                    " AND s.action = 'repeal' AND s.target_year = ? AND s.target_session = ?"
                    " AND LTRIM(s.target_chapter, '0') = LTRIM(?, '0') AND s.target_section = ? AND a.id <> ?"
                    " AND COALESCE(a.effective_date, a.year || '-12-31') > ?"
                    " AND (? IS NULL OR COALESCE(a.effective_date, a.year || '-12-31') < ?)",
                    (y, s, str(c), str(n), aid, act_eff, date, date),
                ).fetchone()
                for y, s, c, n in laws
            ):
                con.execute("DELETE FROM act_sections WHERE id = ?", (rid,))
                stats["law_repealed"] += 1
                ids.remove(rid)
        if not sec or not ids:
            if not ids:
                del kept[key]
            continue
        for rid in list(ids):
            act_eff, date = con.execute(
                "SELECT COALESCE(a.effective_date, a.year || '-12-31'), s.eff_date FROM act_sections s JOIN acts a"
                " ON a.id = s.act_id WHERE s.id = ?",
                (rid,),
            ).fetchone()
            # a later act restating the same law section, in force before the date, that no longer prints the number
            # cancelled it (2016 ch. 372 restates 2009 ch. 96 sec. 17 without 41-1512, which 2012 ch. 343 had added)
            tc = con.execute("SELECT target_chapter FROM act_sections WHERE id = ?", (rid,)).fetchone()[0]
            later = [
                acts.strip_struck(unz(b))
                for b, eff in con.execute(
                    "SELECT u.body_z, COALESCE(a.effective_date, a.year || '-12-31') AS eff FROM act_sections s"
                    " JOIN acts a ON a.id = s.act_id JOIN act_units u ON u.act_id = a.id AND u.number = s.act_section"
                    " WHERE s.target_kind = 'session_law' AND s.action = 'amend' AND s.target_year = ?"
                    " AND s.target_session = ? AND s.target_chapter = ? AND s.target_section = ? AND u.body_z IS NOT NULL"
                    " ORDER BY eff",
                    (ty, ts, tc, tsec),
                )
                if act_eff < eff and (not date or eff < date)
            ]
            printed = re.compile(rf"(?<![\d.-]){re.escape(sec)}(?!\.?\d)")
            # another act took the number away before the date (15-718: 2000 ch. 32 moved the 1998 section's repeal to
            # 2006; 2002 ch. 295 repealed that section, and 2005 ch. 202 added a new one): nothing left to repeal
            gone = (
                date
                and con.execute(
                    # removed, and added again by another act before the date: the number is a new section's by then
                    "SELECT 1 FROM events r JOIN events n ON n.section = r.section AND n.action = 'add'"
                    " AND n.effective > r.effective AND n.effective < ? WHERE r.section = ?"
                    " AND r.action IN ('repeal', 'renumber') AND r.act_id <> ? AND r.effective > ? AND r.effective < ?",
                    (date, sec, con.execute("SELECT act_id FROM act_sections WHERE id = ?", (rid,)).fetchone()[0], act_eff, date),
                ).fetchone()
            )
            if (later and not printed.search(later[-1])) or gone:
                con.execute("DELETE FROM act_sections WHERE id = ?", (rid,))
                stats["cancelled" if not gone else "already_gone"] += 1
                ids.remove(rid)
        if not ids:
            del kept[key]
    # a later act restating the same law's section again replaced the earlier restatement (20-224.03: 2001 ch. 370 moved
    # the repeal to June 30, 2006, and 2006 ch. 387, in force before then, to June 30, 2011): the latest act's stands
    for ids in kept.values():
        ids.sort(key=lambda i: con.execute(
            "SELECT a.year, COALESCE(a.effective_date, '') FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.id = ?",
            (i,)).fetchone())  # fmt: skip
        for rid in ids[:-1]:
            con.execute("DELETE FROM act_sections WHERE id = ?", (rid,))
            stats["restated_again"] += 1
        con.execute(
            "UPDATE act_sections SET target_year = NULL, target_session = NULL, target_chapter = NULL,"
            " target_section = NULL WHERE id = ?",
            (ids[-1],),
        )
        stats["kept"] += 1
    log(f"restated session-law repeals: {stats}")
    return stats


def _scope_repeal_reaches(con: sqlite3.Connection, act_id: int, section: str) -> bool:
    """The act repeals, as a whole, a chapter or article of the A.R.S. that holds ``section``: one the act itself puts it
    in (``store.own_scopes``), or the one the latest compilation before the act places it in."""
    from azlex_mcp.store import in_own_scope, own_scopes

    title = section.split("-")[0]
    repeals = con.execute(
        "SELECT s.scope_chapter, s.scope_article, COALESCE(s.eff_date, a.effective_date), COALESCE(s.eff_kind, a.effective_kind)"
        " FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.act_id = ? AND s.section IS NULL AND s.action = 'repeal'"
        " AND s.target_kind = 'ars' AND s.scope_title = ? AND s.scope_chapter IS NOT NULL",
        (act_id, title),
    ).fetchall()
    if not repeals:
        return False
    # an act that also adds or amends the section re-enacts it: its chapter's repeal stands for the section's only when
    # it comes later (a delayed repeal, as the history shows it); a repeal and re-enactment keeps Council's row
    starts = [
        e
        for (e,) in con.execute(
            "SELECT COALESCE(s.eff_date, a.effective_date) FROM act_sections s JOIN acts a ON a.id = s.act_id"
            " WHERE s.act_id = ? AND s.section = ? AND s.action IN ('add', 'amend')",
            (act_id, section),
        )
    ]
    if (
        not starts
        and con.execute(
            "SELECT 1 FROM council_sections WHERE act_id = ? AND action <> 'repeal' AND (section = ? OR note LIKE ?)",
            (act_id, section, f"%{section})%"),
        ).fetchone()
    ):
        # Council lists the act's add or transfer of the section too, not yet in the index (2006 ch. 53 repeals title
        # 47, chapter 7 and adds a new one, 47-7301 in it): a re-enactment on the act's own date
        starts = [con.execute("SELECT effective_date FROM acts WHERE id = ?", (act_id,)).fetchone()[0]]
    if starts:
        repeals = [r for r in repeals if r[3] == "conditional" or (r[2] and all(e and e < r[2] for e in starts))]
    mine = own_scopes(con, act_id, section)
    year = con.execute("SELECT year FROM acts WHERE id = ?", (act_id,)).fetchone()[0]
    place = con.execute(
        "SELECT chapter, article FROM section_versions WHERE section = ? AND compilation_year < ?"
        " ORDER BY compilation_year DESC LIMIT 1",
        (section, year),
    ).fetchone()
    for chapter, article, _eff, _kind in repeals:
        if in_own_scope(mine, title, chapter, article):
            return True
        if place and str(place[0]) == str(chapter) and (not article or str(place[1]) == str(article)):
            return True
    return False


# --- driver ------------------------------------------------------------------------

_SUFFIX = re.compile(r",?\s+(?:Jr|Sr|II|III|IV)\.?$", re.I)


def name_keys(name: str) -> tuple[str, str]:
    """(surname key, full-name key) of a name as printed in either order: "Ableser, Eddie" (to 2012),
    "Karen Fann" (2013 on), "BLISS, Selina" (2024). Nicknames in quotes and a Jr./Sr./III are left out of the
    surname; the full-name key is given names then surname, for matching every word of a query. The surname key is
    the surname's last word, so "POWERS HANNLEY, Pamela" (2018) and "Pamela Powers Hannley" (2017) both key on
    "hannley", as do "Stahl-Hamilton" and "Stahl Hamilton"."""
    n = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name).strip()
    n = _SUFFIX.sub("", n).strip(" ,")
    if "," in n:
        surname, given = (x.strip() for x in n.split(",", 1))
        surname = _SUFFIX.sub("", surname).strip()  # "Jackson Jr., Jack", "Saldate IV, Macario"
    else:
        parts = n.split()
        surname, given = (parts[-1], " ".join(parts[:-1])) if parts else ("", "")
    last = fold(surname).replace("-", " ").split()
    return (last[-1] if last else ""), fold(f"{given} {surname}")


def index_summaries(con: sqlite3.Connection, root: Path, log) -> dict:
    """Each chamber's staff summary of an act (``session-summaries.md``, ``azlex_tools.session_laws.summaries``), on the act of
    its session and chapter; an entry whose bill is not the act's is left out and counted.

    ``matched_by`` says how: "chapter" (its chapter, and its bill where the act has one), "bill" (an entry naming its
    bill only, 1973-81, on the act of that bill), or "bill, confirmed" (so, where two readings give the act that bill:
    the act's heading and the volume's printed table agree, or the table and the heading read again overruled the
    heading, ``bill_tables``; or the journals' histories of bills give the act's chapter that bill,
    ``journal_chapters``)."""
    stats = {"entries": 0, "attached": 0, "no_act": 0, "bill_differs": 0, "vetoed": 0, "by_bill": 0, "by_bill_confirmed": 0}
    for path in sorted(root.glob("*/*/" + summaries.OUT_NAME)):
        slug = path.parent.name
        table_md = path.parent / bill_tables.OUT_NAME
        printed = {str(ch): row[2] for ch, row in bill_tables.load_session(table_md).items()} if table_md.exists() else {}
        journal_md = path.parent / journal_chapters.OUT_NAME
        journaled = {str(ch): b for ch, b in journal_chapters.load_session(journal_md).items()} if journal_md.exists() else {}
        acts = {
            ch: (aid, re.sub(r"\s", "", bill or "").upper(), ch)
            for aid, ch, bill in con.execute(
                "SELECT id, chapter, bill FROM acts WHERE session_slug = ? AND kind = 'act'", (slug,)
            )
        }
        vetoed: dict[tuple, dict] = {}
        for r in summaries.load(path):
            stats["entries"] += 1
            if r["vetoed"]:  # a book can list one veto under two committees: keep the longest summary
                for bill in r["bills"]:
                    k = (r["chamber"], bill)
                    if k not in vetoed or len(r["text"]) > len(vetoed[k]["text"]):
                        vetoed[k] = r
                continue
            if r["chapter"] is None:  # an Arizona Memory book's entry that names its bill only (1973-81)
                act = next((a for a in acts.values() if a[1] and a[1] in r["bills"]), None)
            else:
                act = acts.get(r["chapter"])
            if act is None:
                stats["no_act"] += 1
            elif act[1] and act[1] not in r["bills"]:
                stats["bill_differs"] += 1
            else:
                stats["attached"] += 1
                matched_by = "chapter"
                if r["chapter"] is None:
                    confirmed = bool(act[1]) and act[1] in (printed.get(act[2]), journaled.get(act[2]))
                    matched_by = "bill, confirmed" if confirmed else "bill"
                    stats["by_bill"] += 1
                    stats["by_bill_confirmed"] += confirmed
                con.execute(
                    "INSERT INTO act_summaries (act_id, chamber, bills, title, text, effective, page, source_url, matched_by)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        act[0],
                        r["chamber"],
                        "/".join(r["bills"]),
                        r["title"],
                        r["text"],
                        r["effective"],
                        r["page"],
                        r["source_url"],
                        matched_by,
                    ),
                )
        for (chamber, bill), r in sorted(vetoed.items()):
            stats["vetoed"] += 1
            con.execute(
                "INSERT INTO veto_summaries (session_slug, bill, chamber, title, text, page, source_url) VALUES (?,?,?,?,?,?,?)",
                (slug, bill, chamber, r["title"], r["text"], r["page"], r["source_url"]),
            )
    log(f"summaries: {stats}")
    return stats


def split_joined_names(con: sqlite3.Connection, log) -> int:
    """A member's or official's name read as one word ("BOBSTUMP", "Marcybyrd", "Johnwettaw") as a name of the same
    letters is printed elsewhere in the index with its words apart (``journal_rosters.name_key``): the commonest such
    form. Returns how many rows changed; logs the one-word names left as they are."""
    forms: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for table in ("members", "officials"):
        for (name,) in con.execute(f"SELECT name FROM {table} WHERE name LIKE '% %'"):
            forms[journal_rosters.name_key(name)][name] += 1
    n, left = 0, set()
    for table in ("members", "officials"):
        rows = con.execute(f"SELECT id, name FROM {table} WHERE name NOT LIKE '% %' AND length(name) >= 6").fetchall()
        for rid, name in rows:
            got = forms.get(journal_rosters.name_key(name))
            if not got:
                left.add(name)
                continue
            form = got.most_common(1)[0][0]
            sk, nk = name_keys(form)
            con.execute(f"UPDATE {table} SET name = ?, surname_key = ?, name_key = ? WHERE id = ?", (form, sk, nk, rid))
            n += 1
    if left:
        log(f"one-word names not split: {sorted(left)}")
    return n


def officer_hit(members: list[dict], chamber: str, office: str, name: str, legislature: list[str] | None = None) -> int | None:
    """The index into ``members`` of the one member of the chamber an officer's name fits: as
    ``journal_members.roles_for`` fits it (the surname, the given name agreeing); else a surname printed alone ("Speaker
    Akers called the House to order") that one member of the chamber has, and no member of another given name has in
    the legislature's other sessions (``legislature``: the chamber's names in all of them; 1961's special session lists
    only Harold L. Cook, its Speaker W. L. Cook missing from the roster); else the one member whose name is the same
    one read another way (``journal_rosters.same_officer``: "ART HAMil.TON" for Hamilton, Art; "ANNE lJNDEMAN" for
    Lindeman, Anne), the given names' first letters agreeing. None where no one, or more than one, fits."""
    hit = journal_members.roles_for(members, [(chamber, office, name)])
    if len(hit) == 1:
        return next(iter(hit))
    mine = [(i, m, persons.parse_name(m["name"])) for i, m in enumerate(members) if m["chamber"] == chamber]
    if re.fullmatch(r"(?:Mc|Mac|De)?[A-Z][a-z]{2,}", name):
        sur = persons.fold(name).lower()
        got = [i for i, _, p in mine if p and p[0] == sur]
        names = [*(m["name"] for _, m, _ in mine), *(legislature or [])]
        initials = {p[1][0][:1] for n in names if (p := persons.parse_name(n)) and p[0] == sur and p[1]}
        return got[0] if len(got) == 1 and len(initials) <= 1 else None
    given = re.sub(r"[^a-z]", "", persons.fold(name.split()[0]).lower())[:1] if name.split() else ""
    got = [i for i, m, p in mine if p and p[1] and p[1][0][:1] == given and journal_rosters.same_officer(name, m["name"])]
    return got[0] if len(got) == 1 else None


def officer_roles(con: sqlite3.Connection, log) -> int:
    """A chamber's presiding officers and leaders the officials rows name (the volume's or journal's officers page,
    where no member's name was matched to the officer) as the role of the member the name fits
    (``officer_hit``: the same surname, the given name agreeing, or the name read another way), cited by the officials row's pages,
    where no member of the chamber already holds the office. The officials row stays. Returns how many roles were
    set."""
    bodies = {"Senate": "senate", "House of Representatives": "house"}
    n = 0
    rows = con.execute(
        "SELECT session_slug, body, office, name, source_pages FROM officials WHERE body IN ('Senate', 'House of Representatives')"
        " ORDER BY id"
    ).fetchall()
    for slug, body, office, name, pages in rows:
        if office not in journal_rosters.LEADER_OFFICES:
            continue
        chamber = bodies[body]
        members = [
            dict(zip(("id", "chamber", "name", "role"), r))
            for r in con.execute("SELECT id, chamber, name, role FROM members WHERE session_slug = ?", (slug,))
        ]
        if any(m["chamber"] == chamber and office in journal_members.offices(m["role"] or "") for m in members):
            continue
        i = officer_hit(members, chamber, office, name)
        if i is None:
            continue
        role = "; ".join(x for x in (members[i]["role"], office) if x)
        con.execute("UPDATE members SET role = ? WHERE id = ?", (role, members[i]["id"]))
        for ref in json.loads(pages or "[]"):
            con.execute(
                "INSERT INTO role_sources (member_id, session_slug, source_page) VALUES (?,?,?)", (members[i]["id"], slug, ref)
            )
        n += 1
    log(f"officer roles from officials: {n}")
    return n


def fill_journal_officers(con: sqlite3.Connection, slug: str, year: int, path: Path, counts: dict, log) -> None:
    """A session's presiding officers and leaders from its journals' officers pages (``journal-officers.md``) where the
    index has no holder of the office in that chamber: as the role of the member the name fits, else (and for the
    staff) as an official; each cited by the journal's page. A holder the Session Laws give stands: a journal naming
    another is counted and logged, not taken."""
    fm = frontmatter.read(path)[0]
    for j in journal_rosters.load_journals({**fm, "journal_chambers": ["house,senate"] * len(fm.get("journal_nodes") or [])}):
        con.execute(
            "INSERT OR REPLACE INTO journals (node_id, session_slug, title, source_url) VALUES (?,?,?,?)",
            (j["node_id"], slug, j["title"], j["source_url"]),
        )
    rows = [
        dict(zip(("id", "chamber", "name", "role"), r))
        for r in con.execute("SELECT id, chamber, name, role FROM members WHERE session_slug = ?", (slug,))
    ]
    bodies = {"senate": "Senate", "house": "House of Representatives"}
    done: set[tuple[str, str]] = set()
    # a chamber's officers as its own journal prints them first ("Shirley L. Wheaton", the Senate journal's Secretary,
    # before the House journal's "SIIlRLEY WIIEATON"), each journal's in page order
    own = {
        n: ("senate" if re.search(r"\bSJ\b|Senate", t) else "house" if re.search(r"\bHJ\b|House", t) else None)
        for n, t in zip(fm.get("journal_nodes") or [], fm.get("journal_titles") or [])
    }
    officers = sorted(journal_rosters.load_memory_officers(path), key=lambda o: own.get(o["node"]) != o["chamber"])
    for o in officers:
        office = journal_rosters.office_name(o["office"])
        if not office or (o["chamber"], office) in done:
            continue
        done.add((o["chamber"], office))
        o["name"] = officials.read_slip(slug, office, o["name"])
        ref = f"{o['node']} p{o['page']}"
        held = [m for m in rows if m["chamber"] == o["chamber"] and office in journal_members.offices(m["role"] or "")]
        held += [
            dict(zip(("id", "name"), r))
            for r in con.execute(
                "SELECT id, name FROM officials WHERE session_slug = ? AND body = ? AND office = ?",
                (slug, bodies[o["chamber"]], office),
            )
        ]
        if held:  # the same name read otherwise ("Art Hamil Ton" / "Hamilton, Art") is no disagreement
            if not any(
                journal_rosters.same_officer(o["name"], h["name"])
                or (p := persons.parse_name(h["name"]))
                and p[0] == persons.fold(o["name"]).lower()  # "Hull" / Hull, Jane Dee
                for h in held
            ):
                counts["journal_officers_disagree"] += 1
                log(f"journal officers: {slug} {o['chamber']} {office}: journal {o['name']} ({ref}), index {held[0]['name']}")
            continue
        wider = [
            r[0]
            for r in con.execute(
                "SELECT name FROM members WHERE session_slug LIKE ? AND chamber = ?", (slug.split("-")[0] + "-%", o["chamber"])
            )
        ]
        i = officer_hit(rows, o["chamber"], office, o["name"], wider) if office in journal_rosters.LEADER_OFFICES else None
        if i is not None:
            role = "; ".join(x for x in (rows[i]["role"], office) if x)
            con.execute("UPDATE members SET role = ? WHERE id = ?", (role, rows[i]["id"]))
            rows[i]["role"] = role
            con.execute(
                "INSERT INTO role_sources (member_id, session_slug, source_page) VALUES (?,?,?)", (rows[i]["id"], slug, ref)
            )
            counts["journal_officer_roles"] += 1
            continue
        if len(o["name"].split()) < 2:
            # a surname alone ("Speaker Cook", where two members are Cook) names no one the index can show; another
            # journal's row of the office may
            done.discard((o["chamber"], office))
            continue
        sk, nk = name_keys(o["name"])
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, surname_key, name_key, party, district,"
            " source_pages) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (slug, year, bodies[o["chamber"]], office, o["name"], sk, nk, None, None, json.dumps([ref])),
        )
        counts["journal_officer_staff"] += 1


def _add_predecessor(
    con: sqlite3.Connection, c: dict, roster: list[dict], sessions: dict[str, tuple[str | None, str | None]]
) -> dict | None:
    """A member row for a change's leaver whom the session's printed roster lacks (``member_changes.predecessor``):
    in the change's session and chamber, the district and county the change gives, no page, and no party: not inferred
    from the successor's (a human reviewer's decision, 2026-11-30); ``fill_added_leaver_parties`` takes it from the
    State Library's page once the persons step has tied the row to a legislator. Its note says where it comes from; the
    change's own words follow (``index_member_changes``)."""
    slug = c["session_slug"]
    rows = [r for r in roster if r["slug"] == slug]
    verdict, _ = member_changes.predecessor(c, rows, *sessions.get(slug, (None, None)))
    if verdict != "add":
        return None
    where = c.get("where") or ""
    district = int(where.split()[1]) if re.fullmatch(r"District \d+", where) else None
    # in the form the session's roster prints ("Nichols, Andrew "Andy" Wilkinson" beside "Yrun, Virginia", 2001)
    name = member_changes.roster_form(member_changes.bare_name(c["left"]), [r["name"] for r in rows])
    sk, nk = name_keys(name)
    year = int(con.execute("SELECT year FROM members WHERE session_slug = ? LIMIT 1", (slug,)).fetchone()[0])
    cur = con.execute(
        "INSERT INTO members (session_slug, year, chamber, name, surname_key, name_key, party, district, counties, home,"
        " note, role, node_id, page) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (slug, year, c["chamber"], name, sk, nk, None, district, c.get("county") or None, None, None, None, None, None),
    )
    return {"id": cur.lastrowid, "slug": slug, "chamber": c["chamber"], "name": name, "counties": c.get("county") or "",
            "district": district, "party": None}  # fmt: skip


def _carry_leaver(
    con: sqlite3.Connection,
    c: dict,
    roster: list[dict],
    left_ids: list[int],
    sessions: dict[str, tuple[str | None, str | None]],
) -> dict | None:
    """A member row in the change's session for a leaver the legislature's earlier roster has and the session's lacks,
    where they left on or after it convened (``member_changes.predecessor``): Harry Mitchell, resigned 2006-03-23,
    on the 47th Legislature's 2005 roster and not its 2006 one. Name, party, district, counties and home as their latest
    earlier row prints them, no page. None where they have a row in the session, or did not sit in it."""
    slug = c["session_slug"]
    if any(r["id"] in left_ids and r["slug"] == slug for r in roster):
        return None
    rows = [r for r in roster if r["slug"] == slug]
    verdict, _ = member_changes.predecessor(c, rows, *sessions.get(slug, (None, None)))
    if verdict != "add":
        return None
    convened = sessions.get(slug, (None, None))[0] or ""
    own = con.execute(
        f"SELECT m.session_slug, m.year, m.name, m.party, m.district, m.counties, m.home FROM members m"
        f" JOIN sessions s ON s.slug = m.session_slug WHERE m.id IN ({','.join('?' * len(left_ids))})"
        " AND m.chamber = ? AND s.convened < ? ORDER BY s.convened DESC LIMIT 1",
        (*left_ids, c["chamber"], convened),
    ).fetchone()
    if own is None:
        return None
    from_slug, _, name, party, district, counties, home = own
    sk, nk = name_keys(name)
    year = int(con.execute("SELECT year FROM members WHERE session_slug = ? LIMIT 1", (slug,)).fetchone()[0])
    cur = con.execute(
        "INSERT INTO members (session_slug, year, chamber, name, surname_key, name_key, party, district, counties, home,"
        " note, role, node_id, page) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (slug, year, c["chamber"], name, sk, nk, party, district, counties, home, None, None, None, None),
    )
    return {"id": cur.lastrowid, "slug": slug, "chamber": c["chamber"], "name": name, "counties": counties or "",
            "district": district, "party": party, "from_slug": from_slug}  # fmt: skip


def index_member_changes(con: sqlite3.Connection, log, folder: Path | None = None) -> dict:
    """``member_changes`` from the sources' rows (``member_changes.load``, joined by ``combine``): each side matched to
    the legislature's members (``members``), and each matched member's ``note`` given the change in plain words after
    any note the roster has ("Appointed 5/5/23; resigned 1933-07-10; succeeded by C. C. Olney, seated 1933-07-18")."""
    folder = folder or member_changes.SOURCES_DIR  # read at the call: a test's index may point it elsewhere
    rows = member_changes.apply_reviewed(
        member_changes.combine(member_changes.load(folder)), folder / "reviewed" / "corrections.tsv"
    )
    by_leg: dict[int, list[dict]] = collections.defaultdict(list)
    for mid, slug, ch, name, counties, district in con.execute(
        "SELECT id, session_slug, chamber, name, counties, district FROM members"
    ):
        if m := re.match(r"(\d+)", slug):
            by_leg[int(m.group(1))].append(
                {"id": mid, "slug": slug, "chamber": ch, "name": name, "counties": counties or "", "district": district}
            )
    counts = collections.Counter()
    notes: dict[int, list[str]] = collections.defaultdict(list)
    nicknames = member_changes.library_nicknames(azlibrary.read_export())
    # each session's days (the sessions table, from data/sessions.yaml): whether a leaver sat in it
    sessions = {r[0]: (r[1], r[2]) for r in con.execute("SELECT slug, convened, sine_die FROM sessions")}
    # a district's changes that name no leaver: the one-leaver rule only where there is one (1991's District 26 had
    # two appointees, Tom Smith and Catherine Eden, whom one leaver cannot both answer)
    leaverless = collections.Counter(
        (int(m.group(1)) if (m := re.match(r"(\d+)", c["session_slug"])) else None, c["chamber"], c.get("where") or "")
        for c in rows
        if not c["left"]
    )
    for c in rows:
        m = re.match(r"(\d+)", c["session_slug"])
        leg = int(m.group(1)) if m else None
        roster = by_leg.get(leg or 0, [])

        def hit_of(name: str) -> dict | None:
            return member_changes.match(name, roster, c["chamber"] or None) if name else None

        def ids(hit: dict | None, other: dict | None) -> list[int]:
            if not hit:
                return []
            # the member's every row in the legislature (a regular and a special session's rosters): the same surname
            # and first given name, not another member of the surname (Carolyn Allen beside Sylvia Allen, 2008; Linda
            # Gray beside Chuck Gray, 2006), nor the change's other side (M. J. Francis and his widow, "Mrs. Mary
            # Francis", who succeeded him, 1931)
            return [
                r["id"]
                for r in roster
                if r["chamber"] == hit["chamber"]
                and member_changes._same(r["name"], hit["name"])
                and member_changes.given_agree(r["name"], hit["name"])
                and not (other and other is not hit and (r is other or member_changes.spellings(other, r)))
            ]

        def fallback(name: str, other: dict | None, successor: bool = False) -> dict | None:
            """A side no printed form matches: a form the change itself or the State Library's list gives
            (``member_changes.alternate_names``), or the library's pages it cites (``member_changes.page_names``), a
            successor her late husband's ("Mrs. W. G. Rosenbaum": ``member_changes.widow_of``), else a spelling a letter or two from the roster's in the seat
            (``member_changes.close_match``): the change's district, else its other side's, else the county."""
            if not name:
                return None
            alts = member_changes.alternate_names(name, nicknames) + member_changes.page_names(c, name, persons.PAGES)
            if successor and (widow := member_changes.widow_of(name, c["left"])):
                alts.append(widow)
            theirs = set(ids(other, None)) if other else set()
            for alt in alts:
                if (hit := hit_of(alt)) and hit["id"] not in theirs:  # never the change's other side
                    counts["linked_by_alternate_name"] += 1
                    return hit
            m = re.fullmatch(r"District (\d+)", c.get("where") or "")
            district = int(m.group(1)) if m else (other or {}).get("district")
            hit = member_changes.close_match(name, roster, c["chamber"], district, c.get("county") or "", theirs)
            counts["linked_by_close_spelling"] += bool(hit)
            return hit

        left_hit, succ_hit = hit_of(c["left"]), hit_of(c["successor"])
        left_fell = None if left_hit else fallback(c["left"], succ_hit)
        succ_hit = succ_hit or fallback(c["successor"], left_hit or left_fell, successor=True)
        left_hit = left_hit or left_fell
        left_ids, succ_ids = ids(left_hit, succ_hit), ids(succ_hit, left_hit)
        # a side's name as the source that spells it as its roster row does ("Aaron Lieberman", not the 2022 House
        # journal's "Aaron Liberman")
        for side, hit in (("left", left_hit), ("successor", succ_hit)):
            if hit:
                c = member_changes.roster_spelling(c, side, hit["name"])
        where = c.get("where") or ""
        if (
            not c["left"]
            and succ_ids
            and leaverless[(leg, c["chamber"], where)] == 1
            and (gone := _only_leaver(roster, succ_ids, where, c, sessions))
        ):
            # the source names the appointee only (1991: Keegan, appointed March 11 to the House for District 19): the
            # one member of the district and chamber whose rows end before the appointee's begin (Don Kenney)
            c = {**c, "left": gone[0]["name"]}
            left_ids = [r["id"] for r in gone]
            counts["leavers_from_roster"] += 1
        if set(left_ids) & set(succ_ids):
            # one member both left and succeeded: a source's leaver read as the successor (1960: "Bollinger" as the
            # roster's Mrs. Thelma Bollinger, who succeeded C. Clyde Bollinger); no change is better than that one
            log(f"member change refused, its leaver is its successor: {c['session_slug']} {c['left']!r} -> {c['successor']!r}")
            counts["refused_self_succession"] += 1
            continue
        # a leaver no single row of the legislature prints alike: a row in the change's session where they sat in it (as
        # before the match took a member's two spellings, B. C. Rhodes and B.C. Rhodes: he died during the 27th
        # Legislature's 3rd special session, whose roster prints his successor)
        # (or one the fallback found: no row is added for a leaver it linked)
        one = c["left"] and (left_fell or member_changes.match(c["left"], roster, c["chamber"] or None, spellings_ok=False))
        if c["left"] and not one and (added := _add_predecessor(con, c, roster, sessions)):
            left_ids = [added["id"]]
            roster.append(added)
            counts["predecessors_added"] += 1
            notes[added["id"]].append(member_changes.predecessor_note(c))
        elif c["left"] and left_ids and (added := _carry_leaver(con, c, roster, left_ids, sessions)):
            left_ids = [added["id"], *left_ids]
            roster.append(added)
            counts["leavers_carried"] += 1
            notes[added["id"]].append(member_changes.carried_note(c, added["from_slug"]))
        # the seat's county as the leaver's roster row prints it, over a source's (a journal's list can pair a county
        # with the wrong appointee)
        county = next((r["counties"] for r in roster if left_ids and r["id"] == left_ids[0] and r["counties"]), None)
        county = county or c.get("county") or None
        con.execute(
            "INSERT INTO member_changes (session_slug, legislature, chamber, county, district, left_member_id, left_name,"
            " how, left_date, successor_member_id, successor_name, appointed_date, seated_date, source, refs, disagree,"
            " certainty) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                c["session_slug"], leg, c["chamber"] or None, county,
                where if where.startswith("District") else None, left_ids[0] if left_ids else None,
                c["left"] or None, c["how"] or None, c["left_date"] or None, succ_ids[0] if succ_ids else None,
                c["successor"] or None, c.get("appointed_date") or None, c["seated_date"] or None,
                "both" if len(set(c["sources"])) > 1 else c["sources"][0], json.dumps(c["refs"]),
                json.dumps(c["disagree"]) if c["disagree"] else None, c.get("certainty") or None,
            ),
        )  # fmt: skip
        counts["changes"] += 1
        counts["both_sources" if len(set(c["sources"])) > 1 else c["sources"][0]] += 1
        # the leaver had sat: a date they left, or a roster row of a session convened before the change's
        start = sessions.get(c["session_slug"], (None, None))[0] or ""
        c["sat"] = bool(c["left_date"]) or bool(
            left_ids
            and start
            and con.execute(
                f"SELECT 1 FROM members m JOIN sessions s ON s.slug = m.session_slug WHERE m.id IN"
                f" ({','.join('?' * len(left_ids))}) AND s.convened < ?",
                (*left_ids, start),
            ).fetchone()
        )
        for i in left_ids:
            notes[i].append(member_changes.note_words(c, "left"))
        for i in succ_ids:
            notes[i].append(member_changes.note_words(c, "successor"))
        counts["members_noted"] += len(left_ids) + len(succ_ids)
    for mid, words in notes.items():
        (old,) = con.execute("SELECT note FROM members WHERE id = ?", (mid,)).fetchone()
        con.execute("UPDATE members SET note = ? WHERE id = ?", (member_changes.join_notes(old, *words), mid))
    log(f"member changes: {dict(counts)}")
    return dict(counts)


def index_recalls(con: sqlite3.Connection, log) -> dict:
    """A member recalled (``election_results``: a recall race's loser the sitting member of that legislature, chamber
    and district) as a member change from the canvass, and both members' notes: the leaver's "recalled; succeeded by
    Jerry Lewis", the winner's "elected in the 2011 recall election to succeed Russell Pearce (recalled)" (Senate
    District 18, 2011). Runs after the election results; a seat a change already records is left as it is."""
    counts: collections.Counter = collections.Counter()
    races: dict[tuple, list[sqlite3.Row]] = collections.defaultdict(list)
    con.row_factory, factory = sqlite3.Row, con.row_factory
    try:
        for r in con.execute(
            "SELECT e.election, e.election_year, e.office, e.district, e.candidate, e.winner, e.member_id, e.source_url,"
            " m.session_slug, m.chamber, m.district AS seat, m.name, m.name_key, m.counties FROM election_results e"
            " LEFT JOIN members m ON m.id = e.member_id WHERE e.election LIKE '% Recall'"
            " AND e.office IN ('State Senator', 'State Representative')"
        ):
            races[(r["election"], r["office"], r["district"])].append(r)
        for (election, office, district), rows in sorted(races.items()):
            counts["races"] += 1
            chamber = "senate" if office == "State Senator" else "house"
            winners = [r for r in rows if r["winner"]]
            lost = [
                r for r in rows
                if not r["winner"] and r["member_id"] and r["chamber"] == chamber and str(r["seat"]) == str(district)
            ]  # fmt: skip
            if len(winners) != 1 or len(lost) != 1 or not winners[0]["member_id"]:
                continue  # the member kept the seat, or the race names no sitting member
            won, gone = winners[0], lost[0]
            leg = int(re.match(r"(\d+)", gone["session_slug"]).group(1))  # pyright: ignore[reportOptionalMemberAccess]

            def rows_of(r: sqlite3.Row, leg: int = leg, chamber: str = chamber) -> list[int]:
                """The member's every row in the legislature, in the seat."""
                return [
                    i for (i,) in con.execute(
                        "SELECT id FROM members WHERE session_slug LIKE ? AND chamber = ? AND district = ? AND name_key = ?"
                        " ORDER BY id",
                        (f"{leg}%-legislature-%", chamber, r["seat"], r["name_key"]),
                    )
                ]  # fmt: skip

            left_ids, succ_ids = rows_of(gone), rows_of(won)
            if con.execute(
                f"SELECT 1 FROM member_changes WHERE left_member_id IN ({','.join('?' * len(left_ids))})"
                f" OR successor_member_id IN ({','.join('?' * len(succ_ids))})",
                (*left_ids, *succ_ids),
            ).fetchone():
                counts["already recorded"] += 1
                continue
            year = won["election_year"] or election[:4]
            con.execute(
                "INSERT INTO member_changes (session_slug, legislature, chamber, county, district, left_member_id,"
                " left_name, how, left_date, successor_member_id, successor_name, appointed_date, seated_date, source,"
                " refs, disagree, certainty) VALUES (?, ?, ?, ?, ?, ?, ?, 'recalled', NULL, ?, ?, NULL, NULL, 'canvass',"
                " ?, NULL, 'canvass')",
                (gone["session_slug"], leg, chamber, gone["counties"] or None, f"District {district}", left_ids[0],
                 gone["candidate"], succ_ids[0], won["candidate"], json.dumps([["canvass", won["source_url"] or "", ""]])),
            )  # fmt: skip
            words = {
                **dict.fromkeys(left_ids, f"recalled; succeeded by {won['candidate']}"),
                **dict.fromkeys(succ_ids, f"elected in the {year} recall election to succeed {gone['candidate']} (recalled)"),
            }
            for mid, w in words.items():
                (old,) = con.execute("SELECT note FROM members WHERE id = ?", (mid,)).fetchone()
                con.execute("UPDATE members SET note = ? WHERE id = ?", (member_changes.join_notes(old, w), mid))
            counts["recalled"] += 1
            counts["members_noted"] += len(words)
    finally:
        con.row_factory = factory
    log(f"recalls: {dict(counts)}")
    return dict(counts)


def _only_leaver(roster: list[dict], succ_ids: list[int], where: str, c: dict, sessions: dict) -> list[dict]:
    """The rows of the one member of the successor's district and chamber in the legislature who sits in none of the
    sessions the successor sits in, every one of their sessions convening before the appointment (else the seating,
    else the successor's first session); [] where there is not exactly one such member, or the change names no
    district."""
    m = re.match(r"District (\d+)$", where)
    if not m:
        return []
    district = int(m.group(1))
    succ = [r for r in roster if r["id"] in succ_ids]
    chamber = succ[0]["chamber"]
    theirs = {r["slug"] for r in succ}
    first = min((sessions.get(s, (None, None))[0] or "9999") for s in theirs)
    limit = c.get("appointed_date") or c.get("seated_date") or first
    others: dict[str, list[dict]] = collections.defaultdict(list)
    for r in roster:
        if r["chamber"] == chamber and r["district"] == district and r["id"] not in succ_ids:
            others[journal_rosters.name_key(r["name"])].append(r)
    gone = [
        rows
        for rows in others.values()
        if not {r["slug"] for r in rows} & theirs
        and all((sessions.get(r["slug"], (None, None))[0] or "9999") < limit for r in rows)
    ]
    return gone[0] if len(gone) == 1 else []


_FOOTNOTE_ROW = re.compile(r"^\W*Appointed\s+to\s+(?:replace|succeed)\s+(?P<who>.+?)[\s.,]*$", re.I)


def fill_added_leaver_parties(con: sqlite3.Connection, log, pages_dir: Path | None) -> dict:
    """The party of each member row added from a change's record (``_add_predecessor``), from the State Library's page
    of the legislator the persons step tied it to (person_members.library_id, else persons.library_id;
    ``<pages_dir>/<library_id>.html``): the page's party for that session and chamber, where its rows there give one
    party and no other (nor a party the page's words do not name). Else left blank: never inferred. A row given its
    party says so in its note, after the line saying where the row comes from. After ``persons.index_persons``,
    before every step that reads party (floor votes, ``parties.fill``)."""
    from azlex_tools.people import azlibrary_import, azlibrary_page

    counts = collections.Counter()
    # (persons.library_id is added by the persons step, azlibrary.index_library_ids)
    person_lid = "p.library_id" if "library_id" in {r[1] for r in con.execute("PRAGMA table_info(persons)")} else "NULL"
    rows = con.execute(
        f"SELECT m.id, m.session_slug, m.chamber, m.note, COALESCE(pm.library_id, {person_lid}) FROM members m"
        " LEFT JOIN person_members pm ON pm.member_id = m.id LEFT JOIN persons p ON p.id = pm.person_id"
        " WHERE m.page IS NULL AND m.note LIKE ? ORDER BY m.id",
        (member_changes.ADDED_NOTE + "%",),
    ).fetchall()
    slugs = azlibrary_import.Slugs() if rows else None
    for mid, slug, chamber, note, lid in rows:
        counts["rows"] += 1
        page_file = pages_dir / f"{lid}.html" if pages_dir is not None and lid is not None else None
        if page_file is None or not page_file.is_file() or slugs is None:
            counts["no_page"] += 1
            continue
        page = azlibrary_page.parse(page_file.read_text(encoding="utf-8", errors="replace"))
        codes = {
            s.party_code
            for s in page.service
            if azlibrary_import.chamber_of(s) == chamber and slugs(s.legislature, s.session, s.number) == slug
        }
        if len(codes) != 1 or None in codes:
            counts["no_single_party" if codes else "no_service_row"] += 1
            continue
        head, sep, rest = (note or "").partition("; ")
        new_note = f"{head}; {member_changes.LIBRARY_PARTY_NOTE}" + (sep + rest if sep else "")
        con.execute("UPDATE members SET party = ?, note = ? WHERE id = ?", (next(iter(codes)), new_note, mid))
        counts["filled"] += 1
    log(f"added leavers' parties: {dict(counts)}")
    return dict(counts)


def drop_footnote_rows(con: sqlite3.Connection, log) -> int:
    """A roster's footnote read as a member ("Appointed to replace B. C. Rhodes", the 27th Legislature's 3rd special
    session, 1965: the page prints "George Peck (D)*" and below "*Appointed to replace B. C. Rhodes (D), deceased."):
    dropped where a recorded change (``member_changes``) of that session and chamber has the one named leave and a
    successor on the roster, whose row then carries the change's note already. The row's roster entry is kept in a
    temporary table (``footnote_rows``) with the successor's member id, so a person key made from it redirects to the
    successor (``persons.index_key_aliases``). A row no change accounts for is left."""
    con.execute("CREATE TEMP TABLE IF NOT EXISTS footnote_rows (session_slug TEXT, chamber TEXT, name TEXT, member_id INTEGER)")
    n = 0
    for mid, slug, ch, name in con.execute(
        "SELECT id, session_slug, chamber, name FROM members WHERE (counties IS NULL OR counties = '') AND home IS NULL"
    ).fetchall():
        m = _FOOTNOTE_ROW.match(name)
        if not m:
            continue
        who = re.sub(r"\s*\([A-Z]\)$", "", m.group("who")).strip()
        succ = [
            s
            for s, left in con.execute(
                "SELECT c.successor_member_id, c.left_name FROM member_changes c JOIN members s ON s.id = c.successor_member_id"
                " WHERE s.session_slug = ? AND c.chamber = ?",
                (slug, ch),
            )
            if member_changes.match(who, [{"name": left, "chamber": ch}], ch)
        ]
        if len(set(succ)) != 1:
            continue
        con.execute("INSERT INTO footnote_rows VALUES (?,?,?,?)", (slug, ch, name, succ[0]))
        con.execute("DELETE FROM members WHERE id = ?", (mid,))
        n += 1
    log(f"roster footnotes read as members, dropped: {n}")
    return n


def index_people(con: sqlite3.Connection, root: Path, log) -> dict:
    """The rosters, officials and governor's messages written beside each session (``members.md``,
    ``officials.md``, ``governor-message.md``)."""
    counts = {
        "members": 0,
        "officials": 0,
        "governor_messages": 0,
        "vetoes": 0,
        "ballot_measures": 0,
        "committees": 0,
        "journal_roles": 0,
        "journal_roles_kept": 0,
        "journal_officer_roles": 0,
        "journal_officer_staff": 0,
        "journal_officers_disagree": 0,
    }
    for year, ydir in _year_dirs(root):
        for sdir in sorted(d for d in ydir.iterdir() if d.is_dir()):
            slug = sdir.name
            mp = sdir / rosters.OUT_NAME
            if mp.exists():
                mfm = frontmatter.read(mp)[0]
                pages = mfm.get("source_pages") or []
                node = pages[0].split()[0] if pages else None
                # a roster from the legislature's journals (azlex_tools.journals.journal_rosters): each chamber's journal, cited
                # by its own title
                journals = journal_rosters.load_journals(mfm)
                by_chamber = {c: j["node_id"] for j in journals for c in j["chambers"]}
                for j in journals:
                    con.execute(
                        "INSERT OR REPLACE INTO journals (node_id, session_slug, title, source_url) VALUES (?,?,?,?)",
                        (j["node_id"], slug, j["title"], j["source_url"]),
                    )
                for m in rosters.load_session(mp):
                    # a reading the page image puts right ("Rlijah Allen" for Elijah, 1953), the reading noted
                    m["name"], slip = rosters.read_slip(slug, m["chamber"], m["name"])
                    if slip:
                        m["note"] = member_changes.join_notes(m["note"], slip)
                        counts["read_slips"] = counts.get("read_slips", 0) + 1
                    # a district the page misprints (Sally Ann Gonzales's "16" for 10, 1997), the misprint noted
                    m["district"], misprint = rosters.district_misprint(slug, m["chamber"], m["name"], m["district"])
                    if misprint:
                        m["note"] = member_changes.join_notes(m["note"], misprint)
                        counts["district_misprints"] = counts.get("district_misprints", 0) + 1
                    sk, nk = name_keys(m["name"])
                    con.execute(
                        "INSERT INTO members (session_slug, year, chamber, name, surname_key, name_key, party, district,"
                        " counties, home, note, role, node_id, page) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            slug,
                            year,
                            m["chamber"],
                            m["name"],
                            sk,
                            nk,
                            m["party"],
                            m["district"],
                            ", ".join(m["counties"]) or None,
                            m["home"],
                            m["note"],
                            m["role"],
                            by_chamber.get(m["chamber"], node),
                            m["page"],
                        ),
                    )
                    counts["members"] += 1
                for o in rosters.load_officers(mp):  # the chambers' staff, and officers no member was matched to
                    o["name"] = officials.read_slip(slug, o["role"], o["name"])
                    sk, nk = name_keys(o["name"])
                    body = {"senate": "Senate", "house": "House of Representatives"}.get(o["chamber"] or "", "Legislature")
                    con.execute(
                        "INSERT INTO officials (session_slug, year, body, office, name, surname_key, name_key, party,"
                        " district, source_pages) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (slug, year, body, o["role"], o["name"], sk, nk, None, None, json.dumps(pages)),
                    )
                    counts["officials"] += 1
            jp = sdir / journal_rosters.MEMORY_MEMBERS
            if not mp.exists() and slug.endswith("regular-session") and jp.exists():
                # the Session Laws volume prints no roster (1975's corrected edition): the journals' roster, read from
                # their scans' text layer (azlex_tools.journals.journal_rosters --memory), each row citing its journal
                for m in journal_rosters.load_memory_members(jp):
                    sk, nk = name_keys(m["name"])
                    note = member_changes.join_notes(m["note"], "from the journal's roster: the volume prints none")
                    con.execute(
                        "INSERT INTO members (session_slug, year, chamber, name, surname_key, name_key, party, district,"
                        " counties, home, note, role, node_id, page) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            slug,
                            year,
                            m["chamber"],
                            m["name"],
                            sk,
                            nk,
                            m["party"],
                            m["district"],
                            ", ".join(m["counties"]) or None,
                            m["home"],
                            note,
                            None,
                            m["node"],
                            m["page"],
                        ),
                    )
                    counts["members"] += 1
                    counts["members_from_journal"] = counts.get("members_from_journal", 0) + 1
            if mp.exists() and frontmatter.read(mp)[0].get("source") == member_roster.SOURCE:
                for c in member_roster.load_captures(frontmatter.read(mp)[0]):
                    con.execute(
                        "INSERT INTO roster_captures (session_slug, chamber, captured, wayback_url) VALUES (?,?,?,?)",
                        (slug, c["chamber"], str(member_roster.captured(c["timestamp"])), c["wayback_url"]),
                    )
            dp = sdir / journal_members.DEPARTED_NAME
            if dp.exists():  # members who left during the session, whom the volume's roster lacks (the journals')
                node = journal_rosters.load_journals(frontmatter.read(dp)[0])
                for j in node:
                    con.execute(
                        "INSERT OR REPLACE INTO journals (node_id, session_slug, title, source_url) VALUES (?,?,?,?)",
                        (j["node_id"], slug, j["title"], j["source_url"]),
                    )
                for m in rosters.load_session(dp):
                    sk, nk = name_keys(m["name"])
                    con.execute(
                        "INSERT INTO members (session_slug, year, chamber, name, surname_key, name_key, party, district,"
                        " counties, home, note, role, node_id, page) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            slug,
                            year,
                            m["chamber"],
                            m["name"],
                            sk,
                            nk,
                            m["party"],
                            m["district"],
                            ", ".join(m["counties"]) or None,
                            m["home"],
                            m["note"],
                            None,
                            node[0]["node_id"] if node else None,
                            m["page"],
                        ),
                    )
                    counts["members"] += 1
            lp = sdir / journal_members.LEADERSHIP_NAME
            if lp.exists():  # the leaders as the House journal's leadership page lists them: fill-only
                fm = frontmatter.read(lp)[0]
                for j in journal_rosters.load_journals(fm):
                    con.execute(
                        "INSERT OR REPLACE INTO journals (node_id, session_slug, title, source_url) VALUES (?,?,?,?)",
                        (j["node_id"], slug, j["title"], j["source_url"]),
                    )
                rows = [
                    dict(zip(("id", "chamber", "name", "role"), r))
                    for r in con.execute("SELECT id, chamber, name, role FROM members WHERE session_slug = ?", (slug,))
                ]
                for i, role in journal_members.roles_for(rows, journal_members.load_leadership(lp)).items():
                    if rows[i]["role"] and journal_members.offices(rows[i]["role"]) != journal_members.offices(role):
                        counts["journal_roles_kept"] += 1
                        continue
                    con.execute("UPDATE members SET role = ? WHERE id = ?", (role, rows[i]["id"]))
                    for ref in fm.get("source_pages") or []:
                        con.execute(
                            "INSERT INTO role_sources (member_id, session_slug, source_page) VALUES (?,?,?)",
                            (rows[i]["id"], slug, ref),
                        )
                    counts["journal_roles"] += 1
            op = sdir / officials.OUT_NAME
            refs = (frontmatter.read(op)[0].get("source_pages") or []) if op.exists() else []
            years = officials.list_page_years(sdir, refs) if refs else None
            other_years = bool(years and not years[0] <= year <= years[1])
            if other_years:
                # a list printed for other years than the session's: the 1936 special session's volume (printed in
                # 1937) heads its list "LIST OF ELECTIVE ARIZONA STATE OFFICIALS 1937—1938", R. C. Stanford governor,
                # where B. B. Moeur held the office in November 1936; the 1937 session lists them itself
                log(f"  {slug}: its officials' list is printed for {years[0]}-{years[1]}, not {year}: not indexed")  # pyright: ignore[reportOptionalSubscript]
                counts["officials_other_years"] = counts.get("officials_other_years", 0) + len(officials.load_session(op))
            elif op.exists():
                pages = json.dumps(refs)
                for o in officials.load_session(op):
                    o["name"] = officials.read_slip(slug, o["office"], o["name"])
                    sk, nk = name_keys(o["name"])
                    con.execute(
                        "INSERT INTO officials (session_slug, year, body, office, name, surname_key, name_key, party,"
                        " district, note, source_pages) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (slug, year, o["body"], o["office"], o["name"], sk, nk, o["party"], o["district"], o.get("note"), pages),
                    )
                    counts["officials"] += 1
            jp = sdir / journal_rosters.MEMORY_OFFICERS
            if jp.exists():  # the Arizona Memory journals' officers pages (1922-1996): fill-only, cited by the journal
                fill_journal_officers(con, slug, year, jp, counts, log)
            gp = sdir / governor_message.OUT_NAME
            fm, body = frontmatter.read(gp) if gp.exists() else ({}, "")
            named = fm.get("session_named")
            if named and named != slug and any(root.glob(f"*/{named}/{governor_message.OUT_NAME}")):
                # the volume reprints another session's message, which that session holds: the 1995 volume's "State
                # of the State" is the January 10, 1994 address to the 41st Legislature, 2nd Regular Session
                log(f"  {slug}: its volume's message is {named}'s, held there; not indexed again")
                gp = None
            if gp is not None and gp.exists():
                text = body.partition("\n\n")[2].strip()  # after the file's note on where the text comes from
                con.execute(
                    "INSERT INTO governor_messages VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        slug,
                        year,
                        fm.get("title"),
                        # a governor the message's file took from an officials' list printed for other years is no
                        # witness (1936's special session: Stanford, from the 1937-38 list; Moeur gave the message)
                        None if other_years and fm.get("governor_from") == "officials" else fm.get("governor"),
                        None if other_years and fm.get("governor_from") == "officials" else fm.get("governor_from"),
                        fm.get("date"),
                        fm.get("messages"),
                        fm.get("session_named"),
                        json.dumps(fm.get("source_pages") or []),
                        len(text),
                        z(text),
                    ),
                )
                text = re.sub(r"<!--[^>]*-->\n?", "", text)
                con.execute("INSERT INTO fts_messages VALUES (?,?,?)", (slug, year, text))
                counts["governor_messages"] += 1
                if fm.get("source") == message_pdf.SOURCE:  # read from Arizona Memory's item, not the Session Laws
                    for node, title, url in zip(
                        fm.get("source_nodes") or [], fm.get("source_titles") or [], fm.get("source_urls") or [], strict=False
                    ):
                        con.execute(
                            "INSERT OR REPLACE INTO message_items (node_id, session_slug, title, source_url) VALUES (?,?,?,?)",
                            (str(node), slug, title, url),
                        )
            counts["vetoes"] += index_session_vetoes(con, sdir / vetoes.OUT_NAME, slug, year)
            counts["ballot_measures"] += _index_session_measures(con, sdir, slug, year)
            cp = sdir / committees.OUT_NAME
            if cp.exists():
                cfm, crows = committees.load_session(cp)
                crows = committees.merge_names(crows)  # one seat per person per committee: "Cobb" and "Regina E. Cobb"
                # a committee filed as joint for want of a kind on its page (2003-2006): its members' chamber
                session_members = con.execute("SELECT chamber, name FROM members WHERE session_slug = ?", (slug,))
                if moved := committees.chambers_from_members(crows, [{"chamber": c, "name": n} for c, n in session_members]):
                    counts["committee_seats_chamber_from_roster"] = counts.get("committee_seats_chamber_from_roster", 0) + moved
                for r in crows:
                    sk, nk = name_keys(r["name"])
                    con.execute(
                        "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key,"
                        " source, as_of, carried_from) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            slug,
                            year,
                            r["chamber"],
                            r["committee"],
                            r["role"],
                            r["name"],
                            sk,
                            nk,
                            cfm.get("source"),
                            r.get("captured") or cfm.get("as_of"),
                            r.get("carried_from"),
                        ),
                    )
                    counts["committees"] += 1
    counts["ballot_measures_added"] = _index_reviewed_measures(con)
    counts["ballot_measures_same"] = _same_measures(con)
    counts["names_split"] = split_joined_names(con, log)
    counts["officer_roles"] = officer_roles(con, log)
    log(f"people: {counts}")
    return counts


REVIEWED_VOTES = Path(__file__).resolve().parent.parent / "data" / "review" / "ballot_measure_votes.tsv"


REVIEWED_MEASURES = Path(__file__).resolve().parent.parent / "data" / "review" / "ballot_measures_added.tsv"


# a page a ballot measure, veto or proclamation cites: "<volume folder>/pNNNN" (the store cites it by its volume)
_PAGE_REF = re.compile(r"[a-z0-9-]+/p\d{4}")


def _check_page_refs(pages: str, where: str, con: sqlite3.Connection | None = None, slug: str | None = None) -> None:
    """Fails the build on a pages cell that is not a JSON list of "<volume folder>/pNNNN" strings: 1970's Proposition
    102 once held [1040, 1049, 1067], and the server's citations of a measure's pages stopped on it. Given the index
    and the row's session, each folder must also be a volume of that session where the index holds the session's
    volumes (the store cites a page by its session's volume; a build of other sessions cannot check it)."""
    try:
        refs = json.loads(pages)
    except json.JSONDecodeError as e:
        raise ValueError(f"{where}: pages is not JSON: {pages!r}") from e
    bad = [r for r in refs if not isinstance(r, str) or not _PAGE_REF.fullmatch(r)] if isinstance(refs, list) else [refs]
    if bad:
        raise ValueError(f'{where}: pages must be "<volume folder>/pNNNN" strings, not {bad!r}')
    if con is None or slug is None:
        return
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'volumes'").fetchone():
        return
    dirs = {d for (d,) in con.execute("SELECT dir FROM volumes WHERE session_slug = ?", (slug,))}
    if dirs and (stray := sorted({r.rpartition("/")[0] for r in refs} - dirs)):
        raise ValueError(f"{where}: pages name {stray!r}, not a volume of {slug} ({sorted(dirs)})")


def _index_reviewed_measures(con: sqlite3.Connection, path: Path | None = None) -> int:
    """``REVIEWED_MEASURES``: a measure Council's memo does not list and no session's results file reads (1970's
    Proposition 102, the 1971 volume's proclamation and canvass), added where the index has no row for its session,
    number and election. Returns how many rows."""
    path = path or REVIEWED_MEASURES
    if not path.exists():
        return 0
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    n = 0
    for line in lines[1:]:
        slug, year, num, election, yes, no, kind, subject, pages, source = line.split("\t")
        _check_page_refs(pages, f"{path.name}: {slug} Proposition {num} ({election})", con, slug)
        if con.execute(
            "SELECT 1 FROM ballot_measures WHERE session_slug = ? AND number = ? AND election = ?", (slug, int(num), election)
        ).fetchone():
            continue
        con.execute(
            "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, description, pages,"
            " votes_source, subject, kind, kind_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (slug, int(year), int(num), election, int(yes), int(no), int(int(yes) > int(no)), subject, pages, source,
             subject, kind, "session laws"),
        )  # fmt: skip
        n += 1
    return n


def _reviewed_votes(path: Path | None = None) -> dict[tuple, tuple]:
    """``REVIEWED_VOTES`` by (session, number, election): (yes and no as read, yes and no as checked, the note)."""
    path = path or REVIEWED_VOTES
    out: dict[tuple, tuple] = {}
    if not path.exists():
        return out
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    for line in lines[1:]:
        slug, num, election, as_yes, as_no, yes, no, note = line.split("\t")
        out[(slug, int(num), election)] = ((int(as_yes), int(as_no)), (int(yes), int(no)), note)
    return out


def _index_session_measures(con: sqlite3.Connection, sdir: Path, slug: str, year: int) -> int:
    """A session's ballot measures (``elections.OUT_NAME``) as ``ballot_measures`` rows, each with Council's memo's
    subject, kind and note for its election and number (``council_elections.OUT_NAME``). Returns how many rows."""
    bp = sdir / elections.OUT_NAME
    if not bp.exists():
        return 0
    n = 0
    # Council's memo names each measure's subject plainly; the volume's description is OCR of the
    # printed results, sometimes the canvass's noise or a resolution's recital
    cmp_ = sdir / council_elections.OUT_NAME
    # by election and number: 1950's Prop. 102 on the general and on the special are two measures
    subjects = (
        {(m["number"], elections.election_key(m["election"])): m["description"] for m in elections.load_session(cmp_)}
        if cmp_.exists()
        else {}
    )
    cfm = frontmatter.read(cmp_)[0] if cmp_.exists() else {}
    kinds = json.loads(cfm.get("measure_kinds") or "{}")
    off_ballot = json.loads(cfm.get("measure_notes") or "{}")  # the memo's note for a measure with no votes
    council_years = {k[0] for _, k in subjects if k}
    # an election Council's memo does not list yet (2026's canvass before the memo): the kind the
    # unofficial count read from the ballot's own wording, kept when the canvass replaced the count
    from azlex_tools.elections import unofficial_results

    up = sdir / unofficial_results.MEASURES_NAME
    worded = json.loads(frontmatter.read(up)[0].get("measure_kinds") or "{}") if up.exists() else {}
    checked_votes = _reviewed_votes()
    for c in elections.load_session(bp):
        ey = str(c["election"] or "")[:4]
        mkey = council_elections.measure_key(c["number"], c["election"])
        # the measure's own election's kind; the year's other election's where the memo lists the number
        # only there (a volume reading a special's measure without the word "Special")
        other = str(c["number"]) if mkey.endswith("Special") else f"{c['number']} Special"
        found_kind = kinds.get(mkey) if mkey in kinds else kinds.get(other)
        kind, kind_source = (found_kind, "council memo") if ey in council_years else (None, None)
        unvoted = c["yes"] is None and c["no"] is None and ey in council_years
        why = off_ballot.get(mkey) if unvoted else None
        if kind is None and ey not in council_years and (k := worded.get(str(c["number"]))):
            kind, kind_source = k, "ballot wording"
        source = vlm.public_label(c.get("votes_from"))
        checked = checked_votes.get((slug, c["number"], c["election"]))
        if checked and (c["yes"], c["no"]) == checked[0]:
            # figures a human reviewer checked against the sources (2016's Prop 123, 2010's Prop 112 after its recount)
            c = {**c, "yes": checked[1][0], "no": checked[1][1], "passed": checked[1][0] > checked[1][1]}
            source = f"{source or 'page OCR'}; corrected: {checked[2]}"
        con.execute(
            "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, description, pages,"
            " votes_source, subject, kind, kind_source, not_on_ballot) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                slug,
                year,
                c["number"],
                c["election"],
                c["yes"],
                c["no"],
                None if c["passed"] is None else int(c["passed"]),
                c["description"],
                json.dumps(c["pages"]),
                source,
                subjects.get((c["number"], elections.election_key(c["election"]))),
                kind,
                kind_source if kind else None,
                why,
            ),
        )
        n += 1
    return n


def _one_slip(a: int, b: int) -> bool:
    """Two figures one misread digit apart (876,737 for 876,727)."""
    x, y = str(a), str(b)
    return len(x) == len(y) and sum(p != q for p, q in zip(x, y)) == 1


def _same_measures(con: sqlite3.Connection) -> int:
    """A contest printed twice, once from Council's election results memo and once read from a volume (the 1988
    general in 1989's and 1990's volumes; 1978's Prop 300 in 1979's regular and special; 1974's Prop 106 printed
    again in 1976's): the volume's row points at the memo's (``same_as``) where the number and yes votes agree (or
    differ by one misread digit) and its election, where read, is the memo's year. The memo's row takes the read
    election's kind ("1988" -> "1988 General"). Returns how many rows were marked."""
    memo = [
        r
        for r in con.execute(
            "SELECT id, number, election, yes, year FROM ballot_measures WHERE votes_source LIKE 'Legislative Council%'"
        )
        if r[3] is not None and r[2]
    ]
    n = 0
    for mid, number, election, yes, _ in memo:
        ey = str(election)[:4]
        for oid, oelection, oyes in con.execute(
            "SELECT id, election, yes FROM ballot_measures WHERE number = ? AND id != ? AND same_as IS NULL"
            " AND (votes_source IS NULL OR votes_source NOT LIKE 'Legislative Council%') AND yes IS NOT NULL",
            (number, mid),
        ).fetchall():
            if oelection and str(oelection)[:4] != ey:
                continue
            if oyes != yes and not _one_slip(oyes, yes):
                continue
            con.execute("UPDATE ballot_measures SET same_as = ? WHERE id = ?", (mid, oid))
            if oelection and len(str(oelection)) > 4 and str(election) == ey:
                con.execute("UPDATE ballot_measures SET election = ? WHERE id = ?", (oelection, mid))
                election = oelection
            n += 1
    n += _misnumbered_measures(con)
    n += _reprinted_measures(con)
    con.execute(
        "UPDATE ballot_measures SET kind = (SELECT m.kind FROM ballot_measures m WHERE m.id = ballot_measures.same_as)"
        " WHERE same_as IS NOT NULL AND kind IS NULL"
    )
    # a reprint read with no election (a special session's volume printing the last election's results under no
    # heading the reader takes: 1976's, 1978's, 1979's and 1980's) is of the election of the contest it points at
    con.execute(
        "UPDATE ballot_measures SET election = (SELECT m.election FROM ballot_measures m WHERE m.id = ballot_measures.same_as)"
        " WHERE same_as IS NOT NULL AND (election IS NULL OR election = '')"
    )
    return n


def _reprinted_measures(con: sqlite3.Connection) -> int:
    """A special session's volume printing the last election's results again, read with no election (the 1974 general
    in the 1976 special session's volume, 1976's in 1978's): a row the passes above left alone, because its votes were
    not read (1976's Proposition 105) or its yes votes were misread by more than a digit (1978's 200: "207,369" for
    207,639), points at the row of the election the session's other reprints are of, where that election has the
    number and, if no votes were read at all, nothing disagrees; if they were, the no votes agree. Returns how many."""
    loose = con.execute(
        "SELECT id, session_slug, number, yes, no FROM ballot_measures WHERE same_as IS NULL"
        " AND (election IS NULL OR election = '') ORDER BY id"
    ).fetchall()
    n = 0
    for rid, slug, number, yes, no in loose:
        of = con.execute(
            "SELECT DISTINCT t.session_slug, t.election FROM ballot_measures b JOIN ballot_measures t ON t.id = b.same_as"
            " WHERE b.session_slug = ? AND (b.election IS NULL OR b.election = '')",
            (slug,),
        ).fetchall()
        if len(of) != 1:
            continue
        hit = con.execute(
            "SELECT id, yes, no FROM ballot_measures WHERE session_slug = ? AND election = ? AND number = ? AND same_as IS NULL",
            (*of[0], number),
        ).fetchall()
        if len(hit) == 1 and ((yes is None and no is None) or (no is not None and no == hit[0][2])):
            con.execute("UPDATE ballot_measures SET same_as = ? WHERE id = ?", (hit[0][0], rid))
            n += 1
    return n


_NOT_SHOWN_AS = re.compile(r"^\[votes not shown: read the same as Proposition (\d+)'s, one number misread\]")


def _misnumbered_measures(con: sqlite3.Connection) -> int:
    """A volume's printing of a contest under a misread number, pointed at the contest's row (``same_as``): no two
    measures of one election poll the same yes and no, so where two rows of an election do, the one whose number
    Council's memo lists keeps them (1980's Proposition 300, which the governor's proclamation prints again as "800";
    the volume read the "800" first). A row ``elections.parse`` held back with no votes, its description saying it read
    the same as another number's (1992's "166", Proposition 100 misread), points at that number's row of its session
    and election. Returns how many rows were marked."""
    rows = con.execute(
        "SELECT id, session_slug, number, election, yes, no, votes_source, subject, description FROM ballot_measures"
        " WHERE same_as IS NULL"
    ).fetchall()
    n = 0
    groups: dict[tuple, list] = collections.defaultdict(list)
    for r in rows:
        key = elections.election_key(r[3])
        if key and r[4] is not None and r[5] is not None:
            groups[(key, r[4], r[5])].append(r)
    for same in groups.values():
        if len({r[2] for r in same}) < 2:
            continue  # one number printed twice: the memo pass above, or a reprint
        # the memo lists the number: its votes came from the memo or match it, or the memo gives its subject
        listed = {r[2] for r in same if "Legislative Council" in (r[6] or "") or r[7]}
        if len(listed) != 1:
            continue
        keep = min((r for r in same if r[2] in listed), key=lambda r: r[0])
        for r in same:
            if r[2] not in listed and "Legislative Council" not in (r[6] or ""):
                con.execute("UPDATE ballot_measures SET same_as = ? WHERE id = ?", (keep[0], r[0]))
                n += 1
    by_number: dict[tuple, int] = {}
    for r in con.execute("SELECT id, session_slug, election, number, same_as FROM ballot_measures ORDER BY id"):
        by_number.setdefault((r[1], r[2], r[3]), r[4] or r[0])
    for r in rows:
        m = _NOT_SHOWN_AS.match(r[8] or "")
        if m and r[4] is None and r[5] is None and (target := by_number.get((r[1], r[3], int(m[1])))) and target != r[0]:
            con.execute("UPDATE ballot_measures SET same_as = ? WHERE id = ?", (target, r[0]))
            n += 1
    return n


def _session_rosters(con: sqlite3.Connection, slug: str, year: int) -> tuple[dict, dict]:
    """Each chamber's roster for resolving a session's names (``journal_votes.resolve``): the session's own, else its
    legislature's regular one of the year; and the Legislature's other rosters, for a member who left before the
    session's roster was printed: the regular roster of the year before (2010's Paton resigned in February; Antenori
    moved to the Senate in March), then the year's other sessions' (1991's Representative Ruiz, appointed to the
    Senate, is on the House roster of that year's special session, not the regular one's). Never a former
    Legislature's: a new one's first session has no year before (1995's "BURNS B" is not the 1994 House's Brenda
    Burns, who sat in the 1995 Senate). A surname is taken from the first of these rosters that has it."""

    def roster(s, chamber):
        return [
            dict(
                zip(
                    ("id", "surname_key", "name_key", "district", "counties", "name", "from", "seated", "until"),
                    (*r[:6], journal_votes.seated_from(r[6]), *journal_votes.tenure(r[6])),
                )
            )
            for r in con.execute(
                "SELECT id, surname_key, name_key, district, counties, name, note FROM members"
                " WHERE session_slug = ? AND chamber = ?",
                (s, chamber),
            )
        ]

    leg = legislature_for_year(year)
    regular = tosa.regular_slug(year)
    specials = [
        s
        for (s,) in con.execute("SELECT DISTINCT session_slug FROM members WHERE year = ? ORDER BY session_slug", (year,))
        if s != regular and s.startswith(regular.split("-legislature-")[0] + "-legislature-")
    ]
    own, earlier = {}, {}
    for chamber in ("senate", "house"):
        used = None
        for s in (slug, regular):
            if got := roster(s, chamber):
                own[chamber], used = got, s
                break
        others = [tosa.regular_slug(year - 1)] if legislature_for_year(year - 1) == leg else []
        others += [s for s in (regular, *specials) if s not in (slug, used)]
        earlier[chamber] = []
        held: set = set()
        for s in others:
            got = roster(s, chamber)
            earlier[chamber] += [r for r in got if r["surname_key"] not in held]
            held |= {r["surname_key"] for r in got}
    return own, earlier


_NONE_TAKEN = cast("set[int]", frozenset())  # journal_votes.resolve's own default: no member taken


def _resolve(printed: str, roster: list[dict], earlier: list[dict], day=None, taken: set[int] = _NONE_TAKEN) -> int | None:
    """``journal_votes.resolve`` on the session's roster; a surname it does not hold, on the year before's (that
    member's entry there)."""
    mid = journal_votes.resolve(printed, roster, day, taken)
    if mid is None and earlier:
        key = journal_votes.voter(printed)[0]
        if key and not any(r["surname_key"] == key for r in roster):
            mid = journal_votes.resolve(printed, [r for r in earlier if r["surname_key"] == key], day, taken)
        elif key and (initial := journal_votes.voter(printed)[1]):
            # the surname is a sitting member's but the printed initial is no sitting one's ("Miranda R", 2012,
            # with Catherine Miranda sitting): a member of it the year before of that initial, who has left
            seated = {r["name_key"][:1] for r in roster if r["surname_key"] == key}
            if initial[0].lower() not in seated:
                gone = [r for r in earlier if r["surname_key"] == key and r["name_key"][:1] == initial[0].lower()]
                if gone:
                    mid = journal_votes.resolve(printed, gone, day, taken)
    return mid


def _other_chamber(printed: str, roster: list[dict], other: list[dict], day=None) -> int | None:
    """A sponsor the sponsor's own chamber's roster has no member for, on the session's other chamber's roster: where
    its surname is no member's of the own chamber, or the initial printed with it fits none of them (1995's House
    "BURNS B", with only Robert Burns in the House: Senator Brenda Burns), the one member of the other chamber of
    that surname it fits. Only where the initial settles it: a bare surname is no other chamber's member here (see
    ``_bill_file_sponsor_member``). A surname only, no near spelling."""
    key, initial, _ = journal_votes.voter(printed)
    if not key or not initial or not other:
        return None
    own = [r for r in roster if r["surname_key"] == key]
    if own and journal_votes.resolve(printed, own, day) is not None:
        return None
    return journal_votes.resolve(printed, [r for r in other if r["surname_key"] == key], day)


def _initialled(rows: list[dict]) -> dict[str, set[str]]:
    """The surnames a session's bill status lists print with an initial ("Rios P"), each with its initials."""
    out: dict[str, set[str]] = {}
    for r in rows:
        if r.get("source") == "status overview" and (m := re.match(r"^(\S+(?:\s\S+)*?)\s+([A-Z])$", r["name"].strip())):
            out.setdefault(fold(m[1]).split(" ")[-1], set()).add(m[2])
    return out


def _status_sponsor(
    r: dict, rosters: dict, earlier: dict, year: int, initialled: dict[str, set[str]] | None = None
) -> tuple[int | None, str]:
    """A bill status sponsor's member and chamber. An overview lists both chambers' sponsors under the bill's chamber:
    a name no member of that roster fits is tried on the other chamber's roster of the session (1997 SB1357's House
    sponsors Allen, Anderson, Knaperek, Marsh), and takes that chamber where one member there fits. A bare surname
    one member of each chamber bears, where the session's lists print the bill's chamber's member with an initial
    (``initialled``: "Rios P" for Senator Pete Rios, 1999-2000), is the other chamber's member: 1999 SB1291 lists
    "Rios P" and "Rios", Senator and Representative Rebecca Rios."""
    chamber = r["chamber"]
    if r.get("source") == "status overview" and initialled and re.fullmatch(r"[A-Za-zÀ-ÿ'’-]+", r["name"].strip()):
        other = "house" if chamber == "senate" else "senate"
        sur = fold(r["name"].strip())
        here = [m for m in rosters.get(chamber, []) if m["surname_key"] == sur]
        there = [m for m in rosters.get(other, []) if m["surname_key"] == sur]
        given = lambda m: fold((m.get("name") or "").partition(",")[2]).strip()[:1].upper()  # noqa: E731
        if (
            len(here) == 1
            and len(there) == 1
            and given(here[0]) in initialled.get(sur, set())
            and given(there[0]) != given(here[0])
        ):
            return there[0]["id"], other
    if tm := re.match(r"(?i)(Senators?|Representatives?)\s+(\S.*)$", r["name"].strip()):
        # a name printed with its title (a row written before introduced lists switched chamber at a title mid-list:
        # 2006 HB2772's "Senators Aguirre" under the House): that chamber's member, not the House's Amanda Aguirre
        chamber = "senate" if tm.group(1).lower().startswith("sen") else "house"
        return _resolve(tm.group(2), rosters.get(chamber, []), earlier.get(chamber, []), f"{year}-01-01"), chamber
    if r.get("source") == "status overview":
        # a surname no member of that chamber bears but one of the other's does: that member, not a near name in the
        # bill's chamber (1997's Senator Henderson had been linked to Representative Anderson, Representative Salinger
        # to Senator Springer)
        other = "house" if chamber == "senate" else "senate"
        sur = fold(re.sub(r"\s+[A-Z]{1,2}$", "", r["name"].strip())).split(" ")[-1]
        here = any(m["surname_key"] == sur for m in rosters.get(chamber, []))
        there = [m for m in rosters.get(other, []) if m["surname_key"] == sur]
        if not here and there and (mid := _resolve(r["name"], rosters.get(other, []), [], f"{year}-01-01")) is not None:
            return mid, other
    mid = _resolve(r["name"], rosters.get(chamber, []), earlier.get(chamber, []), f"{year}-01-01")
    if mid is None and r.get("source") == "status overview":
        other = "house" if chamber == "senate" else "senate"
        if (mid := _resolve(r["name"], rosters.get(other, []), [], f"{year}-01-01")) is not None:
            chamber = other
    return mid, chamber


def _sponsor_name(name: str, roster: list[dict]) -> str:
    """A history's sponsor with what it prints after the name taken off: a note ("Farnsworth D (introduced with
    permission of Committee on Rules)", "Allen C (by request)"), the bill's subject after a dot or run into the name
    (2007: "Gray L · planned communities", "Waringappropriation", "Gray Ltechnical correction"); and a surname of two
    or three words printed by its first ("Stahl" for Stahl Hamilton, "De Los" for De Los Santos)."""
    n = re.sub(r"\s*\(.*$", "", name)
    n = re.split(r"\s*[·•]\s*|\s+-\s+|-\s+(?=\d)", n)[0].strip()
    words = fold(n)
    if not roster or any(r["surname_key"] == words.split(" ")[-1] for r in roster):
        return n
    # the subject run in: the longest roster surname the name starts with, then an initial if one follows
    key = re.sub(r"[^a-z]", "", words)
    best: str | None = max(
        (k for r in roster if (k := r["surname_key"]) and len(k) >= 4 and key.startswith(k) and len(key) >= len(k) + 3),
        key=len,
        default=None,
    )
    if best and (m := re.match(rf"^((?i:{'[^A-Za-z]*'.join(best)}))\s*([A-Z]{{1,2}}(?=[a-z\s]|$))?", n)):
        return m[1] + (f" {m[2]}" if m[2] else "")
    found = {
        r["surname_key"]
        for r in roster
        if r["surname_key"] and re.search(rf"(?:^| ){re.escape(words)} (?:\w+ )?{r['surname_key']}$", r["name_key"] or "")
    }
    return f"{n} {found.pop()}" if len(found) == 1 else n


# the next chapter's running title printed after an act's filing line ("Filed in the Office of the Secretary of State
# July 6, 2022." / "ARIZONA MOTION PICTURE PRODUCTION PROGRAM— INCOME TAX CREDITS", 2022 ch. 386), and the volume's
# running head ("170 LAWS OF ARIZONA"): not the act's text. A measure's printed vote ("301 YES — 223,335") is kept.
_FILED = re.compile(r"Filed\s+in\s+the\s+Office\s+of\s+the\s+Secretary\s+of\s+State[^\n]*")


def _trim_trailer(text: str) -> str:
    if not text or not (m := list(_FILED.finditer(text))):
        return text
    head, tail = text[: m[-1].end()], text[m[-1].end() :]
    lines = [l for l in tail.split("\n") if l.strip()]
    if not lines or any(re.search(r"[a-z]", l) for l in lines):
        return text  # ordinary text after the filing line: left as it is
    kept = [l for l in lines if re.search(r"\b(?:YES|NO)\b\W*[\d,]{3,}", l)]
    return head + "".join(f"\n\n{l.strip()}" for l in kept)


def index_history_checks(con: sqlite3.Connection, root: Path, log) -> dict:
    """``floor_votes.history_check`` from each session's ``floor-vote-history.md`` (``journal_tallies``): the note of
    a vote whose counts a journal's history of bills confirms or prints otherwise, on the vote of that chamber, date,
    bill, page and counts (the first such not yet noted)."""
    counts = {"confirmed": 0, "differs": 0, "unplaced": 0}
    for _, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{journal_tallies.OUT_NAME}")):
            for c in journal_tallies.load_session(path):
                row = con.execute(
                    "SELECT id FROM floor_votes WHERE session_slug = ? AND chamber = ? AND date = ? AND measure = ?"
                    " AND page IS ? AND COALESCE(yes, 0) = ? AND COALESCE(no, 0) = ?"
                    " AND COALESCE(not_voting, 0) + COALESCE(excused, 0) + COALESCE(absent, 0) = ?"
                    " AND history_check IS NULL ORDER BY id LIMIT 1",
                    (path.parent.name, c["chamber"], c["date"], c["bill"], c["page"], c["yes"], c["no"], c["nv"]),
                ).fetchone()
                if row is None:
                    counts["unplaced"] += 1
                    continue
                con.execute("UPDATE floor_votes SET history_check = ? WHERE id = ?", (c["note"], row[0]))
                counts[c["kind"]] += 1
    log(f"floor votes checked against the histories of bills: {counts}")
    return counts


# the journal's own sentence run on after a measure's title ("..., and declaring an emergency, was read the third time in
# full, and passed the House by the following vote:", 1949)
_TITLE_TAIL = re.compile(
    r",?\s+(?:was|were)\s+(?:read|taken up|placed|again read|considered)\b.*$|,?\s+(?:and\s+)?(?:passed|failed)\b[^.]*"
    r"\bby the following vote\b.*$|\s*by the following vote\b.*$",
    re.I | re.S,
)


def vote_title(title: str | None) -> str | None:
    """A floor vote's measure title without the journal's sentence that follows it on the day page."""
    if not title:
        return title
    return _TITLE_TAIL.sub("", title).rstrip(" ,;:") or title


class _BillActs:
    """A session's acts by the bill each was enacted from, for a bill's records (its votes, sponsors, versions, notes)
    to join. Acts and resolutions only: a measure reprints an act under the act's bill (2019's Prop 305 is 2017's
    SB 1431, ch. 139), not that session's bill of the number. Where two share a bill: the record's year's (a slug
    mis-catalogued under another year is another session), the kind its number is (2019's
    SJR 1001, chaptered too, is the resolution), then the one printed and signed (1954's SB 1 is appendix A, not the
    stub of ch. 64); for a record of a day, the act signed first on or after it (1952's HB 12 was ch. 3, signed
    February 26, then ch. 55, signed March 18: its March readings are ch. 55's). Otherwise no act: not a guess."""

    def __init__(self, con: sqlite3.Connection, slug: str, year: int | None = None):
        self._by: dict[str, list[tuple]] = collections.defaultdict(list)
        for aid, bill, kind, signed, units, y in con.execute(
            "SELECT id, bill, kind, signed_date, units_total, year FROM acts WHERE session_slug = ? AND bill IS NOT NULL"
            " AND kind IN ('act', 'resolution') ORDER BY id",
            (slug,),
        ):
            self._by[bill].append((aid, kind, signed, units or 0, y))
        self.year = year

    def get(self, bill: str | None, date: str | None = None) -> int | None:
        cands = self._by.get(bill or "", [])
        if len(cands) > 1 and self.year:  # a mis-catalogued title's slug under another year is another session
            cands = [c for c in cands if c[4] == self.year] or cands
        if len(cands) > 1:
            kind = "resolution" if _RESOLUTION_BILL.fullmatch(bill or "") else "act"
            cands = [c for c in cands if c[1] == kind] or cands
        if len(cands) > 1:
            cands = [c for c in cands if c[2] and c[3]] or cands
        if len(cands) > 1 and date:
            after = sorted((c for c in cands if c[2] and c[2] >= date), key=lambda c: c[2])
            cands = after[:1] if after and (len(after) == 1 or after[0][2] != after[1][2]) else []
        return cands[0][0] if len(cands) == 1 else None

    def __contains__(self, bill: str | None) -> bool:
        return self.get(bill) is not None


def _one_name_each(printed: list[str], ids: list[int | None], members: list[dict]) -> list[int | None]:
    """A roll call's member ids, none on a member two distinct names of it came to (2000's House "Mike Gardner" and
    "Wayne Gardner" on a roster of one Gardner; 1951's "Simms" and "Sims" on Carl Sims) unless one of the names alone
    settles it (``journal_votes.settles``: "Mike Gardner" is Mike Gardner): which of them the member is the names do
    not say, so none is linked. ``members``: the rosters the ids are from."""
    by_id = {r["id"]: r for r in members}
    names: dict[int, set[str]] = collections.defaultdict(set)
    for p, i in zip(printed, ids):
        if i:
            names[i].add(" ".join(p.split()))
    keep = {}
    for i, ps in names.items():
        if len(ps) > 1:
            settled = [p for p in ps if i in by_id and journal_votes.settles(p, by_id[i])]
            keep[i] = settled[0] if len(settled) == 1 else None
    return [i if not i or i not in keep or keep[i] == " ".join(p.split()) else None for p, i in zip(printed, ids)]


def _seated_on(r: dict, day: str | None) -> bool:
    """Whether a roster member held the seat on ``day``: not before the day the roster's note says they were seated
    or sworn in, nor after the day it says they resigned, died or were expelled (``journal_votes.tenure``)."""
    if not day:
        return True
    start = r.get("from") or r.get("seated")
    return not (start and start > day) and not (r.get("until") and r["until"] < day)


def _floor_vote_member_ids(printed: list[str], roster: list[dict], before: list[dict], day, checked: bool) -> list[int | None]:
    """Each name of a floor roll call on the roster member it is (``_resolve``): first by the name alone and the day,
    then the rest against the members the vote names besides; none where two names come to one member. Never a
    member not seated on the vote's day (``_seated_on``): 2010's "1(avanagh" in March is no Kimberly Yee, seated in
    August; 2002's "Noemi Norris" in the fifth special session is not Debora Norris, who resigned in May."""
    roster = [r for r in roster if _seated_on(r, day)]
    before = [r for r in before if _seated_on(r, day)]
    ids = [_resolve(p, roster, before, day) for p in printed]
    taken = {i for i in ids if i}
    ids = [i or _resolve(p, roster, before, day, taken) for i, p in zip(ids, printed)]
    # a name still unread is one of the members the vote does not name elsewhere: 2007's "Flalce" is Flake once Hale
    # is named; kept only where no two names come to the same member, and only on a vote whose checks pass (a list
    # the journal printed short or doubled leaves the wrong members unnamed)
    taken = {i for i in ids if i} if not checked else {r["id"] for r in roster}
    rest = [r for r in roster if r["id"] not in taken]
    again = [i or journal_votes.resolve(p, rest, day) for i, p in zip(ids, printed)]
    twice = {i for i in again if i and again.count(i) > 1}
    ids = [i if i or j in twice else j for i, j in zip(ids, again)]
    ids = _one_name_each(printed, ids, [*roster, *before])
    # a vote whose checks pass naming as many as are seated that day, every name read but one: that name is the one
    # member it leaves unnamed, where the two are alike (1985 Senate, HB 2450's final reading: "Tilarelson", "H" read as
    # "Til", the one name unread and Harelson the one senator unnamed)
    if not checked and len(printed) == len(roster) and ids.count(None) == 1:
        left = [r for r in roster if r["id"] not in set(ids)]
        key = journal_votes.voter_parts(printed[ids.index(None)])[0]
        if (
            len(left) == 1
            and key
            and difflib.SequenceMatcher(None, key, left[0]["surname_key"] or "", autojunk=False).ratio() >= 0.7
        ):
            ids[ids.index(None)] = left[0]["id"]
    return ids


def index_floor_votes(con: sqlite3.Connection, root: Path, log) -> dict:
    """The journals' floor roll calls written beside each session (``floor-votes.md``), each on its act where the
    session enacted the measure, and each name on the session's roster member it is where exactly one fits (a special
    session's on its legislature's regular roster of the year: the journals list no members for it)."""
    counts = {"votes": 0, "with_act": 0, "names": 0, "names_resolved": 0, "votes_with_checks": 0}
    tally = {"yes": "yes", "no": "no", "not voting": "not_voting", "excused": "excused", "absent": "absent", "vacant": "vacant"}
    for year, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{journal_votes.OUT_NAME}")):
            slug = path.parent.name
            fm, votes = journal_votes.load_session(path)
            acts_by_bill = _BillActs(con, slug, year)
            rosters_by, earlier_by = _session_rosters(con, slug, year)
            urls = fm.get("source_url") or []
            for item in fm.get("sworn_in") or []:  # "Sylvia Allen 2008-06-16": that member's first day
                who, day = item.rsplit(" ", 1)
                sk, nk = name_keys(who)
                for roster in rosters_by.values():
                    fits = [r for r in roster if r["surname_key"] == sk and (r["name_key"] or "").split()[:1] == nk.split()[:1]]
                    if len(fits) == 1 and not fits[0]["from"]:
                        fits[0]["from"] = day
            for v in votes:
                n: dict = {k: None for k in tally.values()}
                for b in v["tallies"]:
                    if b["kind"] in tally:
                        n[tally[b["kind"]]] = b["count"] if b["count"] is not None else len(b["names"])
                # an outcome counted from the names (the printed ayes misread: 2006 Senate HB2863, 22 named, "2"
                # printed): the ayes are the names, the printed count kept in the checks and the note, in words
                named = journal_votes.named_ayes(v["notes"])
                if named is not None:
                    n["yes"] = named
                    v["notes"] = [
                        f"{named} ayes named; the journal prints {nt.rsplit(' ', 2)[-2]}"
                        if nt.startswith("outcome counted from the names:")
                        else nt
                        for nt in v["notes"]
                    ]
                act = acts_by_bill.get(v["measure"], v["date"]) if v["measure"] else None
                cur = con.execute(
                    "INSERT INTO floor_votes (session_slug, year, chamber, date, measure, act_id, motion, outcome,"
                    " outcome_basis, emergency, title, context, yes, no, not_voting, excused, absent, vacant, checks,"
                    " notes, page, source, source_url, read_by, question, amendment_by)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        slug,
                        year,
                        v["chamber"],
                        v["date"],
                        v["measure"],
                        act,
                        v["motion"],
                        v["outcome"],
                        v["outcome_basis"],
                        # a vote the journal marks "Without Emergency" passed the bill without the clause: no emergency
                        # vote, though a file written before that rule says so (the note keeps the journal's words)
                        int(v["emergency"] and not any(journal_votes.without_emergency(nt) for nt in v["notes"])),
                        vote_title(v["title"]),
                        v["context"],
                        n["yes"],
                        n["no"],
                        n["not_voting"],
                        n["excused"],
                        n["absent"],
                        n["vacant"],
                        json.dumps(v["checks"]) if v["checks"] else None,
                        json.dumps(v["notes"]) if v["notes"] else None,
                        v.get("page"),
                        fm.get("source"),
                        v.get("url") or next((u for u in urls if v["chamber"] in u.lower()), None),  # azsenate.gov, azhouse.gov
                        v.get("read_by"),
                        *journal_votes.question(v),
                    ),
                )
                counts["votes"] += 1
                counts["with_act"] += act is not None
                counts["votes_with_checks"] += bool(v["checks"])
                roster, before = rosters_by.get(v["chamber"], []), earlier_by.get(v["chamber"], [])
                named = [(b["kind"], p) for b in v["tallies"] if b["kind"] != "vacant" for p in b["names"]]
                ids = _floor_vote_member_ids([p for _, p in named], roster, before, v["date"], bool(v["checks"]))
                for (kind, printed), mid in zip(named, ids):
                    con.execute(
                        "INSERT INTO floor_vote_members (vote_id, vote, printed, member_id) VALUES (?,?,?,?)",
                        (cur.lastrowid, kind, printed, mid),
                    )
                    counts["names"] += 1
                    counts["names_resolved"] += mid is not None
    # "AYES 57 ... NOT VOTING 3" with no NAYS line (the journals and bill-status pages print none for none): where the
    # other counts fill the chamber, its 60 or 30 seats, the nays are 0; a tally that does not is left unread (null)
    counts["nays_none_printed"] = con.execute(
        "UPDATE floor_votes SET no = 0 WHERE no IS NULL AND yes IS NOT NULL AND yes + COALESCE(not_voting, 0)"
        " + COALESCE(excused, 0) + COALESCE(absent, 0) + COALESCE(vacant, 0) = CASE chamber WHEN 'house' THEN 60 ELSE 30 END"
    ).rowcount
    log(f"floor votes: {counts}")
    return counts


_CHAMBER_OF = {"state senator": "senate", "state representative": "house"}


def index_candidate_filings(con: sqlite3.Connection, log, path: Path | None = None) -> dict:
    """The candidates who filed, wrote in or withdrew (``data/research/sos/candidates.jsonl``, 1998-2016), each on the
    person whose election rows carry the same full name (exactly one person; after ``_link_persons``)."""
    from azlex_tools.elections import canvass_results, sos_candidates

    path = path or sos_candidates.OUT
    counts = {"filings": 0, "linked": 0}
    if not path.is_file():
        log(f"candidate filings: {path} not found, none indexed")
        return counts
    names: dict[str, set] = collections.defaultdict(set)
    for name, pid, url in con.execute(
        "SELECT candidate, person_id, source_url FROM election_results WHERE person_id IS NOT NULL"
    ):
        if not _older_return(url):  # the filings (1998-2016) by the canvasses' names, not the older returns'
            names[fold(name)].add(pid)
    for line in path.read_text().splitlines():
        r = json.loads(line)
        office, district = canvass_results.office_of(r.get("office") or "")
        pids = names.get(fold(r["name"]), set())
        pid = next(iter(pids)) if len(pids) == 1 and len(fold(r["name"]).split()) >= 2 else None
        con.execute(
            "INSERT INTO candidate_filings (year, election, office, district, office_printed, party, candidate,"
            " name_printed, kind, status, status_date, filed, source_url, person_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["year"], r["election"], office, district, r.get("office"), r.get("party"), r["name"],
             r.get("name_printed"), r.get("kind"), r.get("status"), r.get("status_date"), r.get("filed"),
             r.get("source_url"), pid),
        )  # fmt: skip
        counts["filings"] += 1
        counts["linked"] += pid is not None
    log(f"candidate filings: {counts}")
    return counts


def _historical_canvass(root: Path) -> Path | None:
    """Where the 1911-1990 returns' readings are written (``historical_canvass.OUT_ROOT``, untracked research data),
    in the checkout whose ``ars`` tree ``root`` is; None unless ``AZLEX_HISTORICAL_CANVASS=1``. They are held out of
    the build until a second reading checks them (the user's decision, 2026-11-23: about half their rows sum to the
    printed totals, and some names and race headings are misread)."""
    import os

    if os.environ.get("AZLEX_HISTORICAL_CANVASS") != "1":
        return None
    from azlex_tools.elections import historical_canvass

    return root.parent / historical_canvass.OUT_ROOT


def _election_files(root: Path, historical: Path | None = None, skipped: dict[str, int] | None = None):
    """Each session's election rows: every canvass first, then the older returns and canvasses Arizona Memory holds
    (1911-1990, ``azlex_tools.elections.historical_canvass``, written in the same form under ``historical``) for the
    elections no canvass beside the sessions has rows for, then the unofficial counts of the elections neither has
    (the canvass replaces an unofficial count whichever session's folder either was written beside).

    An election's canvass rows come from one file only: the one beside the session the election chose
    (``canvass_results.session_for``), else the first. A canvass written beside its election's own year's session
    before the next session's folder existed (the 2026 general beside the 57th Legislature's 2nd regular session,
    then again beside the 58th's 1st) is not read twice; ``skipped`` counts the rows left out, by election and file."""
    from azlex_tools.elections import canvass_results, unofficial_results

    files = [
        (year, path.parent.name, canvass_results.load_session(path)[1])
        for year, ydir in _year_dirs(root)
        for path in sorted(ydir.glob(f"*/{canvass_results.OUT_NAME}"))
    ]
    owner: dict[str, tuple[int, str]] = {}
    for year, slug, rows in files:
        for e in {r["election"] for r in rows}:
            if e not in owner or (year, slug) == canvass_results.session_for(int(e[:4])):
                owner[e] = (year, slug)
    canvassed: set[str] = set(owner)
    for year, slug, rows in files:
        kept = [r for r in rows if owner[r["election"]] == (year, slug)]
        if skipped is not None:
            for r in rows:
                if owner[r["election"]] != (year, slug):
                    k = f"{r['election']} beside {slug}"
                    skipped[k] = skipped.get(k, 0) + 1
        yield year, slug, kept, None, None
    older: set[str] = set()
    if historical is not None and historical.is_dir():
        for year, ydir in _year_dirs(historical):
            for path in sorted(ydir.glob(f"*/{canvass_results.OUT_NAME}")):
                _, rows = canvass_results.load_session(path)
                rows = [r for r in rows if r["election"] not in canvassed]
                older.update(r["election"] for r in rows)
                yield year, path.parent.name, rows, None, None
    canvassed |= older
    for year, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{unofficial_results.OUT_NAME}")):
            fm, rows = unofficial_results.load_session(path)
            rows = [r for r in rows if r["election"] not in canvassed]
            yield year, path.parent.name, rows, unofficial_results.STATUS, fm.get("as_of")


def _county_race(r: dict) -> str | None:
    """The county a legislative race before 1966 was the county's own (its one county's figures): until then each
    county elected its own Senators and Representatives."""
    if int(str(r["election"])[:4]) >= 1966 or len(r.get("counties") or {}) != 1:
        return None
    return next(iter(r["counties"]))


def _county_member(con: sqlite3.Connection, candidate: str, chamber: str, county: str, slug: str, year: int) -> int | None:
    """The roster member a county's legislative candidate is: of the chamber and county and of that surname, the given
    names agreeing, in the session chosen, the legislature's other sessions, then the sessions before (an incumbent
    who lost)."""
    same_leg = [x for (x,) in con.execute(
        "SELECT slug FROM sessions WHERE slug LIKE ? AND slug != ? ORDER BY convened",
        (slug.split("legislature-")[0] + "legislature-%", slug),
    )]  # fmt: skip
    sk = name_keys(candidate)[0]
    for s in (slug, *same_leg, tosa.regular_slug(year - 1), tosa.regular_slug(year - 2)):
        fits = [
            f
            for f in con.execute(
                "SELECT id, name, counties FROM members WHERE session_slug = ? AND chamber = ? AND surname_key = ?",
                (s, chamber, sk),
            ).fetchall()
            if county.lower() in (f[2] or "").lower() and _given_fits(candidate, f[1])
        ]
        if len(fits) == 1:
            return fits[0][0]
    return None


def index_election_results(con: sqlite3.Connection, root: Path, log, historical: Path | None = None) -> dict:
    """The canvasses' candidates written beside each session (``election-results.md``), a legislative candidate on
    the roster member of the chamber and district of that surname: the session's own (the one elected), else the
    session before's (an incumbent who lost). An election no canvass has rows for yet takes the unofficial count
    written beside its session (``election-results-unofficial.md``, ``status`` "unofficial")."""
    from azlex_tools.elections import unofficial_results

    counts = {"candidates": 0, "checked": 0, "legislative": 0, "linked": 0, "unofficial": 0}
    skipped: dict[str, int] = {}
    for year, slug, rows, status, as_of in _election_files(root, historical, skipped):
        # how many of a race's candidates have each surname: a given name rules out no member only for the one
        surnames = collections.Counter((r["election"], r["office"], r["district"], name_keys(r["candidate"])[0]) for r in rows)
        for r in rows:
            mid = None
            if (t := unofficial_results.TICKET.match(r["candidate"])) and not r.get("candidate_printed"):
                # a joint ticket (Governor and Lieutenant Governor, 2026 on): the row is the first named, as the
                # unofficial count gives it, the ticket as printed beside it
                r = {**r, "candidate": t["first"], "candidate_printed": r["candidate"]}
            chamber = _CHAMBER_OF.get((r["office"] or "").lower())
            county = _county_race(r)
            if chamber and county:
                # a county's own race (until 1966 each county elected its members; ``district`` is the county's House
                # district where it had several): the roster member of the chamber and county of that surname
                counts["legislative"] += 1
                mid = _county_member(con, r["candidate"], chamber, county, slug, year)
                counts["linked"] += mid is not None
            elif chamber and r["district"]:
                counts["legislative"] += 1
                sk = name_keys(r["candidate"])[0]
                # the session chosen, the same legislature's other sessions (a roster page one lost: 1975's district
                # 3), then the sessions before (an incumbent who lost)
                same_leg = [x for (x,) in con.execute(
                    "SELECT slug FROM sessions WHERE slug LIKE ? AND slug != ? ORDER BY convened",
                    (slug.split("legislature-")[0] + "legislature-%", slug),
                )]  # fmt: skip
                for s in (slug, *same_leg, tosa.regular_slug(year - 1), tosa.regular_slug(year - 2)):
                    fits = con.execute(
                        "SELECT id, name FROM members WHERE session_slug = ? AND chamber = ? AND district = ? AND surname_key = ?",
                        (s, chamber, r["district"], sk),
                    ).fetchall()
                    # not another of the surname: the given names must agree as the persons linker reads them, a
                    # nickname or initials either way (2000 HD28's John Allen is not Carolyn Allen; E. C. "Polly"
                    # Rosenbaum is Polly Rosenbaum, Bob Hungerford is Robert)
                    fits = [f for f in fits if _given_fits(r["candidate"], f[1])]
                    if len(fits) == 1:
                        mid = fits[0][0]
                        break
                if mid is None:
                    mid = _near_member(
                        con,
                        r["candidate"],
                        chamber,
                        r["district"],
                        (slug, *same_leg, tosa.regular_slug(year - 1), tosa.regular_slug(year - 2)),
                    )
                    if mid is not None:
                        counts["linked_near"] = counts.get("linked_near", 0) + 1
                        # the roster's spelling where it is a plain "Given Surname" (the person's, else the row's)
                        names = con.execute(
                            "SELECT p.name, m.name FROM members m LEFT JOIN person_members pm ON pm.member_id = m.id"
                            " LEFT JOIN persons p ON p.id = pm.person_id WHERE m.id = ?",
                            (mid,),
                        ).fetchone()
                        plain = next((n for n in names or () if n and not re.search(r"[,()]", n) and len(n.split()) >= 2), None)
                        if plain and plain != r["candidate"]:
                            r = {**r, "candidate": plain, "candidate_printed": r["candidate"]}
                if mid is None and surnames[(r["election"], r["office"], r["district"], sk)] == 1:
                    # a given name chooses between namesakes, never rules the one out (as a journal's tally is
                    # resolved): the one member of the surname, chamber and district in the session elected or its
                    # legislature's others, the candidate the race's only one of the surname, the member not one
                    # appointed or sworn in later ("Jerry Everall" is H. Gerard Everall, "Sue Laybe" Suzanne Laybe,
                    # 1982 and 1988). Not the sessions before: a newcomer is not the namesake who sat before him
                    for s in (slug, *same_leg):
                        fits = con.execute(
                            "SELECT id, note FROM members WHERE session_slug = ? AND chamber = ? AND district = ?"
                            " AND surname_key = ?",
                            (s, chamber, r["district"], sk),
                        ).fetchall()
                        if fits:
                            if len(fits) == 1 and not _LATER_MEMBER.search(fits[0][1] or ""):
                                mid = fits[0][0]
                                counts["linked_given_apart"] = counts.get("linked_given_apart", 0) + 1
                            break
                counts["linked"] += mid is not None
                if mid is not None and len(r["candidate"].split()) == 1:
                    # a surname alone (the 1996 results pages print no given names): the roster's full name
                    names = con.execute(
                        "SELECT p.name, m.name FROM members m LEFT JOIN person_members pm ON pm.member_id = m.id"
                        " LEFT JOIN persons p ON p.id = pm.person_id WHERE m.id = ?",
                        (mid,),
                    ).fetchone()
                    plain = next((n for n in names or () if n and not re.search(r"[,()]", n) and len(n.split()) >= 2), None)
                    if plain:
                        r = {**r, "candidate": plain, "candidate_printed": r["candidate"]}
            ey = int(r["election"][:4])
            con.execute(
                "INSERT INTO election_results (session_slug, year, election, election_year, office, district, party,"
                " candidate, write_in, winner, votes, counties, checked, checks, page, read, source_url, member_id,"
                " candidate_printed, status, as_of) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    slug, year, r["election"], ey, r["office"], r["district"], r["party"] or None, r["candidate"],
                    int(r["write_in"]), int(r["winner"]), r["votes"], json.dumps(r["counties"]) if r["counties"] else None,
                    int(r["checked"]), r["checks"] or None, r["page"], vlm.public_label(r["read"]) or None, r["source_url"] or None, mid,
                    r.get("candidate_printed"), status, r.get("as_of") or as_of,  # a row's own (civicAPI's race)
                ),
            )  # fmt: skip
            counts["candidates"] += 1
            counts["checked"] += bool(r["checked"])
            counts["unofficial"] += status is not None
    if skipped:
        # an election's canvass written beside two sessions: the other copy's rows
        log(f"election results: rows of an election read from another session's file, left out: {skipped}")
        counts["duplicate_rows_skipped"] = sum(skipped.values())
    counts.update(_fill_winners(con))
    counts["persons_by_name"] = _link_persons(con)
    log(f"election results: {counts}")
    return counts


_OCR_LETTERS = str.maketrans({"6": "o", "0": "o", "1": "l", "5": "s", "8": "b"})


RANGE_BASIS = "inferred from the range the act repeals"


RESTATED_READINGS = Path("data/review/restated_readings.tsv")


def load_restated_readings(con: sqlite3.Connection, path: Path, log=print) -> dict:
    """The restated session-law sections of ``data/review/restated_readings.tsv`` (two vision readers' words for a
    repeal sentence the OCR misreads), each under the act that restates it. A row whose act the index does not hold is
    counted and skipped."""
    stats = {"rows": 0, "loaded": 0, "no_act": 0}
    if not path.exists():
        return stats
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    head = lines[0].split("\t")
    for line in lines[1:]:
        r = dict(zip(head, line.split("\t"), strict=True))
        stats["rows"] += 1
        act = con.execute(
            "SELECT id FROM acts WHERE year = ? AND session_slug = ? AND chapter = ? AND kind = 'act'",
            (int(r["year"]), r["session_slug"], r["chapter"]),
        ).fetchone()
        if not act:
            stats["no_act"] += 1
            continue
        con.execute(
            "INSERT INTO restated_readings (act_id, target_year, target_chapter, target_section, text, pages)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (act[0], r["target_year"], r["target_chapter"], r["target_section"], r["text"], r["pages"]),
        )
        stats["loaded"] += 1
    log(f"restated readings: {stats}")
    return stats


def range_repeals(con: sqlite3.Connection, log=print, reviewed_rows=()) -> dict:
    """A repealed range covers the decimal sections inside it ("Sections 13-133 through 13-144 ... are repealed"
    repeals 13-135.01, added by Laws 1976, ch. 50; decided 2026-11-12). The parser expands a range into its whole
    numbers only, the index holding no list of the sections of the time; this adds a repeal for each decimal section
    an earlier act added, amended or renumbered to, and none has since repealed or renumbered
    away. The ranges: those an act section's own text prints, every number of them among its repeals, and those a
    reviewed row gives (``range 13-241 through 13-253``)."""
    ranges: set[tuple[int, str, str, str]] = set()
    for aid, sec, body in con.execute(
        "SELECT u.act_id, u.number, u.body_z FROM act_units u WHERE EXISTS (SELECT 1 FROM act_sections s WHERE"
        " s.act_id = u.act_id AND s.act_section = u.number AND s.action = 'repeal' AND s.confidence = 'high'"
        " AND s.section IS NOT NULL)"
    ).fetchall():
        text = zlib.decompress(body).decode("utf-8", "replace")[:3000] if body else ""
        have = {s for (s,) in con.execute(
            "SELECT section FROM act_sections WHERE act_id = ? AND act_section = ? AND action = 'repeal' AND confidence = 'high'",
            (aid, sec))}  # fmt: skip
        for m in acts._RANGE_RE.finditer(text):
            if "." not in m.group(1) + m.group(2) and (got := acts.expand_range(m.group(1), m.group(2))) and set(got) <= have:
                ranges.add((aid, sec, m.group(1), m.group(2)))
    for row in reviewed_rows:
        for lo, hi in row.get("ranges") or ():
            aid = reviewed._act(con, row, row.get("changes") or [])
            if aid is not None:
                ranges.add((aid, row["act_section"], lo, hi))
    stats = {"ranges": len(ranges), "added": 0}
    for aid, sec, lo, hi in sorted(ranges, key=str):
        title, a, b = lo.partition("-")[0], int(lo.partition("-")[2]), int(hi.partition("-")[2])
        year, chapter = con.execute("SELECT year, chapter FROM acts WHERE id = ?", (aid,)).fetchone()
        inside = sorted({s for (s,) in con.execute(
            "SELECT section FROM act_sections WHERE section LIKE ? AND confidence = 'high' AND target_kind = 'ars'"
            " UNION SELECT new_number FROM act_sections WHERE new_number LIKE ? AND confidence = 'high'",
            (f"{title}-%.%", f"{title}-%.%")) if s and re.fullmatch(rf"{title}-\d+\.\d+", s)
            and a <= int(s.partition("-")[2].split(".")[0]) < b})  # fmt: skip
        for s in inside:
            if con.execute(
                "SELECT 1 FROM act_sections WHERE act_id = ? AND section = ? AND action IN ('repeal', 'renumber')", (aid, s)
            ).fetchone():
                continue
            last = con.execute(
                "SELECT x.action, x.section = ?, a.year, a.chapter FROM act_sections x JOIN acts a ON a.id = x.act_id"
                " WHERE (x.section = ? OR x.new_number = ?) AND x.confidence = 'high' AND a.id != ?"
                # an earlier act: a later chapter of the same year adds its section after the repeal (1980 ch. 252)
                " AND (a.year < ? OR (a.year = ? AND CAST(a.chapter AS INTEGER) < CAST(? AS INTEGER)))"
                " ORDER BY a.year DESC, CAST(a.chapter AS INTEGER) DESC LIMIT 1",
                (s, s, s, aid, year, year, chapter),
            ).fetchone()
            if not last or (last[1] and last[0] in ("repeal", "renumber")):
                continue  # not yet a section then, or already gone
            con.execute(
                "INSERT INTO act_sections (act_id, act_section, action, section, basis, target_kind, confidence)"
                " VALUES (?, ?, 'repeal', ?, ?, 'ars', 'high')",
                (aid, sec, s, f"{RANGE_BASIS} ({lo} through {hi}); the section is known from Laws {last[2]}, ch. {last[3]}"),
            )
            stats["added"] += 1
    log(f"range repeals: {stats}")
    return stats


# a roster note of a member who came to the seat after the election ("Appointed 5/5/23", "Sworn in on January 9, 2006
# to replace ...")
_LATER_MEMBER = re.compile(r"(?i)\b(?:appoint|sworn|swom|replac|succeed|vice\b)")


def _given_fits(candidate: str, member: str) -> bool:
    """A candidate's given names and a roster member's agree (``persons.given_ok`` over each form of either, its
    nickname in quotes or brackets among them); a side with no given name agrees."""
    a, b = persons.parse_name(candidate), persons.parse_name(member)
    if not a or not b or not a[1] or not b[1]:
        return True
    forms = lambda printed, parsed: [parsed[1], *[(n,) for n in persons.nicknames(printed)]]  # noqa: E731
    return any(persons.given_ok(x, y) for x in forms(candidate, a) for y in forms(member, b) if x and y)


def _near_member(con: sqlite3.Connection, candidate: str, chamber: str, district: int, slugs) -> int | None:
    """The roster member a candidate's misread surname nearly spells ("Gabaldén", "GABALD6N" for Gabaldón): the one
    member of the chamber and district, in the first of ``slugs`` that has one, whose surname key is at least 0.8
    alike and whose given name starts with the same letter. A surname spelled the same is no misreading: there the
    given names must agree (2026 LD13's Janet Weninger is not the member Jeff Weninger)."""
    sk, nk = name_keys(candidate.translate(_OCR_LETTERS))
    given = nk.replace(sk, "").strip()[:1]
    for s in slugs:
        rows = con.execute(
            "SELECT id, surname_key, name_key, name FROM members WHERE session_slug = ? AND chamber = ? AND district = ?",
            (s, chamber, district),
        ).fetchall()
        whole = nk.replace(sk, "").strip()

        def alike(msk: str, mnk: str, mname: str) -> bool:
            if msk == sk:
                return _given_fits(candidate, mname)
            ratio = difflib.SequenceMatcher(None, sk, msk).ratio()
            mgiven = (mnk or "").replace(msk, "").strip()
            # a short surname a letter misread ("NUTI" for Nutt) where the given name is spelled out the same
            return (ratio >= 0.8 and mgiven[:1] == given) or (
                len(msk) == len(sk) >= 4 and sum(a != b for a, b in zip(sk, msk)) == 1 and len(whole) >= 3 and mgiven == whole
            )

        near = [mid for mid, msk, mnk, mname in rows if msk and alike(msk, mnk, mname)]
        if len(near) == 1:
            return near[0]
        if near:
            return None
    return None


# offices with one seat a race: a race's winner is its top candidate
_ONE_SEAT = ("governor", "secretary of state", "attorney general", "state treasurer", "superintendent of public instruction",
             "state mine inspector", "u.s. senator", "u.s. representative in congress", "state senator")  # fmt: skip


_FILLED_SEAT = re.compile(r"appoint|sworn|swom|replac", re.I)

# a general whose votes elected no one, and why, in plain words: no winner is filled in from its votes
# races a canvass we hold prints, or an election held, with no row in the index: (election year, election, office) ->
# why, in plain words (``election_race_gaps``; get_election_results says so where a query finds no rows)
RACE_GAPS = {
    (1990, "1990 General", "State Treasurer"): (
        "The 1990 canvass prints this race (two candidates, 437,470 and 554,539 votes; canvass1990ge.pdf page 2), but no "
        "reader could make out the candidates' names on the scan, so the index has no rows for it. The 1991 officials "
        "list names Tony West as Treasurer."
    ),
    (1990, "1990 General", "State Mine Inspector"): (
        "The 1990 canvass prints this race (one candidate, 709,490 votes; canvass1990ge.pdf page 2), but the readers "
        'made out only "K. Martin" of the name, so the index has no row for it. The 1991 officials list names Douglas '
        "K. Martin as Mine Inspector."
    ),
    (1991, "1991 Runoff", "Governor"): (
        "The runoff for Governor on February 26, 1991 (Laws 1990, 5th Special Session, chapter 1), which Fife Symington "
        "won, is not in the index: no canvass of it is held. The 1990 general's Governor rows say so too."
    ),
}


def index_race_gaps(con: sqlite3.Connection) -> int:
    """``RACE_GAPS`` as ``election_race_gaps`` rows. Returns how many."""
    con.executemany(
        "INSERT INTO election_race_gaps (election_year, election, office, note) VALUES (?,?,?,?)",
        [(y, e, o, n) for (y, e, o), n in RACE_GAPS.items()],
    )
    return len(RACE_GAPS)


NO_WINNER = {
    ("1990 General", "Governor"): (
        "No candidate won the majority the Constitution then required; a runoff followed on February 26, 1991 "
        "(Laws 1990, 5th Special Session, chapter 1), which Fife Symington won."
    ),
}

# the statewide offices the officials lists (the session-law volumes' front matter) name a holder of, as a race's
# office prints them (lower case); the Corporation Commission is listed as a body (chairman and commissioners)
_HELD_OFFICES = ("governor", "secretary of state", "attorney general", "state treasurer",
                 "superintendent of public instruction", "state mine inspector")  # fmt: skip
_COMMISSION = "corporation commission"
_SEATS_IN_OFFICE = re.compile(r"\b(one|two|three|four|five|\d)\s+seats?\b", re.I)
_SEAT_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


# a short given name as the name it is short for, for its first letter: "Bob Corbin" is "ROBERT K. CORBIN"
_NICKNAMES = {
    "bob": "robert", "bobby": "robert", "rob": "robert", "bill": "william", "billy": "william", "will": "william",
    "jim": "james", "jimmy": "james", "dick": "richard", "rick": "richard", "jack": "john", "ted": "edward",
    "ed": "edward", "eddie": "edward", "tony": "anthony", "chuck": "charles", "peggy": "margaret", "betsy": "elizabeth",
    "liz": "elizabeth", "beth": "elizabeth", "sandy": "sandra", "kris": "kristin", "kit": "katherine",
}  # fmt: skip


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", fold(text))


def _surname_given(name: str) -> tuple[str, str]:
    """A name's surname (every word of it: "De Long", "Marquez Peterson") and given names, as printed in either
    order ("Weeks, Jim", "JIM WEEKS"); nicknames in quotes and a Jr./III left out."""
    n = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name).strip()
    n = _SUFFIX.sub("", n).strip(" ,")
    if "," in n:
        surname, given = (x.strip() for x in n.split(",", 1))
        return _SUFFIX.sub("", surname).strip(), given
    parts = n.split()
    return (parts[-1], " ".join(parts[:-1])) if parts else ("", "")


def _is_holder(candidate: str, holder: str, given: bool = True) -> bool:
    """Whether a candidate is the official (or roster member) ``holder``: the holder's surname is in the candidate's
    name ("De Long, Bill" in 'William J. "Bill" DeLong'; "PETERSON" in "Lea Marquez Peterson") and, with ``given``,
    the holder's first given name starts with a letter one of the candidate's other names (a nickname too) starts
    with: "MARCIA WEEKS" is not "Weeks, Jim"."""
    surname, first = _surname_given(holder)
    sk = _letters(surname.split()[-1] if surname.split() else "")
    if len(sk) < 3 or sk not in _letters(candidate):
        return False
    if not given or not _letters(first):
        return True
    words = [_letters(w) for w in re.split(r"[\s,.\"“”()]+", candidate)]

    def initial(w: str) -> str:
        return _NICKNAMES.get(w, w)[:1]

    mine = initial(next((x for x in map(_letters, first.split()) if x), ""))
    theirs = {initial(w) for w in words if w and w != sk}
    return not mine or not theirs or mine in theirs  # a surname alone ("Salmon", 1996's pages) is not contradicted


def _next_holders(holders: dict, office: str, year: int) -> list[str] | None:
    """The names the officials lists give for ``office`` the year after an election ``year`` (the term it filled),
    or None where no list of that year names it. A later list is not taken: it can follow the next election (the
    1936 list's Governor, Stanford, was elected that year, not in 1934), so 1974's races, with no 1975 list held, have
    none."""
    return holders.get((office, year + 1))


def _later_holders(holders: dict, office: str, year: int) -> list[str] | None:
    """The names the list two years after an election ``year`` gives ``office`` (a list ``_next_holders`` does not
    take: it can follow the next election), or None."""
    return holders.get((office, year + 2))


def _namesake(found: int, namesakes: set, span: dict, sfx: dict, printed_suffix: frozenset, ey: int | None) -> int | None:
    """Which of the persons bearing a race's name ran in it: ``found``, the one the race's name was found for, where no
    other person bears the name. Else the one whose suffix the race prints ("Jack C. Jackson, Jr." is the son), and
    among those, the ones already in public life by then (the race no more than two years before their first year of
    service): one alone is that one (Bob Stump the congressman's races of 1982-2000, the younger Bob Stump serving from
    2003); several, ``found`` if it is one of them (the younger's Corporation Commission races of 2008), else none."""
    if len(namesakes) <= 1:
        return found
    pool = sorted(namesakes)
    if printed_suffix:
        pool = [q for q in pool if sfx.get(q, frozenset()) == printed_suffix]
        if not pool:
            return None
    started = [q for q in pool if span.get(q, (None, None))[0] and ey and ey >= span[q][0] - 2]
    if len(started) == 1:
        return started[0]
    return found if found in started else None


def _older_return(url: str | None) -> bool:
    """A row read from Arizona Memory's older returns (``historical_canvass``), by its source."""
    return bool(url) and "azmemory.azlibrary.gov" in str(url)


def _link_persons(con: sqlite3.Connection) -> int:
    """Each candidate's person: a legislative candidate's through their roster member; any other row (Congress, a
    statewide office, a legislative run no roster holds: a loss before or after serving) where its full name, folded,
    is that of exactly one person's roster-linked candidacies (Kyrsten Sinema's House and Senate races in 2012-2018,
    Wendy Rogers's runs before 2020). Not where two persons bear the name (their keys' stem alike: Bob Stump the
    congressman, 1959-1976 in the Legislature, and Bob Stump of 2003-2008: the congressman's races
    had been credited to the younger) unless the run came no more than two years before the person's own service.
    Returns how many rows were linked by name."""
    con.execute(
        "UPDATE election_results SET person_id = (SELECT pm.person_id FROM person_members pm"
        " WHERE pm.member_id = election_results.member_id) WHERE member_id IS NOT NULL"
    )
    # the names the canvasses beside the sessions link, apart from those of Arizona Memory's older returns: a row of
    # the canvasses is linked by the names they hold alone, as before the older returns were read, and a row of the
    # older returns by every row's
    names: dict[str, set] = collections.defaultdict(set)
    every: dict[str, set] = collections.defaultdict(set)
    for name, pid, url in con.execute(
        "SELECT candidate, person_id, source_url FROM election_results WHERE person_id IS NOT NULL"
    ):
        every[fold(name)].add(pid)
        if not _older_return(url):
            names[fold(name)].add(pid)
    stems: dict[str, set] = collections.defaultdict(set)
    span: dict[int, tuple] = {}
    suffix = lambda n: frozenset(re.findall(r"\b(jr|sr|ii|iii|iv)\b", (n or "").lower()))
    sfx: dict[int, frozenset] = {}
    for pid, key, y0, y1, pname in con.execute("SELECT id, key, first_year, last_year, name FROM persons"):
        stems[re.sub(r"-\d+-(?:house|senate)$", "", key)].add(pid)
        span[pid] = (y0, y1)
        sfx[pid] = suffix(pname)
    stem_of = {pid: st for st, ps in stems.items() for pid in ps}
    n = 0
    for rid, name, ey, url in con.execute(
        "SELECT id, candidate, election_year, source_url FROM election_results WHERE person_id IS NULL AND member_id IS NULL"
    ).fetchall():
        pids = (every if _older_return(url) else names).get(fold(name), set())
        if len(pids) != 1:
            continue
        found = next(iter(pids))
        pid = _namesake(found, stems.get(stem_of.get(found, ""), set()), span, sfx, suffix(name), ey)
        if pid is not None and len(fold(name).split()) >= 2:
            con.execute("UPDATE election_results SET person_id = ? WHERE id = ?", (pid, rid))
            n += 1
    return n


def index_unofficial_measures(con: sqlite3.Connection, root: Path, log) -> dict:
    """The ballot measures of an election not yet canvassed, with the yes and no counted so far
    (``ballot-measures-unofficial.md``, ``azlex_tools.elections.unofficial_results``): a row for each measure no other source
    gives votes for (the canvass or Council's memo replaces it), ``passed`` unset, ``votes_source`` starting
    "unofficial results", the kind from the ballot's wording. Added after the acts are linked to their measures, so
    nothing is linked to a count."""
    from azlex_tools.elections import unofficial_results

    con.execute("DELETE FROM ballot_measures WHERE votes_source LIKE ?", (unofficial_results.SOURCE + "%",))
    counts = {"measures": 0, "replaced_by_official": 0}
    for path in sorted(root.glob(f"*/*/{unofficial_results.MEASURES_NAME}")):
        slug, year = path.parent.name, int(path.parent.parent.name)
        kinds = json.loads(frontmatter.read(path)[0].get("measure_kinds") or "{}")
        for c in elections.load_session(path):
            if not (c.get("votes_from") or "").startswith(unofficial_results.SOURCE):
                continue
            ey = str(c["election"] or "")[:4]
            if con.execute(
                "SELECT 1 FROM ballot_measures WHERE number = ? AND substr(election, 1, 4) = ? AND yes IS NOT NULL",
                (c["number"], ey),
            ).fetchone():
                counts["replaced_by_official"] += 1
                continue
            con.execute(
                "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, description, pages,"
                " votes_source, kind, kind_source) VALUES (?,?,?,?,?,?,NULL,?,?,?,?,?)",
                (slug, year, c["number"], c["election"], c["yes"], c["no"], c["description"], "[]", c["votes_from"],
                 kinds.get(str(c["number"])), "ballot wording" if kinds.get(str(c["number"])) else None),
            )  # fmt: skip
            counts["measures"] += 1
    log(f"unofficial ballot measures: {counts}")
    return counts


def _fill_winners(con: sqlite3.Connection) -> dict:
    """``winner_by`` for each winner: "canvass" where the canvass marks it. Others are filled from other evidence,
    each named: "roster", a legislative general-election candidate on the roster of the session that election seated
    (also beside a winner the canvass marks, up to the race's seats: one for the Senate, two for the House; never in a
    recall or special election, whose roster member sat before it); and in a race the canvass (as read) marks no winner in, "general", a primary candidate who is the party's candidate in the
    same year's general; "votes", the top candidate of a one-seat race whose every figure is checked, ahead of the
    next and not a write-in (a general's President of the United States too: the state's plurality takes its
    electoral votes); "votes and officials", a general's Corporation Commission race's top candidates, as many as its
    seats (as the office prints them, "Three Seats", or else the most one party ran), every figure checked, each
    ahead of the next, and every one of them on the officials list of the next term.

    In a general, the votes are not taken against the next term's holders: a statewide or congressional office's top
    candidate who is not on the officials list of the year after the election (the term it filled; a U.S.
    Representative by district), or a legislative race's who is not on the roster of the district the election
    seated, is no winner. Where no list of that year is held, the list two years after never confirms a candidate
    (it can follow the next election) but one it does not name is withheld (1974's Governor holds Russ Williams's
    row only, Raul Castro's unread; the 1976 list has Castro). The Corporation Commission's fill needs the year
    after's list. An unofficial count (``status``) is left out altogether: it gets no
    winner and is evidence of none."""
    from azlex_tools.elections import canvass_results

    con.execute("UPDATE election_results SET winner_by = 'canvass' WHERE winner = 1")
    # a recount of a primary race decides its nominees among the candidates it recounted (2004 HD20: McComish over
    # Orlich by the recount, Orlich ahead by 4 in the canvass)
    recounts = con.execute(
        "SELECT election_year, office, district, candidate, winner FROM election_results WHERE election LIKE '% Recount'"
    ).fetchall()
    for ey, office, district, candidate, winner in recounts:
        for rid, cand, won in con.execute(
            "SELECT id, candidate, winner FROM election_results WHERE election = ? AND office = ? AND district IS ?",
            (f"{ey} Primary", office, district),
        ).fetchall():
            if fold(cand) == fold(candidate) and won != winner:
                con.execute("UPDATE election_results SET winner = ?, winner_by = 'recount' WHERE id = ?", (winner, rid))
    races: dict[tuple, list] = collections.defaultdict(list)
    for r in con.execute(
        "SELECT r.id, r.session_slug, r.election, r.election_year, r.office, r.district, r.party, r.candidate,"
        " r.write_in, r.winner, r.votes, r.checked, m.session_slug, m.note, pm.person_id, r.counties FROM election_results r"
        " LEFT JOIN members m ON m.id = r.member_id LEFT JOIN person_members pm ON pm.member_id = r.member_id"
        " WHERE r.status IS NOT 'unofficial'"  # a count not canvassed is evidence of no winner, its own or a primary's
    ):
        # a county's own legislative race (before 1966): the county is part of the race
        county = r[15] if r[3] < 1966 and (r[4] or "").lower() in _CHAMBER_OF and r[15] and len(json.loads(r[15])) == 1 else None
        races[(r[2], r[4], r[5], *((next(iter(json.loads(county))),) if county else ()))].append(r)
    # each party's candidates in a general, or a special general (2025 Special, the general of 2025 Special Primary),
    # under the office without its printed term ("U.S. Senator (Term Expires Jan. 2023)", 2020: the primary's "U.S.
    # Senator"), by surname and by every letter of the name (the general's "MANUELHERNANDEZ", 2016 HD22, run together)
    general_rows = [
        r for rows in races.values() for r in rows if r[2].endswith(" General") or r[2].endswith(" Special")
    ]  # fmt: skip
    nominees = {(r[3], _untermed(r[4]), r[5], r[6], name_keys(r[7])[0]) for r in general_rows}
    nominee_letters = {(r[3], _untermed(r[4]), r[5], r[6], _letters(r[7])) for r in general_rows}
    # each person's seats as the rosters give them (session, district), but not a seat filled after the election:
    # a candidate whose entry in the session elected is under another name ("Rachel Keshel (formerly Jones)") is
    # found by the person
    # by legislature, not session: a member a session's roster misses is on another of the legislature's (1990's Don
    # Kenney: the 40th's special session, not its regular one)
    leg_of = lambda slug: (m := re.match(r"(\d+)", slug or "")) and int(m[1])  # noqa: E731
    seated = {
        (pid, leg_of(slug), district)
        for pid, slug, district, note in con.execute(
            "SELECT pm.person_id, m.session_slug, m.district, m.note FROM members m JOIN person_members pm ON pm.member_id = m.id"
        )
        if not _FILLED_SEAT.search(note or "")
    }
    # each district's elected members by legislature and chamber, and each statewide office's holders by year
    roster_names: dict[tuple, list[str]] = collections.defaultdict(list)
    for slug, chamber, district, name, note in con.execute(
        "SELECT session_slug, chamber, district, name, note FROM members WHERE district IS NOT NULL"
    ):
        if not _FILLED_SEAT.search(note or ""):
            roster_names[leg_of(slug), chamber, district].append(name)
    holders: dict[tuple, list[str]] = collections.defaultdict(list)
    for year, body, office, name, district in con.execute("SELECT year, body, office, name, district FROM officials"):
        key = _COMMISSION if (body or "").lower() == _COMMISSION else (office or "").lower()
        if key == _COMMISSION or key in _HELD_OFFICES:
            holders[key, year].append(name)
        elif (body or "").lower() == "congress" and key == "senator":
            holders["u.s. senator", year].append(name)
        elif (body or "").lower() == "congress" and key == "representative" and district is not None:
            # a member of Congress by district: the next term's district map is the one the election was held on
            holders[f"u.s. representative in congress {district}", year].append(name)
    # each year's Corporation Commission general's seats, for its primary's nominees: as the office prints them ("Three
    # Seats"), else the most one party ran
    commission_seats: dict[tuple, int] = {}
    for (election, office, *_), rows in races.items():
        low = (office or "").lower()
        if election.endswith(" General") and low.startswith("corporation commissioner"):
            n = _commission_seats(office, rows)
            commission_seats[rows[0][3], low] = max(commission_seats.get((rows[0][3], low), 0), n)
    contradicted = 0
    unlisted: dict[tuple, int] = {}  # a race the votes would fill but for the year after's list: the later list's year
    fills: dict[int, str] = {}
    for (election, office, *_), rows in races.items():
        low = (office or "").lower()
        if (election, office) in NO_WINNER:
            continue  # a general no one won: the votes name no winner of it
        if low in _CHAMBER_OF and election.endswith(" General"):
            # the roster is evidence enough to add a winner the canvass (as read) left unmarked beside one it marks,
            # while the race has a seat left (the Senate one, the House two; a county's own race before 1966, as many
            # as the roster seats)
            seats = 1 if _CHAMBER_OF[low] == "senate" else 2
            if rows[0][3] < 1966 and rows[0][15] and len(json.loads(rows[0][15])) == 1:
                seats = len(rows)
            room = seats - sum(1 for r in rows if r[9])
            found = []
            for r in rows:
                # the legislature the election seated, which is not the rows' session's while the next session has no
                # folder and the canvass is filed beside the election year's own (2026's general beside the 57th's
                # second session until 2027's exists): that roster is the incumbents', and one who lost is on it
                seat = leg_of(canvass_results.session_for(r[3])[1])
                # not one appointed or sworn in later in the session to fill a seat
                own = r[12] is not None and r[12] == r[1] and leg_of(r[1]) == seat and not _FILLED_SEAT.search(r[13] or "")
                if not r[9] and (own or (r[14] is not None and (r[14], seat, r[5]) in seated)):
                    found.append(r[0])
            if 0 < len(found) <= room:
                fills.update({rid: "roster" for rid in found})
        if " Primary" in election:
            # a party's nominees: one, or two for the House, or for the Corporation Commission as many as the general
            # elects (2020: three, Tovar, Mundell and Stanfield the Democrats'); a race the canvass marks fully is left
            # as it is
            per_party = 2 if _CHAMBER_OF.get(low) == "house" else commission_seats.get((rows[0][3], low), 1)
            marked = collections.Counter(r[6] for r in rows if r[9] or r[0] in fills)
            plain = _untermed(office)
            for r in rows:
                if not r[6] or r[9] or r[0] in fills or marked[r[6]] >= per_party:
                    continue
                sk = name_keys(r[7])[0]
                # the surname a letter misread ("Gabaldén" for Gabaldon): the party's one nominee near it
                near = [
                    n
                    for n in nominees
                    if n[:4] == (r[3], plain, r[5], r[6])
                    and (
                        difflib.SequenceMatcher(None, n[4], sk).ratio() >= 0.85
                        # one letter misread in a surname of the same length ("Proble" for Preble, "Norton" for Horton)
                        or (len(n[4]) == len(sk) >= 5 and sum(a != b for a, b in zip(n[4], sk)) == 1)
                    )
                ]
                if (
                    (r[3], plain, r[5], r[6], sk) in nominees
                    or (r[3], plain, r[5], r[6], _letters(r[7])) in nominee_letters
                    or len(near) == 1
                ):
                    fills[r[0]] = "general"
                    marked[r[6]] += 1
                elif (
                    low in _CHAMBER_OF
                    and r[12] is not None
                    and leg_of(r[12]) == leg_of(canvass_results.session_for(r[3])[1])
                    and not _FILLED_SEAT.search(r[13] or "")
                ):
                    # the party's candidate seated by the general, whose row the general's reading lost (1992 HD4: E.
                    # C. "Polly" Rosenbaum, the primary's top Democrat, on the 41st's roster; the general's rows read
                    # are Brown, Stiffler and Taylor)
                    fills[r[0]] = "roster"
                    marked[r[6]] += 1
            continue
        if any(r[9] or r[0] in fills for r in rows):
            continue
        # a write-in far behind (under a twentieth of the leader's votes, or unread) cannot decide a one-seat race:
        # its unchecked figure does not stop the votes from naming the winner (2018 Secretary of State, Novoa's 169)
        lead = max((r[10] or 0 for r in rows if not r[8]), default=0)
        counted = [r for r in rows if not (r[8] and (r[10] is None or 20 * r[10] < lead))]
        general = election.endswith(" General")
        ranked = sorted((r for r in counted if r[10] is not None), key=lambda r: -r[10])
        if not all(r[11] for r in counted):
            continue
        if low.startswith(_ONE_SEAT) or (general and low.startswith("president of the united states")):
            if ranked and not ranked[0][8] and (len(ranked) == 1 or ranked[0][10] > ranked[1][10]):
                top = ranked[0]
                if general:
                    # the next term's holder, where a list names one, must be the top candidate
                    held = None
                    key = (
                        low if low in _HELD_OFFICES or low == "u.s. senator"
                        else f"u.s. representative in congress {top[5]}"
                        if low.startswith("u.s. representative in congress") and top[5] is not None
                        else None
                    )  # fmt: skip
                    if key:
                        held = _next_holders(holders, key, top[3])
                        # no list of the term the election filled: a later one never confirms the top candidate, but
                        # one that names someone else withholds the mark (1974's Mine Inspector: the 1976 list's
                        # Romero, whose row is unread, over McCutchan, the one row read)
                        later = _later_holders(holders, key, top[3]) if held is None else None
                        if later and not any(_is_holder(top[7], h) for h in later):
                            contradicted += 1
                            continue
                    chamber = _CHAMBER_OF.get(low)
                    if chamber and top[3] >= 1966 and top[5] is not None:
                        held = roster_names.get((leg_of(canvass_results.session_for(top[3])[1]), chamber, top[5]))
                    if held and not any(_is_holder(top[7], h, given=not chamber) for h in held):
                        contradicted += 1
                        continue
                fills[top[0]] = "votes"
        elif general and low.startswith("corporation commissioner"):
            seats = _commission_seats(office, ranked)
            won = ranked[:seats]
            held = _next_holders(holders, _COMMISSION, rows[0][3])
            if (
                seats
                and len(won) == seats
                and not any(r[8] for r in won)
                and (len(ranked) == seats or won[-1][10] > ranked[seats][10])
            ):
                if not held:
                    if _later_holders(holders, _COMMISSION, rows[0][3]):
                        unlisted[(election, office)] = rows[0][3] + 2
                elif all(any(_is_holder(r[7], h) for h in held) for r in won):
                    fills.update({r[0]: "votes and officials" for r in won})
                else:
                    contradicted += 1
    not_seated_notes = _not_seated(con, races, fills, leg_of)
    for rid, by in fills.items():
        con.execute("UPDATE election_results SET winner = 1, winner_by = ? WHERE id = ?", (by, rid))
    out: dict[str, int] = collections.defaultdict(int)
    for by in fills.values():
        out[f"winners_by_{by.replace(' ', '_')}"] += 1
    out["winners_contradicted_by_officials_or_roster"] = contradicted
    # a general left with no winner says why, where the index knows: one no one won, or one whose next-term holder is
    # not among the rows read (a candidate's row the canvass reading lost: 1974's Mine Inspector, Romero's)
    for (election, office, *_), rows in races.items():
        if not election.endswith(" General") or any(r[9] or r[0] in fills for r in rows):
            continue
        note = NO_WINNER.get((election, office)) or _unread_holder_note(
            rows, (office or "").lower(), holders, roster_names, leg_of
        )
        if not note and (election, office) in unlisted:
            # the votes would name the winners and only the year after's list is missing (1974's Corporation
            # Commission: Garfield and Tims, on the 1976 list only)
            note = (
                "The canvass marks no winner, and no list of the next term's officials is in the index to confirm the "
                f"most votes; a later list ({unlisted[election, office]}) is not used to name a winner."
            )
            out["races_without_the_next_terms_list"] += 1
        if note:
            for r in rows:
                con.execute("UPDATE election_results SET race_note = ? WHERE id = ?", (note, r[0]))
            out["races_noted_without_winner"] += 1
    for rows, note in not_seated_notes:
        for r in rows:
            con.execute("UPDATE election_results SET race_note = ? WHERE id = ?", (note, r[0]))
        out["races_noted_seat_not_taken"] += 1
    return dict(out)


_TERM_PRINTED = re.compile(r"\s*\(Term Expires[^)]*\)", re.I)


def _untermed(office: str | None) -> str:
    """An office as a primary and its general both name it: lower case, without the general's printed term ("U.S.
    Senator (Term Expires Jan. 2023)": "u.s. senator")."""
    return _TERM_PRINTED.sub("", office or "").strip().lower()


def _commission_seats(office: str | None, rows: list) -> int:
    """A Corporation Commission general's seats: as the office prints them ("Three Seats"), else the most candidates
    one party ran (write-ins aside)."""
    if m := _SEATS_IN_OFFICE.search(office or ""):
        return int(_SEAT_WORDS.get(m[1].lower(), m[1]))
    return max(collections.Counter(r[6] for r in rows if not r[8]).values(), default=0)


# a roster note of a member appointed to a seat its holder left: "appointed to succeed Edwin "Ned" H. King, Jr.
# (died); seated 1996-12-10", "appointed to succeed Hubbard (left the seat); seated 1977-04-25", or to a seat no one
# is named as leaving: "appointed to fill a vacancy; seated 1991-01-24"
_SUCCEEDS = re.compile(
    r"(?i)appointed to (?:succeed (?P<name>.+?) \((?P<why>died|resigned|left the seat|declined to take the oath)\)"
    r"|(?P<vacancy>fill a vacancy))(?:;\s*seated (?P<seated>[\d-]+))?"
)
_NAME_SUFFIX = re.compile(r"(?i)^(?:jr|sr|ii|iii|iv)\.?$")


def _given_first(name: str) -> str:
    """A name a roster or canvass prints surname first ("Kenney, Donald J", "Hubbard, Keith W.") as a sentence gives
    it; a suffix after the comma ("James Henderson, Jr.") stays where it is."""
    head, sep, rest = name.partition(",")
    if not sep or _NAME_SUFFIX.match(rest.strip()):
        return name.strip()
    return f"{rest.strip()} {head.strip()}"


def _not_seated(con: sqlite3.Connection, races: dict, fills: dict, leg_of) -> list[tuple[list, str]]:
    """A legislative seat won by a candidate the roster does not hold in it: the roster of the legislature elected has
    a member appointed to succeed the candidate (1976 HD21: "appointed to succeed Hubbard (left the seat)"; 1996 HD15: Ned King,
    died), or, in a race of no more candidates than seats, appointed to fill a vacancy (1990 HD22: Joe Eddie Lopez,
    where Art Hamilton and Earl V. Wilcox ran for the two seats). The candidate is not on that roster in the seat. The
    candidate is marked the winner where the votes decide it ("votes": the race's figures all checked and the
    candidate within the seats, ahead of the next; or no more candidates than seats), and the race says, in words,
    that the winner is not on the roster in the seat and who was appointed. It does not say the candidate never sat: a
    roster can lack a member who sat and left early (1977's Keith Hubbard, "left the seat", votes in its roll calls).
    Returns (the race's rows, the note) for each such race; ``fills`` takes the marks."""
    from azlex_tools.elections import canvass_results

    succeeded: dict[tuple, list[tuple[str, re.Match]]] = collections.defaultdict(list)
    for slug, chamber, district, name, note in con.execute(
        "SELECT session_slug, chamber, district, name, note FROM members WHERE district IS NOT NULL"
        " AND (note LIKE '%succeed%' OR note LIKE '%fill a vacancy%')"
    ):
        if m := _SUCCEEDS.search(note or ""):
            succeeded[leg_of(slug), chamber, district].append((name, m))
    # every member of each seat's roster, whatever the note (Eva Burch, 2025: "resigned", her entry's note telling
    # of her successor's appointment): a candidate on it sat in the seat
    everyone: dict[tuple, set[str]] = collections.defaultdict(set)
    for slug, chamber, district, name in con.execute(
        "SELECT session_slug, chamber, district, name FROM members WHERE district IS NOT NULL"
    ):
        everyone[leg_of(slug), chamber, district].add(name)
    notes: list[tuple[list, str]] = []
    for (election, office, district, *rest), rows in races.items():
        low = (office or "").lower()
        if rest or not election.endswith(" General") or low not in _CHAMBER_OF or district is None:
            continue
        chamber = _CHAMBER_OF[low]
        seats = 1 if chamber == "senate" else 2
        seat = leg_of(canvass_results.session_for(rows[0][3])[1])
        if not seat or not succeeded.get((seat, chamber, district)):
            continue
        running = [r for r in rows if not r[8]]
        won = lambda r: bool(r[9] or r[0] in fills)  # noqa: E731
        seen: set[str] = set()
        for member, m in dict.fromkeys(succeeded[seat, chamber, district]):
            if m["vacancy"]:
                # no one named: the race's one candidate unmarked, where every candidate won a seat
                left = [r for r in running if not won(r)]
                hit = left if len(running) <= seats and len(left) == 1 else []
                how = "appointed to fill a vacancy"
            else:
                sk = name_keys(re.sub(r"[\"“”][^\"“”]*[\"“”]", " ", m["name"]))[0]
                hit = [r for r in running if name_keys(r[7])[0] == sk]
                how = f"appointed to succeed {m['name']} ({m['why']})"
            on_roster = {name_keys(n)[0] for n in everyone.get((seat, chamber, district), ()) if n != member}
            if len(hit) != 1 or name_keys(hit[0][7])[0] in on_roster or hit[0][0] in seen:
                continue  # the candidate sat in the seat (and left it later), or is not told apart
            r = hit[0]
            seen.add(r[0])
            if not won(r):
                ranked = sorted((x for x in running if x[10] is not None), key=lambda x: -x[10])
                place = next((i for i, x in enumerate(ranked) if x[0] == r[0]), None)
                by_votes = (
                    all(x[11] for x in running)
                    and len(ranked) == len(running)
                    and place is not None
                    and place < seats
                    and (len(ranked) <= seats or ranked[place][10] > ranked[seats][10])
                    and all(i < seats for i, x in enumerate(ranked) if won(x))
                )
                if not (by_votes or len(running) <= seats):
                    continue
                fills[r[0]] = "votes"
            when = f", seated {m['seated']}" if m["seated"] else ""
            notes.append((rows, (
                f"{_given_first(r[7])} won but is not on the {_ordinal_legislature(seat)} roster in this seat: it has "
                f"{_given_first(member)} {how}{when}."
            )))  # fmt: skip
    return notes


def _ordinal_legislature(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} Legislature's"


def _unread_holder_note(rows: list, low: str, holders: dict, roster_names: dict, leg_of) -> str | None:
    """Why a general race read with no winner has none, where the next term's holders are known (the officials list,
    or the roster of the district the election seated) and none of them is among the race's rows: a candidate's row
    could not be read. None where no list names the office, or a holder is among the rows."""
    from azlex_tools.elections import canvass_results

    year, district = rows[0][3], rows[0][5]
    chamber = _CHAMBER_OF.get(low)
    if chamber:
        if year < 1966 or district is None:
            return None
        held = roster_names.get((leg_of(canvass_results.session_for(year)[1]), chamber, district))
        source = "the roster of the Legislature the election seated"
    else:
        key = (
            _COMMISSION if low.startswith("corporation commissioner")
            else low if low in _HELD_OFFICES or low == "u.s. senator"
            else f"u.s. representative in congress {district}" if low.startswith("u.s. representative in congress")
            else None
        )  # fmt: skip
        held = _next_holders(holders, key, year) if key else None
        source = "the officials list"
        later = _later_holders(holders, key, year) if key and held is None else None
        # a later list names someone none of the rows is: likely a row unread, but that list may follow the next
        # election (1934's Governor, the 1936 list's Stanford), so no one is named
        if later and not any(_is_holder(r[7], h) for r in rows for h in later):
            return (
                "A candidate's row in this race could not be read from the canvass, so no winner is marked; no list of "
                "the next term's officials is in the index to say who won."
            )
    if not held or any(_is_holder(r[7], h, given=not chamber) for r in rows for h in held):
        return None
    names = list({_letters(n): n for n in reversed([_plain_holder(h) for h in held])}.values())[::-1]
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    lead = "A candidate's row in this race could not be read from the canvass, so no winner is marked; "
    if len(names) == 1:
        return lead + f"the next term's holder ({who}, from {source}) is not among the rows read."
    # a body the list names whole (the Commission, the state's two Senators, a House district's two members)
    return lead + f"none of the next term's holders of the office ({who}, from {source}) is among the rows read."


def _plain_holder(name: str) -> str:
    """A list's name as a sentence gives it: given names first ("Hardt, A. V. “Bill”"), a name in capitals in title
    case ("BERT ROMERO" Bert Romero, "DENNIS DeCONCINI" Dennis DeConcini)."""
    surname, given = _surname_given(name) if "," in name else ("", "")
    n = f"{given} {surname}".strip() if surname else name.strip()

    def word(w: str) -> str:
        if w.isupper() and len(w) > 1:
            return w.title()  # "A.V." stays, "O'CONNOR" O'Connor
        if m := re.fullmatch(r"(Mc|Mac|De|La)([A-Z])([A-Z]+)", w):
            return m[1] + m[2] + m[3].lower()  # "DeCONCINI" DeConcini, "McCAIN" McCain
        return w

    return " ".join(word(w) for w in n.split())


def index_voter_protected(con: sqlite3.Connection, root: Path, log) -> dict:
    """Legislative Council's Proposition 105 table (``voter-protected.md``): each protected section's row, a row the
    table carries over a page joined to the one before it (``prop105.join_continued``: 42-5029's later actions broke
    at "L16,"), a row identical to one before it dropped, the fund mark set where Council's "2006 $" puts it beside the
    year (``prop105.normalize``), and each later action as its own row, linked to the act where the index holds it."""
    counts = {"rows": 0, "sections": 0, "later_actions": 0, "linked": 0, "unread": 0, "duplicates_dropped": 0}
    vp = root / prop105.OUT_NAME
    if not vp.exists():
        log(f"voter-protected: {vp} not found, none indexed")
        return counts
    fm = frontmatter.read(vp)[0]
    acts_by = _acts_by_session_chapter(con)
    joined = prop105.join_continued(prop105.load(vp))
    found = prop105.dedupe(joined)  # a row printed twice is one row (13-1204's two versions are two rows)
    counts["duplicates_dropped"] = len(joined) - len(found)
    for r in found:
        cur = con.execute(
            "INSERT INTO voter_protected (number, section, action, election, fund, type, prop, later_action, source,"
            " source_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (r["number"], r["section"], r["action"], r["election"], r["fund"], r["type"], r["prop"], r["later_action"],
             fm.get("source"), fm.get("source_url")),
        )  # fmt: skip
        counts["rows"] += 1
        for k, a in enumerate(prop105.later_actions(r["later_action"])):
            c = a["citation"] or {}
            act_id = None
            if c.get("kind") == "session_law":
                session = f"special-{c['special']}" if c.get("special") else "regular"
                act_id = acts_by.get((c["year"], session, str(c["chapter"])))
            con.execute(
                "INSERT INTO voter_protected_actions (voter_protected_id, ord, text, year, latest_year, kind, special,"
                " chapter, prop, act_section, action, action_date, act_id, as_amended_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cur.lastrowid, k, a["text"], c.get("year"), a["year"], c.get("kind"), c.get("special"), c.get("chapter"),
                 c.get("prop"), c.get("section"), a["action"], a["action_date"], act_id,
                 json.dumps(a["as_amended_by"]) if a["as_amended_by"] else None),
            )  # fmt: skip
            counts["later_actions"] += 1
            counts["linked"] += act_id is not None
            counts["unread"] += not c
    counts["sections"] = len({r["number"] for r in found if r["number"]})
    log(f"voter-protected: {counts}")
    return counts


def index_places(con: sqlite3.Connection, log, path: Path | None = None) -> dict:
    """The Census places ``azlex_tools.elections.districts`` wrote (``data/districts/places.jsonl``): each city, town and
    CDP with its 2020 population by block-group centre point, and that population inside each district of every map."""
    from azlex_tools.elections import districts

    path = path or districts.PLACES_OUT
    counts = {"places": 0, "without_block_groups": 0, "district_places": 0}
    if not path.is_file():
        log(f"places: {path} not found, none indexed")
        return counts
    for line in path.read_text().splitlines():
        p = json.loads(line)
        con.execute(
            "INSERT INTO places (geoid, name, name_key, namelsad, kind, incorporated, population, block_groups, counties,"
            " source, point_districts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (p["geoid"], p["name"], fold(p["name"]), p.get("namelsad"), p.get("kind"), int(bool(p.get("incorporated"))),
             p.get("population"), p.get("block_groups"), json.dumps(p.get("counties") or []), p.get("source"),
             json.dumps(p.get("point_districts") or [])),
        )  # fmt: skip
        counts["places"] += 1
        counts["without_block_groups"] += not p.get("block_groups")
        for d in p.get("districts") or []:
            con.execute(
                "INSERT INTO district_places (map, kind, district, geoid, population, block_groups) VALUES (?,?,?,?,?,?)",
                (d["map"], d["kind"], d["district"], p["geoid"], d.get("population"), d.get("block_groups")),
            )
            counts["district_places"] += 1
    log(f"places: {counts}")
    return counts


def index_districts(con: sqlite3.Connection, log, path: Path | None = None) -> dict:
    """The districts ``azlex_tools.elections.districts`` wrote (``data/districts/districts.jsonl``): each map's legislative and
    congressional districts, the commission's figures, the counties' populations inside each, and its outline."""
    from azlex_tools.elections import districts

    path = path or districts.OUT
    counts = {"districts": 0, "maps": 0}
    if not path.is_file():
        log(f"districts: {path} not found, none indexed")
        return counts
    maps = set()
    for line in path.read_text().splitlines():
        r = json.loads(line)
        figures = {c: r.get(c) for c in districts.FIELDS.values() if c != "population"}
        con.execute(
            "INSERT INTO districts (map, kind, district, name, first_year, last_year, population, figures, counties,"
            " geometry, source) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (r["map"], r["kind"], r["district"], r.get("name"), r.get("first_year"), r.get("last_year"),
             r.get("population"), json.dumps(figures), json.dumps(r.get("counties") or {}),
             json.dumps(r["geometry"]) if r.get("geometry") else None, r.get("source")),
        )  # fmt: skip
        counts["districts"] += 1
        maps.add(r["map"])
    counts["maps"] = len(maps)
    log(f"districts: {counts}")
    return counts


def index_opinions(
    con: sqlite3.Connection, log, azag_root: Path | None = None, manifest: Path | None = None, ocr_root: Path | None = None
) -> dict:
    """The Attorney General's opinions (``azlex_tools.ag_opinions``): azag.gov's files, Arizona Memory's node 41 items
    and their OCR, one row each, the sections each cites, and the title and text for search. A missing input is said
    and gone without."""
    from azlex_tools import ag_opinions as ao

    azag_root = azag_root or ao.azag_root()
    manifest = manifest or ao.manifest()
    ocr_root = ocr_root or downloads.ocr()
    azag = ao.load_azag(azag_root, log)
    rows = ao.read_manifest(manifest) if manifest and manifest.is_file() else []
    if not rows:
        log(f"opinions: Arizona Memory's manifest ({manifest}) not found, no node 41 items")
    elif not ocr_root or not ocr_root.is_dir():
        log(f"opinions: no OCR folder ({ocr_root}), node 41 items indexed without their text")
    merged, joined = ao.merge(azag, list(ao.load_amp(rows, ocr_root if ocr_root and ocr_root.is_dir() else None, log)),
                              ao.ag_terms(rows))  # fmt: skip
    con.execute("DROP TABLE IF EXISTS fts_opinions")  # contentless: cleared by dropping it (a refresh runs this again)
    con.execute("CREATE VIRTUAL TABLE fts_opinions USING fts5(title, text, content='', tokenize='porter unicode61')")
    counts = collections.Counter()
    # the sections the index holds (the compilations', the acts'): an opinion's "Section NN-NNN" is read as one of them
    known = {s for (s,) in con.execute("SELECT section FROM section_versions UNION SELECT section FROM act_sections"
                                       " UNION SELECT new_number FROM act_sections") if s}  # fmt: skip
    for o in merged:
        cites = ao.cites(o, known)
        # every opinion's text ships, an in-copyright-labelled scan's too: an official's legal opinion is public domain
        # under the government edicts doctrine (ADR 0004, decided 2026-11-30); `rights` keeps the source's own label
        text = o.get("text")
        counts["with text"] += bool(text)
        counts["chars"] += len(text) if text else 0
        counts["low-confidence OCR (a page under 70)"] += bool(o.get("low_pages"))
        counts["pages read by a human reviewer"] += len(o.get("reviewed_pages") or [])
        cur = con.execute(
            "INSERT INTO opinions (number, number_printed, request_number, date, year, years_from, years_to,"
            " attorney_general, title, status, variant, amended, source, url, wayback_url, node_id, azmemory_url, citation,"
            " pages, text_from, confidence, rights, sha256, chars, body_z, low_pages, rights_basis, reviewed_pages, also_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (o.get("number"), o.get("number_printed"), o.get("request_number"), o.get("date"), o.get("year"),
             o.get("years_from"), o.get("years_to"), (o.get("attorney_general") or "").rstrip("* ") or None, o.get("title"), o["status"],
             o.get("variant"), o.get("amended") or 0, o.get("source"), o.get("url"), o.get("wayback_url"),
             o.get("node_id"), o.get("azmemory_url"), ao.citation(o), o.get("pages"), o.get("text_from"),
             o.get("confidence"), o.get("rights"), o.get("sha256"), len(text) if text else None, z(text) if text else None,
             json.dumps(o["low_pages"]) if o.get("low_pages") else None, ao.RIGHTS_BASIS,
             json.dumps(o["reviewed_pages"]) if o.get("reviewed_pages") else None,
             json.dumps(o["also_at"]) if o.get("also_at") else None),
        )  # fmt: skip
        counts["copies folded into another item's row"] += len(o.get("also_at") or [])
        oid = cur.lastrowid
        con.execute("INSERT INTO fts_opinions (rowid, title, text) VALUES (?, ?, ?)", (oid, o.get("title") or "", text or ""))
        for sec, code, found in cites:
            con.execute(
                "INSERT INTO opinion_cites (opinion_id, section, code, found_in) VALUES (?,?,?,?)", (oid, sec, code, found)
            )
            counts["cites"] += 1
        counts["opinions"] += 1
        counts[f"source {o.get('source') or 'none (no text)'}"] += 1
        counts[f"status {o['status']}"] += 1
    counts["joined_azag_and_azmemory"] = joined
    counts.update(base_for_paragraph_decimals(con))
    counts.update(tag_earlier_sections(con))
    out = dict(counts)
    log(f"opinions: {out}")
    return out


# an act that replaced a whole title: "repealing title 15, Arizona Revised Statutes, except chapter 9, article 4;
# amending the Arizona Revised Statutes by adding a new title 15" (Laws 1981, ch. 1); not "repealing title 32, chapter 21"
_TITLE_REPLACED = re.compile(r"(?i)\brepealing\s+title\s+(\d{1,2}),\s*Arizona\s+Revised\s+Statutes(?!\s*,?\s*chapter)")


def _act_day(signed: str | None, year: int) -> str:
    """The day an act was passed: its signing, else the first of January of its year (a session opens in January), so
    that an opinion dated before it is surely before the act. Not its effective date: an opinion between the signing
    and the effective date may already be reading the new section."""
    return signed if signed and re.fullmatch(r"\d{4}-\d{2}-\d{2}", signed) else f"{year}-01-01"


PARAGRAPH_DECIMALS_TO = 1990  # before this year a "§ 38-502.10" in an opinion is often 38-502's paragraph 10


def base_for_paragraph_decimals(con: sqlite3.Connection) -> dict:
    """An opinion before 1990 that cites "A.R.S. § 38-502.10" cites 38-502's paragraph 10 where 38-502.10 was not a
    section at its date (the index holds no such section, or the act that added it is later) and 38-502 was: the cite
    becomes 38-502's (dropped where the opinion cites 38-502 already). A decimal section the opinion's date allows
    (38-431.01, in the index before it) stays, as does any ".01" to ".09": a paragraph is written ".2", not ".02", so
    "41-571.02" is a section the index may not hold."""
    known = {s for (s,) in con.execute("SELECT section FROM sections")}
    known |= {s for (s,) in con.execute("SELECT DISTINCT section FROM events")}
    first_add: dict[str, str] = {}
    for sec, signed, year in con.execute(
        "SELECT CASE WHEN s.action = 'renumber' THEN s.new_number ELSE s.section END, a.signed_date, a.year"
        " FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE (s.action = 'add' OR (s.action = 'renumber' AND s.new_number IS NOT NULL))"
    ):
        if sec and "." in sec:
            day = _act_day(signed, year)
            first_add[sec] = min(first_add.get(sec, day), day)
    rows = con.execute(
        "SELECT c.rowid, c.opinion_id, c.section, o.date, o.year FROM opinion_cites c JOIN opinions o ON o.id = c.opinion_id"
        " WHERE c.code = 'ars' AND c.section LIKE '%.%' AND o.year < ?",
        (PARAGRAPH_DECIMALS_TO,),
    ).fetchall()
    counts: collections.Counter = collections.Counter()
    for rowid, oid, sec, date, year in rows:
        base, para = sec.split(".", 1)
        when = date or f"{year}-12-31"
        if int(para) < 10 or base not in known or (sec in known and (sec not in first_add or first_add[sec] <= when)):
            continue
        if con.execute(
            "SELECT 1 FROM opinion_cites WHERE opinion_id = ? AND section = ? AND code = 'ars'", (oid, base)
        ).fetchone():
            con.execute("DELETE FROM opinion_cites WHERE rowid = ?", (rowid,))
            counts["paragraph decimals dropped (the base section cited already)"] += 1
        else:
            con.execute("UPDATE opinion_cites SET section = ? WHERE rowid = ?", (base, rowid))
            counts["paragraph decimals read as their base section"] += 1
    return dict(counts)


def tag_earlier_sections(con: sqlite3.Connection) -> dict:
    """Tag each A.R.S. cite of an opinion dated before the act that put today's section under its number: the last
    act that added the section, renumbered another into it, or replaced its whole title (the act's own title says so,
    and adds the new title: ``_TITLE_REPLACED``). Such a cite names an earlier section that had the number (13-1403 was
    "Arrest by officer without warrant" until the 1977 criminal code put "Public sexual indecency" there), or a misread
    number. An amendment does not count; an opinion with no date counts only where its whole year is before the act.
    The cites are kept, tagged (``earlier_act_id``, ``earlier_reason``)."""
    cut: dict[str, tuple[str, int, str]] = {}  # section -> (day, act id, reason): the latest

    def later(sec: str, day: str, act_id: int, reason: str) -> None:
        if sec not in cut or day > cut[sec][0]:
            cut[sec] = (day, act_id, reason)

    wanted = {s for (s,) in con.execute("SELECT DISTINCT section FROM opinion_cites WHERE code = 'ars'")}
    if not wanted:
        return {}
    for sec, action, act_id, signed, year in con.execute(
        # a ballot measure is not signed: the voters passed it on its election day, which the index holds as its
        # effective date (Propositions 201 and 203 of 2006, printed in 2007's volume: 36-601.01, 8-1162)
        "SELECT CASE WHEN s.action = 'renumber' THEN s.new_number ELSE s.section END, s.action, a.id,"
        " CASE WHEN a.kind = 'measure' AND a.signed_date IS NULL THEN a.effective_date ELSE a.signed_date END, a.year"
        " FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE s.action = 'add' OR (s.action = 'renumber' AND s.new_number IS NOT NULL)"
    ):
        if sec in wanted:
            later(sec, _act_day(signed, year), act_id, "added" if action == "add" else "renumbered")
    for act_id, title, signed, year in con.execute("SELECT id, title_text, signed_date, year FROM acts WHERE kind = 'act'"):
        t = " ".join((title or "").split())
        for m in _TITLE_REPLACED.finditer(t):
            if re.search(rf"(?i)\badding\s+a\s+new\s+title\s+{m[1]}\b", t):
                for sec in wanted:
                    if sec.split("-")[0] == m[1]:
                        later(sec, _act_day(signed, year), act_id, "title replaced")
    rows = con.execute(
        "SELECT c.rowid, c.section, o.date, o.year FROM opinion_cites c JOIN opinions o ON o.id = c.opinion_id"
        " WHERE c.code = 'ars'"
    ).fetchall()
    counts: collections.Counter = collections.Counter()
    con.execute("UPDATE opinion_cites SET earlier_act_id = NULL, earlier_reason = NULL")  # run again once the acts' days settle
    for rowid, sec, date, year in rows:
        if sec not in cut:
            continue
        day, act_id, reason = cut[sec]
        if (date and date < day) or (not date and year and year < int(day[:4])):
            con.execute(
                "UPDATE opinion_cites SET earlier_act_id = ?, earlier_reason = ? WHERE rowid = ?", (act_id, reason, rowid)
            )
            counts[f"cites of an earlier section with the number ({reason})"] += 1
    return dict(counts)


def index_pamphlets(
    con: sqlite3.Connection,
    log,
    manifest: Path | None = None,
    files: Path | None = None,
    ocr_root: Path | None = None,
    cache: Path | None = None,
    vlm_root: Path | None = None,
) -> dict:
    """The initiative and referendum publicity pamphlets (``azlex_tools.elections.pamphlets``): one row each, the
    measures each presents with their parts and pages, each linked to its ballot measure (election year, kind and
    number) and the act the index holds for it, and the A.R.S. sections the measure's printed text changes. The
    measure's own text (``pm.ENACTED_PARTS``, English) and its sections' text are kept as the law put to the voters;
    the other parts' text and the analysis summary only where the pamphlet's rights statement allows (none of node
    255744 does), or for a local build with ``AZLEX_PAMPHLET_TEXT=all`` (``pm.release_reason``). Run after the
    ballot measures and their acts are linked. A missing input is said and gone without."""
    from azlex_tools.elections import pamphlets as pm

    manifest = manifest or pm.manifest()
    rows = pm.read_manifest(manifest) if manifest and manifest.is_file() else []
    counts: collections.Counter = collections.Counter()
    if not rows:
        log(f"pamphlets: the manifest ({manifest}) not found, no pamphlets")
        return {}
    files = files or downloads.files()
    ocr_root = ocr_root or downloads.ocr()
    if not ocr_root or not ocr_root.is_dir():
        log(f"pamphlets: no OCR folder ({ocr_root}), pages read from the PDFs' text layers only")
        ocr_root = None
    loaded = pm.load(rows, files, ocr_root, cache=cache or pm.cache_root(), vlm_root=vlm_root, log=log)
    primary = pm.primaries(loaded)
    counts["measures not on the ballot"] = _pamphlet_off_ballot(con, loaded)
    release_all = pm.release_all_text()
    bms: dict[tuple, tuple] = {}  # (election year, special, number) -> (volume year, session) of its first row
    for slug, year, number, election in con.execute(
        "SELECT session_slug, year, number, election FROM ballot_measures WHERE same_as IS NULL ORDER BY year, id"
    ):
        e = str(election or "")
        if e[:4].isdigit():
            bms.setdefault((int(e[:4]), "Special" in e, number), (year, slug))
    # (volume, number) -> {special: the row's pages read}: where a volume's session holds a number at both of a year's
    # elections (1980's general and special Props 100-109), its PROP-N is the contest whose row its pages printed
    kinds: dict[tuple, dict[bool, bool]] = collections.defaultdict(dict)
    for slug, number, election, pages in con.execute(
        "SELECT session_slug, number, election, pages FROM ballot_measures WHERE same_as IS NULL"
    ):
        if key := elections.election_key(election):
            had = kinds[(slug, number)].get(key[1], False)
            kinds[(slug, number)][key[1]] = had or bool(pages and pages != "[]")
    printed: dict[tuple, int] = {}  # the first act of a volume's PROP-N, as get_ballot_measures takes it
    for i, s, c in con.execute("SELECT id, session_slug, chapter FROM acts WHERE kind = 'measure' ORDER BY id"):
        printed.setdefault((s, c), i)
    # (volume year, number, special): a number on a year's general and special ballots is two measures; a link that
    # names no election answers for either
    referred: dict[tuple, int] = {}
    for i, y, n, sp in con.execute(
        "SELECT id, measure_year, measure_number, measure_special FROM acts WHERE measure_year IS NOT NULL ORDER BY id"
    ):
        for k in (sp,) if sp is not None else (0, 1):
            referred.setdefault((y, n, k), i)
    for p, ms in loaded:
        released = release_all or not pm.in_copyright(p.rights)  # every part, and the analysis summary

        def reason(name: str, p=p) -> str | None:
            return pm.release_reason(p.rights, name, p.language, release_all)

        # the measure text released as the law put to the voters only where it is verified as the measure's own
        # (``pm.Measure.text_release``): else held back like the commentary, its reason said in released_as
        verified: dict[int, tuple[str | None, str]] = {}
        ballot_titles = {n: m.ballot_title("official_title", head=True) for n, m in ms.items()}
        any_text = any(
            reason(name) and part.pages and part.text and not (name == "text" and reason(name) == pm.ENACTED)
            for m in ms.values()
            for name, part in m.parts.items()
        )
        cur = con.execute(
            "INSERT INTO pamphlets (node_id, title, year, kind, election, language, role, url, pages, text_from,"
            " page_sources, rights, text_released, measures) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.node_id, p.title, p.year, p.kind, pm.election_label(p.year, p.kind), p.language, p.role, p.url,
             p.pages or None, p.text_from, json.dumps(p.page_from, sort_keys=True) if p.page_from else None, p.rights,
             int(bool(any_text)), len(ms)),
        )  # fmt: skip
        pid = cur.lastrowid
        counts["pamphlets"] += 1
        counts[f"pamphlets {p.language}"] += 1
        counts["commentary held back (in copyright)" if not released else "all text kept"] += 1
        for n, m in sorted(ms.items()):
            bm = bms.get((p.year, p.kind == "special", n)) if p.year else None
            act_id = link = None
            if bm:
                both = kinds.get((bm[1], n), {})
                other_printed = len(both) > 1 and both.get(p.kind != "special") and not both.get(p.kind == "special")
                if not other_printed and (act_id := printed.get((bm[1], f"PROP-{n}"))) is not None:
                    link = "as printed"
                elif (act_id := referred.get((bm[0], n, int(p.kind == "special")))) is not None:
                    link = "referred by"
            changes = (
                con.execute("SELECT COUNT(*) FROM act_sections WHERE act_id = ?", (act_id,)).fetchone()[0]
                if act_id is not None
                else None
            )
            # the measure's act and its referring resolution or bill, as the index holds them: (document, title)
            ids = {act_id, referred.get((bm[0], n, int(p.kind == "special"))) if bm else None} - {None}
            acts_known = tuple(
                (pm.doc_key(_doc_of(kind, chapter, bill)) or pm.doc_key((title or "")[:200]), title)
                for kind, chapter, bill, title in con.execute(
                    f"SELECT kind, chapter, bill, title_text FROM acts WHERE id IN ({','.join('?' * len(ids))})",
                    tuple(ids),
                )
            ) if ids else ()  # fmt: skip
            verified[n] = m.text_release(acts_known, tuple(t for k, t in ballot_titles.items() if k != n and t))
            any_text = any_text or (verified[n][0] is not None and reason("text") == pm.ENACTED)
            analysis = m.parts.get("analysis")
            cur = con.execute(
                "INSERT INTO pamphlet_measures (pamphlet_id, node_id, year, kind, election, language, number, found_by,"
                " is_primary, title, official_title, descriptive_title, page_first, page_last, arguments_for,"
                " arguments_against, ballot_measure_year, ballot_session_slug, act_id, act_link, act_changes,"
                " analysis_summary) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, p.node_id, p.year, p.kind, pm.election_label(p.year, p.kind), p.language, n, m.printed,
                 int((p.node_id, n) in primary), m.title(),
                 m.official_title(), m.descriptive_title(), min(m.pages), max(m.pages), m.arguments("for"), m.arguments("against"),
                 bm[0] if bm else None, bm[1] if bm else None, act_id, link, changes,
                 pm.summary(analysis.text) if analysis is not None and released else None),
            )  # fmt: skip
            mid = cur.lastrowid
            counts["measures"] += 1
            txt, bf = m.parts.get("text"), m.parts.get("ballot_format")
            if txt and bf and txt.pages and bf.pages and min(txt.pages) > min(bf.pages):
                # a text after its own ballot format: the next measure's, read under this one's number (2010's guide)
                counts["texts after their ballot format (check)"] += 1
                log(f"pamphlets: {p.node_id} Proposition {n}: its text (p{min(txt.pages)}) follows its ballot format"
                    f" (p{min(bf.pages)})")  # fmt: skip
            counts["measures linked to a ballot measure"] += bool(bm)
            counts["measures linked to an act"] += act_id is not None
            for name in pm.PARTS:
                part = m.parts.get(name)
                if part is None or not part.pages:
                    continue
                text = part.text
                lo, hi = part.page_range or (None, None)
                why = reason(name) if text else None
                body = text if why else None
                if why == pm.ENACTED and name == "text":
                    body = verified[n][0]
                    why = why if body else pm.HELD_UNVERIFIED
                    counts[f"measure text {'released' if body else 'held'}: {verified[n][1]}"] += 1
                con.execute(
                    "INSERT INTO pamphlet_parts (pamphlet_measure_id, part, page_first, page_last, chars, body_z,"
                    " released_as) VALUES (?,?,?,?,?,?,?)",
                    (mid, name, lo, hi, len(text), z(body) if body else None, why),
                )
                counts[f"part {name}"] += 1
                counts[f"part {name} with text ({why})" if body else f"part {name} held back"] += 1
            if p.language != "en" or "text" not in m.parts:
                continue
            if reason("text") == pm.ENACTED and verified[n][0] is None:
                continue  # sections only from a measure text verified as the measure's
            body = reason("text") is not None  # a section's text is the measure's text
            for c in pm.section_changes(m.parts["text"]):
                con.execute(
                    "INSERT INTO pamphlet_measure_sections VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (mid, c.section, c.action, c.act_section, c.heading, c.page, c.basis, "pamphlet",
                     len(c.text) or None, z(c.text) if body and c.text else None),
                )  # fmt: skip
                counts["sections"] += 1
                counts["sections with text"] += bool(body and c.text)
                counts["sections of measures whose act has none"] += changes == 0 or act_id is None
        con.execute("UPDATE pamphlets SET text_released = ? WHERE id = ?", (int(bool(any_text)), pid))
    out = dict(counts)
    log(f"pamphlets: {out}")
    return out


# a referred measure's official title, the resolution's or bill's title as the pamphlet prints it, less what names the
# document rather than the measure ("SENATE CONCURRENT RESOLUTION 1019 A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT
# TO THE CONSTITUTION OF ARIZONA; AMENDING ...", "HOUSE BILL 2158 REPEALING ...", "AN ACT ... AMENDING ...")
_TITLE_HEAD = re.compile(
    r"^\s*(?:(?:SENATE|HOUSE)\s+(?:CONCURRENT\s+RESOLUTION|BILL)\s+(?:NO\.?\s*)?\d{1,4}\s*)?(?:A\s+CONCURRENT\s+RESOLUTION\s*)?"
    r"(?:AN\s+ACT[.\s]*)?(?:PROPOSING\s+AN?\s+AMENDMENTS?\s+TO\s+THE\s+CONSTITUTION\s+OF\s+(?:THE\s+STATE\s+OF\s+)?ARIZONA\s*[;:,.]?\s*)?",
    re.I,
)
# the document a pamphlet names: "SENATE CONCURRENT RESOLUTION 1006", "HOUSE BILL 2158"
# a referred bill named at the head of a pamphlet's official title ("SENATE BILL 1007 AN ACT... AMENDING ...")
_HEAD_BILL = re.compile(r"(HOUSE|SENATE)\s+BILL\s+(?:NO\.?\s*)?(\d{3,4})\b", re.I)
_NAMED_DOC = re.compile(r"\b(HOUSE|SENATE)\s+(CONCURRENT\s+RESOLUTION|BILL)\s+(?:NO\.?\s*)?(\d{3,4})\b", re.I)
# a resolution returning an earlier one, whose amendment the voters then saw (1998's Prop 102: "SENATE CONCURRENT
# RESOLUTION 1007 REQUESTING THE SECRETARY OF STATE TO RETURN SENATE CONCURRENT RESOLUTION 1018, FORTY-THIRD
# LEGISLATURE, FIRST REGULAR SESSION")
_RETURNS = re.compile(
    r"RETURN\s+(SENATE|HOUSE)\s+CONCURRENT\s+RESOLUTION\s+(\d{3,4})\s*,?\s*([A-Z-]+)\s+LEGISLATURE\s*,?\s*([A-Z]+)\s+(REGULAR|SPECIAL)",
    re.I,
)
_UNITS = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split(), 1)}
_TEENS = {w: i for i, w in enumerate("tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth"
                                       " eighteenth nineteenth".split(), 10)}  # fmt: skip
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_TENTHS = {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fiftieth": 50, "sixtieth": 60}


def _ordinal_words(words: str) -> int | None:
    """ "FORTY-THIRD" -> 43, "FIFTY-THIRD" -> 53, "FIRST" -> 1, "FORTIETH" -> 40."""
    w = words.lower().replace(" ", "-")
    if w in _UNITS or w in _TEENS or w in _TENTHS:
        return _UNITS.get(w) or _TEENS.get(w) or _TENTHS.get(w)
    tens, _, unit = w.partition("-")
    return _TENS[tens] + _UNITS[unit] if tens in _TENS and unit in _UNITS else None


def _title_key(title: str | None) -> str:
    """A title's letters and digits after its document head (``_TITLE_HEAD``), for an exact comparison: punctuation,
    spacing and a line-break hyphen ("13- 720", "ADD- ING") apart, the words must be the same."""
    t = re.sub(r"(?<=[A-Za-z])-\s+(?=[a-z])", "", title or "", flags=re.I)
    return re.sub(r"[^A-Z0-9]", "", _TITLE_HEAD.sub("", t.upper()))


def _title_words(title: str | None) -> collections.Counter:
    """A title's words after its document head, as a multiset: the same title where the pamphlet's OCR moved a line
    ("BALLOT MEASURES. AMENDING ARTICLE IV, PART 1, SECTION 1, CONSTITUTION OF ARIZONA; RELATING TO", 2024's Prop
    136, for "... RELATING TO BALLOT MEASURES")."""
    t = re.sub(r"(?<=[A-Za-z])-\s+(?=[a-z])", "", title or "", flags=re.I)
    return collections.Counter(re.findall(r"[A-Z0-9]+", _TITLE_HEAD.sub("", t.upper())))


def _within_two(a: str, b: str) -> bool:
    """Whether two keys differ by at most two letters inserted, dropped or changed (an OCR slip: "MENDING TITLE 42"
    for "AMENDING TITLE 42", "TIPLE" for "TITLE", 2022 S.C.R. 1049)."""
    if abs(len(a) - len(b)) > 2:
        return False
    prev = {j: j for j in range(-1, len(b))}  # distances, kept only within two of the diagonal
    for i, ca in enumerate(a):
        cur = {}
        for j in range(max(-1, i - 3), min(len(b), i + 4)):
            if j == -1:
                cur[j] = i + 1
                continue
            cur[j] = min(prev.get(j, 9) + 1, cur.get(j - 1, 9) + 1, prev.get(j - 1, 9) + (ca != b[j]))
        if min(cur.values()) > 2:
            return False
        prev = cur
    return prev.get(len(b) - 1, 9) <= 2


def _doc_of(kind: str, chapter: str | None, bill: str | None) -> str | None:
    """A candidate's document as a pamphlet names it: "SCR1006" (a resolution's chapter SCR-1006), "HB2158"."""
    if kind == "resolution" and chapter and re.fullmatch(r"[HS]CR-\d+", chapter):
        return chapter.replace("-", "")
    return re.sub(r"\W", "", bill).upper() if bill else None


def link_referred_by_pamphlet(con: sqlite3.Connection, log) -> dict:
    """A referred measure the earlier links left without its resolution (or referred bill), linked by the publicity
    pamphlet's official title (``pamphlet_measures.official_title``): to the concurrent resolution or act of the two
    years before the election whose title is the same word for word (``_title_key``) and the only one so; or, where
    none is, to the one title at least 0.85 alike (difflib, the first 300 letters) when it is the only such candidate
    and the pamphlet names that resolution or bill by number. A pamphlet title returning an earlier resolution
    (``_RETURNS``) links that resolution too: its amendment is what the voters saw (1997 S.C.R. 1018, 1998's Prop
    102). Each new link's resolution is then dated by its result (``fix_referred_resolution_effective``), and the
    pamphlet's measure takes it as its "referred by" act where it had none. Run after ``index_pamphlets``."""
    stats: dict = {"title": 0, "title_and_number": 0, "returned": 0}
    rows = con.execute(
        "SELECT m.id, m.year, m.kind, m.number, m.official_title, m.title, m.ballot_measure_year, m.act_id"
        " FROM pamphlet_measures m WHERE m.language = 'en' AND m.is_primary = 1 AND m.ballot_measure_year IS NOT NULL"
        " ORDER BY m.year, m.number"
    ).fetchall()
    linked = {
        (y, n, sp)
        for y, n, sp in con.execute(
            "SELECT measure_year, measure_number, measure_special FROM acts WHERE measure_number IS NOT NULL"
        )
    }
    new: list[tuple[int, int]] = []  # (act id, pamphlet measure id)

    def link(aid: int, how: str, my: int, n: int, sp: int, mid: int) -> None:
        con.execute(
            "UPDATE acts SET measure_year = ?, measure_number = ?, measure_special = ?, measure_link = ? WHERE id = ?",
            (my, n, sp, how, aid),
        )
        linked.add((my, n, sp))
        new.append((aid, mid))
        log(f"referred measures: act {aid} linked to Proposition {n} ({my} volume) by {how}")

    for mid, year, kind, n, official, title, my, act_id in rows:
        sp = int(kind == "special")
        if not year or not (official or title):
            continue
        text = " ".join(
            unz(b)
            for (b,) in con.execute(
                "SELECT body_z FROM pamphlet_parts WHERE pamphlet_measure_id = ? AND part = 'text' AND body_z IS NOT NULL",
                (mid,),
            )
        )
        printed = f"{official or ''} {title or ''}"
        if r := _RETURNS.search(printed):
            leg, sess = _ordinal_words(r[3]), _UNITS.get(r[4].lower())
            if leg and sess:
                slug = f"{leg}{_suffix(leg)}-legislature-{sess}{_suffix(sess)}-{r[5].lower()}-session"
                back = con.execute(
                    "SELECT id FROM acts WHERE kind = 'resolution' AND session_slug = ? AND chapter = ?"
                    " AND measure_number IS NULL AND reprint_of IS NULL",
                    (slug, f"{r[1][0].upper()}CR-{int(r[2])}"),
                ).fetchall()
                if len(back) == 1:
                    link(back[0][0], "returned", my, n, sp, mid)
                    stats["returned"] += 1
        if (my, n, sp) in linked and not _RETURNS.search(printed):
            continue
        want = _title_key(official or title)
        if len(want) < 30:
            continue
        cands = con.execute(
            "SELECT a.id, a.kind, a.chapter, a.bill, a.title_text FROM acts a JOIN sessions s ON s.slug = a.session_slug"
            " WHERE s.year BETWEEN ? AND ? AND a.measure_number IS NULL AND a.reprint_of IS NULL"
            " AND (a.kind = 'act' OR (a.kind = 'resolution' AND a.chapter LIKE '_CR-%'))",
            (year - 1, year),
        ).fetchall()
        words = _title_words(official or title)
        exact = [c for c in cands if _title_key(c[4]) == want or _title_words(c[4]) == words]
        if len(exact) == 1:
            link(exact[0][0], "pamphlet title", my, n, sp, mid)
            stats["title"] += 1
            continue
        if exact:
            continue  # two of the same title: neither
        # the same title but for an OCR slip of a letter or two, in a title long enough that a slip is all it can be
        slipped = [c for c in cands if len(want) >= 60 and _within_two(want, _title_key(c[4]))]
        if len(slipped) == 1:
            link(slipped[0][0], "pamphlet title (OCR)", my, n, sp, mid)
            stats["title_ocr"] = stats.get("title_ocr", 0) + 1
            continue
        close = [
            c
            for c in cands
            if (k := _title_key(c[4])) and difflib.SequenceMatcher(None, want[:300], k[:300], autojunk=False).ratio() >= 0.85
        ]
        named = {
            f"{d[0][0].upper()}{'CR' if d[1].upper().startswith('C') else 'B'}{int(d[2])}"
            for d in _NAMED_DOC.findall(f"{printed} {text}")
        }
        if len(close) == 1 and _doc_of(close[0][1], close[0][2], close[0][3]) in named:
            link(close[0][0], "pamphlet title and number", my, n, sp, mid)
            stats["title_and_number"] += 1
            continue
        # a referred bill the pamphlet names at the head of its title, the title cut short ("SENATE BILL 1007 AN ACT...
        # AMENDING ... SECTION 15-901.01; AMENDING SECTION ...15-910", 2000's Prop 301, Laws 2000, 5th S.S., ch. 1): the
        # one act of that bill whose changes include every A.R.S. section the printed title names (two or more)
        head = _HEAD_BILL.match((official or title or "").strip())
        secs = set(_ARS_NUMBER.findall(re.sub(r"(?<=\d)-\s+(?=\d)", "-", printed)))
        if head and len(secs) >= 2:
            doc = f"{head[1][0].upper()}B{int(head[2])}"
            changed = lambda aid: {
                r[0] for r in con.execute("SELECT section FROM act_sections WHERE act_id = ? AND section IS NOT NULL", (aid,))
            }
            fit = [c for c in cands if c[1] == "act" and _doc_of(c[1], c[2], c[3]) == doc and secs <= changed(c[0])]
            if len(fit) == 1:
                link(fit[0][0], "pamphlet bill number and sections", my, n, sp, mid)
                stats["bill_and_sections"] = stats.get("bill_and_sections", 0) + 1
    for aid, mid in new:
        con.execute(
            "UPDATE pamphlet_measures SET act_id = ?, act_link = 'referred by',"
            " act_changes = (SELECT COUNT(*) FROM act_sections WHERE act_id = ?) WHERE id = ? AND act_id IS NULL",
            (aid, aid, mid),
        )
    if new:
        stats["dated"] = fix_referred_resolution_effective(con, log)
    log(f"referred measures by pamphlet: {stats}")
    return stats


def _suffix(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


# a concurrent resolution that puts an amendment of the state's constitution, or a law, to the voters
_REFERS = re.compile(
    r"PROPOS\w*\s+AN?\s+AMENDMENTS?\s+TO\s+THE\s+CONSTITUTION\s+OF\s+(?:THE\s+STATE\s+OF\s+)?ARIZONA"
    r"|submit\s+th(?:is|e)\s+proposition\s+to\s+the\s+voters",
    re.I,
)


def unlinked_referred_resolutions(con: sqlite3.Connection, log) -> int:
    """A concurrent resolution referring a measure to the voters (``_REFERS``: its title proposes an amendment to the
    state's constitution, or its text has the Secretary of State "submit this proposition to the voters") is law only
    on their approval. One no link ties to its result (2000's Prop 100; the 2026 measures, before Council's memo)
    keeps no session general date: no date, uncertain, the note saying why. Run after every link and date."""
    n = 0
    for aid, title in con.execute(
        "SELECT id, title_text FROM acts WHERE kind = 'resolution' AND chapter LIKE '_CR-%' AND measure_number IS NULL"
        " AND reprint_of IS NULL AND effective_kind = 'general'"
    ).fetchall():
        if not _REFERS.search(title or ""):
            body = " ".join(unz(b) for (b,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ?", (aid,)))
            if not _REFERS.search(re.sub(r"\s+", " ", body)):
                continue
        con.execute(
            "UPDATE acts SET effective_kind = NULL, effective_date = NULL, effective_uncertain = 1, effective_note = ?"
            " WHERE id = ?",
            (
                "Referred to the voters: in effect only if they approved it, on the governor's proclamation of the"
                " canvass. The index does not tie it to its proposition's result, so no effective date is given.",
                aid,
            ),
        )
        n += 1
    log(f"referred resolutions with no result linked: {n} given no effective date")
    return n


PAMPHLET_SOURCE = "the Secretary of State's publicity pamphlet"


def _pamphlet_off_ballot(con: sqlite3.Connection, loaded: list) -> int:
    """A measure a publicity pamphlet numbers but says was not put to the voters, as a ballot measure with no votes
    and the pamphlet's words in ``not_on_ballot`` ("This proposition was removed from the ballot", 2000's Prop. 107;
    "Removed from the General Election Ballot by the Arizona Supreme Court", 2022's Prop. 210): where the index holds
    no row of its election and number. Its row is in the volume after the election, as the canvass's would be. Its
    own rows are cleared first, so the pamphlets step can run again. Returns how many rows were added."""
    from azlex_tools.elections import pamphlets as pm

    if "not_on_ballot" not in {r[1] for r in con.execute("PRAGMA table_info(ballot_measures)")}:
        con.execute("ALTER TABLE ballot_measures ADD COLUMN not_on_ballot TEXT")  # an index built before the column
    con.execute("DELETE FROM ballot_measures WHERE votes_source LIKE ?", (PAMPHLET_SOURCE + "%",))
    held = {k + (n,) for e, n in con.execute("SELECT election, number FROM ballot_measures") if (k := elections.election_key(e))}
    titles: dict[tuple, str] = {}  # the measure's title from any printing that reads it (the large print has none)
    for p, ms in loaded:
        for n, m in ms.items():
            if p.language == "en" and (t := m.title()):
                titles.setdefault((p.year, p.kind, n), t)
    added = 0
    for p, ms in loaded:
        for n, (why, page) in sorted(p.off_ballot.items()):
            key = (str(p.year), p.kind == "special", n)
            if not p.year or key in held:
                continue
            held.add(key)
            con.execute(
                "INSERT INTO ballot_measures (session_slug, year, number, election, passed, description, pages,"
                " votes_source, not_on_ballot) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    tosa.regular_slug(p.year + 1),
                    p.year + 1,
                    n,
                    pm.election_label(p.year, p.kind),
                    None,
                    titles.get((p.year, p.kind, n)),
                    "[]",
                    f"{PAMPHLET_SOURCE} {p.url}, p. {page}",
                    why,
                ),
            )
            added += 1
    return added


def index_bill_titles(con: sqlite3.Connection, log) -> int:
    """``fts_bill_titles`` from the three tables the bill search reads, after they are filled (and again after a
    refresh of any of them)."""
    con.execute(  # a refreshed index built before the table
        "CREATE VIRTUAL TABLE IF NOT EXISTS fts_bill_titles USING fts5(title, session_slug UNINDEXED, year UNINDEXED,"
        " bill UNINDEXED, act_id UNINDEXED, src UNINDEXED, tokenize='trigram')"
    )
    con.execute("DELETE FROM fts_bill_titles")
    con.execute(
        "INSERT INTO fts_bill_titles (title, session_slug, year, bill, act_id, src)"
        " SELECT title, session_slug, year, bill, act_id, 'version' FROM bill_versions WHERE title IS NOT NULL"
        " UNION ALL SELECT title, session_slug, year, bill, act_id, 'fact sheet' FROM bill_summaries WHERE title IS NOT NULL"
        " UNION ALL SELECT DISTINCT title, session_slug, year, measure, act_id, 'sponsor list' FROM sponsors"
        " WHERE title IS NOT NULL AND title <> ''"
    )
    n = con.execute("SELECT COUNT(*) FROM fts_bill_titles").fetchone()[0]
    log(f"bill titles indexed for search: {n}")
    return n


def index_appropriations(con: sqlite3.Connection, root: Path, log) -> dict:
    """The AFR's appropriation lines (``ars/finance/afr-fy<YYYY>.md``) and their links to the acts that made them."""
    from azlex_tools.finance import afr, appropriations

    linker = appropriations.Linker(con)
    counts = {"years": 0, "lines": 0, "checked": 0, "linked": 0, "links": 0}
    for path in appropriations.files(root):
        meta, rows = appropriations.load(path)
        fy = int(meta["fiscal_year"])
        counts["years"] += 1
        for r in rows:
            checked = not r["checks"] or r["checks"].startswith(afr.PASSING)
            cur = con.execute(
                "INSERT INTO appropriations (fiscal_year, statement, function, agency, division, agency_code, bfy, code, name,"
                " carry_in, general, capital, supplemental, net, expended, lapsed, carry_out, checked, checks, page,"
                " source_url, wayback_url, fund) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fy, r["statement"], r["function"], r["agency"], r["division"], r["agency_code"], r["bfy"], r["code"], r["name"],
                 *(r[c] for c in appropriations.FIGURES), int(checked), r["checks"], r["page"],
                 meta.get("source_url") or None, meta.get("wayback_url") or None, r.get("fund")),
            )  # fmt: skip
            counts["lines"] += 1
            counts["checked"] += checked
            links = linker.link(r, fy)
            counts["linked"] += bool(links)
            for k in links:
                con.execute(
                    "INSERT INTO appropriation_acts VALUES (?,?,?,?,?,?,?)",
                    (cur.lastrowid, k["column"], k["act_id"], k["unit"], k["amount"], k["basis"], k["confidence"]),
                )
                counts["links"] += 1
    contested = linker.contested(
        con.execute(
            "SELECT p.rowid, x.fiscal_year, x.agency, x.name, p.column_name, p.act_id, p.unit, p.amount, p.basis"
            " FROM appropriation_acts p JOIN appropriations x ON x.id = p.appropriation_id"
        ).fetchall()
    )
    con.executemany("DELETE FROM appropriation_acts WHERE rowid = ?", [(k,) for k in contested])
    con.executemany(
        "UPDATE appropriation_acts SET basis = basis || '; ' || ? WHERE rowid = ?",
        [(appropriations.Linker.DOUBLE_LOAD_NOTE, k) for k in linker.double_loads],
    )
    counts["contested"] = len(contested)
    counts["links"] -= len(contested)
    counts["linked"] = con.execute("SELECT COUNT(DISTINCT appropriation_id) FROM appropriation_acts").fetchone()[0]
    codes = appropriations.agency_codes(con)
    for rid, agency, code in con.execute("SELECT id, agency, agency_code FROM appropriations").fetchall():
        con.execute(
            "UPDATE appropriations SET agency_key = ? WHERE id = ?", (appropriations.agency_key(agency, code, codes), rid)
        )
    counts["agency_keys"] = con.execute("SELECT COUNT(DISTINCT agency_key) FROM appropriations").fetchone()[0]
    log(f"appropriations: {counts}")
    return counts


_TWO_FIGURES_IN_NAME = re.compile(r"\d\.\d\b.*?\d\.\d(?:\s|$)")


def index_executive_budget(con: sqlite3.Connection, root: Path, log) -> dict:
    """The Executive Budget books' agency tables (``ars/finance/exec-fy<YYYY>.md``), one row per printed figure with
    its fiscal year and kind (actual, appropriation, expenditure plan, recommendation, change) read from its label."""
    from azlex_tools.finance import appropriations, exec_budget

    try:
        codes = appropriations.agency_codes(con)
    except sqlite3.OperationalError:
        codes = {}
    counts = {"books": 0, "figures": 0, "keyed_to_codes": 0}
    for path in exec_budget.files(root):
        meta, rows = exec_budget.load(path)
        counts["books"] += 1
        for r in rows:
            if _TWO_FIGURES_IN_NAME.search(r["name"]):
                # two lines of a two-column page read as one ("SLI Medicare Clawback 1,604.0 1,766.3 ... Child Support
                # Enforcement 37,520.6", FY2012): the figures are another line's, so the row is left out
                counts["two lines read as one, left out"] = counts.get("two lines read as one, left out", 0) + 1
                key = appropriations.agency_key(r["agency"], None, codes)
                # get_executive_budget says so for the agency's book (``counts`` holds this list beside the numbers)
                counts.setdefault("left_out", []).append(  # pyright: ignore[reportArgumentType, reportAttributeAccessIssue]
                    {"book": int(meta["fiscal_year"]), "agency_key": key, "page": r["page"], "name": r["name"][:120]}
                )
                continue
            key = appropriations.agency_key(r["agency"], None, codes)
            counts["keyed_to_codes"] += bool(key and not key.startswith("name:"))
            for label, value in r["values"].items():
                fy, kind = exec_budget.kind_of(label)
                if fy is None:
                    continue  # the revenue appendix's yearless columns
                con.execute(
                    "INSERT INTO executive_budget (book_year, agency, agency_key, table_name, name, fiscal_year, kind,"
                    " label, thousands, page, source_url, wayback_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (int(meta["fiscal_year"]), r["agency"], key, r["table"], r["name"], fy, kind, label, value, r["page"],
                     meta.get("source_url") or None, meta.get("wayback_url") or None),
                )  # fmt: skip
                counts["figures"] += 1
    if reprints := drop_reprinted_pages(con):
        counts["reprinted_pages_dropped"] = reprints  # pyright: ignore[reportArgumentType]
        counts["figures"] -= sum(r["rows"] for r in reprints)
    log(f"executive budget: {counts}")
    return counts


def drop_reprinted_pages(con: sqlite3.Connection) -> list[dict]:
    """A book that prints an agency's pages twice (Water Resources in the FY2019 and FY2021 books: pp 404-406 again as
    407-408, pp 379-382 again as 383-385) is held once: a page of the agency whose every row (three or more) is a row of
    an earlier page of the same agency and book, alike in table, line, label and figure, is dropped."""
    pages: dict[tuple, dict[int, list]] = {}
    for rid, book, agency, page, table, name, label, value in con.execute(
        "SELECT id, book_year, agency, page, table_name, name, label, thousands FROM executive_budget"
        " ORDER BY book_year, agency, page, id"
    ):
        pages.setdefault((book, agency), {}).setdefault(page, []).append((rid, (table, name, label, value)))
    out, drop = [], []
    for (book, agency), by_page in pages.items():
        seen: collections.Counter = collections.Counter()
        gone = []
        for page in sorted(by_page, key=lambda p: (p is None, p or 0)):
            mine = collections.Counter(k for _, k in by_page[page])
            if page is not None and len(by_page[page]) >= 3 and all(seen[k] >= n for k, n in mine.items()):
                gone.append(page)
                drop += [rid for rid, _ in by_page[page]]
            seen.update(mine)
        if gone:
            out.append({"book": book, "agency": agency, "pages": gone, "rows": sum(len(by_page[p]) for p in gone)})
    con.executemany("DELETE FROM executive_budget WHERE id = ?", [(i,) for i in drop])
    return out


def index_bill_amendments(con: sqlite3.Connection, root: Path, log) -> dict:
    """The adopted amendments written beside each session (``adopted-amendments.md``, 1997 on), each on the act its
    bill became where the session enacted it."""
    from azlex_tools.bill_status import bill_status_amendments

    counts: dict = {"amendments": 0, "bills": 0, "strike_everything": 0, "with_act": 0}
    sponsor_by_code: collections.Counter = collections.Counter()  # (year, code, member) of each committee code moved
    committee_by_code: collections.Counter = collections.Counter()  # (year, code, committee) of each header's committee
    ambiguous: collections.Counter = collections.Counter()
    for path in sorted(root.glob(f"*/*/{bill_status_amendments.OUT_NAME}")):
        slug, year = path.parent.name, int(path.parent.parent.name)
        acts_by_bill = _BillActs(con, slug, year)
        _, rows = bill_status_amendments.load_session(path)
        counts["bills"] += len({r["bill"] for r in rows})
        roster = _amendment_roster(con, slug, year)
        # a floor amendment posted as "1237yee1048.pdf" names no chamber: the Senate's naming (the House's are
        # "h.1237-f1-mesnard.pdf"); its sponsor's chamber, where one chamber of the session has the surname
        by_surname: dict[str, set[str]] = {}
        for m in roster:
            by_surname.setdefault(m["surname_key"], set()).add(m["chamber"])
        header_codes, committee_codes = _header_committee_codes(rows)
        try:  # a code that shortens a committee of the session's roster of committees (2003 on) is a committee's
            for chamber, name in con.execute(
                "SELECT DISTINCT chamber, committee FROM committees WHERE session_slug = ?", (slug,)
            ):
                for r in rows:
                    if r["committee"] and r["chamber"] == chamber and bill_status_amendments.abbreviates(r["committee"], name):
                        committee_codes.setdefault(chamber, set()).add(r["committee"])
        except sqlite3.OperationalError:
            pass  # an index built without committees
        for r in rows:
            # a committee read from a file's name that is a member's surname that session ("PATON", "KERR2"): the
            # member's floor amendment (the site lists "HOUSE - Mesnard Floor Amendment", the validator's round 64)
            code = re.sub(r"^(?:F[LI]|[FP]\d+)-", "", re.sub(r"\d+$", "", r["committee"] or "").strip())  # "FL-BIGGS"
            if not r["floor_sponsor"] and re.fullmatch(r"[A-Z'-]{4,}", code) and name_keys(code.title())[0] in by_surname:
                r["committee"], r["floor_sponsor"] = None, code.title()
                counts["sponsor_from_committee"] = counts.get("sponsor_from_committee", 0) + 1
            # the amendment's own heading first ("HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2035")
            if not r["chamber"] and (
                h := re.search(r"\b(HOUSE OF REPRESENTATIVES|SENATE)\s+AMENDMENTS\s+TO\b", r["text"][:3000])
            ):
                r["chamber"] = "senate" if h.group(1) == "SENATE" else "house"
                counts["chamber_from_heading"] = counts.get("chamber_from_heading", 0) + 1
            _amendment_floor_or_committee(
                r, year, roster, header_codes, committee_codes, sponsor_by_code, committee_by_code, ambiguous
            )
            if not r["chamber"] and r["floor_sponsor"]:
                fits = by_surname.get(name_keys(r["floor_sponsor"])[0], set())
                if len(fits) == 1:
                    r["chamber"] = fits.pop()
                    counts["chamber_from_sponsor"] = counts.get("chamber_from_sponsor", 0) + 1
            member_id = r.get("member_id")
            if member_id is None and r["floor_sponsor"]:
                key = name_keys(r["floor_sponsor"])[0]
                ids = {m["id"] for m in roster if m["surname_key"] == key and m["chamber"] in ((r["chamber"],) if r["chamber"] else ("house", "senate"))}  # fmt: skip
                if len(ids) > 1:  # two of the surname: the one serving while the session sat (51st 2nd R.'s Crandells)
                    ids = _serving_in_session(con, slug, ids)
                member_id = ids.pop() if len(ids) == 1 else None
            counts["with_member"] = counts.get("with_member", 0) + (member_id is not None)
            # "Strike everything after the resolving clause" (a resolution's), which a writer before 2026-11-29 missed
            if not r["strike_everything"] and bill_status_amendments._SE.search(r["text"][:3000]):
                r["strike_everything"] = True
                counts["strike_everything_from_text"] = counts.get("strike_everything_from_text", 0) + 1
            r["member_id"] = member_id
        names = _committee_names(rows)
        for r in rows:
            act = acts_by_bill.get(r["bill"])
            name = names.get(id(r))
            con.execute(
                "INSERT INTO bill_amendments (session_slug, year, bill, act_id, chamber, committee, floor_sponsor,"
                " strike_everything, cites, body_z, chars, file, source_url, status, member_id, committee_name, text_from)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (slug, year, r["bill"], act, r["chamber"], r["committee"], r["floor_sponsor"], int(r["strike_everything"]),
                 " ".join(r["cites"]), zlib.compress(r["text"].encode()), len(r["text"]), r["file"], r["url"],
                 r.get("status", "adopted"), r["member_id"], name, r.get("text_from")),
            )  # fmt: skip
            counts["amendments"] += 1
            counts["strike_everything"] += bool(r["strike_everything"])
            counts["with_act"] += act is not None
            counts["with_committee_name"] = counts.get("with_committee_name", 0) + (name is not None)
    counts["sponsor_from_code"] = sum(sponsor_by_code.values())
    counts["committee_from_header"] = sum(committee_by_code.values())
    log(f"bill amendments: {counts}")
    for (y, code, who), n in sorted(sponsor_by_code.items()):
        log(f"  floor sponsor from code {y} {code}: {who} ({n})")
    for (y, code, committee), n in sorted(committee_by_code.items()):
        log(f"  committee from header {y} {code}: {committee} ({n})")
    for (y, code, why), n in sorted(ambiguous.items()):
        log(f"  left as coded {y} {code}: {why} ({n})")
    return counts


def _committee_names(rows: list[dict]) -> dict[int, str]:
    """Each committee row's committee as a heading prints it: its own heading's, where that names the committee its
    code is ("Natural Resources, Energy & Water" for NATURAL RESOURCES ENERGY  WATER), else the name the session's
    other files of that chamber and code print most (a name in capitals only where none prints it otherwise). No name
    is made up from a code."""
    from azlex_tools.bill_status import bill_status_amendments as am

    def committee_row(r: dict) -> bool:
        return bool(r["committee"]) and r["committee"] != "CONFERENCE COMMITTEE" and not r["floor_sponsor"]

    own: dict[int, str] = {}
    seen: dict[tuple, collections.Counter] = {}
    for r in filter(committee_row, rows):
        code = r["committee"]
        name = am.committee_name(r["text"])
        if name and (fold(name) == fold(code) or am.abbreviates(code, name)):
            own[id(r)] = name
            seen.setdefault((r["chamber"], code), collections.Counter())[name] += 1

    def same(name: str) -> str:  # "NATURAL RESOURCES, ENERGY & WATER" is "Natural Resources, Energy & Water"
        return re.sub(r"[^a-z]", "", fold(name).replace("&", "and"))

    out: dict[int, str] = {}
    for r in filter(committee_row, rows):
        if id(r) in own:
            name = own[id(r)]
            if not re.search(r"[a-z]", name):  # in capitals: the session's own lower-case print of it, where one is
                c = seen.get((r["chamber"], r["committee"]), collections.Counter())
                name = next((n for n, _ in c.most_common() if re.search(r"[a-z]", n) and same(n) == same(name)), name)
            out[id(r)] = name
        elif c := seen.get((r["chamber"], r["committee"])):
            # a name in lower case first ("Health & Human Services" over "HEALTH & HUMAN SERVICES"), then the commonest
            out[id(r)] = max(c.items(), key=lambda kv: (bool(re.search(r"[a-z]", kv[0])), kv[1], kv[0]))[0]
    return out


def _serving_in_session(con: sqlite3.Connection, slug: str, ids: set[int]) -> set[int]:
    """The members of ``ids`` who served while the session sat, by the recorded changes: not one seated after it ended
    (Alice Crandell, seated 2014-09-24, after the 51st Legislature's 2nd Regular Session's sine die of 2014-04-24), nor
    one who left before it convened. A member no change dates stays; where the dates leave none, all stay."""
    row = con.execute("SELECT convened, sine_die FROM sessions WHERE slug = ?", (slug,)).fetchone()
    if not row or not row[0]:
        return set(ids)
    convened, sine_die = row  # sine_die NULL: the session has not adjourned, and no seating is after its end
    marks = ",".join("?" * len(ids))
    out = set(ids)
    for mid, day in con.execute(
        f"SELECT successor_member_id, COALESCE(seated_date, appointed_date) FROM member_changes WHERE successor_member_id IN ({marks})",
        tuple(ids),
    ):
        if day and sine_die and day > sine_die:
            out.discard(mid)
    for mid, day in con.execute(
        f"SELECT left_member_id, left_date FROM member_changes WHERE left_member_id IN ({marks})", tuple(ids)
    ):
        if day and day < convened:
            out.discard(mid)
    return out or set(ids)


def _amendment_roster(con: sqlite3.Connection, slug: str, year: int) -> list[dict]:
    """The members an amendment's sponsor is looked for among: the session's roster, else (a special session, with no
    roster of its own) the same year's, else the same legislature's."""
    q = "SELECT id, chamber, name, surname_key FROM members WHERE "
    rows = con.execute(q + "session_slug = ?", (slug,)).fetchall()
    if not rows:
        rows = con.execute(q + "year = ? ORDER BY session_slug", (year,)).fetchall()
        if rows:  # one session's members, not each of them twice
            first = con.execute("SELECT session_slug FROM members WHERE year = ? ORDER BY session_slug", (year,)).fetchone()[0]
            rows = con.execute(q + "session_slug = ?", (first,)).fetchall()
    if not rows and (leg := re.match(r"\d+\w\w-legislature", slug)):
        rows = con.execute(q + "session_slug LIKE ? ORDER BY year DESC", (leg.group(0) + "%",)).fetchall()
    out = []
    for mid, chamber, name, sk in rows:
        n = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name).strip()
        if "," in n:
            surname, given = (x.strip() for x in n.split(",", 1))
        else:
            parts = n.split()
            surname, given = (parts[-1], " ".join(parts[:-1])) if parts else ("", "")
        out.append({"id": mid, "chamber": chamber, "name": name, "surname_key": sk, "surname": surname, "given": given})
    return out


def _header_committee_codes(rows: list[dict]) -> tuple[dict, dict[str | None, set[str]]]:
    """Each committee a session's proposed amendments name in their first lines ("Appropriations"), as the session's
    own file names code it ("APP"): the code most often on a file whose header names it and whose code shortens it
    (keyed by chamber and the header folded), with each bill's adopted amendments' codes (keyed by chamber and bill);
    and each chamber's codes that are a committee's so (a code on a file whose header it shortens: "COM", "WM")."""
    from azlex_tools.bill_status import bill_status_amendments as am

    seen: dict[tuple[str | None, str], collections.Counter] = {}
    codes: dict[str | None, collections.Counter] = {}
    for r in rows:
        if not r["committee"] or r["committee"] == "CONFERENCE COMMITTEE":
            continue
        codes.setdefault(r["chamber"], collections.Counter())[r["committee"]] += 1
        if (h := am.header_committee(r["text"])) and am.abbreviates(r["committee"], h):
            seen.setdefault((r["chamber"], fold(h)), collections.Counter())[r["committee"]] += 1
    out: dict = {k: c.most_common(1)[0][0] for k, c in seen.items()}
    known: dict[str | None, set[str]] = {}
    for (chamber, _), c in seen.items():
        known.setdefault(chamber, set()).update(c)
    for chamber, c in codes.items():  # each chamber's codes, for a header no file's code is learned from
        out[("codes", chamber)] = c
    for r in rows:  # a header no file's code shortens ("Approps"): the session's commonest code that shortens it
        if (h := am.header_committee(r["text"])) and (r["chamber"], fold(h)) not in out:
            fit = [(n, c) for c, n in codes.get(r["chamber"], collections.Counter()).items() if am.abbreviates(c, h)]
            if fit:
                out[(r["chamber"], fold(h))] = max(fit)[1]
    for r in rows:  # the codes of each bill's adopted amendments, first: "S.1106RP.pdf" is "S.1106APPROPS.pdf" proposed
        if r["committee"] and r.get("status", "adopted") == "adopted":
            out.setdefault((r["chamber"], r["bill"]), []).append(re.sub(r"\d+$", "", r["committee"]))
    return out, known


def _amendment_floor_or_committee(
    r: dict,
    year: int,
    roster: list[dict],
    header_codes: dict,
    committee_codes: dict,
    sponsor_by_code,
    committee_by_code,
    ambiguous,
) -> None:
    """A committee read from a file's name that is not one: a member's code ("s.1286gu.htm", the Senate's 1999 floor
    amendments, "GUENTHER FLOOR AMENDMENT" in its heading; the site lists "Guenther Floor") becomes the floor
    amendment's sponsor, where the heading's name is one member of the chamber's roster and the code fits that member;
    a drafter's or requester's initials on a proposed amendment ("S.1106RP.pdf", "H.1100JB.pdf") become the committee
    its first lines name ("Appropriations", "GOV")."""
    from azlex_tools.bill_status import bill_status_amendments as am

    def header_code(h: str) -> str:
        """The committee's code: the bill's adopted amendment's, else the session's for that name (or its commonest
        code that shortens it), else the name as the heading prints it ("Natural Resources, Energy & Water")."""
        on_bill = (c for c in header_codes.get((r["chamber"], r["bill"]), []) if am.abbreviates(c, h))
        if got := next(on_bill, None) or header_codes.get((r["chamber"], fold(h))):
            return got
        fit = [(n, c) for c, n in header_codes.get(("codes", r["chamber"]), {}).items() if am.abbreviates(c, h)]
        return max(fit)[1] if fit else h

    # "Floor" or "flr" in the file's name or the heading's committee line: a floor amendment, whatever else it names
    says_floor = bool(re.search(r"(?i)floor|flr", r["file"])) or bool(
        re.search(r"(?i)\bfloor\b|\bflr\b", am.header_committee(r["text"]) or "")
    )

    # a proposed amendment named for a member ("H.1320-SE-BIGGS.DOC", "H.1445LIVINGSTON.DOCX", "ALLEN J"), or by a bare
    # date ("S.14450310.DOCX"), whose first lines name a committee and no floor amendment: the committee's (the site
    # lists "HOUSE - Transportation and Infrastructure - Strike Everything", "HOUSE - Appropriations"), not the member's
    # floor amendment; no member is set from the file's name
    code = r["committee"]
    surnames = {m["surname_key"] for m in roster if m["chamber"] == r["chamber"]}
    named = bool(r["floor_sponsor"]) or bool(
        code and code != "CONFERENCE COMMITTEE" and name_keys(am.code_letters(code.split()[0]).title())[0] in surnames
    )
    if (
        r.get("status") == "proposed"
        and r["chamber"]
        and (named or not code)
        and not says_floor
        and not am.floor_heading(r["text"])
        and (h := am.header_committee(r["text"]))
        and name_keys(h.title())[0] not in surnames
        and (new := header_code(h))
        and new != code
    ):
        kind = "a member's name" if named else "no code"
        committee_by_code[(year, kind, new)] += 1
        r["committee"], r["floor_sponsor"] = new, None
        r.pop("member_id", None)
        return
    if not code or code == "CONFERENCE COMMITTEE" or r["floor_sponsor"]:
        return
    letters = am.code_letters(code)
    if r["chamber"] and (words := am.floor_heading(r["text"])):
        mine = [m for m in roster if m["chamber"] == r["chamber"]]
        keys = [name_keys(w.title())[0] for w in words]
        cands = [m for m in mine if m["surname_key"] == keys[-1]] or [m for m in mine if m["surname_key"] in keys]
        if len(cands) > 1 and len(words) > 1:
            # the given name the heading gives ("CLOVES CAMPBELL"), else its letters after the surname ("CAMPBELL CH")
            given = {fold(w) for w in words}
            named = [m for m in cands if m["given"] and fold(m["given"].split()[0]) in given]
            extra = am.code_letters("".join(words[1:]))
            cands = (
                named or [m for m in cands if extra and am.code_fits(m["given"][:1] + extra, m["given"], m["surname"])] or cands
            )
        fits = [m for m in cands if not letters or am.code_fits(letters, m["given"], m["surname"])]
        if len(fits) == 1:
            m = fits[0]
            surname = m["surname"]
            if "," not in m["name"]:  # "Kate Brophy McGee" (2013 on): the surname's words the heading gives too
                printed = m["name"].split()
                heading = {fold(w) for w in words}
                n = next((k for k in range(len(printed) - 1, 0, -1) if all(fold(w) in heading for w in printed[-k:])), 1)
                surname = " ".join(printed[-n:])
            surname = surname.title() if surname.isupper() else surname
            r["committee"], r["floor_sponsor"], r["member_id"] = None, surname, m["id"]
            sponsor_by_code[(year, code, m["name"])] += 1
            return
        if len(fits) > 1:
            ambiguous[(year, code, "heading fits " + " / ".join(sorted(m["name"] for m in fits)))] += 1
    # a heading that says FLOOR AMENDMENT and names no committee, whatever the code ("2008_kf.pdf", "s.1326grayl.pdf",
    # "h.2238-fl2-seel.pdf"; "GRAY L FLOOR AMENDMENT", "HOUSE FLOOR AMENDMENT EXPLANATION Bill Number: HB 2008
    # Farnsworth E"): the member's floor amendment, not a committee's; the member the roster has of that surname (and
    # initial, where the heading gives one) in the chamber
    if who := am.floor_sponsor_of(r["text"]):
        surname, _, initial = who.partition(", ")
        key = name_keys(surname)[0]
        mine = [m for m in roster if m["surname_key"] == key and (not r["chamber"] or m["chamber"] == r["chamber"])]
        if initial:
            mine = [m for m in mine if fold(m["given"])[:1] == fold(initial)[:1]] or mine
        if len({m["id"] for m in mine}) == 1:
            m = mine[0]
            printed = m["surname"].title() if m["surname"].isupper() else m["surname"]
            if "," not in m["name"] and fold(surname) != fold(printed):  # "Kate Brophy McGee": the heading's words
                printed = next((w for w in m["name"].split() if fold(w) == fold(surname)), None) or (
                    " ".join(m["name"].split()[-len(surname.split()) :])
                )
            who = printed + (f", {initial}" if initial else "")
            r["member_id"] = m["id"]
            r["chamber"] = r["chamber"] or m["chamber"]
        if not r["chamber"] and re.search(r"\b(HOUSE|SENATE)\s+FLOOR\s+AMENDMENT\b", r["text"][:1500]):
            r["chamber"] = "house" if re.search(r"\bHOUSE\s+FLOOR", r["text"][:1500]) else "senate"
        r["committee"], r["floor_sponsor"] = None, who
        sponsor_by_code[(year, code, who + " (floor heading)")] += 1
        return
    if not r["chamber"]:
        return
    # initials only ("RP1", "KC"), and not a code the session's own files use for a committee ("COM", "WM"); a member's
    # name as the code ("ALLEN J", 2016 on) is left as coded, and so is a header that is a member's name ("Paton") or
    # a committee no file of the session codes
    h = am.header_committee(r["text"])
    if (
        h
        and 2 <= len(letters) <= 3
        and r.get("status") == "proposed"
        and not says_floor
        and code not in committee_codes.get(r["chamber"], set())
        and not am.abbreviates(code, h)
        and name_keys(h.title())[0] not in {m["surname_key"] for m in roster}
        and (new := header_code(h))
        and new != code
    ):
        r["committee"] = new
        committee_by_code[(year, code, new)] += 1


def index_fiscal_notes(con: sqlite3.Connection, root: Path, log) -> dict:
    """JLBC's fiscal notes written beside each session (``fiscal-notes.md``), each on the act its bill became."""
    from azlex_tools.bill_status import bill_status_fiscal_notes

    counts = {"notes": 0, "bills": 0, "with_act": 0}
    for path in sorted(root.glob(f"*/*/{bill_status_fiscal_notes.OUT_NAME}")):
        slug, year = path.parent.name, int(path.parent.parent.name)
        acts_by_bill = _BillActs(con, slug, year)
        _, rows = bill_status_fiscal_notes.load_session(path)
        counts["bills"] += len({r["bill"] for r in rows})
        seen: set[tuple] = set()
        for r in rows:
            # one note posted under two file names ("hb2226.doc.htm", "hb2226b.doc.htm"; 2000 HB2226): once
            if (key := (r["bill"], r["text"])) in seen and key[1]:
                counts["same note under a second file name"] = counts.get("same note under a second file name", 0) + 1
                continue
            seen.add(key)
            act = acts_by_bill.get(r["bill"])
            con.execute(
                "INSERT INTO fiscal_notes (session_slug, year, bill, act_id, title, sponsor, status, requested_by,"
                " prepared_by, revised, body_z, chars, file, source_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (slug, year, r["bill"], act, r["title"], r["sponsor"], r["status"], r.get("requested_by"),
                 r["prepared_by"], int(r["revised"]), zlib.compress(r["text"].encode()), len(r["text"]), r["file"],
                 r["url"]),
            )  # fmt: skip
            counts["notes"] += 1
            counts["with_act"] += act is not None
    log(f"fiscal notes: {counts}")
    return counts


_SUMMARY_BILL = re.compile(r"\b([HS])\.?\s*(B|CR|JR|CM|M|R|JM)\.?\s*(\d{4})\b")
_SUMMARY_SPONSOR = re.compile(r"\bSponsors?:\s*(?:(?:Senator|Representative)s?\s+)?([A-Z][A-Za-z'\-]+)")


def _summary_of_another(con: sqlite3.Connection, slug: str, r: dict) -> str | None:
    """The measure a staff summary is of, where its heading names another measure first and its own nowhere: the
    sheet's first sponsor is a prime sponsor of that measure and not of the file's, or (no sponsor line, or one that
    does not tell them apart) its title is nearly that measure's short title and not the file's (the sponsors' and the
    posted versions' titles, compared as letters: ``_SUMMARY_TITLE_NEAR``). None otherwise: a misprinted number
    (1998 HB2544's "HB 1544"), a federal bill a memorial names, a resolution's companion bill all stay."""
    head = r["text"][:1500]
    named = list(dict.fromkeys(m.group(1) + m.group(2) + m.group(3) for m in _SUMMARY_BILL.finditer(head)))
    if not named or r["bill"] in named:
        return None
    other = named[0]  # the heading's: a later number is one the text cites (2001 SB1211's sheet "As Passed the House HB 2239")

    def of(measure: str) -> tuple[set, set]:
        rows = con.execute(
            "SELECT name, role, title FROM sponsors WHERE session_slug = ? AND measure = ?", (slug, measure)
        ).fetchall()
        primes = {
            fold(n.split(",")[0].split()[-1] if "," not in n else n.split(",")[0]) for n, role, _ in rows if role == "prime"
        }
        titles = {t for _, _, t in rows} | {
            t for (t,) in con.execute("SELECT title FROM bill_versions WHERE session_slug = ? AND bill = ?", (slug, measure))
        }
        return primes, {k for t in titles if (k := re.sub(r"[^a-z]", "", fold(t or "")))}

    mine, theirs = of(r["bill"]), of(other)
    if m := _SUMMARY_SPONSOR.search(head):
        who = fold(m.group(1))
        if who in theirs[0] and who not in mine[0]:
            return other
        if who in mine[0] and who not in theirs[0]:
            return None
    title = re.sub(r"[^a-z]", "", fold(r.get("title") or ""))

    def near(titles: set) -> float:
        return max((difflib.SequenceMatcher(None, title, t, autojunk=False).ratio() for t in titles), default=0.0)

    lo, hi = _SUMMARY_TITLE_NEAR
    return other if title and near(theirs[1]) >= hi and near(mine[1]) < lo else None


# a sheet's title is the other measure's where it is this near one of that measure's titles (letters only, difflib's
# ratio: "International development authority ; technical correction" and "international development authority;
# technical", 0.89) and less than the first near every title of its own file's measure
_SUMMARY_TITLE_NEAR = (0.6, 0.85)


def index_bill_summaries(con: sqlite3.Connection, root: Path, log) -> dict:
    """The staff's fact sheets written beside each session (``bill-summaries.md``, 1999-2006), each on the act its
    bill became where the session enacted it."""
    from azlex_tools.bill_status import bill_status_summaries

    counts = {"summaries": 0, "bills": 0, "with_act": 0}
    for path in sorted(root.glob(f"*/*/{bill_status_summaries.OUT_NAME}")):
        slug, year = path.parent.name, int(path.parent.parent.name)
        acts_by_bill = _BillActs(con, slug, year)
        _, rows = bill_status_summaries.load_session(path)
        counts["bills"] += len({r["bill"] for r in rows})
        for r in rows:
            if other := _summary_of_another(con, slug, r):
                # a sheet saved under another bill's file name ("h.sb1266.jud.htm": "Bill summary for SB 1277 ...
                # Sponsor: Kaites", 1998): the bill its heading names, where its sponsor or title is that bill's
                counts["filed under another bill's name"] = counts.get("filed under another bill's name", 0) + 1
                r = {**r, "bill": other}
            act = acts_by_bill.get(r["bill"], r["date"])
            con.execute(
                "INSERT INTO bill_summaries (session_slug, year, bill, act_id, chamber, stage, date, title, body_z, chars,"
                " file, source_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (slug, year, r["bill"], act, r["chamber"], r["stage"], r["date"], r["title"],
                 zlib.compress(r["text"].encode()), len(r["text"]), r["file"], r["url"]),
            )  # fmt: skip
            counts["summaries"] += 1
            counts["with_act"] += act is not None
    log(f"bill summaries: {counts}")
    return counts


def index_bill_versions(con: sqlite3.Connection, root: Path, log) -> dict:
    """The bills' versions written beside each session (``bill-versions.md``), each on the act its bill became in the
    session where it was enacted, and every A.R.S. section its act head names."""
    from azlex_tools.bill_status import bill_texts

    counts = {"versions": 0, "bills": 0, "on_acts": 0, "sections": 0}
    for year, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{bill_texts.OUT_NAME}")):
            slug = path.parent.name
            _, rows = bill_texts.load_session(path)
            counts["bills"] += len({r["bill"] for r in rows})
            acts = _BillActs(con, slug, year)
            for r in rows:
                aid = acts.get(r["bill"])
                cur = con.execute(
                    "INSERT INTO bill_versions (session_slug, year, bill, version, version_name, label, title, act_head,"
                    " sections_cited, chars, url, wayback_url, timestamp, sha256, act_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        slug, year, r["bill"], r["version"], r["version_name"], r["label"], r["title"], r["act_head"],
                        json.dumps(r["sections_cited"]) if r["sections_cited"] else None, r["chars"], r["url"],
                        r["wayback_url"], r["timestamp"], r["sha256"], aid,
                    ),
                )  # fmt: skip
                con.executemany(
                    "INSERT INTO bill_version_sections (version_id, section) VALUES (?, ?)",
                    [(cur.lastrowid, sec) for sec in r["sections_cited"]],
                )
                counts["versions"] += 1
                counts["on_acts"] += aid is not None
                counts["sections"] += len(r["sections_cited"])
    log(f"bill versions: {counts}")
    return counts


def fix_house_final_readings(con: sqlite3.Connection, log) -> dict:
    """A House journal's "final reading" of a Senate bill that went to no conference (no conference report vote, no
    conference engrossed version): the journal prints such a bill's third reading after its final-passage section
    with no heading of its own (2018, pp. 374-375), and a chamber gives the other's bill a final vote only on a
    conference report. One with a third reading of the bill the same day and count is that vote twice (2021 SB1520,
    31-27) and is dropped; another is its third reading (2018 SB1064, SB1273: "H THIRD" on apps.azleg.gov). The
    Senate's journal is not changed: its final votes on House bills are apps.azleg.gov's "S FINAL" too (2010 HB2037,
    2011 HB2152)."""
    rows = con.execute(
        "SELECT f.id, f.session_slug, f.measure, f.date, f.yes, f.no FROM floor_votes f"
        " WHERE f.chamber = 'house' AND f.motion = 'final reading' AND f.measure LIKE 'S%' AND f.source LIKE 'the % journal%'"
        " AND NOT EXISTS (SELECT 1 FROM floor_votes g WHERE g.session_slug = f.session_slug AND g.measure = f.measure"
        " AND g.motion LIKE '%conference%')"
        " AND NOT EXISTS (SELECT 1 FROM bill_versions v WHERE v.session_slug = f.session_slug AND v.bill = f.measure"
        " AND v.version = 'c')"
    ).fetchall()
    out = {"dropped": 0, "relabelled": 0}
    for fid, slug, measure, date, yes, no in rows:
        twin = con.execute(
            "SELECT 1 FROM floor_votes WHERE session_slug = ? AND measure = ? AND chamber = 'house' AND motion = 'third reading'"
            " AND date IS ? AND yes IS ? AND no IS ?",
            (slug, measure, date, yes, no),
        ).fetchone()
        if twin:
            con.execute("DELETE FROM floor_vote_members WHERE vote_id = ?", (fid,))
            con.execute("DELETE FROM floor_votes WHERE id = ?", (fid,))
            out["dropped"] += 1
        else:
            con.execute(
                "UPDATE floor_votes SET motion = 'third reading', notes = json_insert(COALESCE(notes, '[]'), '$[#]', ?) WHERE id = ?",
                (
                    "read as its third reading: the House journal prints it after the final-passage section, and the bill went to no conference",
                    fid,
                ),
            )
            out["relabelled"] += 1
    log(f"House final readings of Senate bills with no conference: {out}")
    return out


def fix_failed_emergencies(con: sqlite3.Connection, log) -> int:
    """An act printed with an emergency clause whose bill the journal records passing without it (the clause failed
    its two-thirds vote; the print keeps the section) takes the session's general effective date: its kind and date
    become the general ones, the printed clause stays in ``effective_clause``, and ``effective_note`` says why. The
    user confirmed the rule (2026-11-01): a majority short of two-thirds passes the bill without the clause.
    A chamber's last passing vote short of two-thirds of its members (``emergency.short_of_two_thirds``) is the same
    record where it is sure; where it is not (an undated vote reached the bar, or the counts are in doubt), the act keeps
    its clause and date, marked uncertain, ``effective_note`` saying why (the user's ruling, 2026-12-05)."""
    n = unsure = printed = 0
    for aid, slug in con.execute("SELECT id, session_slug FROM acts WHERE effective_kind = 'emergency'").fetchall():
        why = emergency.passed_without_emergency(con, aid)
        if said := _printed_failed_emergency(con, aid):
            # the act's own print says so: "(Failed to pass the House with sufficient votes to carry the emergency
            # clause.)" (Laws 1952, ch. 139), the volume's note under the clause
            why = f"{why}, and " if why else ""
            why += f'its print notes "({said}.)"'
            printed += 1
        if not why:
            if (short := emergency.short_of_two_thirds(con, aid)) and not short[1]:
                con.execute(
                    "UPDATE acts SET effective_uncertain = 1, effective_note = ? WHERE id = ?",
                    (f"The act prints an emergency clause, but {short[0]}: the clause may have failed.", aid),
                )
                unsure += 1
            continue
        general = con.execute("SELECT general_effective_date FROM sessions WHERE slug = ?", (slug,)).fetchone()
        con.execute(
            "UPDATE acts SET effective_kind = 'general', effective_date = ?, effective_note = ? WHERE id = ?",
            (general[0] if general else None, f"The act prints an emergency clause, but {why}.", aid),
        )
        n += 1
    log(
        f"failed emergencies: {n} acts take the general effective date ({printed} on the print's own note), {unsure} marked uncertain"
    )
    return n


# the volume's note under an emergency clause that failed its vote, 1945-1973: "(Failed to pass the House with
# sufficient votes to carry the emergency clause.)", "Failed to pass House with sufficient votes to carry emergency
# clause", "... with sufficient vote to enact the emergency clause"
_FAILED_EMERGENCY_PRINT = re.compile(
    r"\bFailed\s+to\s+pass\b[^.()]{0,120}?\bvotes?\s+to\s+(?:carry|enact|pass)\s+(?:the\s+)?emergency(?:\s+clause)?", re.I
)


def _printed_failed_emergency(con: sqlite3.Connection, act_id: int) -> str | None:
    """The note an act's emergency clause carries in its print saying the clause failed its vote, as printed; None if
    its emergency units have none."""
    try:
        bodies = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND kind = 'emergency'", (act_id,)).fetchall()
    except sqlite3.OperationalError:  # an index built without the act's units
        return None
    for (body,) in bodies:
        if body and (m := _FAILED_EMERGENCY_PRINT.search(re.sub(r"\s+", " ", unz(body)))):
            return m.group(0)
    return None


# the effective clause Proposition 108 (Ariz. Const. art. IX, sec. 22) makes an act raising state revenue print, 1993 on:
# "this act is effective only on the affirmative vote of at least two-thirds of the members of each house of the
# legislature and is effective immediately on the signature of the governor or, if the governor vetoes this act, on the
# subsequent affirmative vote of at least three-fourths ..." (OCR: "ofthe", "cf each house", 1993 ch. 168, 1994 ch. 151)
_ART_IX_CLAUSE = re.compile(
    r"affirmative\s+vote\s+of\s+at\s+least\s+two[- ]thirds\s+of\s*the\s+members\s+[co]f\s+each\s+house", re.I
)
ART_IX_REQUIREMENT = "two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)"


def enactment_requirement(clause: str | None) -> str | None:
    """The vote an act's effective clause requires for enactment where it is art. IX, sec. 22's two-thirds, else None."""
    return ART_IX_REQUIREMENT if clause and _ART_IX_CLAUSE.search(clause) else None


def note_enactment_requirements(con: sqlite3.Connection, log) -> int:
    """``acts.enactment_requirement`` for the acts whose effective clause is art. IX, sec. 22's two-thirds requirement.
    The parser reads that clause as an emergency one (effective on signature, which is right); it is a requirement for
    enactment, not an emergency clause, and no such act prints an emergency clause as well (measured 2026-12-07)."""
    n = 0
    for aid, clause in con.execute("SELECT id, effective_clause FROM acts WHERE effective_clause IS NOT NULL").fetchall():
        if req := enactment_requirement(clause):
            con.execute("UPDATE acts SET enactment_requirement = ? WHERE id = ?", (req, aid))
            n += 1
    log(f"enactment requirements: {n} acts whose effective clause is art. IX, sec. 22's two-thirds")
    return n


def fill_unmarked_emergencies(con: sqlite3.Connection, log) -> int:
    """The Arizona Memory journals of 2003-2008 print no "(Emergency)" beside a vote, where the chambers' later journals
    do: a final passage vote on a bill that became an emergency act (an act whose clause did not fail,
    ``fix_failed_emergencies`` running first) is marked an emergency vote, with a note saying so. Final passage: the
    second chamber's third reading, a final reading, a conference report; the first chamber's readings are left as the
    journal prints them, the clause perhaps added later (the maintainer's decision, 2026-11-20)."""
    n = 0
    rows = con.execute(
        "SELECT v.id, v.chamber, v.measure, v.motion, v.notes, v.yes, v.year, a.effective_clause"
        " FROM floor_votes v JOIN acts a ON a.id = v.act_id"
        " WHERE a.effective_kind = 'emergency' AND v.emergency = 0 AND v.year BETWEEN 2003 AND 2008"
        " AND v.source LIKE '%Arizona Memory Project%'"
        " AND v.motion IN ('third reading', 'final reading', 'conference report')"
    ).fetchall()
    for vid, chamber, measure, motion, notes, yes, year, clause in rows:
        # an act whose effective clause is art. IX, sec. 22's two-thirds requirement prints no emergency clause: its
        # votes carried none (2003 SB1103, ch. 202; 2004 HB2044, ch. 48)
        if enactment_requirement(clause):
            continue
        # (a vote the journal says passed without the emergency is none, whatever the act prints)
        if any(journal_votes.without_emergency(nt) for nt in json.loads(notes or "[]")):
            continue
        origin = "house" if (measure or "").upper().startswith("H") else "senate"
        if motion == "third reading" and chamber == origin:
            continue
        # not a vote short of two-thirds of the members (40 of 60, 20 of 30): no emergency vote, whatever the act prints
        if yes is not None and (n_seats := journal_votes.seats(chamber, year)) and yes < -(-2 * n_seats // 3):
            continue
        note = "emergency: the act is an emergency measure; this journal prints no emergency mark beside its votes"
        con.execute(
            "UPDATE floor_votes SET emergency = 1, notes = ? WHERE id = ?",
            (json.dumps([*json.loads(notes or "[]"), note]), vid),
        )
        n += 1
    log(f"unmarked emergencies: {n} final passage votes of 2003-2008 marked from their emergency acts")
    return n


def _general_election_day(year: int) -> str:
    """The Tuesday after the first Monday of November (A.R.S. 16-211): the day of a year's general election."""
    import datetime as _dt

    d = _dt.date(year, 11, 2)
    while d.weekday() != 1:
        d += _dt.timedelta(days=1)
    return d.isoformat()


def _long_date(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def _note_contradicted(con: sqlite3.Connection, number: int | None, election: str | None, votes: list[dict]) -> str | None:
    """Why a measure's note cannot be taken as its result: its own figures give "no" the majority, or the election
    results the index holds from elsewhere (Council's memo, a volume's printed table) give the measure rejected."""
    if any(v.get("yes") is not None and v.get("no") is not None and v["no"] >= v["yes"] for v in votes):
        return "its own figures give the measure no majority"
    year = str(election or "")[:4]
    for num in {v.get("number") for v in votes if v.get("number")} | ({number} if number else set()):
        row = con.execute(
            "SELECT yes, no FROM ballot_measures WHERE number = ? AND substr(election, 1, 4) = ? AND passed = 0"
            " AND (votes_source IS NULL OR votes_source NOT LIKE ?)",
            (num, year, NOTE_VOTES_SOURCE + "%"),
        ).fetchone()
        if row:
            return f"the election results give Proposition {num} rejected"
    return None


def _proclaimed_note(con: sqlite3.Connection, aid: int) -> tuple[str, int] | None:
    """(effective_note, uncertain) for a measure whose note prints the Governor's proclamation, unless something
    contradicts the note (``_note_contradicted``)."""
    chapter, election, edate, votes, proclaimed = con.execute(
        "SELECT chapter, note_election, note_election_date, note_votes, note_proclaimed FROM acts WHERE id = ?", (aid,)
    ).fetchone()
    if _note_contradicted(con, measure_notes.ballot_number(chapter), election, json.loads(votes or "[]")):
        return None
    held = (f" at the {election} election" + (f" of {_long_date(edate)}" if edate else "")) if election else ""
    note = (
        f"Took effect on the Governor's proclamation dated {_long_date(proclaimed)}, as the Secretary of State's note "
        f"after the measure prints it (approved{held})."
    )
    return note, 0


def _ballot_number(chapter: str | None) -> int | None:
    """The ballot number a measure's chapter names: the first of "BALLOT-100-101" (the volume's "100-101", yes and
    no), "PROP-305". A "MEASURE-n" chapter is the volume's count of measures it could not number, no ballot number."""
    m = re.match(r"(?:PROP|BALLOT)-(\d+)", chapter or "")
    return int(m[1]) if m else None


def _measure_contest(chapter, cands: list[tuple], note_election: str | None) -> tuple:
    """(election, passed, yes, no, not_on_ballot) of the contest a measure is, from the ballot_measures rows of its
    number (``cands``: id, election, passed, yes, no, pages, same_as, not_on_ballot). Where a session lists one number
    at two elections ("1922" and "1922 Special"), the election the Secretary of State's note after the measure names
    decides, else the row read from this volume's own pages (the 1980 general election's Prop 103, printed on p. 1320,
    not the special election's). Still two: rejected at both, it was rejected at one of them (no votes given);
    otherwise unknown."""
    if cands and note_election:  # the note's election, not another of the session's (1925's special, not 1927's)
        want = re.sub(r"\s+General$", "", note_election.strip())
        cands = [c for c in cands if re.sub(r"\s+General$", "", (c[1] or "").strip()) == want]
    if len(cands) > 1:  # a printing tied to the memo's row of the same contest is the same contest
        ids = {c[0] for c in cands}
        cands = [c for c in cands if c[6] not in ids]
    if len(cands) > 1:
        printed = [c for c in cands if c[5] and c[5] != "[]"]
        cands = printed if len(printed) == 1 else cands
    if len(cands) == 1:
        return (*cands[0][1:5], cands[0][7] if len(cands[0]) > 7 else None)
    if cands and all(c[2] == 0 for c in cands):
        return " or ".join(dict.fromkeys(c[1] or "its" for c in cands)), 0, None, None, None
    return None, None, None, None, None


# the heading a volume prints over the measures the voters rejected (Laws 1935, p. 600: "INITIATIVE AND REFERENDUM
# MEASURES WHICH FAILED TO PASS AT GENERAL ELECTION HELD OCTOBER 3rd, 1933."), and what ends its reach: a governor's
# proclamation's signature, another election's heading
_FAILED_HEADING = re.compile(
    r"MEASURES\s+WHICH\s+FAILED\s+TO\s+PASS\s+AT\s+(?:THE\s+)?(?:GENERAL|SPECIAL)\s+ELECTION\s+HELD\s+(?:ON\s+)?"
    r"([A-Z][A-Za-z]{2,9})\.?\s+(\d{1,2})(?:st|nd|rd|th|d)?,?\s+(\d{4})"
)
_HEADING_ENDS = re.compile(r"IN\s+WITNESS\s+WHEREOF|VOTED\s+ON\s+(?:BY\s+THE\s+PEOPLE\s+)?AT\s+THE|MEASURES\s+WHICH\s+(?!FAILED)")
# a measure the volume says never reached the ballot (Laws 1991, vol. 2, p. 872: "THE REFERENDUM NUMBERED PROPOSITION
# 303 WAS NOT CERTIFIED BY THE SECRETARY OF STATE. THE PROPOSITION DID NOT QUALIFY TO APPEAR ON THE GENERAL ELECTION
# BALLOT.")
_NOT_CERTIFIED = re.compile(
    r"(?:THE\s+[A-Z][A-Z0-9 ]{0,60}?\s+)?WAS\s+NOT\s+CERTIFIED\s+BY\s+THE\s+SECRETARY\s+OF\s+STATE\.(?:\s*THE\s+[^.]{0,160}?"
    r"DID\s+NOT\s+QUALIFY[^.]{0,120}\.)?"
)
# the proposition a measure's page prints just above it (Laws 1999, vol. 2, p. 953: "PROPOSITION 301 / OFFICIAL TITLE /
# REFERENDUM PETITION", the measure the volume's chapter calls MEASURE-1)
_PROPOSITION_HEAD = re.compile(r"\bPROPOSITION\s+(\d{3})\b")


def _page_text(vol: Path, n: int) -> str:
    p = vol / "pages" / f"p{n:04d}.md"
    return frontmatter.read(p)[1] if p.exists() else ""


def _chapter_text(root: Path | None, path: str | None) -> str:
    if root is None or not path:
        return ""
    p = root / path / "chapter.md"
    return frontmatter.read(p)[1] if p.exists() else ""


def _opening(text: str) -> str:
    """The first sixty letters of a measure's text, to find where it starts on its page."""
    return re.sub(r"[^A-Z]", "", text.upper())[:60]


def _number_above(root: Path | None, path: str | None, page: int | None) -> int | None:
    """The proposition number the measure's first page prints just above its opening (at most a hundred and twenty
    letters before it: "PROPOSITION 301 OFFICIAL TITLE"), for a measure the volume's chapter does not number."""
    if root is None or not path or page is None:
        return None
    head = _opening(_chapter_text(root, path))
    if len(head) < 30:
        return None
    page_text = _page_text((root / path).parent.parent, page)
    letters = re.sub(r"[^A-Z0-9]", "", page_text.upper())
    at = letters.find(head[:30])
    if at < 0:
        return None
    nums = list(re.finditer(r"PROPOSITION(\d{3})", letters[:at]))
    return int(nums[-1][1]) if nums and at - nums[-1].end() <= 120 else None


def _under_failed_heading(con: sqlite3.Connection, root: Path | None) -> dict[int, tuple[str, str]]:
    """{act id: (the heading as printed, the election's day)} for the measures a volume prints under a heading saying
    they failed (``_FAILED_HEADING``), from that heading to the next proclamation's signature or election heading, or
    to a measure whose own note gives its result."""
    out: dict[int, tuple[str, str]] = {}
    if root is None:
        return out
    by_vol: dict[str, list[tuple]] = collections.defaultdict(list)
    for aid, path, first, last, noted in con.execute(
        "SELECT id, path, page_first, page_last, note_election FROM acts WHERE kind = 'measure' AND page_first IS NOT NULL"
        " AND path IS NOT NULL"
    ):
        by_vol[str(Path(path).parent.parent)].append((first, aid, path, last, noted))
    for vol, ms in by_vol.items():
        vdir = root / vol
        ms.sort()
        lo, hi = ms[0][0], max(m[3] or m[0] for m in ms)
        state: tuple[str, str] | None = None
        starts = collections.defaultdict(list)
        for m in ms:
            starts[m[0]].append(m)
        for n in range(lo, hi + 1):
            text = _clean_caps(_page_text(vdir, n))
            head, end = _FAILED_HEADING.search(text), _HEADING_ENDS.search(text)
            if not starts.get(n):
                if head or end:
                    state = _failed_state(head) if head and (not end or head.start() > end.start()) else None
                continue
            for _first, aid, path, _last, noted in starts[n]:
                own = _clean_caps(_chapter_text(root, path))
                # a mark on the measure's first page is before it unless the measure's own text holds it (the measure
                # before it ends on the page, its text holding the heading)
                if end and not _HEADING_ENDS.search(own):
                    state = None
                if head and not _FAILED_HEADING.search(own):
                    state = _failed_state(head)
                if noted:
                    state = None  # its own note gives its result: the heading's measures are behind
                elif state:
                    out[aid] = state
    return out


def _clean_caps(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"(?<=[A-Z])-\s*\n\s*(?=[A-Z])", "", text))


def _failed_state(m: re.Match) -> tuple[str, str] | None:
    mon = acts._MONTHS.get((acts._month(m[1]) or "").lower())
    try:
        day = dt.date(int(m[3]), mon, int(m[2])).isoformat() if mon else None
    except ValueError:
        day = None
    return (m[0], day) if day else None


def _measure_session_years(con: sqlite3.Connection, by_number: dict, by_year: dict) -> dict[str, int]:
    """The election a session's volume prints its measures for, where it holds no results of its own: the year before
    its own (Laws 1927, 2nd s.s., reprints the 1926 general election's measures) or its own (Laws 1920, 4th s.s., and
    Laws 1952, 2nd s.s., print the measures to go before that November's voters), whichever more of its measures'
    numbers fit."""
    fit: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for slug, year, chapter in con.execute("SELECT session_slug, year, chapter FROM acts WHERE kind = 'measure'"):
        num = _ballot_number(chapter)
        if num is None or by_number.get((slug, num)) or not year:
            continue
        for ey in (year - 1, year):
            fit[slug][ey] += bool(by_year.get((ey, num)))
    out = {}
    for slug, c in fit.items():
        ranked = c.most_common()
        if ranked[0][1] > (ranked[1][1] if len(ranked) > 1 else 0):
            out[slug] = ranked[0][0]
    return out


def fix_measure_effective(con: sqlite3.Connection, log, root: Path | None = None) -> int:
    """A ballot measure the voters approved takes effect on the governor's proclamation of the canvass (Ariz. Const.
    art. IV, pt. 1, sec. 1(5); art. XXI, sec. 1), weeks after the election, not on the general effective date of the
    session whose volume prints it (2010's Proposition 203 is printed in the 2011 volume, in effect that December).
    The volumes do not print the proclamation's date: the kind becomes "proclamation", marked uncertain, and the date
    is the earliest it can be, the election's day (a general election's, by law; a special or primary election's
    year, its first day), so a section as of a day before the vote does not take it. ``effective_note`` says so.

    The result is the ballot_measures row of the measure's number in its own session, else in any session of the
    election the volume prints its measures for (``_measure_session_years``; the note's, where the measure has one).
    A measure with no result found is not taken as approved: no date, uncertain ("1933's measures under the volume's
    "FAILED TO PASS" heading had been dated the 1934 general election's day). Read from the volume's own words too:
    the heading over measures that failed (rejected), and a measure "NOT CERTIFIED BY THE SECRETARY OF STATE" (kind
    "not_on_ballot")."""
    bcols = {r[1] for r in con.execute("PRAGMA table_info(ballot_measures)")}
    rows = {
        r[0]: r
        for r in con.execute(
            "SELECT "
            + ("id" if "id" in bcols else "rowid")
            + ", session_slug, number, election, passed, yes, no, "
            + ("pages" if "pages" in bcols else "NULL")
            + ", "
            + ("same_as" if "same_as" in bcols else "NULL")
            + ", "
            + ("not_on_ballot" if "not_on_ballot" in bcols else "NULL")
            + " FROM ballot_measures"
        )
    }
    by_number: dict[tuple[str, int | None], list[tuple]] = {}
    by_year: dict[tuple[int, int | None], list[tuple]] = {}
    for bid, slug, num, election, passed, yes, no, pages, same_as, off in rows.values():
        # a volume's printing of a contest Council's memo lists has the memo's row for what it lacks
        if (c := rows.get(same_as)) is not None:
            election, passed = election or c[3], passed if passed is not None else c[4]
            yes, no = (yes, no) if yes is not None else (c[5], c[6])
            off = off or c[9]
        row = (bid, election, passed, yes, no, pages, same_as, off)
        by_number.setdefault((slug, num), []).append(row)
        if str(election or "")[:4].isdigit():
            by_year.setdefault((int(str(election)[:4]), num), []).append(row)
    session_year = _measure_session_years(con, by_number, by_year)
    failed_heading = _under_failed_heading(con, root)
    n = rejected = unknown = off_ballot = 0
    acols = {r[1] for r in con.execute("PRAGMA table_info(acts)")}
    noted = "note_proclaimed" in acols
    for aid, slug, year, chapter, proclaimed, note_election, path, first in con.execute(
        "SELECT id, session_slug, year, chapter, "
        + ("note_proclaimed" if noted else "NULL")
        + ", "
        + ("note_election" if "note_election" in acols else "NULL")
        + ", "
        + ("path" if "path" in acols else "NULL")
        + ", "
        + ("page_first" if "page_first" in acols else "NULL")
        + " FROM acts WHERE kind = 'measure'"
    ).fetchall():
        num = _ballot_number(chapter)
        if num is None and str(chapter or "").startswith("MEASURE-"):
            num = _number_above(root, path, first)
        cands = by_number.get((slug, num), []) if num is not None else []
        if num is not None and not cands:
            # the election's rows in whatever session holds them: the note's election, else the session's
            key = elections.election_key(note_election)
            ey = int(key[0]) if key else session_year.get(slug)
            if ey is None and year:
                fits = [y for y in (year - 1, year) if by_year.get((y, num))]
                ey = fits[0] if len(fits) == 1 else None
            cands = by_year.get((ey, num), []) if ey is not None else []
            if key:  # the note's own election, not another of that year
                cands = [c for c in cands if elections.election_key(c[1]) == key]
        election, passed, yes, no, why_off = _measure_contest(chapter, cands, note_election)
        if passed is None and aid in failed_heading:
            heading, day = failed_heading[aid]
            con.execute("UPDATE act_sections SET eff_kind = NULL, eff_date = NULL, eff_uncertain = 0 WHERE act_id = ?", (aid,))
            con.execute(
                "UPDATE acts SET effective_kind = 'rejected', effective_date = NULL, effective_uncertain = 0,"
                " effective_note = ? WHERE id = ?",
                (
                    f"Rejected by the voters at the election of {_long_date(day)}: the volume prints it under the"
                    f' heading "{heading.capitalize()}". It never took effect.',
                    aid,
                ),
            )
            rejected += 1
            continue
        if passed == 0:
            # the voters rejected it: it never took effect, so no date (1978 Prop 200, 207,369 to
            # 487,795, had been given the proclamation's); its section changes stay, marked by the kind
            votes = f" ({yes:,} yes, {no:,} no)" if yes is not None and no is not None else ""
            # nor did a section's own date (the events read it before the act's)
            con.execute("UPDATE act_sections SET eff_kind = NULL, eff_date = NULL, eff_uncertain = 0 WHERE act_id = ?", (aid,))
            con.execute(
                "UPDATE acts SET effective_kind = 'rejected', effective_date = NULL, effective_uncertain = 0,"
                " effective_note = ? WHERE id = ?",
                (
                    f"Rejected by the voters {f'at the {election} election' if election else 'at its election'}{votes}: it never took effect.",
                    aid,
                ),
            )
            rejected += 1
            continue
        if proclaimed and (said := _proclaimed_note(con, aid)):
            # the Secretary of State's note after the measure prints the proclamation's date (1913-1935): that date
            con.execute(
                "UPDATE acts SET effective_kind = 'proclamation', effective_date = ?, effective_uncertain = ?,"
                " effective_note = ? WHERE id = ?",
                (proclaimed, said[1], said[0], aid),
            )
            n += 1
            continue
        if passed is None:
            said = _NOT_CERTIFIED.search(re.sub(r"\s+", " ", _chapter_text(root, path)[:3000]))
            if why_off or said:
                con.execute(
                    "UPDATE act_sections SET eff_kind = NULL, eff_date = NULL, eff_uncertain = 0 WHERE act_id = ?", (aid,)
                )
                why = f'the volume prints "{said[0]}"' if said else f'its result reads "{why_off}"'
                con.execute(
                    "UPDATE acts SET effective_kind = 'not_on_ballot', effective_date = NULL, effective_uncertain = 0,"
                    " effective_note = ? WHERE id = ?",
                    (f"Never put to the voters, so it never took effect: {why}.", aid),
                )
                off_ballot += 1
                continue
            # no result found: not taken as approved (the volume's year before was a measure's election by default,
            # and gave 1920's, 1928's and 1952's measures an odd year's November)
            con.execute(
                "UPDATE acts SET effective_kind = NULL, effective_date = NULL, effective_uncertain = 1,"
                " effective_note = ? WHERE id = ?",
                (
                    "The index holds no result for this measure"
                    + (f" (Proposition {num})" if num is not None else "")
                    + ": whether the voters approved it is not known, so no effective date is given.",
                    aid,
                ),
            )
            unknown += 1
            continue
        m = re.match(r"(\d{4})(?:\s+(\w+))?\s*$", election or "")
        general = bool(m) and (m[2] is None or m[2].lower() == "general")  # Council's memo names a general by its year
        floor = _general_election_day(int(m[1])) if m and general else f"{m[1]}-01-01" if m else None
        note = (
            "Takes effect on the governor's proclamation of the canvass"
            + (f" of the {election} election" if election else "")
            + (
                "; the volume does not print the date, so the date given is the earliest it can be"
                + (" (the election's day)." if general else ".")
                if floor
                else "; the volume does not print the date, and the index holds no day of the election: no date is given."
            )
        )
        con.execute(
            "UPDATE acts SET effective_kind = 'proclamation', effective_date = ?, effective_uncertain = 1,"
            " effective_note = ? WHERE id = ?",
            (floor, note, aid),
        )
        n += 1
    log(
        f"ballot measures: {n} take effect on proclamation, {rejected} rejected by the voters, {off_ballot} never on the"
        f" ballot, {unknown} with no result found"
    )
    return n


NOTE_VOTES_SOURCE = "page OCR of the Secretary of State's note after the measure"
# the chapter a measure's heading says it is ("(Chapter No. 110.)", "CHAPTER NO. 31.", "Chapter 75."), and the volume
# it sends the reader to for the text ("(See Chapter 31, Session Laws of Arizona, 1925, for text of Act.)")
_PRINTED_CHAPTER = re.compile(r"\bChapter\s+(?:No\.?\s*)?(\d{1,3})\b", re.I)
_SEE_CHAPTER = re.compile(r"\bSee\s+Chapter\s+(?:No\.?\s*)?(\d{1,3}),?\s+Session\s+Laws\s+of\s+Arizona,?\s+(\d{4})", re.I)


def link_measure_reprints(con: sqlite3.Connection, root: Path, log) -> dict:
    """A measure printed with an election's results is the act the legislature passed (or the people referred) in an
    earlier session, printed again: Laws 1927, 2nd s.s., "BALLOT-100-101-102-103" is the regular session's ch. 110
    (Substitute HB 177). ``reprint_of`` ties it to that act: the act of the chapter its heading prints, of a session
    of the four years before (or the volume and chapter it names), with the same bill or a title at least 0.8 alike
    (0.6 where it names them), where one act fits. A reprint whose approval line lost its day ("Approved April,
    1927.") takes the act's approval date, ``signed_source`` saying so. The reprint keeps its own changes (a reprint
    can read a change the first printing's OCR lost)."""
    stats = {"measure_reprints": 0, "signed_from_original": 0, "ambiguous": 0}
    for aid, slug, year, bill, title, path, signed in con.execute(
        "SELECT id, session_slug, year, bill, title_text, path, signed_date FROM acts"
        " WHERE kind = 'measure' AND reprint_of IS NULL ORDER BY id"
    ).fetchall():
        p = root / path / "chapter.md"
        if not p.exists():
            continue
        head = frontmatter.read(p)[1][:800]
        see = _SEE_CHAPTER.search(head)
        printed = see or _PRINTED_CHAPTER.search(head)
        if not printed:
            continue
        lo, hi = (int(see.group(2)), int(see.group(2))) if see else (year - 4, year)
        cands = con.execute(
            "SELECT id, year, chapter, bill, title_text, signed_date FROM acts WHERE kind = 'act' AND chapter = ?"
            " AND year BETWEEN ? AND ? AND session_slug <> ?",
            (str(int(printed.group(1))), lo, hi, slug),
        ).fetchall()
        # a heading that sends the reader to the volume and chapter prints both: a title of misread numbers will do
        # ("8699", "37538": Laws 1925, ch. 31's paragraphs, reprinted 1927)
        need = 0.6 if see else 0.8
        fits = [c for c in cands if (bill and c[3] == bill) or _similar(title or "", c[4] or "") >= need]
        if len(fits) > 1:  # both: the same bill and a like title
            fits = [c for c in fits if bill and c[3] == bill and _similar(title or "", c[4] or "") >= need]
        if len(fits) != 1:
            stats["ambiguous"] += bool(fits)
            continue
        orig = fits[0]
        con.execute("UPDATE acts SET reprint_of = ? WHERE id = ?", (orig[0], aid))
        stats["measure_reprints"] += 1
        if signed is None and orig[5]:
            con.execute(
                "UPDATE acts SET signed_date = ?, signed_source = ? WHERE id = ?",
                (orig[5], f"the approval date of the act it reprints (Laws {orig[1]}, chapter {orig[2]})", aid),
            )
            stats["signed_from_original"] += 1
    log(f"measure reprints: {stats}")
    return stats


def _note_page(vol: Path, first: int | None, last: int | None, text: str) -> str | None:
    """The page (``<volume dir>/pNNNN``) a note starts on: of the act's pages and the two after, the one whose letters
    hold the most of the note's opening, at least its first fifty letters (1912's notes open alike for their first
    hundred and more; a note running over a page holds only its start on the first)."""
    key = re.sub(r"[^a-z]", "", text.lower())
    if first is None or len(key) < 50:
        return None
    best, score = None, 0
    for n in range(first, (last or first) + 3):
        p = vol / "pages" / f"p{n:04d}.md"
        if not p.exists():
            continue
        page = re.sub(r"[^a-z]", "", frontmatter.read(p)[1].lower())
        held = next((size for size in (400, 200, 120, 80, 50) if key[:size] in page), 0)
        if held > score:
            best, score = f"{vol.name}/p{n:04d}", held
    return best


def index_measure_notes(con: sqlite3.Connection, root: Path, log) -> dict:
    """The Secretary of State's note after each measure the voters approved (``measure_notes``, 1913-1935), on the
    measure's row (``note_election``, ``note_election_date``, ``note_votes``, ``note_proclaimed``, ``note_page``),
    and the election's votes in ``ballot_measures`` where the index holds none for that number and election year
    (the 1925 and 1927 special elections: Council's memo lists them, but under years no session directory
    holds). A row whose text holds two notes is two measures printed as one: neither is read. The votes are OCR: two
    or more questions of one note whose totals agree are taken as read; one question has no second total to check
    it against, and its source says so. ``fix_measure_effective``, run after this, takes the note's proclamation
    date. Its own rows are cleared first, so it can run again."""
    stats = collections.Counter()
    con.execute("DELETE FROM ballot_measures WHERE votes_source LIKE ?", (NOTE_VOTES_SOURCE + "%",))
    con.execute(
        "UPDATE acts SET note_election = NULL, note_election_date = NULL, note_votes = NULL, note_proclaimed = NULL,"
        " note_page = NULL WHERE kind = 'measure'"
    )
    for aid, slug, year, chapter, path, first, last, title in con.execute(
        "SELECT id, session_slug, year, chapter, path, page_first, page_last, title_text FROM acts"
        " WHERE kind = 'measure' ORDER BY id"
    ).fetchall():
        adir = root / path
        if not adir.is_dir():
            continue
        chap, units = acts.load_act(adir)
        notes = measure_notes.parse_notes(
            "\n\n".join([chap, *(u.text for u in units)]), year, measure_notes.ballot_number(chapter)
        )
        if len(notes) > 1:
            stats["rows_with_two_notes"] += 1
            continue
        if not notes:
            continue
        n = notes[0]
        stats["notes"] += 1
        page = _note_page(adir.parent.parent, first, last, n.text)
        votes = [{"number": q.number, "yes": q.yes, "no": q.no, **({"label": q.label} if q.label else {})} for q in n.questions]
        con.execute(
            "UPDATE acts SET note_election = ?, note_election_date = ?, note_votes = ?, note_proclaimed = ?,"
            " note_page = ? WHERE id = ?",
            (
                n.election,
                _iso(n.election_date),
                json.dumps(votes) if votes else None,
                _iso(n.proclaimed) if n.proclaimed_year_printed else None,
                page,
                aid,
            ),
        )
        checked = measure_notes.totals_agree(n.questions)
        for q in n.questions:
            if q.number is None or not n.election_date:
                stats["votes_without_number"] += 1
                continue
            # the contest held already: by its number, or by its votes under another number (1928's fish and game
            # repeal is "314" on its heading, Prop. 114 in Council's memo, 24,200 to 21,853 in both)
            held = con.execute(
                "SELECT number, yes FROM ballot_measures WHERE substr(election, 1, 4) = ?", (str(n.election_date.year),)
            ).fetchall()
            if any(num == q.number or (yes is not None and (yes == q.yes or _one_slip(yes, q.yes))) for num, yes in held):
                stats["votes_already_held"] += 1
                continue
            source = NOTE_VOTES_SOURCE + (
                "; the questions' totals agree, so the figures are taken as read"
                if checked
                else "; one question, so no second total to check its figures against: read them against the page"
            )
            con.execute(
                "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, description, pages,"
                " votes_source) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    slug,
                    year,
                    q.number,
                    n.election,
                    q.yes,
                    q.no,
                    int(q.yes > q.no),
                    q.label or _short_title(title),
                    json.dumps([page] if page else []),
                    source,
                ),
            )
            stats["ballot_measures_added"] += 1
    log(f"measure notes: {dict(stats)}")
    return dict(stats)


def _short_title(title: str | None) -> str | None:
    """A measure's title as its ballot description: where the heading's title ran on into the text ("TO AMEND
    ARTICLE IV ... Be it Enacted by the People ..."), the part before the enacting words, at most 300 characters."""
    if not title:
        return None
    t = re.split(r"\b(?:Be|Re)\s+it\s+Enacted\b", title, maxsplit=1, flags=re.I)[0].strip(" ,.")
    return t if len(t) <= 300 else t[:300].rsplit(" ", 1)[0] + " ..."


def _unshift_measure_years(con: sqlite3.Connection) -> int:
    """An index built before ``_reprinted_year``: a measure's approval date moved into the volume's year goes back to
    the year printed (what ``index_acts`` now leaves as printed)."""
    n = 0
    for aid, signed, printed, year in con.execute(
        "SELECT id, signed_date, signed_date_printed, year FROM acts WHERE kind = 'measure' AND signed_date_printed IS NOT NULL"
    ).fetchall():
        if _reprinted_year(int(printed[:4]), year):
            con.execute("UPDATE acts SET signed_date = ?, signed_date_printed = NULL WHERE id = ?", (printed, aid))
            n += 1
    return n


def _add_note_columns(con: sqlite3.Connection) -> None:
    have = {r[1] for r in con.execute("PRAGMA table_info(acts)")}
    for col in ("note_election", "note_election_date", "note_votes", "note_proclaimed", "note_page"):
        if col not in have:
            con.execute(f"ALTER TABLE acts ADD COLUMN {col} TEXT")


def index_committee_votes(con: sqlite3.Connection, root: Path, log) -> dict:
    """The committee roll calls written beside each session (``committee-votes.md``), each on the act its bill became
    in the session, where the session enacted it."""
    counts = {"votes": 0, "with_act": 0}
    for path in sorted(root.glob(f"*/*/{committee_minutes.OUT_NAME}")):
        slug, year = path.parent.name, int(path.parent.parent.name)
        acts_by_bill = _BillActs(con, slug, year)
        _, rows = committee_minutes.load_session(path)
        # one meeting filed twice ("020711JUD.PDF" and "020711JUD2.PDF", "031510 JUD MIN.PDF"): the same vote of the
        # same bill from a second file is that vote again (2011 SB1201, as the validator found doubled); a vote
        # repeated within one file is kept
        first_file: dict[tuple, str] = {}
        for r in rows:
            if r["bill"] and r["date"]:
                key = (r["chamber"], r["committee"], r["date"], r["bill"], r["ayes"], r["nays"], r["recommendation"])
                src = r["wayback_url"] or r["url"]
                if first_file.setdefault(key, src) != src:
                    counts["same_vote_other_file"] = counts.get("same_vote_other_file", 0) + 1
                    continue
            act = acts_by_bill.get(r["bill"], r["date"]) if r["bill"] else None
            con.execute(
                "INSERT INTO committee_votes (session_slug, year, date, chamber, committee, bill, act_id, recommendation,"
                " outcome, ayes, nays, counts, mover, nominee, office, motion, notes, source_url, wayback_url)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    slug,
                    year,
                    r["date"],
                    r["chamber"],
                    r["committee"],
                    r["bill"],
                    act,
                    r["recommendation"],
                    r["outcome"],
                    r["ayes"],
                    r["nays"],
                    r["counts"],
                    r["mover"],
                    r["nominee"],
                    r["office"],
                    r["motion"],
                    r["notes"],
                    r["url"],
                    r["wayback_url"],
                ),
            )
            counts["votes"] += 1
            counts["with_act"] += act is not None
    counts |= _status_committee_votes(con, root)
    log(f"committee votes: {counts}")
    return counts


def _status_committee_votes(con: sqlite3.Connection, root: Path) -> dict:
    """1997-2002's committee roll calls from azleg.gov's bill status pages (``committee-roll-calls.md``): each member's
    vote, on the minutes' roll call of the same bill, chamber, day and counts where one is held, else a roll call of
    its own (the committee by its printed code)."""
    from azlex_tools.bill_status import bill_status_committee_votes as bscv

    counts = {"status_votes": 0, "status_on_minutes": 0, "status_names": 0, "status_names_resolved": 0,
              "status_committees_named": 0}  # fmt: skip
    # a committee's code -> its name, from the minutes the same Legislature filed under that code ("0119APPROP.PDF",
    # Appropriations): only where one name has four in five of the minutes' rows (a code was reused: the Senate's ED)
    from urllib.parse import unquote

    seen: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
    for ch, name, url, yr in con.execute(
        "SELECT chamber, committee, COALESCE(wayback_url, source_url), year FROM committee_votes"
    ):
        g = re.search(r"comm_min/(?:house|senate)/\d{3,4}([^/]+?)\.(?:pdf|htm|html|doc)", unquote(url or "").lower())
        if g and name:
            code = re.sub(r"[^a-z&]+", "", g.group(1)).upper()
            seen[(ch, (yr + 1) // 2, code)][name] += 1
    names = {k: c.most_common(1)[0][0] for k, c in seen.items() if c.most_common(1)[0][1] * 5 >= sum(c.values()) * 4}
    # a code every Legislature with minutes under it names alike (JUD, Judiciary) is that name in the others too
    by_code: dict[tuple, set] = collections.defaultdict(set)
    for (ch, _leg, code), c in seen.items():
        by_code[(ch, code)].add(names.get((ch, _leg, code)))  # None where a Legislature's own minutes disagree
    steady = {k: next(iter(v)) for k, v in by_code.items() if len(v) == 1 and None not in v}
    for path in sorted(root.glob(f"*/*/{bscv.OUT_NAME}")):
        slug, year = path.parent.name, int(path.parent.parent.name)
        acts_by_bill = _BillActs(con, slug, year)
        rosters, earlier = _session_rosters(con, slug, year)
        _, votes = bscv.load_session(path)
        for v in votes:
            vid = None
            if not v["members"]:  # an overview row's counts alone: nothing to add where the minutes hold the vote
                if con.execute(
                    "SELECT 1 FROM committee_votes WHERE session_slug = ? AND chamber = ? AND bill = ? AND date = ?"
                    " AND ayes = ? AND nays = ?",
                    (slug, v["chamber"], v["bill"], v["date"], v["ayes"], v["nays"]),
                ).fetchone():
                    continue
            code = re.sub(r"[^A-Z&]+", "", v["committee"])
            named = names.get((v["chamber"], (year + 1) // 2, code)) or steady.get((v["chamber"], code))
            if v["members"] and v["date"]:
                got = con.execute(
                    "SELECT id, committee FROM committee_votes WHERE session_slug = ? AND chamber = ? AND bill = ?"
                    " AND date = ? AND ayes = ? AND nays = ?"
                    " AND id NOT IN (SELECT DISTINCT vote_id FROM committee_vote_members)",
                    (slug, v["chamber"], v["bill"], v["date"], v["ayes"], v["nays"]),
                ).fetchall()
                # two committees' minutes votes alike that day (2001 SB1041, Health and Judiciary 7-0-1): the one the
                # roll call's code names
                if len(got) > 1 and named:
                    got = [g for g in got if g[1] == named]
                # and never another committee's vote, one alone alike in bill, day and counts (1999 HB2477: House Rules'
                # 8-0 roll call "hb2477.hrules.1.htm" on Health's 8-0 of the same day; SB1087: NR's 6-0 on GOV OP's)
                got = [g for g in got if _committee_fits(g[1], code, named)]
                if len(got) == 1:
                    vid = got[0][0]
                    counts["status_on_minutes"] += 1
            counts["status_committees_named"] += bool(named)
            if vid is None:
                recommendation, outcome = _status_vote_outcome(v["action"], v["ayes"], v["nays"])
                vid = con.execute(
                    "INSERT INTO committee_votes (session_slug, year, date, chamber, committee, bill, act_id, recommendation,"
                    " outcome, ayes, nays, counts, notes, source_url, wayback_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (slug, year, v["date"], v["chamber"], named or v["committee"], v["bill"], acts_by_bill.get(v["bill"], v["date"]),
                     recommendation, outcome, v["ayes"], v["nays"], v["counts"],
                     (f"azleg.gov's bill status roll call ({v['file']}); " if v["members"]
                      else f"azleg.gov's bill status overview ({v['file']}): counts only, no roll call page saved; ")
                     + (f"committee code {v['committee']}, named by the Legislature's minutes filed under it" if named
                        else "committee by its printed code")
                     + ("" if v["date"] else "; undated: the bill's status overview has no row with its counts"),
                     v["url"], v["url"]),
                ).lastrowid  # fmt: skip
                counts["status_votes"] += 1
            roster, before = rosters.get(v["chamber"], []), earlier.get(v["chamber"], [])
            printed = [p for p, _ in v["members"]]
            ids = _one_name_each(printed, [_resolve(p, roster, before, v["date"]) for p in printed], [*roster, *before])
            for (printed, kind), mid in zip(v["members"], ids):
                con.execute("INSERT INTO committee_vote_members VALUES (?,?,?,?)", (vid, kind, printed, mid))
                counts["status_names"] += 1
                counts["status_names_resolved"] += mid is not None
    return counts


# a bill status action that is no recommendation the committee carried: the bill withdrawn
_STATUS_NOT_CARRIED = {"W/D"}


def _status_vote_outcome(action: str | None, ayes: int | None, nays: int | None) -> tuple[str | None, str | None]:
    """A bill status page's committee action as (recommendation, outcome), as the minutes' rows give them: "FAILED"
    is no motion but the committee voting the bill down (outcome "failed", the motion not printed); any other action
    is the recommendation the committee made, "carried" where its counts carry it (more ayes than nays), else no
    outcome. An overview row with no action has neither."""
    if not action:
        return None, None
    if action.strip().upper() == "FAILED":
        return None, "failed"
    if action.strip().upper() in _STATUS_NOT_CARRIED or ayes is None or nays is None or ayes <= nays:
        return action, None
    return action, "carried"


def _committee_fits(held: str | None, code: str, named: str | None) -> bool:
    """Whether a committee vote's committee (``held``, a name or a printed code) can be the one a status roll call's
    code names: the same name (the code's, as the Legislature's minutes name it, or the code itself), or a name the code
    shortens ("NR" Natural Resources and Agriculture); a vote with no committee can be any."""
    from azlex_tools.bill_status import bill_status_amendments as am

    if not held:
        return True
    if fold(held) in {fold(x) for x in (code, named) if x}:
        return True
    return bool(code) and am.abbreviates(code, held)


def index_session_vetoes(con: sqlite3.Connection, vp: Path, slug: str, year: int) -> int:
    """A session's ``vetoes.md`` into the vetoes table: one row per bill a letter vetoes, and the vetoed bills printed
    in full. Returns the rows added."""
    n = 0
    if vp.exists():
        text = vp.read_text(encoding="utf-8")
        bodies = re.split(r"^## Letter \d+:.*$", text, flags=re.M)[1:]
        for i, v in enumerate(vetoes.load_session(vp)):
            body = bodies[i].strip() if i < len(bodies) else ""
            for k, bill in enumerate(v["bills"] or [None]):  # one row per bill a letter vetoes
                # the writer's checks of the letter's bills against the session's records: a bill's own
                # note on its row, a note of no row's bill (a number dropped) on the letter's first
                notes = [
                    x
                    for x in v.get("notes") or []
                    if x.split(":")[0].split(" ")[0] == bill or (k == 0 and x.split(":")[0].split(" ")[0] not in v["bills"])
                ]
                con.execute(
                    "INSERT INTO vetoes (session_slug, year, kind, bill, date, addressee, line_item, unnamed,"
                    " subject, pages, body_z, signer) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        slug,
                        year,
                        "letter",
                        bill,
                        v["date"],
                        v["to"],
                        int(v["line_item"]),
                        v.get("unnamed", 0) if k == 0 else 0,
                        "; ".join(notes) or None,
                        json.dumps(v["pages"]),
                        z(body),
                        v.get("signer"),
                    ),
                )
                n += 1
        for b in vetoes.load_printed(vp):
            con.execute(
                "INSERT INTO vetoes (session_slug, year, kind, bill, subject, pages) VALUES (?,?,?,?,?,?)",
                (slug, year, "bill_printed", b["bill"], b["subject"], json.dumps([b["path"]])),
            )
            n += 1
    return n


def _letter_day(text: str | None) -> str | None:
    """ "February 16 2023" (a veto letter's date as the vetoes table holds it) as 2023-02-16."""
    m = re.match(r"([A-Z][a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})$", (text or "").strip())
    months = cast("list[str]", "January February March April May June July August September October November December".split())
    if not m or m[1] not in months:
        return None
    return f"{int(m[3]):04d}-{months.index(m[1]) + 1:02d}-{int(m[2]):02d}"


def _name_unnamed_vetoes(con: sqlite3.Connection, slug: str, year: int, path: Path) -> int:
    """The bills a veto letter covers without naming ("Today I vetoed SB 1523, along with the twelve other FY2024
    budget bills", 2023): those the Senate's history of bills records vetoed that day and no letter names, where they
    are as many as the letter says. Returns the vetoes added."""
    vetoed = [a for a in bill_histories.load_actions(path) if a["action"] == "vetoed"]
    if not vetoed:
        return 0
    added = 0
    for vid, own, day, addressee, pages, body, unnamed, signer in con.execute(
        "SELECT id, bill, date, addressee, pages, body_z, unnamed, signer FROM vetoes WHERE session_slug = ? AND kind = 'letter'"
        " AND (unnamed > 0 OR (bill IS NULL AND line_item = 0))",
        (slug,),
    ).fetchall():
        # a letter that names no bill vetoes one: "This bill doesn't do it" (2016, the boards bill)
        unnamed = unnamed or 1
        named = {r[0] for r in con.execute("SELECT bill FROM vetoes WHERE session_slug = ? AND bill IS NOT NULL", (slug,))}
        same = [a for a in vetoed if a["date"] == _letter_day(day) and a["measure"] not in named]
        if len(same) != unnamed:
            continue  # the history's count is not the letter's: which bills are meant is not known
        if own is None:  # the letter's own row is the first bill's
            a = same.pop(0)
            con.execute(
                "UPDATE vetoes SET bill = ?, subject = ? WHERE id = ?",
                (
                    a["measure"],
                    f"named by the {a['journal'].title()} journal's history of bills, p. {a['page']} (the letter does not name it)",
                    vid,
                ),
            )
            added += 1
        for a in same:
            con.execute(
                "INSERT INTO vetoes (session_slug, year, kind, bill, date, addressee, line_item, unnamed, subject, pages,"
                " body_z, signer) VALUES (?,?,?,?,?,?,0,0,?,?,?,?)",
                (
                    slug,
                    year,
                    "letter",
                    a["measure"],
                    day,
                    addressee,
                    f"named by the {a['journal'].title()} journal's history of bills, p. {a['page']} (the letter does not name it)",
                    pages,
                    body,
                    signer,
                ),
            )
        con.execute("UPDATE vetoes SET unnamed = 0 WHERE id = ?", (vid,))
        added += len(same)
    # a veto the history records that no letter names, even unnamed ("SB1443 ... vetoed 5/18", 2016: its letter
    # names neither the bill nor a veto): a row of the journal's, without a letter (decided 2026-11-04)
    # a day whose letter still covers bills unnamed has none: they are that letter's, not unrecorded
    named = {r[0] for r in con.execute("SELECT bill FROM vetoes WHERE session_slug = ? AND bill IS NOT NULL", (slug,))}
    covered = {_letter_day(r[0]) for r in con.execute("SELECT date FROM vetoes WHERE session_slug = ? AND unnamed > 0", (slug,))}
    for a in vetoed:
        if a["measure"] in named or a["date"] in covered:
            continue
        d = dt.date.fromisoformat(a["date"])
        con.execute(
            "INSERT INTO vetoes (session_slug, year, kind, bill, date, line_item, unnamed, subject, pages)"
            " VALUES (?,?,?,?,?,0,0,?,?)",
            (
                slug,
                year,
                "journal",
                a["measure"],
                f"{d:%B} {d.day} {d.year}",
                f"recorded vetoed by the {a['journal'].title()} journal's history of bills, p. {a['page']}; no veto"
                " letter names it",
                json.dumps([]),
            ),
        )
        named.add(a["measure"])
        added += 1
    return added


def index_sponsors(con: sqlite3.Connection, root: Path, log) -> dict:
    """The senators' measures written beside each regular session (``sponsors.md``), each senator on the session's
    roster member of their surname and district, each measure on its act where the session enacted it."""
    counts = {
        "rows": 0,
        "prime": 0,
        "with_act": 0,
        "senators": 0,
        "senators_resolved": 0,
        "senators_with_checks": 0,
        "history_rows": 0,
        "history_resolved": 0,
        "history_measures": 0,
    }
    held: set[tuple[str, str]] = set()
    # the histories of bills first: every sponsor of both chambers, the measure's own session
    for year, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{bill_histories.OUT_NAME}")):
            slug = path.parent.name
            fm, rows = bill_histories.load_session(path)
            # an act whose printed approval line was lost: the Senate's history of bills has the day (fill-only; the
            # session laws' own date stands where both are read, as they agree in all but a handful)
            for measure, (day, journal, page) in bill_histories.load_approvals(path).items():
                got = con.execute(
                    "UPDATE acts SET signed_date = ?, signed_source = ?,"
                    " effective_date = CASE WHEN effective_kind = 'emergency' AND effective_date IS NULL THEN ?"
                    " ELSE effective_date END"
                    " WHERE session_slug = ? AND bill = ? AND signed_date IS NULL AND without_signature = 0"
                    " AND COALESCE(over_veto, 0) = 0 AND kind IN ('act', 'resolution')",
                    (day, f"the {journal.title()} journal's history of bills, p. {page}", day, slug, measure),
                ).rowcount
                counts["approvals_filled"] = counts.get("approvals_filled", 0) + got
            counts["vetoes_named"] = counts.get("vetoes_named", 0) + _name_unnamed_vetoes(con, slug, year, path)
            acts_by_bill = _BillActs(con, slug, year)
            rosters, earlier = _session_rosters(con, slug, year)
            urls = fm.get("source_url") or []
            for r in rows:
                if (slug, r["measure"]) not in held:
                    held.add((slug, r["measure"]))
                    counts["history_measures"] += 1
                if not r["name"]:
                    continue
                # a measure is introduced at the session's start: of two namesakes, the member seated then (2014's
                # Chester Crandell, not his widow, sworn in that September)
                roster, before = rosters.get(r["chamber"], []), earlier.get(r["chamber"], [])
                mid = _resolve(r["name"], roster, before, f"{year}-01-01")
                if mid is None and (clean := _sponsor_name(r["name"], roster)) != r["name"]:
                    mid = _resolve(clean, roster, before, f"{year}-01-01")
                con.execute(
                    "INSERT INTO sponsors (session_slug, year, measure, act_id, name, member_id, role, title, source_url,"
                    " chamber, source, page) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        slug,
                        year,
                        r["measure"],
                        acts_by_bill.get(r["measure"]),
                        r["name"],
                        mid,
                        r["role"],
                        r["title"],
                        next((u for u in urls if r["journal"] in (u or "").lower()), None),
                        r["chamber"],
                        f"the {r['journal'].title()} journal's history of bills",
                        r["page"],
                    ),
                )
                counts["history_rows"] += 1
                counts["history_resolved"] += mid is not None
                counts["prime"] += r["role"] == "prime"
                counts["with_act"] += r["measure"] in acts_by_bill
    # azleg.gov's bill status overviews and introduced bills (1997-2006): for the measures no history holds
    from azlex_tools.bill_status import bill_status_sponsors

    counts["status_rows"] = counts["status_resolved"] = 0
    for year, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{bill_status_sponsors.OUT_NAME}")):
            slug = path.parent.name
            fm, rows = bill_status_sponsors.load_session(path)
            acts_by_bill = _BillActs(con, slug, year)
            rosters, earlier = _session_rosters(con, slug, year)
            initialled = _initialled(rows)
            for r in rows:
                if (slug, r["measure"]) in held:
                    continue
                mid, chamber = _status_sponsor(r, rosters, earlier, year, initialled)
                counts["status_other_chamber"] = counts.get("status_other_chamber", 0) + (chamber != r["chamber"])
                con.execute(
                    "INSERT INTO sponsors (session_slug, year, measure, act_id, name, member_id, role, source_url, chamber,"
                    " source) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (slug, year, r["measure"], acts_by_bill.get(r["measure"]), r["name"], mid, r["role"], r["url"],
                     chamber, f"azleg.gov's bill {r['source']}"),
                )  # fmt: skip
                counts["status_rows"] += 1
                counts["status_resolved"] += mid is not None
            held.update((slug, m) for m in {r["measure"] for r in rows})
    # the index of senators: for the measures no history holds
    for year, ydir in _year_dirs(root):
        for path in sorted(ydir.glob(f"*/{journal_sponsors.OUT_NAME}")):
            slug = path.parent.name
            fm, senators = journal_sponsors.load_session(path)
            acts_by_bill = {
                (bill, ch): aid
                for bill, ch, aid in con.execute(
                    "SELECT bill, chapter, MIN(id) FROM acts WHERE session_slug = ? AND bill IS NOT NULL GROUP BY bill, chapter",
                    (slug,),
                )
            }
            for sen in senators:
                sk, nk = name_keys(sen["name"])
                found = con.execute(
                    "SELECT id, name_key FROM members WHERE session_slug = ? AND chamber = 'senate' AND surname_key = ? AND district = ?",
                    (slug, sk, sen["district"]),
                ).fetchall()
                if not found:  # resigned before the roster was printed (2010's Paton, Gorman): the year before's entry
                    found = con.execute(
                        "SELECT id, name_key FROM members WHERE session_slug = ? AND chamber = 'senate' AND surname_key = ?"
                        " AND district = ?",
                        (tosa.regular_slug(year - 1), sk, sen["district"]),
                    ).fetchall()
                if len(found) > 1:  # two of the surname in the district (2014: Chester Crandell, his widow Alice)
                    found = [f for f in found if (f[1] or "").split()[:1] == nk.split()[:1]] or found
                ids = [f[0] for f in found]
                mid = ids[0] if len(ids) == 1 else None
                counts["senators"] += 1
                counts["senators_resolved"] += mid is not None
                counts["senators_with_checks"] += bool(sen["checks"])
                for i in sen["items"]:
                    if (slug, i["measure"]) in held:
                        continue
                    # the index lists a special session's measures with the regular session's (SB 1001 twice): an act
                    # is the measure's where the index gives its chapter and the session's act of that bill has it
                    act = acts_by_bill.get((i["measure"], str(i["chapter"]))) if i["chapter"] else None
                    # the index's star ("Denotes prime sponsor") beside a House measure does not make the senator its
                    # prime sponsor, a representative the index does not name (2012 HB2400's prime was Stevens; the
                    # index stars Klein): the senator is kept as a sponsor whose role the mark does not tell
                    role = "cosponsor" if not i["prime"] else "sponsor" if i["measure"].startswith("H") else "prime"
                    con.execute(
                        "INSERT INTO sponsors (session_slug, year, measure, act_id, name, district, member_id, role, chapter,"
                        " vetoed, title, checks, source_url, chamber, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'senate',"
                        " 'the Senate journal''s index of senators')",
                        (
                            slug,
                            year,
                            i["measure"],
                            act,
                            sen["name"],
                            sen["district"],
                            mid,
                            role,
                            i["chapter"],
                            int(i["vetoed"]),
                            i["title"],
                            json.dumps(sen["checks"]) if sen["checks"] else None,
                            fm.get("source_url"),
                        ),
                    )
                    counts["rows"] += 1
                    counts["prime"] += role == "prime"
                    counts["with_act"] += act is not None
    log(f"sponsors: {counts}")
    return counts


def _file_sponsor_name(name: str, roster: list[dict]) -> str:
    """A bill file's sponsor as a tally prints a name: the report's capitals ("HUPPENTHAL") in title case, and an
    initial run into the surname ("BURNSB", two Burnses in 1996) set apart where the surname alone is a member's."""
    n = name.strip()
    if n.isupper():
        n = " ".join(w.capitalize() for w in n.split())
        keys = {r["surname_key"] for r in roster}
        k = re.sub(r"[^a-z]", "", n.lower())
        if k not in keys and len(k) > 4 and k[:-1] in keys and " " not in n:
            n = f"{n[:-1]} {n[-1].upper()}"
    return n


def _front_letter_surname(name: str, roster: list[dict]) -> str | None:
    """A bill file's sponsor with a letter run onto the front of a surname ("AKUNASEK", 1986's HB2511: the A of the
    "GUTIERREZ A" printed above it, or a slip): the rest, where it is the surname of exactly one member of the roster
    and the name as printed is no member's. Tried only where the name as printed resolves to no one ("DRIDGE" is
    Aldridge's, not Ridge's with a D); the row keeps the name as printed."""
    n = name.strip()
    k = re.sub(r"[^a-z]", "", n.lower())
    if not n.isupper() or " " in n or len(k) < 5 or any(r["surname_key"] == k for r in roster):
        return None
    if len({r["name_key"] for r in roster if r["surname_key"] == k[1:]}) != 1:
        return None
    return n[1:].capitalize()


def _former_surnames(con: sqlite3.Connection, year: int) -> dict[str, set]:
    """In a new Legislature's first session, each chamber's surnames on the former Legislature's last regular roster
    (``_bill_file_sponsor_member``); else none."""
    if legislature_for_year(year - 1) == legislature_for_year(year):
        return {}
    out: dict[str, set] = {"senate": set(), "house": set()}
    for chamber, key in con.execute(
        "SELECT chamber, surname_key FROM members WHERE session_slug = ?", (tosa.regular_slug(year - 1),)
    ):
        out.setdefault(chamber, set()).add(key)
    return out


def _bill_file_sponsor_member(
    s: dict, chamber: str, rosters: dict, earlier: dict, year: int, former: dict | None = None
) -> tuple[int | None, str, bool]:
    """A bill file's sponsor's member, the chamber it was found in, and whether a letter run onto the front of the
    surname was dropped to find it: the sponsor's chamber's roster (and the year before's), then the other chamber's,
    then ``_front_letter_surname`` on either. A committee is no member; a name two members fit is left unlinked.
    ``former`` (``_former_surnames``): a bare surname of the own chamber's former Legislature that no member of the
    session's own chamber bears is left unlinked, not given to the other chamber's namesake: the roster may lack the
    member (1977's House roster has no Keith Hubbard, who votes in its roll calls), or the member left (1995's House
    "PATTERSON": Greg Patterson was in the 1994 House, Thomas Patterson in the 1995 Senate)."""
    sch = s.get("chamber") or chamber
    if s["role"] == "committee":
        return None, sch, False
    roster = rosters.get(sch, [])
    printed = _file_sponsor_name(s["name"], roster)
    mid = _resolve(printed, roster, earlier.get(sch, []), f"{year}-01-01")
    folded = f" {fold(printed)} "
    other = "senate" if sch == "house" else "house"
    if mid is None:
        # the initial no member of the own chamber of that surname has, one of the other chamber's does (1995's
        # House "BURNS B": Senator Brenda Burns, not the 1994 House's row of her)
        oname = _file_sponsor_name(s["name"], rosters.get(other, []))
        if (mid := _other_chamber(oname, roster, rosters.get(other, []), f"{year}-01-01")) is not None:
            return mid, other, False
    if mid is None and any(m["surname_key"] and f" {m['surname_key']} " in folded for m in roster):
        # a surname two members of the sponsor's own chamber bear: left unlinked, not given to a namesake in the other
        # chamber
        return None, sch, False
    if mid is None and former:
        key, initial, _ = journal_votes.voter(printed)
        if key and not initial and key in former.get(sch, ()):
            return None, sch, False
    if mid is None:
        oname = _file_sponsor_name(s["name"], rosters.get(other, []))
        if (mid := _resolve(oname, rosters.get(other, []), [], f"{year}-01-01")) is not None:
            return mid, other, False
    if mid is None:
        # a letter run onto the front of the surname, either chamber's roster (the printed name is kept)
        for c in dict.fromkeys((sch, "senate", "house")):
            fixed = _front_letter_surname(s["name"], rosters.get(c, []))
            if fixed and (mid := _resolve(fixed, rosters.get(c, []), [], f"{year}-01-01")) is not None:
                return mid, c, True
    return mid, sch, False


def _file_tally(e: dict) -> tuple[int | None, int | None, int | None, int | None]:
    c = list(e.get("counts") or []) + [None] * 4
    return c[0], c[1], c[2], c[3]


def _bill_file_failed_set_aside(b: dict, act: tuple | None, year: int) -> bool:
    """A bill with an act (``act``: (id, chapter, signed date, kind), its chapter set) did not fail: a file's "failed" is
    set aside, the outcome left unread for the act check, and a note says why (1996 HB2295, ch. 235). True where it was."""
    if (b["facts"].get("outcome") or {}).get("value") != "failed" or not act or not act[1]:
        return False
    b["notes"] = [
        *(b.get("notes") or []),
        f"the file's reading 'failed' is set aside: the bill has an act (Laws {year}, ch. {act[1]})",
    ]
    b["facts"] = {**b["facts"], "outcome": None}
    return True


# a member "of" a district number, as the 1969-1975 forms list sponsors: never a title's words
_SPONSORS_AS_TITLE = re.compile(r"\bof\s+\d{1,2}\s*(?:[;,:]|$)")


def _bill_file_act_check(b: dict, act: tuple | None, chapter_act: tuple | None, vetoed: bool) -> tuple[str | None, str | None]:
    """How a file's outcome and chapter compare with the act (``act``: the session's act of the bill, as (id, chapter,
    signed date, kind); ``chapter_act``: the act of the chapter the file prints, as (id, bill)): a code and a note."""
    o = (b["facts"].get("outcome") or {}).get("value")
    ch = (b["facts"].get("chapter") or {}).get("value")
    ch = int(ch) if ch and str(ch).isdigit() else None
    if o in ("signed", "law without signature", "veto overridden"):
        if act and act[3] == "act":
            if ch is None:
                return "agrees", f"acts: chapter {act[1]} (no chapter read in the file)"
            if str(ch) == str(act[1]):
                return "agrees", None
            return "chapter differs", f"the file prints chapter {ch}; acts has chapter {act[1]} for {b['bill']}"
        if act and act[3] == "resolution":
            # a resolution the file calls signed (1971 SCR19, the joint resolutions of 1973-1995): the index holds it
            return "agrees", f"the file says {o}; acts holds it as a resolution"
        if chapter_act:
            return (
                "another bill's chapter",
                f"the file prints chapter {ch}; acts has chapter {ch} as {chapter_act[1] or 'no bill'}",
            )
        return "no act", "the file says " + o + (f", chapter {ch}" if ch else "") + "; the index has no act of the bill"
    if o == "vetoed":
        if act and act[3] == "act":
            return "act exists", f"the file says vetoed; acts has chapter {act[1]}"
        return ("agrees", None) if vetoed else ("no veto known", "the file says vetoed; the index holds no veto letter of it")
    if o == "filed":
        if act and act[3] == "resolution":
            return "agrees", None
        return ("act exists", f"acts has chapter {act[1]}") if act else ("no act", "no resolution of it in the index")
    if act and act[3] == "act":
        if o in ("held", "failed"):
            return "act exists", f"the file says {o}; acts has chapter {act[1]}"
        if ch is not None:  # the chapter read, the Governor's action not
            if str(ch) == str(act[1]):
                return "agrees", "the file's chapter; its action was not read"
            return "chapter differs", f"the file prints chapter {ch}; acts has chapter {act[1]} for {b['bill']}"
        return "not read", f"acts has chapter {act[1]}; the file's outcome was not read"
    if ch is not None and o == "unknown":
        if chapter_act:
            return (
                "another bill's chapter",
                f"the file prints chapter {ch}; acts has chapter {ch} as {chapter_act[1] or 'no bill'}",
            )
        return "no act", f"the file prints chapter {ch}; the index has no act of the bill"
    if vetoed and o in ("held", "failed"):
        return "veto exists", f"the file says {o}; the index holds the Governor's veto"
    return None, None


def index_bill_files(con: sqlite3.Connection, root: Path, log) -> dict:
    """The measures of 1969-1996 a chamber kept a file of (``bill-files.md``, azlex_tools.bill_files.facts): the
    file's facts as read, each sponsor on the session's roster, each floor vote against the journal's roll call of the
    day, and the outcome and chapter against the act (``act_check``, a finding: nothing in acts is changed)."""
    from azlex_tools.bill_files import facts as bill_facts
    from azlex_tools.bill_files import forms as bill_forms
    from azlex_tools.bill_files import house_record as hr
    from azlex_tools.bill_files import reviewed as bill_reviewed

    base = bill_facts.facts_root(root)
    counts: collections.Counter = collections.Counter()
    if not base.is_dir():
        return dict(counts)
    # every session's files first: a reviewed row (data/review/bill_file_facts.tsv) can move a file between sessions
    loaded = {
        path.parent.name: bill_facts.load_session(path)[1]
        for _, ydir in _year_dirs(base)
        for path in ydir.glob(f"*/{bill_facts.OUT_NAME}")
    }
    for k, v in bill_reviewed.apply(bill_reviewed.load(), loaded).items():
        counts[f"reviewed {k}"] += v
    for year, ydir in _year_dirs(base):
        for path in sorted(ydir.glob(f"*/{bill_facts.OUT_NAME}")):
            slug = path.parent.name
            bills = loaded[slug]
            acts_by_bill = {
                r[0]: r[1:]
                for r in con.execute(
                    "SELECT bill, MIN(id), chapter, signed_date, kind FROM acts WHERE session_slug = ? AND bill IS NOT NULL"
                    " AND kind IN ('act', 'resolution') GROUP BY bill",
                    (slug,),
                )
            }
            acts_by_chapter = {
                str(ch): (aid, bill)
                for ch, aid, bill in con.execute(
                    "SELECT chapter, MIN(id), bill FROM acts WHERE session_slug = ? AND kind = 'act' AND chapter IS NOT NULL"
                    " GROUP BY chapter",
                    (slug,),
                )
            }
            vetoed = {
                b
                for (b,) in con.execute("SELECT bill FROM vetoes WHERE session_slug = ? AND COALESCE(line_item, 0) = 0", (slug,))
            }
            jpath = root / str(year) / slug / journal_chapters.OUT_NAME
            journaled = journal_chapters.load_session(jpath) if jpath.exists() else {}
            votes: dict[tuple, list[dict]] = collections.defaultdict(list)
            for r in con.execute(
                "SELECT id, measure, chamber, motion, date, yes, no, not_voting, excused, absent FROM floor_votes"
                " WHERE session_slug = ? AND measure IS NOT NULL",
                (slug,),
            ):
                v = dict(zip(("id", "measure", "chamber", "motion", "date", "yes", "no", "not_voting", "excused", "absent"), r))
                votes[(v["measure"], v["chamber"], v["motion"])].append(v)
            rosters, earlier = _session_rosters(con, slug, year)
            former = _former_surnames(con, year)
            # two sponsors read as one word are parted by the session's surnames, both chambers' (forms.split_fused)
            surnames = frozenset(
                r["surname_key"] for rs in (*rosters.values(), *earlier.values()) for r in rs if r["surname_key"]
            )
            for b in bills:
                f = b["facts"]
                act = acts_by_bill.get(b["bill"])
                if _bill_file_failed_set_aside(b, act, year):
                    f = b["facts"]
                    counts["failed set aside by an act"] += 1
                ch = (f.get("chapter") or {}).get("value")
                check, note = _bill_file_act_check(b, act, acts_by_chapter.get(str(ch)) if ch else None, b["bill"] in vetoed)
                # a House record's fact one reader gave and the act confirmed (house_record.settle: "glm+acts") is the
                # act's own word: no check of it
                by_act = any("+acts" in ((f.get(k) or {}).get("source") or "") for k in ("chapter", "outcome"))
                if check == "agrees" and by_act:
                    check = "settled by the act"
                counts[f"act_check {check}"] += 1
                signed = (f.get("signed") or {}).get("value")
                if signed and (f.get("signed") or {}).get("action") == "vetoed":
                    # a veto's date is not a signing: kept as a note, signed_date left empty (review, 2026-12-04); the web
                    # parses this note's exact wording (web/ outcome line): keep it
                    b["notes"] = [*(b["notes"] or []), f"the file dates its veto {signed} ({f['signed'].get('source')})"]
                    signed = None
                    counts["veto dates as notes"] += 1
                signed_check = None
                if signed and act and act[2]:
                    signed_check = "agrees" if signed == act[2] else f"differs: acts {act[2]}"
                    if "+acts" in ((f.get("signed") or {}).get("source") or ""):
                        signed_check = "settled by the act"
                journal_check = None
                if ch and str(ch).isdigit() and int(ch) in journaled:
                    jb = journaled[int(ch)]
                    journal_check = None if jb is None else "agrees" if jb == b["bill"] else f"differs: the journals {jb}"
                chamber = "house" if b["bill"].startswith("H") else "senate"
                if _SPONSORS_AS_TITLE.search((f.get("title") or {}).get("value") or ""):
                    # the form's sponsor list read where its title is ("cdrlson, Stone of 14; Buehl, King of 15; Lewis,",
                    # 1971 HB10: each name with its district): no title is better than that one
                    f = {**f, "title": None}
                    counts["sponsor lists read as titles, dropped"] += 1
                cur = con.execute(
                    "INSERT INTO bill_files (session_slug, year, bill, chamber, title, title_confidence, title_source, title_now,"
                    " outcome, outcome_printed, outcome_confidence, outcome_source, last_event, chapter, chapter_confidence,"
                    " chapter_source, signed_date, signed_confidence, signed_source, act_id, act_check, act_note, signed_check,"
                    " journal_check, files, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        slug, year, b["bill"], chamber,
                        (f.get("title") or {}).get("value"), (f.get("title") or {}).get("confidence"),
                        (f.get("title") or {}).get("source"), (f.get("title_now") or {}).get("value"),
                        (f.get("outcome") or {}).get("value"), (f.get("outcome") or {}).get("printed"),
                        (f.get("outcome") or {}).get("confidence"), (f.get("outcome") or {}).get("source"),
                        (f.get("outcome") or {}).get("last_event"),
                        int(ch) if ch and str(ch).isdigit() else None, (f.get("chapter") or {}).get("confidence"),
                        (f.get("chapter") or {}).get("source"),
                        signed, *(((f.get("signed") or {}).get("confidence"), (f.get("signed") or {}).get("source")) if signed else (None, None)),
                        act[0] if act else None, check, note, signed_check, journal_check,
                        json.dumps(b["files"]), json.dumps(b["notes"]) if b["notes"] else None,
                    ),
                )  # fmt: skip
                fid = cur.lastrowid
                counts["bills"] += 1
                # (a session file read before the district fragments were cut: "Dist", "Lindman of Dist")
                # a list a human reviewer gave (bill_file_facts.tsv) is as printed: not parted again
                listed = b["sponsors"] if b.get("sponsors_reviewed") else bill_forms.clean_sponsors(b["sponsors"], surnames)
                for s in listed:
                    mid, sch, front = _bill_file_sponsor_member(s, chamber, rosters, earlier, year, former)
                    counts["sponsors_front_letter"] += front
                    con.execute(
                        "INSERT INTO bill_file_sponsors (bill_file_id, session_slug, year, bill, name, role, position, chamber,"
                        " member_id, confidence, source) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            fid,
                            slug,
                            year,
                            b["bill"],
                            s["name"],
                            s["role"],
                            s["position"],
                            sch,
                            mid,
                            s["confidence"],
                            f"{s['source']}; printed as one word with the next, {s['fused']}" if s.get("fused") else s["source"],
                        ),
                    )
                    counts["sponsors"] += 1
                    counts["sponsors_split"] += bool(s.get("fused"))
                    counts["sponsors_resolved"] += mid is not None
                for e in b["events"]:
                    yes, no, nv, exc = _file_tally(e)
                    vote_id = vote_check = None
                    motion = {"third reading": "third reading", "final reading": "final reading"}.get(e["event"])
                    if motion and e.get("counts") and e.get("chamber") in ("house", "senate"):
                        same_day = [v for v in votes.get((b["bill"], e["chamber"], motion), []) if v["date"] == e["date"]]
                        if same_day:
                            hit = next((v for v in same_day if hr.tally_matches((yes, no, nv), v)), None)
                            v = hit or same_day[0]
                            vote_id = v["id"]
                            if hit:
                                vote_check = "agrees"
                            elif v["yes"] is None or v["no"] is None:  # the journal's text lost a count
                                vote_check = (
                                    "agrees on the ayes (the journal's nays not read)" if v["yes"] == yes
                                    else "the journal's counts not read"
                                )  # fmt: skip
                            else:
                                vote_check = f"differs: the journal {v['yes']}-{v['no']}-{v['not_voting']}"
                        elif votes.get((b["bill"], e["chamber"], motion)):
                            vote_check = "no roll call that day"
                        if "+floor_votes" in (e.get("source") or ""):
                            vote_check = "settled by the journal"  # one reader and the journal's tally: not a check
                        counts[f"floor_vote_check {vote_check}"] += 1
                    con.execute(
                        "INSERT INTO bill_file_events (bill_file_id, session_slug, year, bill, date, chamber, event, committee,"
                        " action, yes, no, not_voting, excused, counts, counts_confidence, confidence, source, floor_vote_id,"
                        " floor_vote_check) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (fid, slug, year, b["bill"], e["date"], e["chamber"], e["event"], e["committee"], e["action"],
                         yes if motion else None, no if motion else None, nv if motion else None, exc if motion else None,
                         "-".join(map(str, e["counts"])) if e.get("counts") else None, e.get("counts_confidence"),
                         e["confidence"], e["source"], vote_id, vote_check),
                    )  # fmt: skip
                    counts["events"] += 1
    log(f"bill files: {dict(counts)}")
    return dict(counts)


# the years whose volumes are scanned for the governor's signature: the governor's messages name him from 1950
# on, the officials lists from 1950 on; before that a signature is the only record (none 1938-1949)
SIGNATURE_YEARS = range(1912, 1971)


def fill_message_governors(con: sqlite3.Connection, log) -> int:
    """A governor's message with no governor named (its heading or signature unreadable: 1948's "SIDNEY P. OS BORN /
    GOVERIOR") takes the governor whose signature the session's own volumes carry, where they carry one name only
    (``governor_from`` "session_signatures", apart from "signature", the message's own)."""
    n = 0
    for (slug,) in con.execute("SELECT session_slug FROM governor_messages WHERE governor IS NULL").fetchall():
        names = [nm for (nm,) in con.execute("SELECT name FROM governor_signatures WHERE session_slug = ?", (slug,))]
        keys = {re.sub(r"[^A-Z]", "", nm.upper()) for nm in names}
        if len(keys) == 1:
            con.execute(
                "UPDATE governor_messages SET governor = ?, governor_from = 'session_signatures' WHERE session_slug = ?",
                (names[0], slug),
            )
            n += 1
    log(f"governor's messages: {n} governors from the session's signatures")
    return n


def index_governor_signatures(con: sqlite3.Connection, root: Path, log) -> int:
    """One row per name signed as governor in a session's volumes, with the pages (after the rosters, whose given
    names admit a signature)."""
    words = collections.Counter(w for (nk,) in con.execute("SELECT name_key FROM members") for w in (nk or "").split()[:-1])
    given = {w for w, n in words.items() if n >= 3 and len(w) > 1}
    n = 0
    for year, ydir in _year_dirs(root):
        if year not in SIGNATURE_YEARS:
            continue
        for sdir in sorted(d for d in ydir.iterdir() if d.is_dir()):
            by_name: dict[tuple[str, int | None], list[str]] = {}
            proclaimed: set[str] = set()
            for vol in sorted(sdir.glob("session-laws*")):
                title = frontmatter.read(vol / "README.md")[0].get("volume_title", "") if (vol / "README.md").exists() else ""
                in_title = {int(y) for y in re.findall(r"\b(1[89]\d\d|20\d\d)\b", title or "")}
                if (vol / "pages").is_dir():
                    found = governor_signatures.scan_volume(vol, given)
                    # an undated signature takes the date of the same name's nearest dated one in the volume
                    # (Pyle's 1951 letters in the 1950-1951 volume, one dated, two not)
                    pno = lambda ref: int(ref.rsplit("/p", 1)[1])
                    found = [
                        (
                            name,
                            page,
                            how,
                            dated
                            if dated is not None
                            else next(
                                (
                                    d
                                    for _, d in sorted(
                                        ((abs(pno(pg) - pno(page)), d) for n2, pg, _, d in found if n2 == name and d is not None)
                                    )
                                ),
                                None,
                            ),
                        )
                        for name, page, how, dated in found
                    ]
                    for name, page, how, dated in found:
                        # a document of late the year before, printed with the session (Phillips' proclamation of
                        # December 1930 in 1931's volume); the next year only in a volume that spans it (1950-1951)
                        y = dated if dated == year - 1 or (dated == year + 1 and dated in in_title) else year
                        by_name.setdefault((name, y), []).append(page)
                        if how == "proclaims":
                            proclaimed.add(name)
            for (name, y), pages in by_name.items():
                con.execute(
                    "INSERT INTO governor_signatures (session_slug, year, name, pages, proclaims) VALUES (?,?,?,?,?)",
                    (sdir.name, y, name, json.dumps(pages), 1 if name in proclaimed else 0),
                )
                n += 1
    log(f"governor signatures: {n} (session, name) rows")
    return n


def missing_inputs(sessions_path: Path) -> list[str]:
    """The inputs a full build reads beside ``ars/`` that are not there, each said on stderr whatever the log level:
    their loaders give an empty result for a missing file, and the build otherwise goes on without districts,
    filings, State Library links, vision-model readings or reviewed corrections. Paths are the
    repository's, the build running from it (``main`` changes to the parent of ``--root``)."""
    from azlex_tools import ag_opinions
    from azlex_tools.elections import districts, pamphlets, sos_candidates
    from azlex_tools.ocr import vlm
    from azlex_tools.people import azlibrary
    from azlex_tools.session_laws import reviewed

    wanted = {
        "sessions": sessions_path,
        "districts": districts.OUT,
        "candidate filings": sos_candidates.OUT,
        "State Library legislators": azlibrary.LIBRARY,
        "vision-model readings": vlm.VLM_ROOT,
        "reviewed corrections": reviewed.PATH,
        "azag.gov's opinions": ag_opinions.azag_root() / "opinions.jsonl",
        "Arizona Memory's AG opinions (AZLEX_DOWNLOADS)": ag_opinions.manifest() or "AZLEX_DOWNLOADS unset",
        "their OCR (AZLEX_OCR)": downloads.ocr() or "AZLEX_OCR unset",
        "the publicity pamphlets (AZLEX_DOWNLOADS)": pamphlets.manifest() or "AZLEX_DOWNLOADS unset",
    }
    missing = [f"{name} ({path})" for name, path in wanted.items() if not Path(path).exists()]
    for m in missing:
        print(f"warning: input missing, built without it: {m} (from {Path.cwd()})", file=sys.stderr)
    return missing


def _lock(db: Path):
    """An exclusive lock on ``<db>.lock``, or SystemExit when another build or refresh holds it: the two wrote the same
    temporary file. The open file is returned; the lock lasts while it is open."""
    import fcntl

    if os.environ.get("AZLEX_BUILD_LOCK_HELD") == str(Path(db).resolve()):
        # build_dist.sh holds the lock for its whole run (index, manifest, skill), so no refresh slips in between the
        # steps: a step it runs does not take it again
        return open(os.devnull, "w")  # noqa: SIM115 (closed like the lock file)
    fh = open(db.with_name(db.name + ".lock"), "w")  # noqa: SIM115 (held for the process's life)
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise SystemExit(f"{db}: another build or refresh is running (its lock is {fh.name})") from None
    return fh


def build(
    root: Path,
    db: Path,
    sessions_path: Path,
    fts_from: int = 1997,
    log=print,
    validate_threshold: float = 0.85,
    validate_from: int = 1997,
    workers: int = 1,
) -> dict:
    t0 = time.time()
    phases: dict[str, float] = {}
    mark = [t0]

    def phase(name: str) -> None:  # seconds spent in each step, kept in the meta table and the stats
        now = time.time()
        phases[name] = round(now - mark[0], 1)
        mark[0] = now
        log(f"{name}: {phases[name]} s")

    db.parent.mkdir(parents=True, exist_ok=True)
    lock = _lock(db)  # held until the process ends: one build or refresh of an index at a time
    # build beside the index and move it into place at the end, so a server never opens a half-written one
    final, db = db, db.with_name(db.name + ".build.tmp")
    for suffix in ("", "-journal", "-wal"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")
    con.executescript(SCHEMA)
    missing = missing_inputs(sessions_path)
    SESSIONS_NOT_IN_YAML.clear()
    ACT_BILLS_STATUS.clear()
    sessions = sessions_data.load(sessions_path)
    from concurrent.futures import ProcessPoolExecutor

    pool = ProcessPoolExecutor(workers) if workers > 1 else None
    try:
        snapshot = index_compilations(con, root, log, pool)
        fix_collapsed_structures(con, log)
        phase("compilations")
        dupes = index_acts(con, root, sessions, fts_from, log, pool)
        phase("acts")
        # before any step reads an act's approval date: the days the OCR misread, and those that cannot be right
        signed = signed_dates.settle(con, root, log)
    finally:
        if pool:
            pool.shutdown()
    # the Arizona Revised Statutes took effect January 1, 1956: an earlier act's section numbers are the 1939 Code's
    retyped = con.execute(
        "UPDATE act_sections SET target_kind = 'code1939' WHERE target_kind = 'ars' AND act_id IN"
        " (SELECT id FROM acts WHERE year < 1956)"
    ).rowcount
    log(f"pre-1956 citations retyped to the 1939 Code: {retyped}")
    label_code1939(con)
    repaired = repair_invalid_numbers(con, log)
    validation = validate_against_compilations(con, validate_threshold, validate_from, log)
    validation["invalid_numbers"] = repaired
    validation["council"] = reconcile_with_council(con, root, log)
    validation["council_version_dates"] = council_version_dates(con, log)
    validation["chaptered_witness"] = chaptered_witness.reconcile(con, root, log, _COUNCIL_BASIS)
    validation["chaptered_headings"] = chaptered_witness.fill_headings(con, root, log)
    validation["session_law_links"] = link_session_laws(con, log)
    validation["affected_session_laws"] = reconcile_session_laws(con, root, log)
    validation["reviewed"] = reviewed.apply(
        con, log, root.parent / reviewed.PATH
    )  # a human reviewer's readings of the page settle the rest
    validation["late_rows_dated"] = date_late_rows(con, log)  # after every step that adds a row from outside the text
    validation["clause_readings"] = clause_readings.apply(con, root.parent, log)  # a dating clause the OCR misreads
    validation["range_repeals"] = range_repeals(con, log, reviewed.load(root.parent / reviewed.PATH))
    # after the reviewed readings: a number a review row corrects in the restated law counts as held
    validation["restated_repeals"] = restated_repeals(con, log)
    # after the reviewed readings, so a row a reviewer settled is not touched (each logged only: the coverage summary
    # stays small)
    repair_impossible_numbers(con, log)
    amend_under_new_number(con, log)
    demote_amended_session_law_repeals(con, log)
    file_under_printed_section(con, log)
    validation["council_rechecked"] = recheck_council_matches(con, log)  # after every step that drops a change
    validation["council_event_days"] = council_event_days(con, log)  # an event the clause names, Council's day
    validation["bill_conditions"] = bill_conditions.apply(con, log)  # a condition on another bill's becoming law
    # after every step that dates a row, so a row another source dated is held, not moved
    validation["amended_dates"] = amended_dates.apply(con, log)
    # after every step that dates a row; a dating clause the OCR misreads read as both vision readers print it
    validation["retroactive_in_part"] = retro_part.apply(con, log, clause_readings.checked(con, root.parent)[0])
    # after every rule that dates a row: the dates read from the acts' words where the rules give a wrong one
    validation["date_settlements"] = date_settlements.apply(con, log, root.parent / date_settlements.PATH)
    date_note_last(con, log)  # after every step that adds to a basis
    phase("validation")
    validation["voter_protected"] = index_voter_protected(con, root, log)
    validation["restated_readings"] = load_restated_readings(con, root.parent / RESTATED_READINGS, log)
    dr = root / delayed_repeals.OUT_NAME
    if dr.exists():
        fm = frontmatter.read(dr)[0]
        edition = fm.get("through")  # the newest session the list reads: a later act may have moved a date
        for r in delayed_repeals.load(dr):
            for number in (r["sections"] or "").split():
                con.execute(
                    "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation,"
                    " subject, edition, source, source_url) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        number,
                        r["kind"],
                        r["citation"],
                        1 if r["et_seq"] else 0,
                        r["date"],
                        r["condition"],
                        r["act_citation"],
                        r["subject"],
                        int(r["through"]) if r.get("through") else edition,
                        r.get("source") or fm.get("source"),
                        r.get("source_url") or fm.get("source_url"),
                    ),
                )
    summarized = index_summaries(con, root, log)
    people = index_people(con, root, log)
    people["member_changes"] = index_member_changes(con, log)
    people["roster_footnotes_dropped"] = drop_footnote_rows(con, log)
    if not persons.PAGES.is_dir():
        # without the pages the session matcher does not run: about a hundred legislators split in two (a trial build
        # on a second machine, 2026-12-04, whose copy of the folder was a link to a drive it did not have)
        log(
            f"WARNING: {persons.PAGES} is missing or a broken link: persons are built without the State Library's "
            "pages, so roster entries are not tied across sessions"
        )
    people["persons"] = persons.index_persons(con, log, pages_dir=persons.PAGES, keys_dir=persons.PERSON_KEYS)
    people["person_key_aliases"] = persons.index_key_aliases(con, log=log)
    # after the persons' library ids, before any step that reads party
    people["added_leaver_parties"] = fill_added_leaver_parties(con, log, persons.PAGES)
    people["party_changes"] = party_flips.settle(con, persons.PAGES, log)[0]
    people["floor_votes"] = index_floor_votes(con, root, log)
    people["floor_vote_history_checks"] = index_history_checks(con, root, log)
    people["sponsors"] = index_sponsors(con, root, log)
    people["committee_votes"] = index_committee_votes(con, root, log)
    people["bill_files"] = index_bill_files(con, root, log)
    people["election_results"] = index_election_results(con, root, log, _historical_canvass(root))
    people["recalls"] = index_recalls(con, log)  # a member recalled: the change, from the canvass just indexed
    people["election_race_gaps"] = index_race_gaps(con)
    people["candidate_filings"] = index_candidate_filings(con, log)
    people["bill_versions"] = index_bill_versions(con, root, log)
    people["bill_summaries"] = index_bill_summaries(con, root, log)
    people["bill_amendments"] = index_bill_amendments(con, root, log)
    people["bill_titles"] = index_bill_titles(con, log)
    people["fiscal_notes"] = index_fiscal_notes(con, root, log)
    people["districts"] = index_districts(con, log)
    people["places"] = index_places(con, log)
    people["appropriations"] = index_appropriations(con, root, log)
    people["executive_budget"] = index_executive_budget(con, root, log)
    people["opinions"] = index_opinions(con, log)
    people["enactment_requirements"] = note_enactment_requirements(con, log)
    people["failed_emergencies"] = fix_failed_emergencies(con, log)
    people["unmarked_emergencies"] = fill_unmarked_emergencies(con, log)
    people["house_final_readings"] = fix_house_final_readings(con, log)
    people["measure_reprints"] = link_measure_reprints(con, root, log)
    people["measure_notes"] = index_measure_notes(con, root, log)  # the ballot measures loaded; before the dates
    people["measures_on_proclamation"] = fix_measure_effective(con, log, root)
    # the opinions were tagged before the measures had their election days: again, now that they do (an opinion of
    # December 2006 cites the sections November's Propositions 201 and 203 added, not earlier ones)
    people["opinions"].update(tag_earlier_sections(con))
    people["party_codes"] = parties.fill(con)
    phase("people")
    people["governor_signatures"] = index_governor_signatures(con, root, log)
    people["message_governor_from_signature"] = fill_message_governors(con, log)
    referred = link_referred_measures(con, log, root)  # needs the ballot measures; drops reprints' changes
    referred.update(link_referred_acts(con, log))
    referred["resolutions_on_the_vote"] = fix_referred_resolution_effective(con, log)
    people["resolutions_undated"] = fix_resolution_effective(con, log)  # after every step that fills a date
    people["unofficial_measures"] = index_unofficial_measures(con, root, log)  # after the links: none is made to a count
    people["pamphlets"] = index_pamphlets(con, log)  # after the measures and their acts are linked
    # an act's condition on a ballot measure, settled by its result: after the measures are loaded
    people["conditions"] = conditions.apply(con, log, root.parent / conditions.PATH)
    referred["by_pamphlet"] = link_referred_by_pamphlet(con, log)
    referred["resolutions_dated_by_pamphlet"] = date_referred_resolutions_by_pamphlet(con, log)
    referred["resolutions_without_result"] = unlinked_referred_resolutions(con, log)  # after every link and date
    # the effective dates are settled: retroactive dates apart, then the snapshots the next session's acts had changed
    note_unconfirmed_general_dates(con, log)  # logged only: the coverage summary stays small
    referred["council_notes"] = apply_council_notes(con, log)
    referred["proclamation_shared"] = share_proclamation_dates(con, log)  # after every firm proclamation day
    referred["unsigned_emergencies_dated"] = date_unsigned_emergencies_by_council(con, log)
    referred["general_appropriations_noted"] = note_general_appropriations(con, log)
    validation["retroactive_after_in_force"] = retroactive_after_in_force(con, log)  # printed oddities, listed
    validation["retroactive_dates"] = separate_retroactive(con, log)
    validation["council_retroactive_filled"] = fill_council_retroactive(con, log)
    validation["late_snapshots"] = refile_late_snapshots(con, snapshot, log)
    index_sections_table(con, snapshot)
    phase("sections")
    stats = {
        **people,
        "referred_measures": referred,
        "summaries": summarized,
        "validation": validation,
        "signed_dates": signed,
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "root": root.name,  # the folder's name only: a full path would publish the builder's home folder
        "fts_acts_from": fts_from,
        "phase_seconds": phases,
        "compilations": con.execute("SELECT COUNT(*) FROM compilations").fetchone()[0],
        "section_versions": con.execute("SELECT COUNT(*) FROM section_versions").fetchone()[0],
        "sections": con.execute("SELECT COUNT(*) FROM sections").fetchone()[0],
        "sessions": con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
        "acts": con.execute("SELECT COUNT(*) FROM acts WHERE kind='act'").fetchone()[0],
        "resolutions": con.execute("SELECT COUNT(*) FROM acts WHERE kind<>'act'").fetchone()[0],
        "act_units": con.execute("SELECT COUNT(*) FROM act_units").fetchone()[0],
        "act_sections": con.execute("SELECT COUNT(*) FROM act_sections").fetchone()[0],
        "cites": con.execute("SELECT COUNT(*) FROM cites").fetchone()[0],
        "fts_sections": con.execute("SELECT COUNT(*) FROM fts_sections").fetchone()[0],
        "fts_acts": con.execute("SELECT COUNT(*) FROM fts_acts").fetchone()[0],
        "recall_by_session": {
            slug: round(cls / tot, 3) if tot else None
            for slug, cls, tot in con.execute(
                "SELECT session_slug, SUM(units_classified), SUM(units_total) FROM acts GROUP BY session_slug"
            )
        },
    }
    stats["missing_inputs"] = missing
    stats["sessions_not_in_yaml"] = sorted(set(SESSIONS_NOT_IN_YAML))
    stats["act_bills"] = dict(sorted(ACT_BILLS_STATUS.items()))
    for k, v in stats.items():
        con.execute("INSERT INTO meta VALUES (?, ?)", (k, json.dumps(v)))
    con.commit()
    con.execute("VACUUM")
    con.close()
    phase("vacuum")
    for suffix in ("-journal", "-wal"):
        Path(str(final) + suffix).unlink(missing_ok=True)
    os.replace(db, final)
    lock.close()
    stats["duplicate_scans_skipped"] = dupes
    stats["db_bytes"] = os.path.getsize(final)
    stats["seconds"] = round(time.time() - t0, 1)
    return stats


# parts of a built index that can be rebuilt in a copy of it without the 40-minute full build: (tables cleared, the
# step that fills them). Some steps also write outside their tables, as the full build runs them: elections clears and
# refills its own (unofficial) rows of ballot_measures; sponsors fills acts' missing approval dates and names unnamed
# vetoes (fill-only, so a second run changes nothing it already filled); floor_votes runs fix_failed_emergencies
# again, which moves a newly found failed clause's act to the general date but cannot undo one (a full build does).
REFRESHABLE = {
    "elections": (
        ("election_results", "candidate_filings", "election_race_gaps"),
        lambda con, root, log: {
            **index_election_results(con, root, log, _historical_canvass(root)),
            "recalls": index_recalls(con, log),  # a change already recorded is kept, its notes not added twice
            "race_gaps": index_race_gaps(con),
            "filings": index_candidate_filings(con, log),
            "unofficial_measures": index_unofficial_measures(con, root, log),  # clears its own rows of ballot_measures
            # the measures' effective dates follow their votes, which this step refills (a full build runs it too)
            "measures_on_proclamation": fix_measure_effective(con, log, root),
            "party_codes": parties.fill(con),
        },
    ),
    # the Secretary of State's notes after the measures, and the reprints' links: writes only acts' note and reprint
    # fields, its own ballot_measures rows and the measures' effective dates (an index built before the note columns
    # gets them, and its measures' approval years moved into the volume's go back to the year printed)
    "measure_notes": (
        (),
        lambda con, root, log: {
            "columns": _add_note_columns(con),
            "measure_years_unshifted": _unshift_measure_years(con),
            "measure_reprints": link_measure_reprints(con, root, log),
            "measure_notes": index_measure_notes(con, root, log),
            "measures_on_proclamation": fix_measure_effective(con, log, root),
        },
    ),
    "districts": (("districts",), lambda con, root, log: index_districts(con, log)),
    "places": (("district_places", "places"), lambda con, root, log: index_places(con, log)),
    "voter_protected": (
        ("voter_protected_actions", "voter_protected"),
        lambda con, root, log: index_voter_protected(con, root, log),
    ),
    "appropriations": (("appropriation_acts", "appropriations"), lambda con, root, log: index_appropriations(con, root, log)),
    "executive_budget": (("executive_budget",), lambda con, root, log: index_executive_budget(con, root, log)),
    "opinions": (("opinion_cites", "opinions"), lambda con, root, log: index_opinions(con, log)),
    # reads the ballot measures and acts as built; writes its own tables and its own ballot_measures rows (a measure a
    # pamphlet says was not on the ballot)
    "pamphlets": (
        ("pamphlet_measure_sections", "pamphlet_parts", "pamphlet_measures", "pamphlets"),
        lambda con, root, log: index_pamphlets(con, log),
    ),
    "floor_votes": (
        ("floor_vote_members", "floor_votes"),
        lambda con, root, log: {
            **index_floor_votes(con, root, log),
            "history_checks": index_history_checks(con, root, log),
            "failed_emergencies": fix_failed_emergencies(con, log),
            "unmarked_emergencies": fill_unmarked_emergencies(con, log),
            "house_final_readings": fix_house_final_readings(con, log),
        },
    ),
    "sponsors": (
        ("sponsors",),
        lambda con, root, log: {**index_sponsors(con, root, log), "bill_titles": index_bill_titles(con, log)},
    ),
    "bill_summaries": (
        ("bill_summaries",),
        lambda con, root, log: {**index_bill_summaries(con, root, log), "bill_titles": index_bill_titles(con, log)},
    ),
    "bill_amendments": (("bill_amendments",), lambda con, root, log: index_bill_amendments(con, root, log)),
    "bill_files": (
        ("bill_file_events", "bill_file_sponsors", "bill_files"),
        lambda con, root, log: index_bill_files(con, root, log),
    ),
    "fiscal_notes": (("fiscal_notes",), lambda con, root, log: index_fiscal_notes(con, root, log)),
    "committee_votes": (
        ("committee_vote_members", "committee_votes"),
        lambda con, root, log: index_committee_votes(con, root, log),
    ),
    "bill_versions": (
        ("bill_version_sections", "bill_versions"),
        lambda con, root, log: {**index_bill_versions(con, root, log), "bill_titles": index_bill_titles(con, log)},
    ),
}


def refresh(db: Path, parts: list[str], root: Path, log=print) -> dict:
    """Rebuild only ``parts`` (keys of ``REFRESHABLE``) of a built index, in a copy moved into place at the end, the
    rest kept as built: for iterating on one part (2 minutes, not 40). A release is still a full build; ``meta``
    records each refresh (``refreshed``) beside the full build's own stats."""
    import shutil

    unknown = [p for p in parts if p not in REFRESHABLE]
    if unknown:
        raise SystemExit(f"cannot refresh {unknown}: one of {sorted(REFRESHABLE)}")
    lock = _lock(db)
    missing_inputs(sessions_data.DEFAULT_PATH)  # said on stderr, as a full build says it
    tmp = db.with_name(db.name + ".refresh.tmp")
    out: dict = {}
    con = None
    try:  # any failure, from the copy to the final replace, leaves the index as it was and no copy behind
        shutil.copyfile(db, tmp)
        con = sqlite3.connect(tmp)
        con.execute("PRAGMA journal_mode = OFF")
        con.execute("PRAGMA synchronous = OFF")
        _refresh_parts(con, parts, root, log, out)
        row = con.execute("SELECT value FROM meta WHERE key = 'refreshed'").fetchone()
        done = json.loads(row[0]) if row else []
        done.append({"parts": parts, "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "stats": out})
        con.execute("DELETE FROM meta WHERE key = 'refreshed'")
        con.execute("INSERT INTO meta VALUES ('refreshed', ?)", (json.dumps(done),))
        con.commit()
        con.close()
        con = None
        tmp.replace(db)
    except BaseException:
        if con is not None:
            con.close()
        tmp.unlink(missing_ok=True)
        raise
    finally:
        lock.close()
    return out


def _refresh_parts(con: sqlite3.Connection, parts: list[str], root: Path, log, out: dict) -> None:
    for part in parts:
        t = time.time()
        tables, step = REFRESHABLE[part]
        for table in tables:
            have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            want = {r[1] for r in sqlite3.connect(":memory:").executescript(SCHEMA).execute(f"PRAGMA table_info({table})")}
            if have != want:  # missing, or the schema moved on: the table and its indexes as this code builds them
                con.execute(f"DROP TABLE IF EXISTS {table}")
                for stmt in SCHEMA.split(";"):
                    if re.search(rf"CREATE (?:TABLE {table}\b|INDEX \w+ ON {table}\()", stmt):
                        con.execute(stmt)
            con.execute(f"DELETE FROM {table}")
        out[part] = step(con, root, log)
        out[part + "_seconds"] = round(time.time() - t, 1)
        log(f"{part}: {out[part]} ({out[part + '_seconds']} s)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--sessions", type=Path, default=sessions_data.DEFAULT_PATH)
    ap.add_argument("--fts-acts-from", type=int, default=1997, help="index act text for full-text search from this year")
    ap.add_argument(
        "--validate-threshold",
        type=float,
        default=0.85,
        help="validate cited numbers only in titles whose best snapshot covers this share of listed sections",
    )
    ap.add_argument(
        "--workers",
        type=int,
        default=max(1, min(12, (os.cpu_count() or 2) - 2)),
        help="processes that parse the acts (1: in this process)",
    )
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--refresh",
        metavar="PARTS",
        help=f"rebuild only these parts of the built --db, comma-separated ({', '.join(REFRESHABLE)}); not for a release",
    )
    args = ap.parse_args(argv)
    log = (lambda *a, **k: None) if args.quiet else (lambda *a, **k: print(*a, file=sys.stderr, **k))
    # one base for every input: the repository holding --root (data/... and ars/ side by side), whatever the
    # directory this was started from
    args.root, args.db, args.sessions = args.root.resolve(), args.db.resolve(), args.sessions.resolve()
    start = Path.cwd()
    if args.root.parent != start.resolve():
        print(f"reading inputs from {args.root.parent}", file=sys.stderr)
        os.chdir(args.root.parent)
    try:
        return _main(args, log)
    finally:
        os.chdir(start)  # a caller in this process (a test, a script) keeps its own directory


def _main(args, log) -> int:
    if args.refresh:
        print(json.dumps(refresh(args.db, [p.strip() for p in args.refresh.split(",") if p.strip()], args.root, log), indent=1))
        return 0
    stats = build(args.root, args.db, args.sessions, args.fts_acts_from, log, args.validate_threshold, workers=args.workers)
    recall = stats.pop("recall_by_session")
    print(json.dumps(stats, indent=1))
    low = {k: v for k, v in recall.items() if v is not None and v < 0.9}
    print(f"parser recall below 90% in {len(low)} sessions: {json.dumps(low)}")
    print(f"database {stats['db_bytes'] / 1e6:.0f} MB at {args.db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
