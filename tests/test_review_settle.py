import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "review"))

from review_settle import changes_of  # noqa: E402


def test_subsections_run_together_keep_their_own_verbs():
    # 1974 ch. 139 sec. 25 as the readers give it: A cites 28-1598 (a fund), B repeals an article
    s = (
        "Repeals A. Laws 1973, chapter 148, section 27, session laws of Arizona, is repealed and the balance shall be "
        "transferred to the Arizona highway user revenue fund created by section 28-1598, Arizona Revised Statutes, "
        "and distributed pursuant thereto. B. Title 28, chapter 8, article 3, Arizona Revised Statutes, is repealed."
    )
    assert ("repeal", "28-1598", None) not in changes_of(s, "25", 1974)


def test_plain_list():
    assert changes_of("Repeals Sections 13-1825 and 13-1829, Arizona Revised Statutes, are repealed.", "38", 1977) == [
        ("repeal", "13-1825", None),
        ("repeal", "13-1829", None),
    ]
