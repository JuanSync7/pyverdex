"""
title: markdown_reader — how the gates read a Markdown document
summary: The one Markdown grammar the gate scripts share, by CommonMark containers and GitHub's anchors. It gives a document's lines with fences, HTML blocks of types 1 to 7 and closed inline comments blanked, its paragraphs, code spans, headings, anchors, numbered sections and link targets. Text goes in and values come out; it opens no file and reports no finding. scripts/check_structure.py judges what it returns and hands on its names, and scripts/jobs/review_docs.py reads prose through it: importing this module puts no check_structure read in a copier job's conflict guard. Not for tables, tool-spec sections or `§N` citations, which are check_structure's own.
"""

# 3.6-safe and stdlib-only: the pre-commit hook runs check_structure, which
# imports this, under whatever interpreter the machine has.
import os
import posixpath
import re
import sys
from typing import Any, Dict, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import corpus_level  # noqa: E402
import markdown_html_data  # noqa: E402

# scripts/jobs/conflict_guard.py reads this: no path literal here is opened.
PROJECT_PATHS_NOT_READ = (
    ("README.md", "the name a link to a folder resolves to, never opened"),
)

# What one check_structure run derived, or None outside a run. run_checks binds
# this to its own store and unbinds it when the run ends, so nothing read here
# outlives a run.
_RUN_MEMO: Optional[Dict[Tuple[Any, ...], Any]] = None


def _once(derive, *key):
    """derive(*key), computed once per run for each *key*, and on every call
    outside a run. The answer is shared, so no caller changes it."""
    if _RUN_MEMO is None:
        return derive(*key)
    slot = (derive,) + key
    if slot not in _RUN_MEMO:
        _RUN_MEMO[slot] = derive(*key)
    return _RUN_MEMO[slot]


INLINE_CODE = re.compile(r"(`+)(.+?)\1")
_MD_LINK = re.compile(
    r"!?\[[^\]]*\]\(\s*(?:<([^>]*)>|((?:[^()\s]|\([^()\s]*\))*))(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\)))?\s*\)"
)
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_ATX_HEADING = re.compile(r"^#{1,6}(?:\s+(.*?))?\s*$")
# CommonMark's full ATX form: up to three spaces of indent, empty heading
# included (_ATX_HEADING reads the empty one too, at column 0). _markdown_headings
# and traceability.py read it; check_Z counts depth from column 0 through
# _ATX_HEADING, so widening that one to indent would give an indented
# heading depth 0 there.
_ATX_HEADING_ANY = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?[ \t]*$")
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(=+|-+)\s*$")
_HTML_ANCHOR = re.compile(r"""<a\s+(?:id|name)=["']([^"']+)["']""")
_NUMBERED_HEADING = re.compile(r"^#{1,6}\s+(\d+)\.")
# Four digits bound integer conversion; int also accepts underscores and
# non-ASCII digits, neither of which belongs to section numbers.
_ASCII_NUMBER = re.compile(r"[0-9]{1,4}")


def _frontmatter_end(lines):
    """Index of the first body line: past a leading `---` block, else 0."""
    if lines and corpus_level.opens_frontmatter(lines[0]):
        for i in range(1, len(lines)):
            if corpus_level.opens_frontmatter(lines[i]):
                return i + 1
    return 0


# CommonMark 6.6 permits > inside quoted values; a whole tag ends type 7's start.
# Type-1 open names are excluded even when self-closing; closing names qualify.
HTML_BLOCK_TYPE_7 = re.compile(
    r"^ {0,3}(?:"
    r"<(?!(?:script|pre|style|textarea)(?:[ \t\f\r/>]))[a-z][a-z0-9-]*"
    r"(?:[ \t\f\r]+[a-z_:][a-z0-9_.:-]*"
    r"(?:[ \t\f\r]*=[ \t\f\r]*(?:[^ \t\f\r\"'=<>`]+|\"[^\"]*\"|'[^']*'))?)*"
    r"[ \t\f\r]*/?>|</[a-z][a-z0-9-]*[ \t\f\r]*>)[ \t]*$",
    re.IGNORECASE | re.ASCII,
)
HTML_BLOCK_TYPE_6_TAGS = markdown_html_data.HTML_BLOCK_TYPE_6_TAGS


def _fence_scan(text):
    """Return (lines, 1-based EOF opener or 0), blanking fences, HTML 1-7 and inline comments within one cmark-gfm paragraph. Does not model inline code spans hiding a comment opener."""

    def leading(line):
        """The number of leading spaces in a tab-expanded line."""
        return len(line) - len(line.lstrip(" "))

    def quote_prefix(line):
        """The width of a blockquote prefix, or zero."""
        indent = leading(line)
        if indent <= 3 and line[indent : indent + 1] == ">":
            end = indent + 1
            return end + (line[end : end + 1] == " ")
        return 0

    def list_prefix(line):
        """(content column, first number) for an item, or (0, None)."""
        indent = leading(line)
        if indent > 3 or not line[indent:]:
            return 0, None
        end, first = indent + 1, None
        if line[indent] not in "-+*":
            end = indent
            while end < len(line) and "0" <= line[end] <= "9":
                end += 1
            # CommonMark limits ordered markers to nine digits; treating a
            # longer number as a marker would give prose a false content column.
            if not 1 <= end - indent <= 9 or line[end : end + 1] not in (".", ")"):
                return 0, None
            first = int(line[indent:end])
            end += 1
        if line[end:] and line[end] != " ":
            return 0, None
        padding = leading(line[end:])
        if not line[end:].strip(" ") or padding > 4:
            padding = 1
        return end + padding, first

    def thematic(line):
        """Whether a line is a thematic break."""
        body = line.replace(" ", "")
        return len(body) >= 3 and body[0] in "-*_" and body == body[0] * len(body)

    def heading(line):
        """Whether a line starts an ATX heading."""
        end = 0
        while end < len(line) and line[end] == "#":
            end += 1
        return 1 <= end <= 6 and (end == len(line) or line[end] == " ")

    def fence_run(line):
        """A fence run and its suffix, or an empty run."""
        indent = leading(line)
        body = line[indent:]
        if indent > 3 or not body or body[0] not in "`~":
            return "", ""
        end = 0
        while end < len(body) and body[end] == body[0]:
            end += 1
        return (body[:end], body[end:]) if end >= 3 else ("", "")

    def html_end(line, *, interrupt=False):
        """HTML terminators, ("",) for blank-ended types 6/7, or ()."""
        if leading(line) > 3:
            return ()
        body = line.lstrip(" ")
        tags = ("script", "pre", "style", "textarea")
        lower = body.lower()
        for tag in tags:
            start = "<" + tag
            if lower.startswith(start) and (
                len(body) == len(start) or body[len(start)] in " >"
            ):
                return tuple("</" + name + ">" for name in tags)
        if body.startswith("<!--"):
            return ("-->",)
        if body.startswith("<?"):
            return ("?>",)
        if body.startswith("<![CDATA["):
            return ("]]>",)
        if body.startswith("<!") and (
            "A" <= body[2:3] <= "Z" or "a" <= body[2:3] <= "z"
        ):
            return (">",)
        tag_match = re.match(r"</?([A-Za-z][A-Za-z0-9-]*)(?=[ \t\f\r>]|/>|$)", body)
        if tag_match and tag_match.group(1).lower() in HTML_BLOCK_TYPE_6_TAGS:
            return ("",)
        if not interrupt and HTML_BLOCK_TYPE_7.fullmatch(line):
            return ("",)
        return ()

    def interrupts(line):
        """Whether a line can interrupt a paragraph in a missing container."""
        # Indented text continues a paragraph, even when its text resembles a
        # block start; otherwise a lazy line would wrongly end its container.
        if leading(line) > 3:
            return False
        body = line.lstrip(" ")
        run, suffix = fence_run(line)
        column, _first = list_prefix(line)
        # CommonMark's empty-item and start-at-one limits apply only when the
        # paragraph is the last open container. A missing item or quote ends
        # before a new list starts, whatever its first number or content.
        return bool(
            (run and (run[0] != "`" or "`" not in suffix))
            or heading(body)
            or thematic(body)
            or quote_prefix(line)
            or html_end(line, interrupt=True)
            or column
        )

    # Columns are relative to the parent: dropping a quote or item must also
    # drop its descendants, even when their absolute indentation still fits.
    containers = []
    boundaries = [0]
    out, fence, opened, paragraph = [], "", 0, False
    html: Tuple[str, ...] = ()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.expandtabs(4).rstrip("\r")
        matched = 0
        for index, (kind, column, empty) in enumerate(containers):
            if empty and not line.strip(" "):
                break
            width = quote_prefix(line) if kind == "quote" else column
            if kind == "item" and not line.strip(" "):
                width = min(leading(line), column)
            # An item's full content column is required: accepting partial
            # indentation would attach an outside block to the wrong item.
            elif not width or (kind == "item" and leading(line) < column):
                break
            containers[index] = (kind, column, False)
            line = line[width:]
            matched += 1
        if matched < len(containers):
            # Only paragraph text can omit a container's prefix. In particular,
            # fence content and HTML never borrow paragraph laziness.
            if paragraph and line.strip(" ") and not interrupts(line):
                out.append(raw)
                continue
            boundaries.append(len(out))
            containers = containers[:matched]
            fence, opened, html, paragraph = "", 0, (), False

        if fence:
            boundaries.append(len(out))
            run, suffix = fence_run(line)
            if (
                run
                and run[0] == fence[0]
                and len(run) >= len(fence)
                and not suffix.strip(" ")
            ):
                fence, opened = "", 0
            out.append("")
            continue
        # A blank belongs to the following block, unlike a marker end line.
        if html == ("",) and not line.strip(" "):
            html = ()
        if html:
            boundaries.append(len(out))
            # Type-1 end tags are case-insensitive HTML, unlike the literal
            # terminators of types 2 to 5; each still hides its entire end line.
            if html != ("",) and any(
                end in line.lower() if end.startswith("</") else end in line
                for end in html
            ):
                html = ()
            out.append("")
            continue

        while True:
            width = quote_prefix(line)
            if width:
                containers.append(("quote", width, False))
            else:
                width, first = list_prefix(line)
                # Thematic breaks win over item markers; otherwise spaced
                # dashes would create containers and change later indentation.
                if thematic(line.lstrip(" ")) or (
                    paragraph
                    and (first not in (None, 1) or not line[width:].strip(" "))
                ):
                    width = 0
                if not width:
                    break
                containers.append(("item", width, not line[width:].strip(" ")))
            boundaries.append(len(out))
            line = line[width:]
            paragraph = False

        html = html_end(line, interrupt=paragraph)
        if html:
            boundaries.append(len(out))
            # HTML blocks can end on their start line, so a complete comment
            # must hide that line's trailing text without consuming later prose.
            if html != ("",) and any(
                end in line.lower() if end.startswith("</") else end in line
                for end in html
            ):
                html = ()
            out.append("")
            paragraph = False
            continue
        run, suffix = fence_run(line)
        if run and (run[0] != "`" or "`" not in suffix):
            boundaries.append(len(out))
            fence, opened, paragraph = run, number, False
            out.append("")
            continue
        body = line.lstrip(" ")
        continues = bool(body) and not (
            (leading(line) <= 3 and (heading(body) or thematic(body)))
            or (not paragraph and leading(line) >= 4)
            # Setext underlines end a paragraph, including the one- and
            # two-dash forms that cannot be thematic breaks or list items.
            or (paragraph and leading(line) <= 3 and re.fullmatch(r"(?:=+|-+) *", body))
        )
        if not paragraph or not continues:
            boundaries.append(len(out))
        paragraph = continues
        out.append(raw)
    # Block precedence keeps comment markers in code from consuming prose.
    # An inline comment must close within its paragraph: block and container
    # boundaries end that scope, while lazy continuation lines stay inside it.
    boundaries.append(len(out))
    prose = []
    for index, start in enumerate(boundaries[:-1]):
        end = boundaries[index + 1]
        if start == end:
            continue
        paragraph_text = re.sub(
            r"<!--.*?-->",
            lambda match: "\n" * match.group().count("\n"),
            "\n".join(out[start:end]),
            flags=re.DOTALL,
        )
        prose.extend(paragraph_text.split("\n"))
    return prose, opened


def unfenced_lines(text):
    """The document's lines with container-aware fences, HTML blocks of types
    1 to 7 and closed inline comments blanked, numbering kept (_fence_scan)."""
    return list(_once(_fence_scan, text)[0])


def _prose_lines(text):
    """unfenced_lines with inline code spans blanked too — what a renderer
    would treat as prose, so a link written inside backticks is not a link."""
    return list(_once(_read_prose, text))


def _read_prose(text):
    """_prose_lines' answer, from the text."""
    lines = unfenced_lines(text)
    out = []
    at = 0
    # A span may wrap onto the next line, so spans are read on the paragraph
    # (code_spans), then blanked in each of its lines; numbering is kept.
    for _rel, _first, paragraph, _starts in markdown_paragraphs(
        [("", i, line) for i, line in enumerate(lines, 1)]
    ):
        count = paragraph.count("\n") + 1
        joined = "\n".join(lines[at : at + count])
        kept = blank_code_spans(joined)
        out.extend(kept.split("\n"))
        at += count
    return out


# A list marker with its text, read at the start of a line's text: a heading,
# a table row or a break is judged by the patterns below, and the marker only
# when a space or the end of the line follows it. _item_column and
# _LIST_MARKER read the same marker.
_ITEM_START = re.compile(r"(?:[-*+]|(\d{1,9})[.)])(?: |$)")
# A heading or a table row is one line, and the line after it starts a new
# paragraph; a list item keeps its continuation lines.
_ONE_LINE_BLOCK = re.compile(r"(?:#{1,6}(?:\s|$)|\|)")
# A setext underline (_SETEXT_UNDERLINE, shared with the anchor check) closes
# the text lines above it as a heading; a thematic break is a block of its own
# either way.
_THEMATIC_BREAK = re.compile(r"(?:(?:\*\s*){3,}|(?:_\s*){3,}|(?:-\s*){3,})$")
# A `>` later in a line is text, not a quote mark: the helpers below read it
# only at the start of a line's text, 0 to 3 columns past the content column
# of the container the line sits in.
_QUOTE_MARK = re.compile(r"> ?")
_LIST_MARKER = re.compile(r"([-*+]|\d{1,9}[.)])( *)")
_BACKTICK_RUN = re.compile(r"`+")
# A block starts 0 to 3 columns past its container's content column; 4 or
# more is an indented continuation, or indented code where no paragraph with
# text is open (CommonMark).
_BLOCK_INDENT = 3
# markdown_paragraphs expands each line's tabs to this stop from the line's
# own start, so the column helpers below read spaces only.
_TAB_STOP = 4


def _block_start(line, column):
    """`(text, indent, inside)` of *line*: its text without the indent, the
    indent in columns, and whether it is 0 to 3 columns past *column*, the
    content column of its innermost container, so the text may open a block."""
    text = line.lstrip(" ")
    indent = len(line) - len(text)
    return text, indent, indent - column <= _BLOCK_INDENT


def _after_quote_mark(text):
    """*text* (a line without its indent, starting `>`) without the mark and
    the one space that may follow it."""
    mark = _QUOTE_MARK.match(text)
    assert mark is not None
    return text[mark.end() :]


def _continued(line, stack):
    """`(matched, rest, column)` for *line* against *stack*, the open
    containers `(is_quote, content column)` outermost first: how many it
    continues, from the outside in and stopping at the first it does not; the
    line without the quote marks it continued; and the content column of the
    innermost list item it continued in that quote (0 if none). A blank line
    continues a list item but not a quote, and a line needs a quote's mark
    0 to 3 columns past the item column it sits in."""
    column = 0
    for index, (is_quote, content) in enumerate(stack):
        text, indent, inside = _block_start(line, column)
        if is_quote:
            if not inside or not text.startswith(">"):
                return index, line, column
            line, column = _after_quote_mark(text), 0
        elif text and indent < content:
            return index, line, column
        else:
            column = content
    return len(stack), line, column


def _item_column(line, indent):
    """The content column of the list item *line* opens: where its text starts
    after the marker, or one past the marker when five or more spaces (or
    none) follow it, as in CommonMark."""
    text = line.lstrip(" ")
    marker = _LIST_MARKER.match(text)
    assert marker is not None
    after = indent + len(marker.group(1))
    gap = len(marker.group(2))
    if gap > 4 or not text[marker.end() :].strip():
        return after + 1
    return after + gap


def markdown_paragraphs(prose):
    """Prose lines `(relpath, line number, text)` joined into paragraphs:
    `(relpath, first line, text, line start offsets)`. A code span and a
    sentence may wrap, so the scans read a paragraph, not a line. A paragraph
    is a run of plain text lines, as in CommonMark: a blank line (a fence
    blanks to one), a heading, a table row, a setext underline or a thematic
    break ends it, so the next line starts a new one; a setext underline ends
    the paragraph it closes inside the containers that paragraph sits in (a
    line outside them is lazy text, never an underline); a list item starts
    one and keeps its continuation lines; a list item holding a heading, a
    table row or a break is closed after it. The open list items and quotes
    are a stack, each with its content column, and every marker on a line
    opens one:
    the rest of the line is judged again against the new content column, so
    `- - o` opens two items and `- # H` an item holding a heading. A marker
    takes the columns up to that column and the rest keeps its own: five or
    more spaces after it leave indented code, and a line is text only if its
    own content after the markers is not empty, so an empty item holds none.
    As in CommonMark, an item interrupts a paragraph with text only if it is not
    empty and, if ordered, starts at 1 (`10.` is text of the paragraph), and
    only where the paragraph is the open tip of the containers the line
    continued. A line continues the containers it
    sits in from the outside in and closes the rest, unless it is a lazy
    continuation: plain text under a paragraph that holds text, which keeps
    every container open (a blank line, even a quoted one, ends that
    paragraph). A line opens a block only 0 to 3 columns past the content
    column of its innermost container, so a break, item or heading nested 4
    or more columns in is judged against its own item, not column 0. A line 4
    or more columns past it, where no paragraph with text is open, is indented
    code: a paragraph of its own, so a span in it pairs with nothing outside
    it, though the scans still read its text; it ends at the first line under
    4 columns past its container (a blank line does not end it). A tab counts to the next multiple of 4 columns of its
    line, and the paragraph text holds it expanded. A quote mark is dropped
    from the start of each line; a quote that opens on a line, as a quote
    under a plain line or a deeper quote, starts a paragraph."""
    out = []
    current = None  # [relpath, first, lines, offsets, kind, last line has text]
    size = 0
    stack = []  # open containers: (is_quote, content column)
    for relpath, number, line in prose:
        line = line.expandtabs(_TAB_STOP)
        if current is None or current[0] != relpath:
            stack = []
        matched, line, column = _continued(line, stack)
        full = matched == len(stack)
        adjacent = (
            current is not None
            and current[0] == relpath
            and current[1] + len(current[2]) == number
        )
        # Whether a paragraph with text is the open tip of the containers this
        # line continued: only then may a marker interrupt it (CommonMark).
        tip = adjacent and current[4] in ("text", "item") and current[5] and full
        # Every marker on the line opens a container, and what follows it is
        # judged again against the new content column: the innermost one holds
        # the heading, the break or the text.
        fresh = []
        rest = line
        quotes_only = True  # the stored line drops quote marks, not item markers
        text, indent, inside = _block_start(rest, column)
        while inside:
            if text.startswith(">"):
                fresh.append((True, 0))
                rest, column = _after_quote_mark(text), 0
                if quotes_only:
                    line = rest
            elif _ONE_LINE_BLOCK.match(text) or _THEMATIC_BREAK.fullmatch(text):
                break
            else:
                item = _ITEM_START.match(text)
                if item is None:
                    break
                marker = _LIST_MARKER.match(text)
                assert marker is not None
                empty = not text[marker.end() :].strip()
                starts_one = item.group(1) is None or int(item.group(1)) == 1
                if tip and not fresh and (empty or not starts_one):
                    break
                column = _item_column(rest, indent)
                fresh.append((False, column))
                quotes_only = False
                # The marker takes the columns up to the content column and
                # the rest of the line keeps its own: five or more spaces after
                # the marker leave the line's text indented code (CommonMark).
                rest = " " * column + text[column - indent :]
            text, indent, inside = _block_start(rest, column)
        blank = not text
        breaks = inside and _THEMATIC_BREAK.fullmatch(text) is not None
        one_line = inside and _ONE_LINE_BLOCK.match(text) is not None
        para = adjacent and current[4] in ("text", "item") and not fresh
        holds = para and current[5]
        plain = not (blank or one_line or breaks)
        underline = (
            holds
            and current[4] in ("text", "item")
            and full
            and inside
            and _SETEXT_UNDERLINE.fullmatch(text) is not None
        )
        in_code = (
            adjacent
            and current[4] == "code"
            and not fresh
            and full
            and (blank or not inside)
        )
        # Plain text under a paragraph with text is its continuation, lazy
        # when a container it sits in is not continued. A blank line leaves
        # a blank-headed paragraph that the next line may continue, but the
        # text of 4 or more columns past it is indented code.
        continues = (
            underline or in_code or (para and plain and (holds or (inside and full)))
        )
        if not continues:
            if current is not None:
                out.append((current[0], current[1], "\n".join(current[2]), current[3]))
            if not blank and not inside:
                kind = "code"
            elif one_line or breaks:
                kind = "closed"
            elif fresh and not fresh[-1][0]:
                kind = "item"
            else:
                kind = "text"
            current, size = [relpath, number, [], [], kind, False], 0
        assert current is not None
        if not continues or full:
            stack = stack[:matched] + fresh
        current[3].append(size)
        current[2].append(line)
        current[5] = not blank
        if underline:
            current[4] = "closed"
        size += len(line) + 1
    if current is not None:
        out.append((current[0], current[1], "\n".join(current[2]), current[3]))
    return out


def code_spans(text):
    """The code spans of *text* as `(start, end, width)`, *end* past the
    closing run. A span opens at a backtick run and closes at the next run of
    exactly the same length, and may hold line breaks (CommonMark); an opener
    with no such closer is literal backticks. A backslash escapes the first
    backtick of an opener only: inside a span it is literal, so `C:\\` is a
    closed span (CommonMark: backslash escapes do not work in code spans)."""
    runs = [(run.start(), run.end()) for run in _BACKTICK_RUN.finditer(text)]
    spans = []
    index = 0
    while index < len(runs):
        start, end = runs[index]
        slashes = len(text[:start]) - len(text[:start].rstrip("\\"))
        if slashes % 2:
            start += 1
        if start == end:
            index += 1
            continue
        runs[index] = (start, end)
        width = end - start
        close = None
        for j in range(index + 1, len(runs)):
            if runs[j][1] - runs[j][0] == width:
                close = j
                break
        if close is None:
            index += 1
            continue
        spans.append((start, runs[close][1], width))
        index = close + 1
    return spans


def blank_code_spans(text):
    """*text* with every code span replaced by spaces, line breaks kept, so
    offsets are unchanged (`code_spans` says what a span is)."""
    blanked = list(text)
    for start, end, _width in code_spans(text):
        for at in range(start, end):
            if blanked[at] != "\n":
                blanked[at] = " "
    return "".join(blanked)


def _heading_slug(heading):
    """GitHub's anchor for a heading: the heading as RENDERED (code spans kept
    verbatim, link markup reduced to its text, emphasis markers dropped),
    lowercased, everything but word characters, spaces and hyphens removed,
    spaces to hyphens. Leading `#`s and optional closing `#`s are markup."""
    t = re.sub(r"^#{1,6}\s*", "", heading.strip())
    t = re.sub(r"\s*#+\s*$", "", t)
    spans = []

    def keep(m):
        spans.append(m.group(2))
        return "\x00%d\x00" % (len(spans) - 1)

    t = INLINE_CODE.sub(keep, t)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = t.replace("*", "")
    t = re.sub(r"(?<!\w)_+(\S(?:.*?\S)?)_+(?!\w)", r"\1", t)
    t = re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], t)
    t = re.sub(r"[^\w\- ]", "", t.lower())
    return t.replace(" ", "-")


_LINK_DEFINITION = re.compile(
    r"^ {0,3}\[(?P<label>(?:\\[^\n]|[^\[\]\\]){1,999})\]:[ \t]*"
    r"(?:\n[ \t]*)?"
    r"(?P<destination><(?:\\[^\n]|[^<>\\\n])*>|(?!<)(?:\\[^\n]|[^\x00-\x20\x7f\\])+?)"
    r"(?:(?:[ \t]+|[ \t]*\n[ \t]*)"
    r"(?:\"(?:\\[\s\S]|[^\"\\])*\"|'(?:\\[\s\S]|[^'\\])*'|"
    r"\((?:\\[\s\S]|[^()\\])*\)))?"
    r"[ \t]*(?=\n|$)"
)


def _reference_definition_lines(lines):
    """Count the leading lines of one complete CommonMark reference definition.

    A destination and an optional title must consume their whole final line.
    Balanced bare destinations are checked separately because regular
    expressions cannot count nested parentheses.
    """
    match = _LINK_DEFINITION.match("\n".join(lines))
    if (
        match is None
        or not match.group("label").strip()
        or len(match.group("label")) > 999
    ):
        return 0
    definition = match.group()
    if re.search(r"\n[ \t]*\n", definition):
        return 0
    destination = match.group("destination")
    if not destination.startswith("<"):
        depth, escaped = 0, False
        for char in destination:
            if ord(char) <= 32 or ord(char) == 127:
                return 0
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth < 0:
                    return 0
        if depth:
            return 0
    return definition.count("\n") + 1


def _markdown_headings(lines, *, skip_frontmatter=True):
    """Yield (line, depth, text) from the shared scanner's visible Markdown lines.
    A caller that holds a body, its frontmatter already cut off, passes
    skip_frontmatter=False: a rule (`---`) that opens a body is prose."""
    start = _frontmatter_end(lines) if skip_frontmatter else 0
    body, containers = [], []
    for line in lines[start:]:
        stack, column = [], 0
        # A heading belongs to its container's content column, after every
        # quote or list marker, rather than to the document's first column.
        while True:
            marker = re.match(r"^ {0,3}(> ?|(?:[-*+]|\d{1,9}[.)])[ \t]+)", line)
            if marker is None:
                break
            quote = marker.group(1).startswith(">")
            column = 0 if quote else column + marker.end()
            stack.append((quote, column))
            line = line[marker.end() :]
        body.append(line)
        containers.append(stack)
    # GFM permits tables without outer pipes. Only a delimiter row starts a
    # table; later rows need no pipe. Escaped characters cannot delimit cells
    # or supply a delimiter's dashes, including an escaped backslash before |.
    rows = []
    for line in body:
        cells = re.sub(r"\\.", "x", line.strip()).split("|")
        has_pipe = len(cells) > 1
        if cells[0] == "":
            cells = cells[1:]
        if cells and cells[-1] == "":
            cells = cells[:-1]
        rows.append((has_pipe, cells))
    in_table, table_lines = False, set()
    table_stack = []
    for i, _line in enumerate(body):
        if in_table:
            matched, rest, column = _continued(
                lines[start + i].expandtabs(_TAB_STOP), table_stack
            )
            content, _indent, inside = _block_start(rest, column)
            in_table = (
                bool(content)
                and matched == len(table_stack)
                and not (
                    inside
                    and (
                        _ATX_HEADING_ANY.fullmatch(content)
                        or content.startswith(">")
                        or _ITEM_START.match(content)
                        or _THEMATIC_BREAK.fullmatch(content)
                    )
                )
            )
            if in_table:
                table_lines.add(i)
                continue
        has_pipe, cells = rows[i]
        delimiter = (
            has_pipe
            and bool(cells)
            and all(re.fullmatch(r"\s*:?-+:?\s*", cell) for cell in cells)
        )
        if delimiter and i and rows[i - 1][0]:
            matched, rest, column = _continued(
                lines[start + i].expandtabs(_TAB_STOP), containers[i - 1]
            )
            _content, _indent, inside = _block_start(rest, column)
            header_line = body[i - 1].expandtabs(_TAB_STOP)
            header = rows[i - 1][1]
            in_table = (
                len(header) == len(cells)
                and matched == len(containers[i - 1])
                and inside
                and len(header_line) - len(header_line.lstrip(" ")) <= _BLOCK_INDENT
            )
            if in_table:
                table_stack = containers[i - 1]
                table_lines.add(i - 1)
        if in_table:
            table_lines.add(i)
    paragraphs = {}
    # A table closes the preceding paragraph even when its rows have no
    # outer pipes; later list markers may therefore start fresh paragraphs.
    for _path, first, paragraph, _offsets in markdown_paragraphs(
        [
            ("", i, "" if i in table_lines else line)
            for i, line in enumerate(lines[start:])
        ]
    ):
        for i in range(first, first + paragraph.count("\n") + 1):
            paragraphs[i] = first
    # Where each paragraph's text starts after the definitions already passed:
    # reading them again for every later line is cubic in a long link list.
    settled = {}
    for i, line in enumerate(body):
        first = settled.get(paragraphs[i], paragraphs[i])
        while first <= i:
            if not body[first].strip():
                first += 1
                continue
            consumed = _reference_definition_lines(body[first : i + 1])
            if not consumed:
                break
            first += consumed
            # A quote or parenthesis on the next line may open a title that
            # belongs to this definition, so its end is not known yet.
            if first <= i and body[first].lstrip()[:1] not in ("'", '"', "("):
                settled[paragraphs[i]] = first
        underline = None
        if first <= i and i + 1 < len(body):
            matched, rest, column = _continued(lines[start + i + 1], containers[first])
            content, _indent, inside = _block_start(rest, column)
            # A setext underline must continue its heading's whole container.
            if (
                matched == len(containers[first])
                and inside
                and _SETEXT_UNDERLINE.fullmatch(content)
            ):
                underline = content
        m = _ATX_HEADING_ANY.fullmatch(line)
        if m:
            heading = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", m.group(1) or "")
            marker = line.lstrip(" ")
            yield start + i + 1, len(marker) - len(marker.lstrip("#")), heading
        elif (
            first <= i
            and line.strip()
            and not _ONE_LINE_BLOCK.match(line.lstrip())
            and not _THEMATIC_BREAK.fullmatch(line.lstrip())
            and not _SETEXT_UNDERLINE.fullmatch(line)
            and not _ITEM_START.match(body[first].lstrip())
            and i not in table_lines
            and underline is not None
        ):
            content = body[first : i + 1]
            for j in range(first + 1, i + 1):
                matched, rest, column = _continued(
                    lines[start + j].expandtabs(_TAB_STOP), containers[first]
                )
                text, _indent, _inside = _block_start(rest, column)
                item = _ITEM_START.match(text)
                # Noninitial ordered markers cannot interrupt a paragraph,
                # so their text belongs to the heading, including the number.
                if (
                    matched == len(containers[first])
                    and item is not None
                    and item.group(1) is not None
                    and int(item.group(1)) != 1
                ):
                    content[j - first] = rest
            # Only paragraph text can become setext: indented code and link
            # definitions remain blocks even when a dash rule follows them.
            if (
                len(content[0].expandtabs(_TAB_STOP))
                - len(content[0].expandtabs(_TAB_STOP).lstrip(" "))
                > _BLOCK_INDENT
            ):
                continue
            depth = 1 if underline.startswith("=") else 2
            yield start + first + 1, depth, " ".join(part.strip() for part in content)


def _anchors(text):
    """Every anchor a renderer would emit for `text`: ATX and setext headings
    (repeats numbered -1, -2) plus explicit `<a id=...>` / `<a name=...>`."""
    counts, anchors = {}, set()
    lines = unfenced_lines(text)
    for _line, _depth, heading in _markdown_headings(lines):
        slug = _heading_slug(heading)
        n = counts.get(slug, 0)
        counts[slug] = n + 1
        anchors.add(slug if n == 0 else "%s-%d" % (slug, n))
    # The shared prose scanner must hide HTML blocks. Prefix tag openers for
    # this anchor-only scan so they cannot open blocks, while comment openers
    # and fence/container syntax retain their original meaning.
    anchor_lines = unfenced_lines(re.sub(r"<(?!!--)", "\x00<", text))
    for line in anchor_lines[_frontmatter_end(anchor_lines) :]:
        anchors.update(_HTML_ANCHOR.findall(line))
    return anchors


def _numbered_sections(text, relpath="<document>"):
    """(section numbers, findings) for numbered headings outside fenced code."""
    found, findings = set(), []
    for lineno, line in enumerate(unfenced_lines(text), 1):
        m = _NUMBERED_HEADING.match(line)
        if m:
            if _ASCII_NUMBER.fullmatch(m.group(1)):
                found.add(int(m.group(1)))
            else:
                findings.append(
                    "%s:%d: numbered section must match [0-9]{1,4} -- use one to four ASCII digits"
                    % (relpath, lineno)
                )
    return found, findings


def _resolve_link(base, path):
    """`path` as written in a doc under directory `base` -> a root-relative path
    ('' is the root), or None when it climbs above the repository."""
    joined = path.lstrip("/") if path.startswith("/") else posixpath.join(base, path)
    resolved = posixpath.normpath(joined)
    if resolved == ".." or resolved.startswith("../"):
        return None
    return "" if resolved == "." else resolved


def _link_document(path, documents):
    """The document a link to the root-relative `path` opens: the folder's
    README.md where `path` names a folder ('' is the root) whose README.md is
    in `documents`, else `path` itself."""
    readme = posixpath.join(path, "README.md")
    return readme if path not in documents and readme in documents else path
