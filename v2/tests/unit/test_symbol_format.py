import json
from pathlib import Path

from adlc.rca.symbol_format import MAX_RESULTS, format_references, format_symbols

RECORDED = Path(__file__).resolve().parents[2] / "fixtures/recorded"


def symbol(
    name: str, path: str = "a.py", start: int = 0, end: int = 1, kind: str = "Function"
) -> dict[str, object]:
    return {
        "name_path": name,
        "kind": kind,
        "relative_path": path,
        "body_location": {"start_line": start, "end_line": end},
    }


# --- format_symbols ---------------------------------------------------------------------------


def test_the_recorded_find_symbol_answer_becomes_one_line_counted_from_one() -> None:
    raw = (RECORDED / "serena_find_symbol.json").read_text()
    assert format_symbols(raw) == "legal_demo/coverage.py:11-13 Function check_coverage"


def test_several_symbols_keep_serenas_order_and_show_their_kind() -> None:
    raw = json.dumps(
        [symbol("Foo", "m.py", 0, 9, "Class"), symbol("Foo/bar", "m.py", 2, 4, "Method")]
    )
    assert format_symbols(raw).split("\n") == [
        "m.py:1-10 Class Foo",
        "m.py:3-5 Method Foo/bar",
    ]


def test_a_symbol_without_a_kind_still_shows_with_a_question_mark() -> None:
    item = symbol("x", "k.py", 1, 2)
    del item["kind"]
    assert format_symbols(json.dumps([item])) == "k.py:2-3 ? x"


def test_an_empty_list_says_so() -> None:
    assert format_symbols("[]") == "no symbols found"


def test_only_the_first_twenty_symbols_are_shown() -> None:
    raw = json.dumps([symbol(f"f{n}") for n in range(30)])
    lines = format_symbols(raw).split("\n")
    assert len(lines) == MAX_RESULTS + 1 == 21
    assert lines[0].endswith("f0") and lines[19].endswith("f19")
    assert lines[-1] == "... 10 more results cut; narrow the search"


def test_a_custom_limit_is_used() -> None:
    raw = json.dumps([symbol(f"f{n}") for n in range(5)])
    assert (
        format_symbols(raw, limit=2).split("\n")[-1] == "... 3 more results cut; narrow the search"
    )


def test_text_that_is_not_json_becomes_an_error_text_cut_to_200_characters() -> None:
    out = format_symbols("Error: language server crashed " + "x" * 500)
    assert out.startswith("error: Error: language server crashed")
    assert len(out) == len("error: ") + 200


def test_an_item_with_a_missing_field_is_skipped_not_a_crash() -> None:
    broken = {"name_path": "x", "kind": "Function"}  # no path, no location
    raw = json.dumps([broken, symbol("good", "g.py", 4, 5)])
    assert format_symbols(raw) == "g.py:5-6 Function good"


def test_a_json_value_that_is_not_a_list_is_an_error_text() -> None:
    assert format_symbols('{"oops": 1}').startswith("error: ")
    assert format_symbols("null").startswith("error: ")


# --- format_references ------------------------------------------------------------------------


def test_the_recorded_answer_shows_each_use_with_its_code_counted_from_one() -> None:
    raw = (RECORDED / "serena_find_references.json").read_text()
    assert format_references(raw).split("\n") == [
        "legal_demo/answer.py:3 (in answer): from legal_demo.coverage import check_coverage",
        "legal_demo/answer.py:8 (in answer): if not check_coverage(state, topic):",
    ]


def reference(name: str, line: int, code: str) -> dict[str, object]:
    return {
        "name_path": name,
        "body_location": {"start_line": 0, "end_line": 50},
        "content_around_reference": (
            f"...  {line - 1}:before\n  >  {line}:  {code}\n...  {line + 1}:after"
        ),
    }


def test_references_are_sorted_by_path_then_by_line() -> None:
    raw = json.dumps(
        {
            "z.py": {"Function": [reference("z1", 4, "z()")]},
            "a.py": {"Function": [reference("a2", 9, "a(2)"), reference("a1", 1, "a(1)")]},
        }
    )
    assert format_references(raw).split("\n") == [
        "a.py:2 (in a1): a(1)",
        "a.py:10 (in a2): a(2)",
        "z.py:5 (in z1): z()",
    ]


def test_references_from_different_kinds_in_one_file_are_merged_and_sorted() -> None:
    raw = json.dumps(
        {
            "m.py": {
                "Method": [reference("B/m", 20, "later()")],
                "Function": [reference("f", 3, "early()")],
            }
        }
    )
    assert [x.split(":")[1].split(" ")[0] for x in format_references(raw).split("\n")] == [
        "4",
        "21",
    ]


def test_a_code_line_containing_colons_is_kept_whole() -> None:
    raw = json.dumps({"m.py": {"Function": [reference("f", 1, "d = {'a': 1}  # why: x")]}})
    assert format_references(raw) == "m.py:2 (in f): d = {'a': 1}  # why: x"


def test_a_reference_without_a_marked_line_is_skipped() -> None:
    odd = {
        "name_path": "f",
        "body_location": {"start_line": 0, "end_line": 1},
        "content_around_reference": "no marker here",
    }
    raw = json.dumps({"m.py": {"Function": [odd, reference("g", 1, "ok()")]}})
    assert format_references(raw) == "m.py:2 (in g): ok()"


def test_no_references_says_so() -> None:
    assert format_references("{}") == "no references found"


def test_only_the_first_twenty_references_are_shown() -> None:
    many = {"m.py": {"Function": [reference("f", n, f"c{n}()") for n in range(1, 31)]}}
    lines = format_references(json.dumps(many)).split("\n")
    assert len(lines) == 21
    assert lines[-1] == "... 10 more references cut"


def test_references_text_that_is_not_json_is_an_error_text() -> None:
    assert format_references("Error: no such symbol").startswith("error: Error: no such symbol")
    assert format_references("[]").startswith("error: ")
