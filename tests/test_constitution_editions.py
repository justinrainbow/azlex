"""The printed Constitution editions reader (azlex_tools/constitution/editions.py), on lines copied from the scans."""

from collections import Counter

import pymupdf

from azlex_tools import frontmatter
from azlex_tools.constitution import editions as ed


def _lines(*texts: str, page: int = 1) -> list[ed.Line]:
    return [ed.Line(page, t) for t in texts]


def _parse(*texts: str) -> list[ed.Section]:
    sections, _articles, _repairs, _dropped = ed.parse_edition(_lines(*texts))
    for s in sections:
        ed.finish(s, Counter())
    return sections


def _by_key(sections: list[ed.Section]) -> dict[tuple[str, str | None, str], ed.Section]:
    return {s.key: s for s in sections}


def test_an_article_heading_with_its_title_on_the_next_line():
    """1929 (181375), p. 4: "ARTICLE I" then "STATE BOUNDARIES"; 1912's Tesseract reading prints "LRTICLE XI."."""
    assert ed.match_article_heading("ARTICLE II", "DECLARATION OF RIGHTS", "1") == (("2", "II"), "", 0, False)
    assert ed.match_article_heading("LRTICLE XI.", "LDTCATICI.", "10") == (("11", "XI"), "", 0, False)
    vi_i = ed.match_article_heading("ARTICLE VI.I. COMMISSION ON", "JUDICIAL CONDUCT", "6")
    assert vi_i is not None and vi_i[0] == ("6.1", "VI.I")
    # a garbled numeral where the next article belongs (1912 OCR "ARTICLI LIX." after XVIII)
    assert ed.match_article_heading("ARTICLI LIX.", "LIJES.", "18") == (("19", "XIX"), "", 0, True)
    # references in the body and contents lines are not headings
    assert ed.match_article_heading("Article IV, Part 1, Section 1.", "", "2") is None
    assert ed.match_article_heading("article VI, section 23, or for an appointive office", "", "12") is None
    assert ed.match_article_heading("ARTICLE III. DISTRIBUTION OF POWERS ··············· 9", "", None) is None

    sections = _parse(
        "PREAMBLE",
        "We, the people of the State of Arizona, grateful to Almighty God",
        "for our liberties, do ordain this Constitution.",
        "ARTICLE I",
        "STATE BOUNDARIES",
        "The boundaries of the State of Arizona shall be as follows, namely:",
        "ARTICLE II",
        "DECLARATION OF RIGHTS",
        "SECTION 1.",
        "A frequent recurrence to fundamental principles is essen-",
        "tial to the security of individual rights and the perpetuity of free gov-",
        "ernment.",
    )
    keys = _by_key(sections)
    assert keys[("preamble", None, "preamble")].text.startswith("We, the people of the State of Arizona")
    boundaries = keys[("1", None, "1")]
    assert (boundaries.article_title, boundaries.section_printed) == ("STATE BOUNDARIES", None)
    s1 = keys[("2", None, "1")]
    assert s1.article_title == "DECLARATION OF RIGHTS"
    assert s1.text == (
        "A frequent recurrence to fundamental principles is essential to the security of individual rights and the "
        "perpetuity of free government."
    )


def test_a_catchline_and_its_section_line_are_one_section():
    """1990 (102909), p. 11: "§ 3." and its catchline, then "Section 3." and the text, then the history line."""
    sections = _parse(
        "ARTICLE VI",
        "JUDICIAL DEPARTMENT",
        "§ 3.",
        "Supreme court; administrative supervision; chief",
        "justice",
        "Section 3.",
        "The supreme court shall have administrative",
        "supervision over all the courts of the state.",
        "Added, election Nov. 8, 1960, effective Dec. 9, 1960, amended,",
        "election Nov. 5, 1974, effective Dec. 5, 1974.",
    )
    s = _by_key(sections)[("6", None, "3")]
    assert s.section_title == "Supreme court; administrative supervision; chief justice"
    assert s.text == "The supreme court shall have administrative supervision over all the courts of the state."
    assert (s.facts.added, s.facts.amended) == (["1960-11-08"], ["1974-11-05"])


def test_the_amendment_note_is_dropped_and_its_date_kept():
    """1975 (102901), p. 10: art. IV pt. 2 sec. 3 with Council's parenthesized note under it; a 1929 NOTE paragraph."""
    sections = _parse(
        "ARTICLE IV",
        "LEGISLATIVE DEPARTMENT",
        "PART 2. THE LEGISLATURE",
        "Sec. 3.",
        "The sessions of the Legislature shall",
        "be held annually at the Capitol of the State, and",
        "shall commence on the second Monday of January",
        "of each year. (Amend-",
        "ment referred by the Legislature; approved at",
        "special election September 12, 1950; effective Octo-",
        "ber 2, 1950.)",
        "Sec. 4.",
        "No person holding any public office of",
        "profit or trust shall be a member of the Legislature.",
        # 1929 (181375), p. 70
        "NOTE: This amendment was submitted to the people by INITIATIVE PETI-",
        "TION, filed in the office of the Secretary of State, July 6th, 1916, and approved by a",
        "majority of the ,,otes cast thereon at the general election, held on the 7th day of",
        "November, 1916. There n•ere 28,473 votes cast for said amendment and 17,379 against,",
    )
    keys = _by_key(sections)
    s3 = keys[("4", "2", "3")]
    assert "Amend" not in s3.text and s3.text.endswith("on the second Monday of January of each year.")
    assert s3.facts.amended == ["1950-09-12"] and not s3.facts.by_initiative
    s4 = keys[("4", "2", "4")]
    assert "NOTE" not in s4.text and s4.facts.by_initiative == ["1916-11-07"]


def test_article_four_part_one_section_one():
    """1929 (181375), p. 8: the part's number and title on separate lines; 2015 (102919), p. 9: "PART 1." inline."""
    for part_lines in (["1.", "INITIATIVE AND REFERENDUM"], ["PART 1. INITIATIVE AND REFERENDUM"]):
        sections = _parse(
            "ARTICLE IV",
            "LEGISLATIVE DEPARTMENT",
            *part_lines,
            "SECTION 1.",
            "(1) The legislative authority of the State shall be vested",
            "in a Legislature, consisting of a Senate and a House of Representatives,",
            "PART 2. THE LEGISLATURE",
            "Section 1. (1) The senate shall be composed of one member.",
        )
        keys = _by_key(sections)
        s = keys[("4", "1", "1")]
        assert s.part_title == "INITIATIVE AND REFERENDUM"
        assert s.relpath() == "article-4/part-1/section-1.md"
        assert s.text.startswith("(1) The legislative authority of the State")
        assert keys[("4", "2", "1")].relpath() == "article-4/part-2/section-1.md"


def test_running_heads_and_page_numbers_are_dropped():
    """1928 (102897): "CONSTITUTION OF THE STATE OF ARIZONA" heads each page; 1912 prints "- 3 -" as two lines."""
    words = ["Sec. 32. The provisions of this Constitution", "are mandatory, unless by express words they"]
    words += ["are declared to be otherwise.", "Sec. 33. The enumeration in this Consti-"]
    words += ["tution of certain rights shall not be construed", "to deny others retained by the people."]
    lines = []
    for p, text in enumerate(words, 1):
        lines += [ed.Line(p, "CONSTITUTION OF THE STATE OF ARIZONA"), ed.Line(p, text)]
        lines += [ed.Line(p, "-"), ed.Line(p, f"{p} -")]
    lines.append(ed.Line(7, "CONSTI'I1JTION OF THE STATE OF ARIZONA"))
    assert [x.text for x in ed.strip_running_heads(lines)] == words


def test_the_1956_ocr_path(tmp_path):
    """1956 (102898) has no text layer: its pages come from the Tesseract reading at <ocr-dir>/<node>/pNNNN.txt."""
    pdf_dir, ocr_dir = tmp_path / "pdf", tmp_path / "ocr"
    pdf_dir.mkdir()
    (ocr_dir / "102898").mkdir(parents=True)
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page()
    doc.save(pdf_dir / "102898.pdf")
    (pdf_dir / ed.MANIFEST).write_text("102898\tConstitution of the State of Arizona 1956\thttps://example\n")
    (ocr_dir / "102898" / "p0001.txt").write_text(
        "CONSTITUTION\n\nPREAMBLE\n\nWe, the people of the State of Arizona, grateful to Almighty God for our\n"
        "liberties, do ordain this Constitution.\n\nARTICLE I\nSTATE BOUNDARIES\n\n"
        "The boundaries of the State of Arizona shall be as follows, namely:\n"
    )
    (ocr_dir / "102898" / "p0002.txt").write_text(
        "ARTICLE II\nDECLARATION OF RIGHTS\n\nSection 1. A frequent recurrence to fundamental principles is\n"
        "essential to the security of individual rights and the perpetuity of free government.\n\n"
        "Sec. 2. All political power is inherent in the people.\n\nINDEX\n"
    )
    assert ed.edition_nodes(pdf_dir) == {"102898": (1956, "Constitution of the State of Arizona 1956")}
    (edition,) = ed.read_all(pdf_dir, ocr_dir)
    assert edition.source == {1: "ocr", 2: "ocr"} and edition.end_marker == "INDEX"
    out = ed.write_edition(edition, tmp_path / "ars")
    fields, body = frontmatter.load((out / "article-2" / "section-2.md").read_text())
    assert (fields["edition"], fields["node_id"], fields["pages"], fields["source"]) == (1956, "102898", [2], "ocr")
    assert body.strip() == "All political power is inherent in the people."
    assert (out / "preamble.md").exists() and (out / "article-1" / "section-1.md").exists()


def test_section_headings_as_the_1912_typescript_reads():
    """1912 (135956) Tesseract, p. 4: "Sec," "Sco." and "Sea," for "Sec.", and a numeral read as letters."""
    sections = _parse(
        "ARTICLE II.",
        "DECLARATION OF RIGHTS.",
        "Sec, 9. lo law granting irrevocably any privilege,",
        "franchise, or immunity shall be enacted.",
        "Sco. 10. Jo person shall be coupelled in any criminal",
        "case to give evidence against himself, or be twice put in",
        "Jeopardy for the same offense.",
        "Sec. 1l. Justice in all cases shall be administered",
        "openly, und without unnecessary delay.",
        "Sea, 12. The literty of conscience secured by the",
        "* officers, provisions ol thie Conutitution shall not be so construed",
    )
    keys = _by_key(sections)
    assert [s.section for s in sections if s.article == "2"] == ["9", "10", "11", "12"]
    assert keys[("2", None, "10")].section_printed == "Sco. 10"
    # a speck read as "*" is not a footnote: the line stays in the text
    assert keys[("2", None, "12")].text.endswith("shall not be so construed")


def test_a_catchline_printed_after_the_section_label():
    """1977 (102902), p. 5: the catchline follows "Sec. 9." and wraps before the text."""
    sections = _parse(
        "ARTICLE II",
        "DECLARATION OF RIGHTS",
        "Sec. 9. Irrevocable grants of privileges, franchises or",
        "immunities",
        "No law granting irrevocably any privilege,",
        "franchise, or immunity shall be enacted.",
    )
    s = _by_key(sections)[("2", None, "9")]
    assert s.section_title == "Irrevocable grants of privileges, franchises or immunities"
    assert s.text == "No law granting irrevocably any privilege, franchise, or immunity shall be enacted."


def _edition(sections: list[ed.Section], pages: dict[int, str]) -> ed.Edition:
    return ed.Edition("135956", 1912, "t", sections, [], None, pages, {}, [], 0, None, [])


def _sec(num: str, text: str, page: int = 4, repaired: bool = False) -> ed.Section:
    s = ed.Section("2", "II", "DECLARATION OF RIGHTS", None, None, None, num, f"Sec. {num}", repaired_number=repaired)
    s.lines = [ed.Line(page, text)]
    s.text = text
    return s


def test_the_vision_readings_are_used_where_they_agree():
    """1912 (135956) p. 4, art. II secs. 9, 10, 12: the two models agree on sec. 9; on sec. 10 they differ and
    Tesseract confirms GLM; on sec. 12 nothing confirms either model, so Tesseract's text stays."""
    tess = _edition(
        [
            _sec("9", "lo law granting irrevocably any privilege, franchise, or immunity shall be enacted."),
            _sec("10", "Jo person shall be coupelled in any criminal case to give evidence against himself."),
            _sec("12", "The literty of conscience secured by the provisions ol thie Conutitution shall not be so"),
        ],
        {4: "ocr"},
    )
    glm = _edition(
        [
            _sec("9", "No law granting irrevocably any privilege, franchise, or immunity shall be enacted."),
            _sec("10", "No person shall be compelled in any criminal case to give evidence against himself."),
            _sec("12", "The liberty of conscience secured by the provisions of this Constitution shall not be so"),
        ],
        {4: "glm-ocr"},
    )
    deepseek = _edition(
        [
            _sec("9", "No law granting irrevocably any privilege. franchise, or immunity shall be enacted."),
            _sec("10", "Case to give evidence against himself, or be twice put in Jeopardy for the same offense."),
            _sec("12", "religious establishment. No religious qualification shall be required for any public office"),
        ],
        {4: "deepseek-ocr-2"},
    )
    result = ed.combine_readings(tess, {"glm-ocr": glm, "deepseek-ocr-2": deepseek})
    s9, s10, s12 = tess.sections
    assert (s9.agreement, s9.text) == ("glm-ocr+deepseek-ocr-2", glm.sections[0].text)
    assert (s10.agreement, s10.text) == ("tesseract+glm-ocr", glm.sections[1].text)
    assert s12.agreement == "tesseract" and "literty" in s12.text
    assert result.by_source == {"glm-ocr+deepseek-ocr-2": 1, "tesseract+glm-ocr": 1, "tesseract": 1}


def test_a_page_one_model_could_not_read():
    """1956 (102898) p. 5: DeepSeek has no reading, so GLM is used where Tesseract agrees at the lower bar."""
    tess = _edition([_sec("2", "All political power is inherent in the pcople, and governments derive", 5)], {5: "ocr"})
    glm = _edition([_sec("2", "All political power is inherent in the people, and governments derive", 5)], {5: "glm-ocr"})
    deepseek = _edition([], {})
    ed.combine_readings(tess, {"glm-ocr": glm, "deepseek-ocr-2": deepseek})
    assert tess.sections[0].agreement == "tesseract+glm-ocr"
    assert "people" in tess.sections[0].text


def test_the_deepseek_grounding_tags_are_dropped():
    """deepseek-ocr-2-c1/135956_p0004.txt: each region opens with its label and box."""
    page = "<|ref|>text<|/ref|><|det|>[[335, 211, 856, 225]]<|/det|>\nSec. 9. No law granting irrevocably any privilege.\n"
    assert ed.vlm_page_lines(page) == ["Sec. 9. No law granting irrevocably any privilege."]


def test_1939_annotations_do_not_come_back_with_the_models():
    """1939 (181376) p. 14, art. II sec. 34: the models read the small-type annotation under the section too; the
    text layer, which drops it, must confirm the text, and a case citation keeps the model's text out."""
    text = "The State of Arizona and each municipal corporation within the State of Arizona shall have the right to engage in industrial pursuits."
    note = " Effect. This amendment supersedes art. 13, sec. 5. City of Tombstone v. Macia. 30 Ariz. 218, 245 Pac. 677."
    tess = ed.Edition("181376", 1939, "t", [_sec("34", text, 14)], [], None, {14: "text layer"}, {}, [], 0, None, [])
    models = {
        r: ed.Edition("181376", 1939, "t", [_sec("34", text + note, 14)], [], None, {14: r}, {}, [], 0, None, [])
        for r in ("glm-ocr", "deepseek-ocr-2")
    }
    ed.combine_readings(tess, models)
    assert tess.sections[0].agreement == "text layer" and tess.sections[0].text == text


def test_the_titles_without_the_manifest(tmp_path):
    """The PDFs can be read from a folder without the manifest (the USB drive's copies)."""
    assert ed.read_manifest(tmp_path)["102919"] == "Constitution of the State of Arizona 2015"
    assert ed.PDF_DIRS[0] == ed.Path("data/research/council_pdf")
