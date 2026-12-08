from azlex_mcp import citations
from azlex_tools.governor import govlettr, vetoes

# 2025 HB2088's file on azleg.gov: one letter vetoes seven bills, and each bill's file is a copy of it
SHARED = """STATE OF ARIZONA
OFFICE OF THE GOVERNOR EXECUTIVE OFFICE
April 15, 2025
The Honorable Steve Montenegro
Speaker of the House
RE: House Bills 2086, 2088, 2089
Speaker Montenegro,
Today, I vetoed the following bills:
HB 2086 water improvements program; water hauling
HB 2088 subsequent AMA; director; removal
HB 2089 subsequent AMA; voters; removal
Sincerely,
Katie Hobbs
Governor
"""
URL = "https://web.archive.org/web/20260128172553/https://www.azleg.gov/govlettr/57leg/1r/hb2088.pdf"


def test_a_posted_letter_is_the_bill_its_file_is_named_for():
    d, note = govlettr.letter({"bill": "HB2088", "url": URL.split("/", 5)[-1], "wayback_url": URL}, [SHARED])
    assert (d["bills"], d["date"], d["pages"]) == (["HB2088"], "April 15 2025", [URL])
    assert note is None or note.startswith("HB2088: the letter")


def test_posted_letters_round_trip_through_vetoes_md(tmp_path):
    session = tmp_path / "2025" / "57th-legislature-1st-regular-session"
    session.mkdir(parents=True)
    d, _ = govlettr.letter({"bill": "HB2088", "url": "u", "wayback_url": URL}, [SHARED])
    (session / govlettr.OUT_NAME).write_text(vetoes.render(session, [d], []).replace(vetoes.NOTE, govlettr.NOTE))
    vetoes.main(["--root", str(tmp_path)])  # no printed volume: vetoes.md is the posted letters
    [row] = vetoes.load_session(session / vetoes.OUT_NAME)
    assert (row["bills"], row["pages"]) == (["HB2088"], [URL])


def test_letters_sort_by_date_with_unread_dates_last():
    assert sorted(["May 2, 2025", None, "April 15, 2025"], key=vetoes.sort_date) == ["April 15, 2025", "May 2, 2025", None]


def test_a_wayback_capture_is_cited_by_the_letters_own_url():
    c = citations.veto_letter(URL)
    assert c.startswith("Office of the Governor, veto letter. Arizona State Legislature, https://www.azleg.gov/govlettr/")
    assert c.endswith(f"(archived at {URL})")
