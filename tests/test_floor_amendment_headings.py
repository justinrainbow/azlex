"""A floor amendment filed under a code that is not a committee's ("2008_kf.pdf", "s.1326grayl.pdf",
"h.2238-fl2-seel.pdf", "s.2190gerardbill.doc.htm") is the member's floor amendment where its heading says FLOOR AMENDMENT
and names no committee. The first lines are the real files' (``data/research/legtext/files``), cut short."""

import collections

from azlex_tools import index
from azlex_tools.bill_status import bill_status_amendments as M

GRAY_L = (
    "Forty-ninth Legislature \nGray L \nFirst Regular Session \nS.B. 1326 \n \nGRAY L FLOOR AMENDMENT \n \nSENATE "
    "AMENDMENTS TO S.B. 1326 \n \n(Reference to PSHS amendment) \n \n \nPage 2, line 25 after “LIABILITY” insert period"
)
FANN_2015 = (
    "Amendment explanation prepared by Michael Madden \nPhone Number 602.926.5989 \nlcs \n02/26/2015 \nHOUSE FLOOR "
    "AMENDMENT EXPLANATION \n \n \n \n \nBill Number: HB 2008 \n \n \n \n Fann \n \n \n \n \nAs passed by the Committee on "
    "Government & Higher Education, the strike-everything \namendment to HB 2008 establishes regulations"
)
SEEL = (
    "Forty-ninth Legislature \nSeel \nFirst Regular Session \nH.B. 2238 \n \n \nSEEL FLOOR AMENDMENT \n \nHOUSE OF "
    "REPRESENTATIVES AMENDMENTS TO H.B. 2238 \n \n(Reference to printed bill) \n"
)
GERARD = (
    "Forty-fifth Legislature Gerard\nFirst Regular Session H.B.\n2190\nGERARD FLOOR\nAMENDMENT\nSENATE AMENDMENTS TO\n"
    "H.B. 2190\n(Reference to House\nengrossed bill)\n\nPage 18, between lines 13 and 14, insert:\n"
)
WEIERS = (
    "Forty-seventh Legislature Weiers J. First Regular Session H.B. 2728 JAMES P. WEIERS FLOOR AMENDMENT HOUSE OF "
    "REPRESENTATIVES AMENDMENTS TO H.B. 2728 (Reference to printed bill)"
)
COMMITTEE = (
    "Forty-ninth Legislature \nFirst Regular Session \nS.B. 1326 \nCOMMITTEE ON PUBLIC SAFETY AND HUMAN SERVICES\n"
    "SENATE AMENDMENTS TO S.B. 1326 \n(Reference to Gray L floor amendment)\n"
)


def test_the_floor_amendments_heading_names_its_member():
    assert M.floor_sponsor_of(GRAY_L) == "Gray, L"
    assert M.floor_sponsor_of(FANN_2015) == "Fann"
    assert M.floor_sponsor_of(SEEL) == "Seel"
    assert M.floor_sponsor_of(GERARD) == "Gerard"
    assert M.floor_sponsor_of(WEIERS) == "Weiers, J"
    assert M.floor_sponsor_of(COMMITTEE) is None


def _row(text, code, chamber, file):
    return {"text": text, "committee": code, "floor_sponsor": None, "chamber": chamber, "file": file, "bill": "SB1326",
            "status": "adopted"}  # fmt: skip


def test_the_index_files_it_as_the_members_floor_amendment():
    roster = [
        {"id": 1, "chamber": "senate", "name": "Gray, Chuck", "surname_key": "gray", "surname": "Gray", "given": "Chuck"},
        {"id": 2, "chamber": "senate", "name": "Gray, Linda", "surname_key": "gray", "surname": "Gray", "given": "Linda"},
        {"id": 3, "chamber": "house", "name": "Karen Fann", "surname_key": "fann", "surname": "Fann", "given": "Karen"},
    ]
    c = collections.Counter
    r = _row(GRAY_L, "GRAYL", "senate", "s.1326grayl.pdf")
    index._amendment_floor_or_committee(r, 2009, roster, {}, {}, c(), c(), c())
    assert (r["committee"], r["floor_sponsor"], r["member_id"]) == (None, "Gray, L", 2)
    r = _row(FANN_2015, "KF", "house", "2008_kf.pdf")
    index._amendment_floor_or_committee(r, 2015, roster, {}, {}, c(), c(), c())
    assert (r["committee"], r["floor_sponsor"], r["member_id"]) == (None, "Fann", 3)
    r = _row(COMMITTEE, "PSHS", "senate", "s.1326pshs.pdf")
    index._amendment_floor_or_committee(r, 2009, roster, {}, {}, c(), c(), c())
    assert (r["committee"], r["floor_sponsor"]) == ("PSHS", None)
