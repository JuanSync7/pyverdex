"""
title: expiring_tier_data — the ceiling date and the checks of the tier for a project's own code
kind: script
layer: n/a
summary: Data, not logic (CONVENTIONS §18). `CEILING` is the latest date config/project.json `expiring_tier.expires` may hold: a generated project may set an earlier one, and scripts/expiring_tier.py refuses a later one. `CHECKS` maps each check id that adopts the tier to the pytest node id of the gate test that hands it its findings, which scripts/record_gate_baseline.py runs to record a baseline. `WARN_ONLY` maps each check id whose findings warn and never fail, in the template and in every project, to the reason the warning prints; it records no baseline, so a check is in one map or the other. keel owns this file and copier rewrites it on every update, so a project's edit to it shows as a diff or a conflict on the next update; nothing inside a repository stops a determined edit. Imports nothing, reads nothing and writes nothing.
effect: read-only
"""

__all__ = ["CEILING", "CHECKS", "WARN_ONLY"]

# The date the maintainer ruled (rulings 9 and 10): from this day a project's own code that breaks a keel gate check is
# red, whatever its baseline records.
CEILING = "2027-01-31"

_CONFIG_READS = "tests/integration/test_config_reads_gate.py::"
_EXIT = "tests/integration/test_exit_gate.py::"
_SWALLOW = "tests/integration/test_swallowed_error_gate.py::"

CHECKS = {
    "heading-contract": (
        "tests/integration/test_heading_contract_gate.py::"
        "test_documents_meet_heading_contracts"
    ),
    "document-kind-home": (
        "tests/integration/test_document_kinds_gate.py::"
        "test_governed_documents_use_their_kind_homes_and_statuses"
    ),
    "spawn-flow": (
        "tests/integration/test_spawn_flow_gate.py::"
        "test_module_local_child_environments_are_allowlisted"
    ),
    "defence-record": (
        "tests/integration/test_defence_record_gate.py::"
        "test_design_and_spec_documents_have_defence_records"
    ),
    "hand-coverage-register": (
        "tests/integration/test_doc_freshness.py::"
        "test_requirement_coverage_has_no_hand_register"
    ),
    "config-reads-file": _CONFIG_READS
    + "test_no_code_root_reads_a_config_file_outside_the_loader",
    "config-reads-variable": _CONFIG_READS
    + "test_no_code_root_reads_a_declared_variable_outside_the_loader",
    "config-reads-shell": _CONFIG_READS
    + "test_no_shell_script_names_a_config_file_outside_the_loader",
    "exit-helper": _EXIT + "test_no_process_in_the_tree_ends_outside_the_helper",
    "exit-shared-module": _EXIT + "test_a_shared_module_never_ends_the_process",
    "dropped-error-narrow": _SWALLOW
    + "test_no_narrow_handler_in_the_tree_only_drops_an_error",
    "dropped-error-call": _SWALLOW + "test_no_call_in_the_tree_drops_an_error",
    "pattern-allowlist": (
        "tests/integration/test_pattern_allowlist_gate.py::"
        "test_references_in_the_tree_match_the_shrinking_allowlist"
    ),
}

# The maintainer ruled on 2026-10-30 that the held-status rule ships as a
# warning: it still found 5 of 12 ordinary scripts red, so it may not fail a
# project's gate yet.
WARN_ONLY = {
    "exit-held-status": "the held-status rule still flags ordinary scripts, so "
    "it warns until it judges them right (docs/guides/limits-and-troubleshooting.md)",
}
