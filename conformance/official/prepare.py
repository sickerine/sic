#!/usr/bin/env python3
"""Turns a checkout of Meilisearch v1.60.2 into tests of an external server.

    prepare.py CHECKOUT

The checkout is changed: `meilisearch.patch` is applied to its integration tests, and milli's tests
are copied into a new package, `milli-over-http`.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Tests of milli that look at what only the process itself can see. `not-tested.md` says why.
LEFT_OUT = {
    "search/new/tests/stop_words.rs": ["test_stop_words_not_indexed"],
    "search/new/tests/sort.rs": ["test_redacted"],
    "search/facet/filter.rs": [
        "from_array",
        "filter_depth",
        "empty_filter",
        "test_serialize_index_filter_to_filter_string",
    ],
}
FROM_TEST_INDEX = ["test_basic_geo_bounding_box", "test_contains", "unexpected_extra_fields_in_geo_field"]


def function(source, name):
    """A top-level function with its attributes."""
    found = re.search(rf"(?:^#\[[^\n]*\]\n)*^(?:pub )?fn {name}\b.*?^}}\n", source, re.M | re.S)
    assert found, name
    return found.group()


def translate(text):
    """Changes what a test expects into what can be seen from outside."""
    # Dumps of the database. The later snapshots are numbered, so something has to stay.
    text = re.sub(r"\b(?:crate::)?db_snap!\(.*?\);", 'insta::assert_snapshot!("", @"");', text, flags=re.S)
    text = re.sub(r"\bdb_snap, ", "", text)
    text = re.sub(r"^use crate::criterion::AttributeState;\n", "", text, flags=re.M)
    text = re.sub(r"^use crate::\{score_details, ", "use crate::{", text, flags=re.M)
    # A rank among a number of ranks is seen as their quotient.
    rank = r"rank: (\d+),(\s+)max_rank: (\d+),"
    text = re.sub(rank, lambda m: f"score: {round(int(m[1]) / int(m[3]), 12)!r},", text)
    # Exact words are only counted where the attribute as a whole isn't exact.
    exact = r"(ExactAttribute\(\s*(?:ExactMatch|MatchesStart),\s*\),)\s*ExactWords\(\s*ExactWords \{[^}]*\},\s*\),"
    return re.sub(exact, r"\1", text)


def limit(text):
    """Gives each test a time limit. Some wait for a call to a server of theirs, forever if need be."""
    test = r"^(#\[actix_\w+::test\]\n(?:#\[[^\n]*\]\n)*async fn \w+\(\) )\{\n(.*?)^\}\n"
    return re.sub(test, r"\1{ crate::common::external::in_time(async {\n\2}).await }\n", text, flags=re.M | re.S)


def copy(source, target, name=None):
    text = translate(source.read_text())
    for left_out in LEFT_OUT.get(name, []):
        text = text.replace(function(text, left_out), "")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def main():
    checkout = Path(sys.argv[1])
    crates = checkout / "crates"

    subprocess.run(["git", "-C", checkout, "apply", HERE / "meilisearch.patch"], check=True)
    for name in ["app.rs", "external.rs"]:
        shutil.copy(HERE / name, crates / "meilisearch/tests/common" / name)
    for path in (crates / "meilisearch/tests").rglob("*.rs"):
        if path.is_file():
            text = limit(path.read_text())
            # The address is that of an embedder. Its name isn't looked up elsewhere this way.
            text = text.replace('"http://test"', '"http://127.0.0.1:9"')
            # Stand-ins for servers of a network pass requests on to ours, which takes a connection.
            text = text.replace("new_current_thread().build()", "new_current_thread().enable_all().build()")
            path.write_text(text)

    milli, ours = crates / "milli", crates / "milli-over-http"
    shutil.copytree(HERE / "milli", ours)
    shutil.copy(HERE / "external.rs", ours / "src/external.rs")

    tests = milli / "src/search/new/tests"
    for path in [*tests.glob("*.rs"), *tests.glob("snapshots/*.snap")]:
        name = f"search/new/tests/{path.relative_to(tests)}"
        if path.name not in ("cutoff.rs", "integration.rs"):
            copy(path, ours / "src" / name, name)
    module = ours / "src/search/new/tests/mod.rs"
    module.write_text(re.sub(r"^(pub mod (cutoff|integration);|#\[cfg.*)\n", "", module.read_text(), flags=re.M))

    name = "search/facet/filter.rs"
    copy(milli / "src/search/facet/filter/tests.rs", ours / "src" / name, name)
    text = (ours / "src" / name).read_text()
    # Conversions between two forms of parsed filters. We send them unparsed.
    text = re.sub(r"^///[^\n]*\n///[^\n]*\nimpl From<Filter>.*?^}\n", "", text, flags=re.M | re.S)
    text = text.replace(function(text, "condition_to_index_condition"), "")
    text = re.sub(r"^use (std::fmt::Write|std::iter::FromIterator|either::Either|filter_parser::.*);\n", "", text, flags=re.M)
    text = text.replace("super::index_filter::IndexFilter", "super::IndexFilter")
    (ours / "src" / name).write_text(text)

    source = translate((milli / "src/test_index.rs").read_text())
    (ours / "src/test_index.rs").write_text(
        "use crate::constants::RESERVED_GEO_FIELD_NAME;\n"
        "use crate::{Filter, FilterableAttributesRule, IndexFilter, TempIndex};\n\n"
        + "\n".join(function(source, name) for name in FROM_TEST_INDEX)
    )

    for path in (milli / "tests/search").glob("*.rs"):
        copy(path, ours / "tests/search" / path.name)
    shutil.copytree(milli / "tests/assets", ours / "tests/assets")
    filters = ours / "tests/search/filters.rs"
    text = filters.read_text()
    text = text.replace(function(text, "condition_to_index_condition"), "")
    text = text.replace("IndexFilter { condition: condition_to_index_condition(filter.condition) }", "filter.into()")
    text = re.sub(r"^use filter_parser::.*\n", "", text, flags=re.M)
    filters.write_text(text)


if __name__ == "__main__":
    main()
