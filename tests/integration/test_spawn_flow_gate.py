"""
title: Integration — module-local child environment flow
kind: tests
layer: n/a
summary: Scans a nonempty source inventory for bound receivers and local parent-to-extra parameter flow through the expiring tier. Methods as forwarders, factories, computed names and cross-module calls remain unseen.
"""

import datetime
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import child_env_copy  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
import expiring_tier_data  # noqa: E402

import source_tree  # noqa: E402

pytestmark = pytest.mark.integration


def test_module_local_child_environments_are_allowlisted():
    manifest = config_loader.read(str(_ROOT), "config/project.json")
    names = child_env_copy.derived_names(child_env_copy.inspect(str(_ROOT), manifest))
    findings = []
    scanned = 0
    for path in source_tree.python_files(_ROOT):
        if cs.spawn_left_out_folder(path) is None:
            scanned += 1
            source = (_ROOT / path).read_text(encoding="utf-8-sig")
            findings.extend(cs.spawn_flow_findings(source, path, names))
    assert scanned > 0, "spawn-flow scanned zero files"
    red = expiring_tier.apply("spawn-flow", findings, str(_ROOT))
    assert not red, "\n".join(red)


def test_a_recorded_flow_warns_until_expiry_and_an_additional_call_is_red(tmp_path):
    source = "import subprocess\nsp = subprocess\nsp.run([])\n"
    findings = cs.spawn_flow_findings(source, "src/worker.py")
    assert len(findings) == 1
    config = tmp_path / "config"
    config.mkdir()
    (config / "project.json").write_text(
        json.dumps(
            {
                "expiring_tier": {
                    "baseline": "config/gate-baseline.json",
                    "expires": "2027-01-15",
                }
            }
        ),
        encoding="utf-8",
    )
    identities = {name: [] for name in expiring_tier_data.CHECKS}
    identities["spawn-flow"] = [expiring_tier.identity(findings[0])]
    (config / "gate-baseline.json").write_text(
        json.dumps({"checks": identities, "commit": "fixture"}), encoding="utf-8"
    )
    before = datetime.date(2027, 1, 14)
    verdict = expiring_tier.judge("spawn-flow", findings, str(tmp_path), today=before)
    assert verdict.warned == findings and not verdict.red
    expired = expiring_tier.judge(
        "spawn-flow", findings, str(tmp_path), today=datetime.date(2027, 1, 15)
    )
    assert len(expired.red) == 1 and findings[0] in expired.red[0]
    assert "ended on 2027-01-15" in expired.red[0] and not expired.warned
    additional = expiring_tier.judge(
        "spawn-flow", findings * 2, str(tmp_path), today=before
    )
    assert len(additional.red) == 1 and len(additional.warned) == 1


def test_scan_refuses_zero_files(monkeypatch):
    monkeypatch.setattr(source_tree, "python_files", lambda root: [])
    with pytest.raises(AssertionError, match="scanned zero files"):
        test_module_local_child_environments_are_allowlisted()
