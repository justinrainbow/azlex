"""An argument a tool does not take is said, never dropped silently: the answer is the one without it, with an
argument_ignored caveat naming it and the tool's own argument that may have been meant (the first user's calls of
0.1.0: get_act(year=...), get_scheduled_repeals(before=...), get_section(citation=...))."""

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from azlex_mcp import server, store


@pytest.fixture
def call(synthetic_index):
    server.configure(synthetic_index[0])

    def run(name, args):
        res = asyncio.run(server.mcp.call_tool(name, args))
        assert isinstance(res, CallToolResult) and isinstance(res.content[0], TextContent)
        return json.loads(res.content[0].text)

    yield run
    server.configure(None)


def _ignored(env):
    return [c for c in env["caveats"] if c["code"] == "argument_ignored"]


def test_get_act_with_year_says_year_or_slug_was_perhaps_meant(call):
    env = call("get_act", {"year": 2023, "chapter": "130"})
    assert env["result"] is None  # answered as without year, which is what it was before
    (note,) = _ignored(env)
    assert note["ignored"] == ["year"]
    assert note["text"].startswith(
        "This tool does not take year, so the answer leaves it out; use the year or slug argument for year if that is "
        "what was meant."
    )
    assert "It takes year or slug, chapter, bill," in note["text"]
    assert env["caveats"][:-1] == call("get_act", {"chapter": "130"})["caveats"]


def test_get_scheduled_repeals_with_before_is_the_whole_list_and_says_date_to(call):
    env = call("get_scheduled_repeals", {"before": "2027-12-31"})
    plain = call("get_scheduled_repeals", {})
    assert env["result"] == plain["result"] and env["coverage"] == plain["coverage"]
    assert env["caveats"] == [*plain["caveats"], _ignored(env)[0]]
    assert (
        "use the date to argument for before (which includes the year or day given, where before does not) if that is "
        "what was meant" in _ignored(env)[0]["text"]
    )


def test_get_section_with_citation_keeps_its_error_and_adds_the_sentence(call):
    with pytest.raises(ToolError) as e:
        call("get_section", {"citation": "13-4517"})
    msg = str(e.value)
    assert "Field required" in msg  # the SDK's own message stays first
    assert msg.endswith(
        "This tool does not take citation; use the section argument for citation if that is what was meant. "
        "It takes section, as of, version, max chars and compilation year."
    )


def test_the_tools_own_arguments_add_nothing(call):
    assert not _ignored(call("get_section", {"section": "13-4517"}))
    assert not _ignored(call("get_act", {"year_or_slug": "2023", "chapter": "130"}))


def test_an_alias_given_beside_its_argument_is_not_offered_again(call):
    env = call("get_section", {"section": "13-4517", "as_of": "2010", "date": "2005"})
    (note,) = _ignored(env)
    assert note["text"].startswith("This tool does not take date, so the answer leaves it out. It takes")


def test_the_wording():
    takes = ["date_from", "date_to", "title", "limit"]
    assert store.ignored_arguments(takes, ["date_to"]) is None
    two = store.ignored_arguments(takes, ["after", "foo", "limit"])
    assert two is not None and two["ignored"] == ["after", "foo"]
    assert two["text"] == (
        "This tool does not take after and foo, so the answer leaves them out; use the date from argument for after "
        "(which includes the year or day given, where after does not) if that is what was meant. It takes date from, "
        "date to, title and limit."
    )


def test_every_tool_goes_through_the_one_path():
    # the check is the server's, not each tool's: every tool listed is one the hook finds by name
    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) == 34
    for t in tools:
        found = server.mcp._tool_manager.get_tool(t.name)
        assert found is not None and set(found.parameters["properties"]) == set(t.input_schema["properties"])


def test_no_suggestion_names_an_argument_the_value_could_not_be():
    """Over every tool, every alias and values of each kind: an argument offered for the value given validates it (q
    was offered text, a boolean on get_amendments, get_bill_summaries and get_fiscal_notes, so q="water" sent the
    client to a validation error)."""
    from pydantic import ValidationError

    values = ["water", "2020", 2020, 3.5, True, ["13-3601"]]
    offered = 0
    for t in asyncio.run(server.mcp.list_tools()):
        tool = server.mcp._tool_manager.get_tool(t.name)
        assert tool is not None
        props = tool.parameters["properties"]
        for alias in store._ARG_ALIASES:
            if alias in props:
                continue
            for v in values:
                for name in store.suggested_arguments(props, {alias: v}).get(alias, []):
                    offered += 1
                    try:
                        tool.fn_metadata.arg_model.model_validate({name: v})
                    except ValidationError as e:
                        bad = [x for x in e.errors() if x["loc"][:1] == (name,)]
                        assert not bad, (t.name, alias, v, name, bad[0]["msg"])
    assert offered > 100  # the check reaches real suggestions


def test_a_word_for_q_is_not_sent_to_a_boolean_and_page_is_not_offset(call):
    for tool in ("get_amendments", "get_bill_summaries", "get_fiscal_notes"):
        env = call(tool, {"year_or_slug": 2019, "q": "water"})
        (note,) = _ignored(env)
        assert "text argument" not in note["text"], (tool, note["text"])
    note = _ignored(call("get_bills", {"year_or_slug": 2019, "page": 2}))[0]
    assert "offset argument" not in note["text"]
    # an alias whose argument takes the value is still offered
    assert "use the year or slug argument for year" in _ignored(call("get_act", {"year": 2023, "chapter": "130"}))[0]["text"]


def _props(name: str) -> dict:
    tool = server.mcp._tool_manager.get_tool(name)
    assert tool is not None, name
    return tool.parameters["properties"]


def test_a_string_of_digits_is_offered_an_integer_argument_and_a_word_is_not():
    # after="2020" for year_from, since="2020" for amended_since: the tools take "2020" as the year, so the hint names
    # the argument; "water" fits no integer
    for t in asyncio.run(server.mcp.list_tools()):
        props = _props(t.name)
        for alias in store._ARG_ALIASES:
            if alias in props:
                continue
            words = store.suggested_arguments(props, {alias: "water"}).get(alias, [])
            assert not [n for n in words if "string" not in store._types(props[n]) and store._types(props[n])], (
                t.name,
                alias,
                words,
            )
            digits = store.suggested_arguments(props, {alias: "2020"}).get(alias, [])
            assert set(store.suggested_arguments(props, {alias: 2020}).get(alias, [])) <= set(digits), (t.name, alias)
    props = _props
    assert store.suggested_arguments(props("search"), {"after": "2020"}) == {"after": ["year_from"]}
    assert store.suggested_arguments(props("get_voter_protected"), {"since": "2020"}) == {"since": ["amended_since"]}
    assert store.suggested_arguments(props("search"), {"after": "water"}) == {}


def test_digits_other_than_ascii_and_overlong_numbers_are_offered_nothing():
    # "２０２０" passed the digit test and was offered year_from, which its validation then refused
    props = _props
    assert store.suggested_arguments(props("search"), {"after": "２０２０"}) == {}
    assert store.suggested_arguments(props("search"), {"after": "9" * 40}) == {}
    assert store.suggested_arguments(props("search"), {"after": 10**40}) == {}
    assert store.suggested_arguments(props("search"), {"after": "2020"}) == {"after": ["year_from"]}


def test_a_year_is_not_offered_an_id_argument():
    # id=2020 read as act 2020 answers about another act; a year-like value is offered no id argument
    props = _props("get_act")
    assert "act_id" in props
    assert store.suggested_arguments(props, {"id": 2020}) == {}
    assert store.suggested_arguments(props, {"id": "1997"}) == {}
    assert store.suggested_arguments(props, {"id": 15642}) == {"id": ["act_id"]}


def test_an_integer_too_large_for_the_index_gets_a_plain_message(call):
    for value in (10**40, "9" * 40):
        with pytest.raises(ToolError) as e:
            call("get_voter_protected", {"amended_since": value})
        assert str(e.value).startswith("amended since is too large: give a number of at most 9223372036854775807")
    assert "result" in call("get_voter_protected", {"amended_since": 2020, "limit": 1})  # a year still answers


def test_a_digit_string_past_the_limit_fits_no_argument_that_takes_a_number():
    takes = {"as_of": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}
    assert store.suggested_arguments(takes, {"date": "9" * 40}) == {}
    assert store.suggested_arguments(takes, {"date": "2020"}) == {"date": ["as_of"]}


def test_the_smallest_integer_sqlite_holds_fits():
    assert store._in_range(-(2**63)) and not store._in_range(-(2**63) - 1) and not store._in_range(2**63)


def test_get_act_takes_a_chapter_as_a_number_and_says_when_act_id_overrides_the_year_and_chapter(synthetic_index):
    db = store.open_db(synthetic_index[0])
    year, chapter, aid = db.execute(
        "SELECT year, chapter, id FROM acts WHERE chapter GLOB '[0-9]*' ORDER BY id LIMIT 1"
    ).fetchone()
    by_text = store.get_act(db, str(year), chapter)
    by_number = store.get_act(db, str(year), int(chapter))
    assert by_number["result"] and by_number["result"]["id"] == by_text["result"]["id"]
    other = db.execute("SELECT id FROM acts WHERE NOT (year = ? AND chapter = ?) LIMIT 1", (year, chapter)).fetchone()[0]
    out = store.get_act(db, year, chapter, act_id=other)
    assert out["result"]["id"] == other
    note = next(c for c in out["caveats"] if c["code"] == "argument_ignored")
    assert f"year_or_slug={year}" in note["text"] or f"chapter={chapter}" in note["text"]
    assert set(note["ignored"]) <= {"year_or_slug", "chapter"} and note["ignored"]
    # one code for an argument not used, whatever the reason: no near-twin a client could miss
    assert not [c for c in store.CAVEAT_CODES if c != "argument_ignored" and c.startswith("argument")]
    same = store.get_act(db, str(year), chapter, act_id=by_text["result"]["id"])
    assert not [c for c in same["caveats"] if c["code"] == "argument_ignored"]
