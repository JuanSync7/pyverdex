"""
title: corpus_vocabulary — the closed sets a corpus row's fields are judged by
kind: script
layer: n/a
summary: The closed set of ways a corpus node may have got its owner (CONVENTIONS §12). scripts/jobs/check_corpus.py refuses any other value and scripts/accountability_report.py counts by it, so the two cannot drift.
effect: read-only

It imports nothing, so a reader takes the set without loading the corpus gate.
build_corpus decides a node's source.
"""

__all__ = ["OWNER_SOURCES"]

OWNER_SOURCES = frozenset({"frontmatter", "marker", "inherited", "default", "none"})
