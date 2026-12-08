import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "review"))

from recover_sections import changes  # noqa: E402


def test_changes_keep_whole_articles_and_ranges():
    # 1977 ch. 142 secs. 22 and 28, as the readers give them
    s = "Repeal Title 13, chapter 2, articles 32 and 33, Arizona Revised Statutes, are repealed."
    assert changes(s, "22") == ["repeal title 13 chapter 2 article 32", "repeal title 13 chapter 2 article 33"]
    s = "Repeals Sections 13-881 through 13-883 and 13-890, Arizona Revised Statutes, are repealed."
    assert changes(s, "28") == ["repeal 13-881", "repeal 13-882", "repeal 13-883", "repeal 13-890"]


def test_a_chapter_or_article_change_needs_its_numbers_in_the_ocr():
    from recover_sections import scope_in_ocr

    assert scope_in_ocr("add 41-1001", "")  # a section's change: its number is checked apart
    assert scope_in_ocr("add title 41 chapter 7 article 3", "Title 41, Chapter 7, Article 3, Arizona Revised")
    assert not scope_in_ocr("add title 41 chapter 7 article 3", "Title 41, chapter 7, Arizona Revised")
    assert not scope_in_ocr("repeal title 9 chapter 4", "title 9, chapter 14")
    assert scope_in_ocr("repeal title 13 chapter 2 article 33", "Title 13, chapter 2, articles 32 and 33, Arizona")
