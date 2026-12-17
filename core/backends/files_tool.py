#!/usr/bin/env python3
"""Helper for Matriarch's `files` memory backend. Standard library only.

  files_tool.py query <dir> [filter]...        rows whose properties match, newest first
  files_tool.py get <file>                     one row: properties, sections and body
  files_tool.py new <dir> <stem> [Key=Value]...  create <dir>/<stem>.md (never overwrites)
  files_tool.py set <file> Key=Value...        update one-line properties (front matter)
  files_tool.py section <file> <Name> <textfile>  replace or add the "## <Name>" section
                                                 (multi-line properties: Statement, Progress, ...)
  files_tool.py check <dir>                    problems to show the owner (tidy): leftover
                                                 temp files older than one hour, rows with
                                                 a section name twice, unreadable rows;
                                                 never changes anything

Rows are the `*.md` files of a folder whose names do not start with `.`.
Filters: Key=Value (exact; Key=a|b for any of several), Key!=Value, Key~text
(contains, any case), Key>=YYYY-MM-DD, Key<=YYYY-MM-DD. Checkboxes are true or false.
Output is JSON; errors are {"error": ...} with exit code 1. When query skips a row
it cannot read, it prints {"warning": "row skipped", "file": ..., "reason": ...}
to stderr, one line per file, and still exits 0.
"""
from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
import time
from pathlib import Path

FRONT = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", re.S)
STEM = re.compile(r"^[\w][\w.-]*$")  # never a dot file, so never mistaken for a temp file
TEMP_PREFIX = ".tmp-"
FILTER = re.compile(r"^([A-Za-z][\w ]*?)\s*(!=|>=|<=|=|~)(.*)$")


class Fail(Exception):
    pass


def read(path: Path) -> str:
    """The file's text. A UTF-16 file (with its byte order mark, as some Windows
    editors save) is read too; every write is UTF-8, so the next write converts it."""
    if not path.is_file():
        raise Fail(f"no such file: {path}")
    try:
        data = path.read_bytes()
    except OSError as e:
        raise Fail(f"{path}: cannot read: {e.strerror or e}")
    try:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return data.decode("utf-16")
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Fail(f"{path}: not valid UTF-8")


def parse(text: str) -> tuple[dict, str]:
    m = FRONT.match(text)
    if not m:
        return {}, text
    props: dict = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            props[key.strip()] = value.strip()
    return props, m.group(2)


FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^## (.+?)\s*$")


def fence_state(line: str, state: tuple[str, int] | None) -> tuple[str, int] | None:
    """CommonMark fences: 3 or more backticks or tildes, indented at most 3 spaces.
    A fence closes only on a line of the same character, at least as long, with
    nothing else but spaces. state is None outside a fence, else (char, length)."""
    if state is None:
        m = FENCE_OPEN.match(line)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            return m.group(1)[0], len(m.group(1))
        return None
    char, length = state
    m = re.match(rf"^ {{0,3}}({re.escape(char)}{{{length},}})\s*$", line)
    return None if m else state


def spans(lines: list[str]) -> list[tuple[str, int, int]]:
    """(name, first line, end line) of each `## Name` section outside a fence.
    The heading is lines[first]; the section runs to the next heading or the end."""
    found, state = [], None
    for i, line in enumerate(lines):
        if state is None:
            m = HEADING.match(line)
            if m:
                found.append([m.group(1), i, len(lines)])
        state = fence_state(line, state)
    for a, b in zip(found, found[1:]):
        a[2] = b[1]
    return [tuple(s) for s in found]


def sections(body: str) -> dict:
    """Sections by name. When a name appears twice, the first one counts."""
    lines, out = body.splitlines(), {}
    for name, start, end in spans(lines):
        out.setdefault(name, "\n".join(lines[start + 1:end]).strip("\n"))
    return out


def duplicate_sections(body: str) -> list[str]:
    names = [s[0] for s in spans(body.splitlines())]
    return sorted({n for n in names if names.count(n) > 1})


def prepare_section_text(text: str) -> tuple[str, int, bool]:
    """Demote `## ` lines outside fences to `### ` and close a fence left open, so
    the text can never start a new section. Returns (text, demoted, closed)."""
    out, state, demoted = [], None, 0
    for line in text.splitlines():
        if state is None and (line.startswith("## ") or line == "##"):
            line, demoted = "#" + line, demoted + 1
        out.append(line)
        state = fence_state(line, state)
    if state is not None:
        out.append(state[0] * state[1])
    return "\n".join(out), demoted, state is not None


def render(props: dict, body: str) -> str:
    lines = []
    for key, value in props.items():
        if "\n" in value:
            raise Fail(f"{key} has several lines: use the section command")
        lines.append(f"{key}: {value}")
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def row_files(directory: Path) -> list[Path]:
    """The rows of a folder: `*.md` files whose names do not start with `.`."""
    return [f for f in directory.glob("*.md") if not f.name.startswith(".") and f.is_file()]


def _new_file_mode() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def write_atomic(path: Path, text: str) -> None:
    """Write to a temp file next to path, then rename it over path. The temp file is
    removed on failure, and the row keeps its permissions (mkstemp makes 0600)."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=TEMP_PREFIX, suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            mode = stat.S_IMODE(os.stat(path).st_mode)
        except FileNotFoundError:
            mode = _new_file_mode()
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    if os.name == "posix":  # make the rename durable; not possible on Windows
        try:
            dfd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass


def parse_args(args: list[str], allowed: set[str]) -> list[tuple[str, str, str]]:
    out = []
    for a in args:
        m = FILTER.match(a)
        if not m or m.group(2) not in allowed:
            raise Fail(f"bad argument {a!r}; allowed operators: {' '.join(sorted(allowed))}")
        out.append((m.group(1).strip(), m.group(2), m.group(3).strip()))
    return out


def matches(props: dict, filters: list[tuple[str, str, str]]) -> bool:
    for key, op, want in filters:
        have = props.get(key, "")
        if op == "=" and have not in want.split("|"):
            return False
        if op == "!=" and have in want.split("|"):
            return False
        if op == "~" and want.lower() not in have.lower():
            return False
        if op == ">=" and not (have and have >= want):
            return False
        if op == "<=" and not (have and have <= want):
            return False
    return True


def need_dir(directory: str) -> Path:
    d = Path(directory)
    if not d.is_dir():
        raise Fail(f"no such folder: {d} (check memory.*.path)")
    return d


def cmd_query(directory: str, *args: str) -> list:
    filters = parse_args(list(args), {"=", "!=", "~", ">=", "<="})
    rows = []
    for f in row_files(need_dir(directory)):
        try:
            props, _ = parse(read(f))
        except Fail as e:  # one bad file must not hide every other row
            warn = {"warning": "row skipped", "file": str(f), "reason": str(e)}
            print(json.dumps(warn, ensure_ascii=False), file=sys.stderr)
            continue
        if matches(props, filters):
            rows.append({"file": str(f), **props})
    rows.sort(key=lambda r: (r.get("Date", ""), r["file"]), reverse=True)
    return rows


def cmd_get(file: str) -> dict:
    props, body = parse(read(Path(file)))
    out = {"file": file, "properties": props, "sections": sections(body), "body": body}
    dups = duplicate_sections(body)
    if dups:
        out["duplicate_sections"] = dups
    return out


def cmd_new(directory: str, stem: str, *args: str) -> dict:
    if not STEM.match(stem):
        raise Fail(f"bad file name {stem!r}: letters, digits, '.', '-', '_' only, "
                   "starting with a letter, digit or '_'")
    d = Path(directory)
    if not d.is_dir():
        need_dir(str(d.parent))  # the memory folder itself must exist
        d.mkdir()
    path = d / f"{stem}.md"
    props = {k: v for k, _, v in parse_args(list(args), {"="})}
    try:
        with open(path, "x", encoding="utf-8") as fh:  # "x": fail if it exists
            fh.write(render(props, ""))
    except FileExistsError:
        raise Fail(f"exists: {path}")
    return {"file": str(path), "created": True}


def cmd_set(file: str, *args: str) -> dict:
    path = Path(file)
    props, body = parse(read(path))
    updates = parse_args(list(args), {"="})
    for key, _, value in updates:
        props[key] = value
    write_atomic(path, render(props, body))
    return {"file": file, "updated": sorted(k for k, _, _ in updates)}


def cmd_section(file: str, name: str, textfile: str) -> dict:
    if not name.strip() or "\n" in name or "\r" in name or name.startswith("#") or name != name.strip():
        raise Fail(f"bad section name {name!r}: one line, not empty, not starting with '#'")
    path = Path(file)
    props, body = parse(read(path))
    text, demoted, closed = prepare_section_text(read(Path(textfile)).strip("\n"))
    block = f"## {name}\n{text}\n\n"
    lines = body.splitlines(keepends=True)
    hit = next((s for s in spans([ln.rstrip("\r\n") for ln in lines]) if s[0] == name), None)
    if hit:
        body = "".join(lines[:hit[1]]) + block + "".join(lines[hit[2]:])
    else:
        body = body.rstrip("\n") + ("\n\n" if body.strip() else "") + block
    write_atomic(path, render(props, body))
    out = {"file": file, "section": name}
    if demoted:
        out["demoted_headings"] = demoted
    if closed:
        out["closed_fence"] = True
    return out


def cmd_check(directory: str) -> dict:
    """Problems under directory (all folders below it) for tidy to show the owner."""
    root = need_dir(directory)
    now = time.time()
    leftovers = sorted(str(f) for f in root.rglob(f"{TEMP_PREFIX}*.md")
                       if f.is_file() and now - f.stat().st_mtime > 3600)
    dups, unreadable = {}, {}
    for f in sorted(root.rglob("*.md")):
        if f.is_file() and not f.name.startswith("."):
            try:
                names = duplicate_sections(parse(read(f))[1])
            except Fail as e:
                unreadable[str(f)] = str(e)
                continue
            if names:
                dups[str(f)] = names
    return {"folder": str(root), "leftover_temp_files": leftovers, "duplicate_sections": dups,
            "unreadable_rows": unreadable}


def main(argv: list[str]) -> int:
    commands = {"query": cmd_query, "get": cmd_get, "new": cmd_new, "set": cmd_set, "section": cmd_section,
                "check": cmd_check}
    if len(argv) < 3 or argv[1] not in commands:
        print(__doc__)
        return 2
    try:
        result = commands[argv[1]](*argv[2:])
    except (Fail, TypeError) as e:  # TypeError: wrong number of arguments
        print(json.dumps({"error": str(e)}))
        return 1
    except Exception as e:  # noqa: BLE001  keep the JSON contract for anything else
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
