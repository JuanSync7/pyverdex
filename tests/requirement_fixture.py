"""
title: Test helper — an uncovered requirement fixture
kind: tests
layer: n/a
summary: Appends a well-formed requirement no test names to a scratch project's first spec, using its configured id prefix. A second call appends the same requirement again.
effect: writes
rerun: append-only
"""

import check_structure


def unnamed_requirement(project, block):
    """Append to the project's first spec a well-formed requirement no test names, built
    from the project's own first id-prefix row; returns the id."""
    row = block["id_prefixes"][0]
    planted = "%s%s" % (row["prefix"], "9" * row["digits"])
    specs = sorted(
        path
        for path in (project / block["specs_root"]).rglob("*.md")
        if (check_structure.parse_frontmatter(str(path)) or {}).get("kind") == "spec"
    )
    assert specs, "the generated project ships no spec -- zero items"
    with specs[0].open("a", encoding="utf-8") as fh:
        fh.write(
            "\n## %s A requirement no test names\n\n"
            "- Status: implemented\n"
            "- EARS: The tracer shall report an uncovered requirement.\n"
            "- Rationale: Exercise the uncovered requirement verdict.\n" % planted
        )
    return planted
