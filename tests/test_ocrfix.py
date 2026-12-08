from azlex_tools.ocr import ocrfix


def test_learned_misreadings_are_corrected_keeping_their_case():
    text, n = ocrfix.correct("Ifthe attomey shal file it. IFTHE ATTOMEY SHAL FILE IT.")
    assert text == "If the attorney shall file it. IF THE ATTORNEY SHALL FILE IT." and n == 6


def test_a_reading_split_by_a_line_break_is_joined_but_not_across_a_paragraph():
    assert ocrfix.correct("as provided in this sec\ntion.")[0] == "as provided in this section."
    assert ocrfix.correct("as provided in this sec\n\ntion.")[1] == 0


def test_struck_wording_numbers_and_labels_are_left_alone():
    text = "~~the attomey shal~~ shall file. Section 41-1758.07, subsection (xxxviil) and ifthe-2 stay."
    fixed, n = ocrfix.correct(text)
    assert n == 0 and fixed == text
    assert "ts" not in ocrfix.fixes() and "ec" not in ocrfix.fixes()  # too short, and a label


def test_real_statute_words_are_never_in_the_table():
    import gzip
    from pathlib import Path

    vocab = set(gzip.open(Path(ocrfix.__file__).with_name("statute_words.txt.gz"), "rt").read().split())
    assert not [k for k in ocrfix.fixes() if " " not in k and k in vocab]
