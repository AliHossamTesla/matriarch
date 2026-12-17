"""Structure checks for Matriarch. Run: python3 -m pytest"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402

SKILLS = build.skills()
PERSONAS = build.personas()
METHOD_FILES = (
    [s / "SKILL.md" for s in SKILLS]
    + list((ROOT / "personas").glob("*.md"))
    + list((ROOT / "core").glob("*.md"))
    + list((ROOT / "standards").glob("*.md"))
)
PUBLIC_DOCS = [ROOT / "README.md"] + list((ROOT / "docs").glob("*.md"))
ROOT_BLOCK = "Matriarch's shared files live in the plugin root (`ROOT`)"


def test_generated_files_current():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/build.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.name)
def test_skill_frontmatter(skill):
    meta, body = build.frontmatter(skill / "SKILL.md")
    assert meta["name"] == skill.name
    assert 40 < len(meta["description"]) <= 1024
    assert ROOT_BLOCK in body, "missing the 'Before you start' ROOT block"


@pytest.mark.parametrize("persona", PERSONAS, ids=lambda p: p.name)
def test_persona_frontmatter(persona):
    meta, body = build.frontmatter(persona)
    assert meta["name"] == persona.stem
    assert meta["description"]
    if persona.stem != "synthesizer":
        assert "_mandates.md" in body
        assert "Write" not in meta.get("claude-tools", []), "goldfish must be read-only"


ROOT_REF = re.compile(r"ROOT/((?:core|personas|standards|settings)/[\w.-]+\.(?:md|yaml|json))")
LENS_REF = re.compile(r"`(business|code-quality|zoom-out|comprehension|design-critic|implementation-readiness|codebase-fit|decision-fit|correctness|security|test-evidence|spec-compliance|premortem|parity|db-change|synthesizer)`")


@pytest.mark.parametrize("path", METHOD_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_references_exist(path):
    text = path.read_text(encoding="utf-8")
    for ref in ROOT_REF.findall(text):
        assert (ROOT / ref).exists(), f"{path.name} names missing file {ref}"
    for link in re.findall(r"\]\((\.{1,2}/[^)#]+)", text):
        assert (path.parent / link).resolve().exists(), f"{path.name}: broken link {link}"
    for lens in LENS_REF.findall(text):
        assert (ROOT / "personas" / f"{lens}.md").exists(), f"{path.name}: unknown lens {lens}"


FACT_PATTERNS = [
    (re.compile(r"collection://[0-9a-f]{8}-"), "a Notion collection ID"),
    (re.compile(r"notion\.(so|com)/p/[0-9a-f]{20,}"), "a Notion page URL"),
]
# Project-specific names (people, repositories) are listed one per line in
# tests/forbidden-terms.local.txt, which is git-ignored so this repository does
# not carry them.
_LOCAL = Path(__file__).with_name("forbidden-terms.local.txt")
if _LOCAL.exists():
    for term in filter(None, (l.strip() for l in _LOCAL.read_text().splitlines())):
        FACT_PATTERNS.append((re.compile(rf"\b{re.escape(term)}\b", re.I), f"the project term {term!r}"))


@pytest.mark.parametrize("path", METHOD_FILES + PUBLIC_DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_project_facts_in_method(path):
    text = path.read_text(encoding="utf-8")
    for pattern, what in FACT_PATTERNS:
        assert not pattern.search(text), f"{path.relative_to(ROOT)} contains {what}"


DEDICATION = "For Ahmed Gamal, my first manager"


@pytest.mark.parametrize("name", ["DEDICATION.md", "NOTICE", "README.md"])
def test_dedication_is_kept(name):
    """The dedication must stay in all three files (AGENTS.md rule 9)."""
    text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
    assert "Ahmed Gamal" in text, f"{name} lost the dedication to Ahmed Gamal"
    if name != "NOTICE":
        assert DEDICATION in text, f"{name} lost the dedication line"


def test_dedication_file_is_whole():
    text = " ".join((ROOT / "DEDICATION.md").read_text(encoding="utf-8").split())
    for line in (
        "put the Elephant-Goldfish paper in front of me",
        "believed in me when I was just starting out",
        "Matriarch began with your nudge",
        "Thank you, from the heart.",
    ):
        assert line in text, f"DEDICATION.md lost: {line!r}"


def test_manifests_agree():
    base = json.loads((ROOT / "plugin.json").read_text())
    for rel in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
        m = json.loads((ROOT / rel).read_text())
        assert m["name"] == base["name"] and m["version"] == base["version"], rel
    claude = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    for agent in claude["agents"]:
        assert (ROOT / agent).exists(), agent


def test_zip_layout(tmp_path):
    import zipfile

    zips = build.build_zips()
    assert len(zips) == len(SKILLS)
    names = zipfile.ZipFile(zips[0]).namelist()
    skill = zips[0].stem
    assert skill.startswith("matriarch-")
    assert f"{skill}/SKILL.md" in names
    assert f"name: {skill}" in zipfile.ZipFile(zips[0]).read(f"{skill}/SKILL.md").decode()
    for shared in build.SHARED:
        assert any(n.startswith(f"{skill}/matriarch/{shared}/") for n in names), shared
    for z in zips:
        bad = [n for n in zipfile.ZipFile(z).namelist() if "__pycache__" in n or "/." in n]
        assert not bad, bad


def test_settings_defaults_match_schema():
    import jsonschema
    import yaml
    defaults = yaml.safe_load((ROOT / "settings/defaults.yaml").read_text())
    schema = json.loads((ROOT / "settings/schema.json").read_text())
    jsonschema.validate(defaults, schema)
    lenses = set(schema["$defs"]["lenses"]["items"]["enum"])
    assert lenses == {p.stem for p in PERSONAS if p.stem != "synthesizer"}


def test_panels_used_by_skills_exist():
    import yaml
    panels = yaml.safe_load((ROOT / "settings/defaults.yaml").read_text())["project"]["review"]["panels"]
    for path in METHOD_FILES:
        for point in re.findall(r"review point `([a-z_]+)`", path.read_text(encoding="utf-8")):
            assert point in panels, f"{path.name}: unknown review point {point}"


def test_files_tool_roundtrip(tmp_path):
    tool = ROOT / "core/backends/files_tool.py"
    run = lambda *a: json.loads(subprocess.run([sys.executable, str(tool), *a], capture_output=True, text=True, check=True).stdout)
    d = tmp_path / "decisions"
    run("new", str(d), "ORD-D01", "ID=ORD-D01", "Decision=One item table", "Status=Proposed", "Area=ORD", "Date=2026-11-16")
    run("new", str(d), "ORD-D02", "ID=ORD-D02", "Decision=Cost in cents", "Status=Decided", "Area=ORD", "Date=2026-11-17")
    assert [r["ID"] for r in run("query", str(d), "Area=ORD")] == ["ORD-D02", "ORD-D01"]
    assert [r["ID"] for r in run("query", str(d), "Decision~item")] == ["ORD-D01"]
    run("set", str(d / "ORD-D01.md"), "Status=Superseded")
    assert run("get", str(d / "ORD-D01.md"))["properties"]["Status"] == "Superseded"
    dup = subprocess.run([sys.executable, str(tool), "new", str(d), "ORD-D01"], capture_output=True, text=True)
    assert dup.returncode == 1 and "exists" in dup.stdout
    assert [r["ID"] for r in run("query", str(d), "Status!=Superseded")] == ["ORD-D02"]
    assert len(run("query", str(d), "Status=Superseded|Decided")) == 2
    assert [r["ID"] for r in run("query", str(d), "Date>=2026-11-17")] == ["ORD-D02"]
    note = tmp_path / "progress.txt"
    note.write_text("ORD-API-03.data · B · round 1\nORD-API-03.logic · A · round 1\n")
    run("section", str(d / "ORD-D02.md"), "Progress", str(note))
    run("section", str(d / "ORD-D02.md"), "Progress", str(note))
    got = run("get", str(d / "ORD-D02.md"))
    assert got["sections"]["Progress"].count("ORD-API-03.data") == 1
    for bad in (["query", str(tmp_path / "missing")], ["query", str(d), "Status"], ["get", str(d / "nope.md")]):
        r = subprocess.run([sys.executable, str(tool), *bad], capture_output=True, text=True)
        assert r.returncode == 1 and "error" in r.stdout, bad


FILES_TOOL = ROOT / "core/backends/files_tool.py"


def _files(*args):
    r = subprocess.run([sys.executable, str(FILES_TOOL), *map(str, args)], capture_output=True, text=True)
    return r.returncode, json.loads(r.stdout) if r.stdout.strip() else None, r.stderr


def _files_module():
    sys.path.insert(0, str(ROOT / "core/backends"))
    import files_tool  # noqa: PLC0415
    return files_tool


def test_files_query_skips_dot_files(tmp_path):
    d = tmp_path / "tasks"
    _files("new", d, "T-01", "Status=Open", "Date=2026-12-01")
    (d / ".tmp-abc.md").write_text((d / "T-01.md").read_text())
    code, rows, _ = _files("query", d, "Status=Open")
    assert code == 0 and [Path(r["file"]).name for r in rows] == ["T-01.md"]


def test_files_new_refuses_a_dot_file(tmp_path):
    code, out, _ = _files("new", tmp_path / "tasks", ".hidden")
    assert code == 1 and "bad file name" in out["error"]


def test_files_failed_write_leaves_no_temp_file(tmp_path, monkeypatch):
    ft = _files_module()
    d = tmp_path / "tasks"
    _files("new", d, "T-01", "Status=Open")
    before = (d / "T-01.md").read_text()
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(ft.os, "replace", boom)
    with pytest.raises(OSError):
        ft.cmd_set(str(d / "T-01.md"), "Status=Done")
    assert sorted(f.name for f in d.iterdir()) == ["T-01.md"]
    assert (d / "T-01.md").read_text() == before


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_files_set_keeps_the_row_permissions(tmp_path):
    d = tmp_path / "tasks"
    _files("new", d, "T-01", "Status=Open")
    row = d / "T-01.md"
    row.chmod(0o644)
    _files("set", row, "Status=Done")
    assert row.stat().st_mode & 0o777 == 0o644
    _files("section", row, "Progress", row)  # any text file
    assert row.stat().st_mode & 0o777 == 0o644


def test_files_check_lists_old_temp_files(tmp_path):
    import os  # noqa: PLC0415
    d = tmp_path / "tasks"
    d.mkdir()
    old, new = d / ".tmp-old.md", d / ".tmp-new.md"
    old.write_text("x")
    new.write_text("x")
    os.utime(old, (0, 0))
    code, out, _ = _files("check", tmp_path)
    assert code == 0 and out["leftover_temp_files"] == [str(old)]
    assert old.exists()  # never deletes


def _section(tmp_path, row, name, text):
    f = tmp_path / "text.txt"
    f.write_text(text)
    return _files("section", row, name, f)


def _row(tmp_path):
    _files("new", tmp_path / "tasks", "T-01", "Status=Open")
    return tmp_path / "tasks" / "T-01.md"


def test_files_section_with_a_heading_line_is_replaced_whole(tmp_path):
    row = _row(tmp_path)
    code, out, _ = _section(tmp_path, row, "Progress", "line1\n## Notes inside\nline2\n")
    assert code == 0 and out["demoted_headings"] == 1
    got = _files("get", row)[1]
    assert list(got["sections"]) == ["Progress"] and "### Notes inside" in got["sections"]["Progress"]
    _section(tmp_path, row, "Progress", "replaced\n")
    got = _files("get", row)[1]
    assert got["sections"] == {"Progress": "replaced"}
    assert "line2" not in got["body"]


def test_files_section_fences(tmp_path):
    row = _row(tmp_path)
    _section(tmp_path, row, "Progress", "```\n## not a heading\n```\nafter\n")
    got = _files("get", row)[1]
    assert got["sections"] == {"Progress": "```\n## not a heading\n```\nafter"}
    code, out, _ = _section(tmp_path, row, "Notes", "````\n```\n## x\n````\n")
    assert "demoted_headings" not in out
    assert _files("get", row)[1]["sections"]["Notes"] == "````\n```\n## x\n````"


def test_files_section_closes_an_open_fence(tmp_path):
    row = _row(tmp_path)
    code, out, _ = _section(tmp_path, row, "Progress", "start\n~~~~\ncode\n")
    assert out["closed_fence"] is True
    _section(tmp_path, row, "Status", "ok\n")
    got = _files("get", row)[1]["sections"]
    assert got["Progress"].endswith("~~~~") and got["Status"] == "ok"


def test_files_duplicate_sections_use_the_first(tmp_path):
    row = _row(tmp_path)
    row.write_text(row.read_text() + "## Progress\nfirst\n\n## Progress\nsecond\n")
    got = _files("get", row)[1]
    assert got["sections"]["Progress"] == "first" and got["duplicate_sections"] == ["Progress"]
    _section(tmp_path, row, "Progress", "new\n")
    body = _files("get", row)[1]["body"]
    assert "new" in body and "first" not in body and "second" in body
    assert _files("check", tmp_path)[1]["duplicate_sections"] == {str(row): ["Progress"]}


def test_files_section_keeps_the_next_section(tmp_path):
    row = _row(tmp_path)
    _section(tmp_path, row, "Statement", "s1\n")
    _section(tmp_path, row, "Progress", "p1\n")
    _section(tmp_path, row, "Statement", "s2\n")
    assert _files("get", row)[1]["sections"] == {"Statement": "s2", "Progress": "p1"}


@pytest.mark.parametrize("name", ["A\nB", "", "# X"])
def test_files_section_refuses_bad_names(tmp_path, name):
    code, out, _ = _section(tmp_path, _row(tmp_path), name, "x\n")
    assert code == 1 and "bad section name" in out["error"]


def test_files_query_skips_an_unreadable_row(tmp_path):
    d = tmp_path / "tasks"
    _files("new", d, "T-01", "Status=Open")
    (d / "BAD.md").write_bytes(b"---\nStatus: Open\n---\n\xff bad\n")
    code, rows, err = _files("query", d, "Status=Open")
    assert code == 0 and [Path(r["file"]).name for r in rows] == ["T-01.md"]
    warn = json.loads(err.strip().splitlines()[-1])
    assert warn["warning"] == "row skipped" and warn["file"].endswith("BAD.md") and "UTF-8" in warn["reason"]
    code, out, _ = _files("get", d / "BAD.md")
    assert code == 1 and "BAD.md" in out["error"] and "not valid UTF-8" in out["error"]
    assert list(_files("check", tmp_path)[1]["unreadable_rows"]) == [str(d / "BAD.md")]


def test_files_reads_utf16_rows(tmp_path):
    d = tmp_path / "tasks"
    d.mkdir()
    (d / "W.md").write_bytes("---\nStatus: Open\n---\nbody\n".encode("utf-16"))
    code, rows, _ = _files("query", d, "Status=Open")
    assert code == 0 and len(rows) == 1
    _files("set", d / "W.md", "Status=Done")
    assert (d / "W.md").read_bytes().startswith(b"---\nStatus: Done")


@pytest.mark.skipif(sys.platform == "win32" or (hasattr(__import__("os"), "geteuid") and __import__("os").geteuid() == 0),
                    reason="POSIX permissions, not as root")
def test_files_query_skips_a_row_without_permission(tmp_path):
    d = tmp_path / "tasks"
    _files("new", d, "T-01", "Status=Open")
    _files("new", d, "T-02", "Status=Open")
    (d / "T-02.md").chmod(0)
    try:
        code, rows, err = _files("query", d, "Status=Open")
        assert code == 0 and len(rows) == 1 and "cannot read" in err
        code, out, _ = _files("get", d / "T-02.md")
        assert code == 1 and "cannot read" in out["error"]
    finally:
        (d / "T-02.md").chmod(0o644)


def test_files_tool_unexpected_errors_are_json(tmp_path, monkeypatch, capsys):
    ft = _files_module()
    def boom(*a):
        raise RuntimeError("surprise")
    monkeypatch.setitem(ft.__dict__, "cmd_get", boom)
    assert ft.main(["files_tool.py", "get", "x"]) == 1
    assert json.loads(capsys.readouterr().out) == {"error": "RuntimeError: surprise"}
    code, out, _ = _files("get", "a", "b")  # wrong number of arguments: still says so
    assert code == 1 and "argument" in out["error"]


def test_doctor_lists_unreadable_rows(tmp_path):
    mem = tmp_path / "central"
    (mem / "p" / "tasks").mkdir(parents=True)
    (mem / "p" / "tasks" / "BAD.md").write_bytes(b"\xff\xfe\x00\xd8")  # broken UTF-16
    (mem / "p" / "tasks" / "BAD2.md").write_bytes(b"ok \xff")
    user = tmp_path / "u.yaml"
    user.write_text(f"memory:\n  central: {{backend: files, path: '{mem}'}}\n")
    code, out = _tool("doctor", "--user", str(user), "--cwd", str(tmp_path))
    rows = [c for c in out["checks"] if c["check"] == "central memory rows"]
    assert rows and rows[0]["status"] == "warn" and "BAD2.md" in rows[0]["detail"]


def test_standup_settings_exist_everywhere():
    import yaml  # noqa: PLC0415
    defaults = yaml.safe_load((ROOT / "settings/defaults.yaml").read_text())
    assert defaults["user"]["name"] == "" and defaults["user"]["git_authors"] == []
    assert defaults["models"]["sessions"]["standup"] == "standard"
    schema = json.loads((ROOT / "settings/schema.json").read_text())
    for root in (schema["properties"], schema["$defs"]["project_override"]["properties"]):
        assert {"name", "git_authors"} <= set(root["user"]["properties"])
        assert "standup" in root["models"]["properties"]["sessions"]["properties"]
    html = (ROOT / "dashboard/settings.html").read_text(encoding="utf-8")
    assert "git_authors" in html and "standup" in html


def test_standup_databases_are_documented():
    memory = (ROOT / "core/memory.md").read_text()
    for needle in ["**Standups**", "**Effort**", "| Sessions | relation | → Work log",
                   "| Started | date-time |", "| Ended | date-time |", "| Hours | rollup |"]:
        assert needle in memory, needle
    setup = (ROOT / "skills/setup/SKILL.md").read_text()
    assert "standups=" in setup and "effort=" in setup and "add missing databases" in setup.lower()
    files = (ROOT / "core/backends/files.md").read_text()
    assert "standups/<YYYY-MM-DD>-<who-slug>.md" in files and "effort/<standup stem>-<n>.md" in files
    assert "UTC with `Z`" in files and "Started<=2026-12-17T23:59Z" in files


def test_files_tool_filters_utc_date_times(tmp_path):
    d = tmp_path / "worklog"
    _files("new", d, "a", "Started=2026-12-16T22:10Z")
    _files("new", d, "b", "Started=2026-12-17T08:51Z")
    _files("new", d, "c", "Started=2026-12-18T00:05Z")
    names = lambda *f: sorted(Path(r["file"]).stem for r in _files("query", d, *f)[1])
    assert names("Started>=2026-12-17T08:00Z") == ["b", "c"]
    # A date-only lower bound includes that day's timestamps.
    assert names("Started>=2026-12-17") == ["b", "c"]
    # A date-only upper bound leaves that day's timestamps out (files.md says so);
    # a full timestamp includes them.
    assert names("Started<=2026-12-17") == ["a"]
    assert names("Started<=2026-12-17T23:59Z") == ["a", "b"]


TOOL = ROOT / "core/tools/matriarch.py"
SHA_A = "a" * 64
SHA_B = "b" * 64
SUBTASK_PANEL = ["spec-compliance", "code-quality", "business", "test-evidence"]


# The tool reads ~/.matriarch/config.yaml and $MATRIARCH_CONFIG by default: keep the
# tests away from the real ones.
import os as _os  # noqa: E402
import tempfile as _tempfile  # noqa: E402

TEST_HOME = Path(_tempfile.mkdtemp(prefix="matriarch-home-"))
TEST_ENV = {k: v for k, v in _os.environ.items() if k != "MATRIARCH_CONFIG"} | {"HOME": str(TEST_HOME)}


def _tool(*args, env=None):
    r = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, env=env or TEST_ENV)
    return r.returncode, json.loads(r.stdout)


def _record(lenses=None, findings=None, point="subtask", sha=SHA_A, **extra):
    names = {l["name"]: l for l in (lenses or [])}
    full = [names.pop(n, {"name": n, "status": "completed"}) for n in SUBTASK_PANEL] if point == "subtask" else []
    return {"point": point, "target_sha256": sha, "lenses": full + list(names.values()),
            "findings": findings or [], **extra}


def _gate(tmp_path, record, *previous, extra_args=()):
    f = tmp_path / "round.json"
    f.write_text(json.dumps(record))
    args = ["gate", str(f), *extra_args]
    if "--project" not in extra_args and "--no-project" not in extra_args:
        args.append("--no-project")
    for i, rec in enumerate(previous):
        pf = tmp_path / f"prev{i}.json"
        pf.write_text(json.dumps(rec))
        args += ["--previous", str(pf)]
    return _tool(*args)


WAIVER = {"owner": "o", "reason": "r", "decision": "ORD-D01", "review_by": "2026-12-01"}


@pytest.mark.parametrize("lenses,findings,expected", [
    ([{"name": "business", "status": "not_run", "reason": "timeout"}], [], "INCOMPLETE"),
    ([], [{"id": "F1", "severity": "Nit", "resolution": "open"}], "INCOMPLETE"),
    ([], [{"id": "F1", "severity": "Blocker", "resolution": "open"}], "FAIL"),
    ([], [{"id": "F1", "severity": "Blocker", "resolution": "waived", **WAIVER}], "PASS_WITH_WAIVERS"),
    ([], [{"id": "F1", "severity": "Major", "resolution": "action", "owner": "o", "where": "X.edge"}], "PASS_WITH_ACTIONS"),
    ([], [{"id": "F1", "severity": "Blocker", "resolution": "fixed"}, {"id": "F2", "severity": "Nit", "resolution": "declined"}], "PASS"),
    ([{"name": "business", "status": "skipped", "reason": "no business logic", "owner": "o"}], [], "PASS_WITH_WAIVERS"),
])
def test_gate(tmp_path, lenses, findings, expected):
    code, out = _gate(tmp_path, _record(lenses, findings))
    assert out["gate"] == expected, out


def test_gate_requires_the_whole_panel(tmp_path):
    record = {"point": "pr", "target_sha256": SHA_A, "lenses": [{"name": "comprehension", "status": "completed"}], "findings": []}
    code, out = _gate(tmp_path, record)
    assert out["gate"] == "INCOMPLETE" and code == 1
    assert "spec-compliance" in out["reasons"][0]


def test_gate_adds_sensitive_panel(tmp_path):
    code, out = _gate(tmp_path, _record(sensitive=True))
    assert out["gate"] == "INCOMPLETE" and "security" in out["expected_lenses"]
    code, out = _gate(tmp_path, _record([{"name": "correctness", "status": "completed"},
                                         {"name": "security", "status": "completed"}], sensitive=True))
    assert out["gate"] == "PASS" and code == 0


@pytest.mark.parametrize("flag,lens", [("port", "parity"), ("database", "db-change")])
def test_gate_adds_port_and_database_panels(tmp_path, flag, lens):
    code, out = _gate(tmp_path, _record(**{flag: True}))
    assert out["gate"] == "INCOMPLETE" and lens in out["expected_lenses"]
    code, out = _gate(tmp_path, _record([{"name": lens, "status": "completed"}], **{flag: True}))
    assert out["gate"] == "PASS" and code == 0
    code, out = _gate(tmp_path, _record())
    assert lens not in out["expected_lenses"]


def test_port_panel_reaches_the_spec_and_database_does_not(tmp_path):
    spec = lambda **flags: {"point": "spec", "target_sha256": SHA_A, "findings": [],
                            "lenses": [{"name": "x", "status": "completed"}], **flags}
    code, out = _gate(tmp_path, spec(port=True))
    assert "parity" in out["expected_lenses"]
    code, out = _gate(tmp_path, spec(database=True))
    assert "db-change" not in out["expected_lenses"]


def test_port_is_set_once_per_task(tmp_path):
    parity = [{"name": "parity", "status": "completed"}]
    code, out = _gate(tmp_path, _record(parity, port=True, round=2), _record(port=False, round=1))
    assert code == 2 and "once per task" in out["error"]
    code, out = _gate(tmp_path, _record(parity, port=True, round=2), _record(parity, port=True, round=1))
    assert code == 0 and out["gate"] == "PASS"


def test_gate_uses_mode_panels(tmp_path):
    rec = {"point": "subtask", "mode": "quick", "target_sha256": SHA_A, "findings": [],
           "lenses": [{"name": "spec-compliance", "status": "completed"}, {"name": "test-evidence", "status": "completed"}]}
    code, out = _gate(tmp_path, rec)
    assert out["gate"] == "PASS" and out["move_on"] and code == 0


def test_streak_counts_rounds_on_the_same_version(tmp_path):
    spec = lambda sha, n=1: {"point": "spec", "target_sha256": sha, "findings": [], "round": n,
                        "lenses": [{"name": n, "status": "completed"} for n in
                                   ["comprehension", "zoom-out", "business", "decision-fit", "design-critic", "implementation-readiness"]]}
    code, out = _gate(tmp_path, spec(SHA_A))
    assert out["streak"] == 1 and out["needed"] == 2 and not out["move_on"] and code == 1
    code, out = _gate(tmp_path, spec(SHA_A, 2), spec(SHA_A, 1))
    assert out["streak"] == 2 and out["move_on"] and code == 0
    code, out = _gate(tmp_path, spec(SHA_B, 2), spec(SHA_A, 1))
    assert out["streak"] == 1 and not out["move_on"]


SPEC_PANEL = ["comprehension", "zoom-out", "business", "decision-fit", "design-critic", "implementation-readiness"]


def _spec(n=None, **extra):
    rec = {"point": "spec", "target_sha256": SHA_A, "findings": [],
           "lenses": [{"name": l, "status": "completed"} for l in SPEC_PANEL], **extra}
    if n is not None:
        rec["round"] = n
    return rec


def _gate_files(tmp_path, current, *previous, extra=()):
    args = ["gate", str(current), "--no-project", *extra]
    for p in previous:
        args += ["--previous", str(p)]
    return _tool(*args)


def _save(tmp_path, name, rec):
    f = tmp_path / name
    f.write_text(json.dumps(rec))
    return f


def test_gate_refuses_the_same_file_twice(tmp_path):
    r = _save(tmp_path, "r.json", _spec(1))
    code, out = _gate_files(tmp_path, r, r, r)
    assert code == 2 and "passed twice" in out["error"]


@pytest.mark.parametrize("field, value", [("point", "idea"), ("mode", "quick"), ("sensitive", True), ("database", True)])
def test_gate_refuses_a_series_with_other_inputs(tmp_path, field, value):
    code, out = _gate(tmp_path, _spec(2), _spec(1, **{field: value}))
    assert code == 2 and f"same {field}" in out["error"], out


def test_gate_applies_defaults_when_comparing_a_series(tmp_path):
    code, out = _gate(tmp_path, _spec(2, mode="standard"), _spec(1))
    assert code == 0 and out["streak"] == 2


@pytest.mark.parametrize("current, previous", [(None, [None]), (2, [None]), (None, [1])])
def test_gate_series_needs_round_numbers(tmp_path, current, previous):
    code, out = _gate(tmp_path, _spec(current), *[_spec(n) for n in previous])
    assert code == 2 and "need 'round'" in out["error"]


def test_gate_single_round_needs_no_number(tmp_path):
    code, out = _gate(tmp_path, _spec())
    assert code == 1 and out["streak"] == 1 and out["series"]["target"] == "not given"


def test_gate_series_must_be_consecutive(tmp_path):
    code, out = _gate(tmp_path, _spec(3), _spec(1))
    assert code == 2 and "round 2 is missing between 1 and 3" in out["error"]
    code, out = _gate(tmp_path, _spec(1), _spec(2))
    assert code == 2 and "in order" in out["error"]


def test_gate_accepts_identical_records_as_two_rounds(tmp_path):
    code, out = _gate(tmp_path, _spec(2), _spec(1))
    assert code == 0 and out["streak"] == 2 and out["move_on"]
    assert out["series"]["rounds"] == [1, 2] and "round" in out["series"]["checked"]


def test_gate_target_check(tmp_path):
    import hashlib  # noqa: PLC0415
    target = tmp_path / "spec.md"
    target.write_text("the spec\n")
    rec = _spec(target_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    code, out = _gate(tmp_path, rec, extra_args=("--target", str(target)))
    assert out["series"]["target"] == "checked"
    target.write_text("changed\n")
    code, out = _gate(tmp_path, rec, extra_args=("--target", str(target)))
    assert code == 2 and "not about this file" in out["error"]


def test_fixed_round_is_not_clean(tmp_path):
    code, out = _gate(tmp_path, _record(findings=[{"id": "F1", "severity": "Blocker", "resolution": "fixed"}]))
    assert out["gate"] == "PASS" and out["clean"] is False and not out["move_on"]


@pytest.mark.parametrize("record", [
    [],
    {"point": "subtask", "target_sha256": SHA_A, "lenses": [{"status": "completed"}], "findings": []},
    {"point": "subtask", "target_sha256": "abc", "lenses": [{"name": "x", "status": "completed"}], "findings": []},
    {"point": "nope", "target_sha256": SHA_A, "lenses": [{"name": "x", "status": "completed"}], "findings": []},
    {"point": "subtask", "target_sha256": SHA_A, "lenses": [{"name": "x", "status": "completed"}], "findings": ["F1"]},
    {"point": "subtask", "target_sha256": SHA_A, "lenses": [{"name": "x", "status": "completed"}],
     "findings": [{"id": "F1", "severity": "Major", "resolution": "declined"}]},
    {"point": "subtask", "target_sha256": SHA_A, "lenses": [{"name": "x", "status": "completed"}],
     "findings": [{"id": "F1", "severity": "Major", "resolution": "waived", "owner": "o", "reason": "r"}]},
    {"point": "subtask", "target_sha256": SHA_A, "lenses": [{"name": "x", "status": "completed"}],
     "findings": [{"id": "F1", "severity": "Blocker", "resolution": "action", "owner": "o", "where": "x"}]},
    {"point": "subtask", "target_sha256": SHA_A, "lenses": [{"name": "x", "status": "completed"}], "findings": [],
     "port": "false"},
])
def test_gate_bad_input_is_an_error(tmp_path, record):
    code, out = _gate(tmp_path, record)
    assert code == 2 and "error" in out, out


def test_scan_and_export(tmp_path):
    clean = tmp_path / "clean.md"
    clean.write_text("Use the user's email from settings; contact dev@example.com.\n")
    dirty = tmp_path / "dirty.md"
    dirty.write_text('db_password = "S3cretValue!"\nurl: postgres://app:hunter22@db:5432/x\n')
    assert _tool("scan", str(clean))[0] == 0
    code, out = _tool("scan", str(dirty))
    assert code == 1 and {h["kind"] for h in out["hits"]} >= {"secret assignment", "credential in URL"}
    assert "hunter22" not in json.dumps(out)
    proj = tmp_path / "p.yaml"
    proj.write_text("project:\n  confidentiality:\n    level: confidential\n    external_review: ask\n    store_code_in_memory: false\n")
    assert _tool("export", "--to", "external", "--project", str(proj), str(clean))[0] == 1
    assert _tool("export", "--to", "external", "--approved-by", "owner", "--project", str(proj), str(clean))[0] == 0
    assert _tool("export", "--to", "memory", "--project", str(proj), str(clean))[0] == 1
    assert _tool("export", "--to", "external", "--approved-by", "owner", "--project", str(proj), str(dirty))[0] == 1


# Realistic tokens are built by concatenation so push protection does not block the repository.
_SECRET_LINES = {
    "GitHub token": "token " + "ghp_" + "A1b2" * 9,
    "GitHub fine-grained token": "github_" + "pat_" + "11ABCDEFG0123456789_" + "abcdefghijklmnopqrstuvwxyzABCDEFGHIJ",
    "GitLab token": "glpat" + "-" + "Ab1" * 8,
    "Google API key": "AI" + "za" + "SyA1234567890abcdefghijklmnopqrstuv",
    "Anthropic key": "sk-" + "ant-" + "api03-" + "Ab1x" * 6,
    "OpenAI project key": "sk-" + "proj-" + "Ab1x" * 6,
    "bare sk- key": "sk-" + "Ab1x" * 8,
    "Stripe key": "sk_" + "live_" + "Ab1x" * 6,
    "npm token": "npm_" + "Ab1x" * 9,
    "Bearer token": "Authorization: Bearer " + "abcdefghijklmnopqrstuvwxyz123456",
    "issue: token": "token: github_" + "pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyzABCDEFGHIJ",
    "issue: key": "key: AI" + "zaSyA1234567890abcdefghijklmnopqrstu",
    "JSON api_key": '{"api_key": "abcd1234efgh5678ijkl"}',
    "JSON password": '"password": "hunter2hunter2"',
    "JSON token": '"token": "' + "Zq3" * 8 + '"',
    "hex key": "key: " + "0123456789abcdef" * 4,
}
_CLEAN_LINES = [
    "primary key: id",
    "token: <your token>",
    "key: ${API_KEY}",
    "key: user_id_2024_primary_lookup",
    "uses sk-learn-compatible-estimator-design",
    "target_sha256: " + "a" * 64,
    "commit: " + "0123456789abcdef0123456789abcdef01234567",
]


@pytest.mark.parametrize("name", list(_SECRET_LINES))
def test_scan_finds_secret_formats(tmp_path, name):
    f = tmp_path / "s.txt"
    f.write_text(_SECRET_LINES[name] + "\n")
    code, out = _tool("scan", str(f))
    assert code == 1 and out["hits"], name


@pytest.mark.parametrize("line", _CLEAN_LINES)
def test_scan_leaves_ordinary_lines_alone(tmp_path, line):
    f = tmp_path / "s.txt"
    f.write_text(line + "\n")
    code, out = _tool("scan", str(f))
    assert code == 0, out


@pytest.mark.parametrize("line, flagged", [
    ("Date: 2026-12-17 10:00:00", False),
    ("order total 1234567890123", False),
    ("range 2026-01-01 - 2026-12-31", False),
    ("at 2026-12-17T10:00:00Z", False),
    ("years 2026-2027", False),
    ("call +20 100 123 4567", True),
    ("call +1-415-555-0100", True),
    ("call (415) 555-0100", True),
    ("call 01012345678", True),
    ("call 010 1234 5678", True),
    ("2026-12-17 call +20 100 123 4567", True),
])
def test_scan_phone_numbers(tmp_path, line, flagged):
    f = tmp_path / "s.txt"
    f.write_text(line + "\n")
    code, out = _tool("scan", str(f))
    kinds = {h["kind"] for h in out["hits"]}
    assert ("phone number" in kinds) == flagged, out


def test_config_rejects_overlapping_memory_paths(tmp_path):
    central = tmp_path / "central"
    (central / "me").mkdir(parents=True)
    user = tmp_path / "u.yaml"
    user.write_text(f"memory:\n  central: {{backend: files, path: '{central}'}}\n  personal: {{backend: files, path: '{central / 'me'}'}}\n")
    code, out = _tool("config", "--user", str(user))
    assert code == 1 and any("contain each other" in e for e in out["errors"])
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    user.write_text(f"memory:\n  personal: {{backend: files, path: '{repo / 'notes'}'}}\n")
    code, out = _tool("config", "--user", str(user))
    assert code == 1 and any("git repository" in e for e in out["errors"])


def test_config_defaults_valid():
    code, out = _tool("config")
    assert code == 0 and out["ok"], out["errors"]


@pytest.mark.parametrize("text,needle", [
    ("project:\n  bogus: 1\n", "unknown key"),
    ("project:\n  review:\n    panels:\n      sensitive: [correctness]\n", "security"),
    ("project:\n  confidentiality:\n    level: confidential\n", "confidential"),
    ("project:\n  merge_method: squash\n", "merge-commit or rebase"),
    ("user:\n  language: en\n", "not a project key"),
])
def test_config_rejects(tmp_path, text, needle):
    f = tmp_path / "project.yaml"
    f.write_text(text)
    code, out = _tool("config", "--project", str(f))
    assert code == 1 and any(needle in e for e in out["errors"]), out["errors"]


@pytest.mark.parametrize("layer,text,needle", [
    ("--project", "project:\n  review:\n    modes:\n      quick:\n        panels:\n          sensitive: [correctness]\n", "sensitive panel must include security"),
    ("--project", "project:\n  review:\n    modes:\n      critical:\n        clean_rounds_needed: {code: 5}\n", "at most max_rounds"),
    ("--project", "project:\n  review:\n    clean_rounds_needed: {spec: 0}\n", "at least 1"),
    ("--user", "models:\n  lenses:\n    strong: []\n", "security, spec-compliance"),
    ("--user", "models:\n  advisor:\n    tier: fast\n", "advisor tier"),
])
def test_config_rejects_weakening(tmp_path, layer, text, needle):
    f = tmp_path / "s.yaml"
    f.write_text(text)
    code, out = _tool("config", layer, str(f))
    assert code == 1 and any(needle in e for e in out["errors"]), out["errors"]


def _git_repo(path, remote):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
    return path


def test_which_picks_the_project_by_folder_then_remote(tmp_path):
    work = _git_repo(tmp_path / "work" / "billing", "git@gitlab.example.test:corp/billing-api.git")
    side = _git_repo(tmp_path / "side", "https://github.com/me/side-app.git")
    other = _git_repo(tmp_path / "other", "https://github.com/me/unrelated.git")
    user = tmp_path / "u.yaml"
    user.write_text(
        "projects:\n"
        f"  Billing:\n    match: {{path: ['{tmp_path / 'work'}']}}\n"
        "    memory: {central: {backend: files, path: '" + str(tmp_path / "billing-memory") + "'}}\n"
        "  Side:\n    match: {repo: ['me/side-app*']}\n"
        "    user: {language: en}\n"
    )
    code, out = _tool("which", "--user", str(user), "--cwd", str(work))
    assert code == 0 and out["project"] == "Billing" and out["how"].startswith("path")
    code, out = _tool("which", "--user", str(user), "--cwd", str(side))
    assert code == 0 and out["project"] == "Side" and out["remote"] == "github.com/me/side-app"
    code, out = _tool("which", "--user", str(user), "--cwd", str(other))
    assert code == 1 and out["project"] is None
    code, out = _tool("config", "--user", str(user), "--cwd", str(work))
    assert out["project_match"]["project"] == "Billing"
    assert out["effective"]["memory"]["central"]["backend"] == "files"
    code, out = _tool("config", "--user", str(user), "--cwd", str(side))
    assert out["effective"]["memory"]["central"]["backend"] == "notion"


def _home_env(tmp_path, user_text=None):
    home = tmp_path / "home"
    (home / ".matriarch").mkdir(parents=True)
    if user_text is not None:
        (home / ".matriarch" / "config.yaml").write_text(user_text)
    return {k: v for k, v in TEST_ENV.items()} | {"HOME": str(home)}


def test_which_reads_the_default_user_file(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    env = _home_env(tmp_path, f"projects:\n  W:\n    match: {{path: ['{work}']}}\n")
    code, out = _tool("which", "--cwd", str(work), env=env)
    assert code == 0 and out["project"] == "W"
    code, out = _tool("which", "--no-user", "--cwd", str(work), env=env)
    assert code == 1 and out["project"] is None
    other = tmp_path / "other.yaml"
    other.write_text(f"projects:\n  O:\n    match: {{path: ['{work}']}}\n")
    code, out = _tool("which", "--cwd", str(work), env=env | {"MATRIARCH_CONFIG": str(other)})
    assert code == 0 and out["project"] == "O"


def test_export_needs_the_project_layer(tmp_path):
    f = tmp_path / "clean.md"
    f.write_text("nothing secret\n")
    hub = tmp_path / "hub.yaml"
    hub.write_text("project:\n  confidentiality:\n    external_review: deny\n")
    code, out = _tool("export", "--to", "external", str(f))
    assert code == 2 and "--project" in out["error"]
    code, out = _tool("export", "--to", "external", "--project", str(hub), str(f))
    assert code == 1 and any("deny" in r for r in out["reasons"])
    assert out["settings"]["layers"] == ["defaults", "project:hub.yaml"]


def test_gate_needs_the_project_layer_and_says_what_it_used(tmp_path):
    rec = tmp_path / "round.json"
    rec.write_text(json.dumps(_record()))
    code, out = _tool("gate", str(rec))
    assert code == 2 and "gate needs --project" in out["error"]
    env = _home_env(tmp_path, "user: {language: en}\n")
    code, out = _tool("gate", str(rec), "--no-project", env=env)
    assert code == 0 and out["settings"]["layers"] == ["defaults", "user:~/.matriarch/config.yaml"]
    assert len(out["settings"]["sha256"]) == 64
    assert str(tmp_path / "home") not in json.dumps(out)


def test_gate_refuses_a_record_written_with_other_settings(tmp_path):
    code, out = _gate(tmp_path, _record())
    good = out["settings"]["sha256"]
    code, out = _gate(tmp_path, _record(settings_sha256=good))
    assert code == 0
    code, out = _gate(tmp_path, _record(settings_sha256="b" * 64))
    assert code == 2 and "settings" in out["error"]


def test_docs_call_gate_and_export_with_a_project_layer():
    """Every documented gate or export call names --project or --no-project."""
    bad = []
    for path in [*(ROOT / "core").rglob("*.md"), *(ROOT / "skills").rglob("SKILL.md")]:
        text = path.read_text()
        for m in re.finditer(r"matriarch\.py (gate|export)\b", text):
            call = re.split(r"```|\n\n|`", text[m.start():m.start() + 400], maxsplit=1)[0]
            if "--project" not in call and "--no-project" not in call:
                bad.append(f"{path.relative_to(ROOT)}: {call[:80]!r}")
    assert not bad, bad


def test_which_and_config_agree_on_a_string_match_path(tmp_path):
    user = tmp_path / "u.yaml"
    user.write_text(f"projects:\n  shop:\n    match:\n      path: {tmp_path}\n")
    code_w, out_w = _tool("which", "--user", str(user), "--cwd", str(tmp_path))
    code_c, out_c = _tool("config", "--user", str(user), "--cwd", str(tmp_path))
    msg = f"user.projects.shop.match.path: must be an array, for example path: [{tmp_path}]"
    assert code_w == 2 and msg in out_w["error"]
    assert code_c == 1 and msg in out_c["errors"]


def test_type_errors_use_the_right_article(tmp_path):
    user = tmp_path / "u.yaml"
    user.write_text("projects: [a]\n")
    code, out = _tool("config", "--user", str(user))
    assert code == 1 and "user.projects: must be an object" in out["errors"]


@pytest.mark.parametrize("url, expected", [
    ("ssh://git@github.com:22/acme/shop.git", "github.com/acme/shop"),
    ("git@github.com:Acme/Shop.git", "github.com/acme/shop"),
    ("https://github.com/acme/shop/", "github.com/acme/shop"),
    ("https://user:tok@github.com/acme/shop.git", "github.com/acme/shop"),
    ("ssh://git@host:2222/o/n.git", "host/o/n"),
    ("git@gitlab.com:group/sub/name.git", "gitlab.com/group/sub/name"),
    ("git@github.com:/o/n.git", "github.com/o/n"),
    ("https://github.com/o/n.git/", "github.com/o/n"),
    ("/srv/Git/Shop.git", "/srv/Git/Shop"),
    ("file:///srv/Git/Shop.git/", "/srv/Git/Shop"),
])
def test_normalize_remote(url, expected):
    sys.path.insert(0, str(ROOT / "core/tools"))
    import matriarch  # noqa: PLC0415
    got = matriarch.normalize_remote(url)
    assert got == expected
    assert "tok" not in got and "user" not in got


def test_which_ignores_case_in_repo_patterns(tmp_path):
    repo = _git_repo(tmp_path / "shop", "https://github.com/acme/shop.git")
    user = tmp_path / "u.yaml"
    user.write_text("projects:\n  Shop:\n    match: {repo: ['Acme/Shop']}\n")
    code, out = _tool("which", "--user", str(user), "--cwd", str(repo))
    assert code == 0 and out["project"] == "Shop" and out["remote"] == "github.com/acme/shop"


def test_dashboard_invariants_match_the_tool():
    """The dashboard checks the same invariants as matriarch.py config."""
    sys.path.insert(0, str(ROOT / "core/tools"))
    import matriarch  # noqa: PLC0415

    template = (ROOT / "dashboard/template.html").read_text(encoding="utf-8")
    js = set(re.findall(r'^\s*\["([^"]+)", \(s\) =>', template, re.M))
    py = {text for text, _ in matriarch.INVARIANTS}
    assert js == py, {"only in dashboard": js - py, "only in tool": py - js}


def test_dashboard_has_the_current_settings():
    html = (ROOT / "dashboard/settings.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1))
    import yaml
    assert data["defaults"] == yaml.safe_load((ROOT / "settings/defaults.yaml").read_text())
    assert data["docs"]["project.review.mode"].startswith("Default review mode")


def test_doctor_reports_checks(tmp_path):
    code, out = _tool("doctor", "--cwd", str(tmp_path))
    names = {c["check"] for c in out["checks"]}
    assert {"python", "pyyaml", "git", "settings valid", "project here", "repository"} <= names
    assert all(c["status"] in ("ok", "info", "warn", "fail") for c in out["checks"])


def test_doctor_explicit_missing_user_file_fails(tmp_path):
    code, out = _tool("doctor", "--cwd", str(tmp_path), "--user", str(tmp_path / "nope.yaml"))
    assert code == 1
    assert any(c["check"] == "user settings" and c["status"] == "fail" for c in out["checks"])


def test_doctor_marks_notion_memory_as_not_checked(tmp_path):
    code, out = _tool("doctor", "--cwd", str(tmp_path))
    notion = [c for c in out["checks"] if c["check"].endswith("memory")]
    assert notion and all(c["status"] == "info" for c in notion)


def test_config_malformed_yaml_is_an_input_error(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("user: [unclosed\n")
    code, out = _tool("config", "--user", str(bad))
    assert code == 2


def test_config_outputs_raw_layers(tmp_path):
    u = tmp_path / "u.yaml"
    u.write_text("user:\n  language: ar\n")
    code, out = _tool("config", "--user", str(u), "--cwd", str(tmp_path))
    assert code == 0 and out["layers"]["user"] == {"user": {"language": "ar"}}


def test_project_override_to_files_may_inherit_its_path(tmp_path):
    mem = tmp_path / "central"; mem.mkdir()
    work = tmp_path / "work"; work.mkdir()
    u = tmp_path / "u.yaml"
    u.write_text(f"memory:\n  central:\n    backend: files\n    path: {mem}\n"
                 f"projects:\n  side:\n    match:\n      path: [{work}]\n"
                 f"    memory:\n      central:\n        backend: files\n")
    code, out = _tool("config", "--user", str(u), "--cwd", str(work))
    assert code == 0, out["errors"]
    assert out["project_match"]["project"] == "side"
    assert out["effective"]["memory"]["central"]["path"] == str(mem)


def test_config_bad_inputs_are_reported_not_crashes(tmp_path):
    cases = {
        "bytes.yaml": b"user:\n  language: \xff\xfe en\n",
        "tilde.yaml": b"projects:\n  w:\n    match:\n      path: ['~nosuchuser-matriarch/work']\n",
    }
    for name, raw in cases.items():
        f = tmp_path / name
        f.write_bytes(raw)
        code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
        expected = 1 if name == "tilde.yaml" else 2  # a path error, not unreadable input
        assert code == expected, (name, out)
        code, out = _tool("doctor", "--user", str(f), "--cwd", str(tmp_path))
        assert code == 1 and any(c["status"] == "fail" for c in out["checks"]), (name, out)


def test_config_wrong_types_keep_schema_errors(tmp_path):
    for text in ("projects: [a, b]\n", "projects:\n  w:\n    match:\n      path: 5\n",
                 "user:\n  language: 2024-01-01\n"):
        f = tmp_path / "u.yaml"
        f.write_text(text)
        code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
        assert code == 1 and out["errors"], (text, out)
        code, out = _tool("doctor", "--user", str(f), "--cwd", str(tmp_path))
        assert any(c["check"] == "settings valid" and c["status"] == "fail" for c in out["checks"]), out


def test_config_more_bad_inputs(tmp_path):
    f = tmp_path / "u.yaml"
    f.write_text("user: &a {x: *a}\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 2 and "error" in out
    f.write_text("projects:\n  1: {}\n  b: {}\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1 and any("keys must be text" in e for e in out["errors"])
    f.write_text('schedule:\n  tidy:\n    reset: "Fri 18:00\\n"\n')
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1


def test_doctor_reports_unreadable_settings(tmp_path):
    d = tmp_path / "dir.yaml"
    d.mkdir()
    code, out = _tool("doctor", "--user", str(tmp_path / "missing.yaml"), "--project", str(d), "--cwd", str(tmp_path))
    assert code == 1 and out["checks"]


def test_unusable_memory_path_is_an_error_not_a_crash(tmp_path):
    f = tmp_path / "u.yaml"
    f.write_text("memory:\n  central:\n    backend: files\n    path: '~nosuchuser-matriarch/mem'\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1 and any("cannot be used" in e for e in out["errors"])
    f.write_text(f.read_text() + "models:\n  floor_for_strong_lenses: fast\n")
    code, out = _tool("doctor", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1 and out["checks"]


def test_which_same_folder_twice_is_not_ambiguous(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    import matriarch  # noqa: PLC0415
    projects = {"A": {"match": {"path": [str(work), str(work) + "/"]}}}
    assert matriarch.which(projects, work)["project"] == "A"


def test_which_rejects_relative_match_paths(tmp_path):
    import matriarch  # noqa: PLC0415
    with pytest.raises(matriarch.InputError):
        matriarch.which({"A": {"match": {"path": ["work"]}}}, tmp_path)


def test_config_date_in_a_list_is_a_schema_error(tmp_path):
    f = tmp_path / "u.yaml"
    f.write_text("models:\n  lenses:\n    fast: [2024-01-01]\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1 and any("fast[0]" in e for e in out["errors"])


def test_claude_ai_zips_use_only_accepted_frontmatter_keys():
    import zipfile
    allowed = {"name", "description", "license", "allowed-tools", "metadata", "compatibility"}
    for z in build.build_zips():
        text = zipfile.ZipFile(z).read(f"{z.stem}/SKILL.md").decode()
        head = re.match(r"^---\n(.*?)\n---\n", text, re.S).group(1)
        keys = set(re.findall(r"^([A-Za-z][\w-]*):", head, re.M))
        assert keys <= allowed, (z.name, keys - allowed)
        desc = re.search(r"^description: (.*)$", head, re.M).group(1)
        assert "<" not in desc and ">" not in desc, z.name


def test_model_tiers_must_keep_their_order(tmp_path):
    f = tmp_path / "u.yaml"
    f.write_text("models:\n  tiers:\n    claude-code: {strong: sonnet, standard: opus, fast: haiku}\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1 and any("strong must be at least as strong" in e for e in out["errors"])
    f.write_text("models:\n  tiers:\n    claude-code: {strong: claude-opus-4, standard: claude-opus-4, fast: haiku}\n"
                 "    codex: {strong: my-big, standard: my-small, fast: ''}\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 0, out["errors"]
    f.write_text("models:\n  order: [my-big, my-small]\n  tiers:\n    codex: {strong: my-small, standard: my-big, fast: ''}\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1


def test_status_lines_name_the_current_minor_version():
    version = json.loads((ROOT / "plugin.json").read_text())["version"]
    mm = ".".join(version.split(".")[:2])
    assert f"**Status: v{mm}," in (ROOT / "README.md").read_text(), "update the README status line"
    assert f"**Status:** v{mm}" in (ROOT / "docs/design.md").read_text(), "update the docs/design.md status line"


def test_versions_agree_and_changelog_names_the_current_one():
    version = json.loads((ROOT / "plugin.json").read_text())["version"]
    py = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    assert py == version
    first = re.search(r"^## (\S+)", (ROOT / "CHANGELOG.md").read_text(), re.M).group(1)
    assert first == version, "add a CHANGELOG.md entry for the new version"
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert market["plugins"][0]["version"] == version


def test_model_rank_prefers_the_longest_matching_name(tmp_path):
    f = tmp_path / "u.yaml"
    f.write_text("models:\n  order: [gpt-5, gpt-5-mini]\n  tiers:\n    codex: {strong: gpt-5-mini, standard: gpt-5, fast: ''}\n")
    code, out = _tool("config", "--user", str(f), "--cwd", str(tmp_path))
    assert code == 1 and any("strong must be at least as strong" in e for e in out["errors"])
