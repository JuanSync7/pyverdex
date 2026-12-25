"""
title: Shared tool-report reader
kind: script
layer: n/a
summary: Reads an agent tool's JSON object or list of objects; malformed, deeply nested or wrong-shaped output raises ToolReportUnreadable with the tool, status, root, stderr and remedy. require_field validates present field types and optional list item types without changing read_report's container contract. Never ends the process.
effect: read-only
"""

import json
from typing import (
    TYPE_CHECKING,
    Any,
    Dict,
    List,
    Optional,
    Tuple,
    Type,
    Union,
    overload,
)

if TYPE_CHECKING or __package__:
    from .config_loader import check_json_depth
    from .module_identity import register_module
else:
    from config_loader import check_json_depth
    from module_identity import register_module

__all__ = ["read_report", "require_field", "ToolReportUnreadable"]


class ToolReportUnreadable(RuntimeError):
    """A tool report that cannot be read, as report()'s three message parts."""

    def __init__(self, what: str, on: str, next_step: str) -> None:
        super().__init__("%s: %s; %s" % (what, on, next_step))
        self.parts = (what, on, next_step)


def require_field(
    tool: str,
    report: Dict[str, Any],
    field: str,
    expected: Union[Type[Any], Tuple[Type[Any], ...]],
    root: str,
    *,
    item_type: Optional[Type[Any]] = None,
) -> Any:
    """Require a present, exactly typed field and optional list item type.

    Exact types keep JSON booleans distinct from integer counts. A tuple
    permits only the explicitly named alternatives, including null.
    """
    allowed = expected if isinstance(expected, tuple) else (expected,)
    if field in report and type(report[field]) in allowed:
        value = report[field]
        if (
            item_type is None
            or value is None
            or (
                isinstance(value, list)
                and all(type(item) is item_type for item in value)
            )
        ):
            return value
    raise ToolReportUnreadable(
        "%s gave the agent no readable report" % tool,
        "%s under %s has a missing or mistyped field %s (expected %s%s)"
        % (
            tool,
            root,
            field,
            "/".join(t.__name__ for t in allowed),
            " of " + item_type.__name__ if item_type is not None else "",
        ),
        "run %s on that checkout to inspect field %s, then rerun" % (tool, field),
    )


@overload
def read_report(
    tool: str,
    rc: int,
    out: str,
    err: str,
    root: str,
    *,
    container: Type[Dict[str, Any]],
) -> Dict[str, Any]: ...


@overload
def read_report(
    tool: str,
    rc: int,
    out: str,
    err: str,
    root: str,
    *,
    container: Type[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]: ...


def read_report(
    tool: str,
    rc: int,
    out: str,
    err: str,
    root: str,
    *,
    container: Union[Type[Dict[str, Any]], Type[List[Dict[str, Any]]]],
) -> Union[Dict[str, Any], List[Dict[str, Any]]]:
    """Read *tool*'s object or list of objects, or raise ToolReportUnreadable.

    Status accompanies the report rather than choosing its verdict: a red
    gate or a declined edit can return a readable report with nonzero status.
    Callers decide which tools must also succeed. Individual fields are not
    validated here.
    """

    def unreadable(why: str) -> ToolReportUnreadable:
        return ToolReportUnreadable(
            "%s gave the agent no readable report" % tool,
            "%s exited %d under %s with %s; its stderr: %s"
            % (tool, rc, root, why, err.strip() or "(empty)"),
            "run %s on that checkout to see its output, then rerun" % tool,
        )

    try:
        report = json.loads(out)
        check_json_depth(report)
    except (ValueError, RecursionError) as exc:
        raise unreadable("output that cannot be read as JSON (%s)" % exc) from exc
    if container is dict:
        if isinstance(report, dict):
            return report
        raise unreadable("a JSON %s, not an object" % type(report).__name__)
    if not isinstance(report, list) or not all(
        isinstance(node, dict) for node in report
    ):
        raise unreadable("a JSON %s, not a list of objects" % type(report).__name__)
    return report


register_module(__name__, __file__)
