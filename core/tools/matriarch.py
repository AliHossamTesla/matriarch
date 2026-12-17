#!/usr/bin/env python3
"""Deterministic checks for Matriarch. Agents run this instead of judging by hand.

  matriarch.py gate <round.json> (--project F | --no-project) [--previous <earlier round.json>]...
                   [--target FILE] [--user F | --no-user]
      Compute the review gate (core/gate.md) for one round: the panel it must
      have (from the settings and the task's mode), INCOMPLETE, FAIL,
      PASS_WITH_WAIVERS, PASS_WITH_ACTIONS or PASS, and whether work may move on
      (clean rounds in a row on the same target version). Exit 0 only when it may.
      The --previous rounds must be the same review point, mode and flags, each
      with 'round', consecutive, oldest first. --target recomputes the SHA-256 of
      the reviewed file and refuses a record that does not match it.

  matriarch.py scan <file>...
      Look for secrets and personal data. Exit 1 on any hit.

  matriarch.py export --to external|memory (--project F | --no-project) [--approved-by NAME]
                     [--user F | --no-user] <file>...
      May these files go to another provider (external) or into memory, under
      project.confidentiality? Runs scan first. Exit 0 only when allowed.

  matriarch.py config [--user FILE] [--project FILE]
      Validate settings layers against settings/schema.json and the invariants,
      print the effective settings and their SHA-256. --project takes a YAML file
      holding the hub's Settings block. Needs PyYAML.

  matriarch.py which [--user F] [--cwd DIR]
      Which entry of your per-project settings (`projects:`) applies here: by
      folder path first, then by the git remote of the repository you are in.
      Exit 1 when none or several match: ask the owner, never guess.

  The user settings file is --user F, else $MATRIARCH_CONFIG, else
  ~/.matriarch/config.yaml when it exists; --no-user uses the defaults only
  (config, gate, export, which, doctor). gate and export need --project F (the
  hub's Settings block as YAML; an empty file when it has none) or --no-project;
  they print the settings they used ("settings": sha256 and layers).
  config, gate and export also take --project-name NAME or --cwd DIR to apply
  that project's personal settings.

  matriarch.py doctor [--user F] [--project F] [--cwd DIR]
      Local checks before use: Python, PyYAML, git, gh, Claude Code version,
      settings, which project applies here, memory folders, repository state.
      Exit 1 when a check fails. Memory connector checks are in the doctor skill.

  matriarch.py sha256 <file>
      SHA-256 of a file, for round records and locks.

Output is JSON. Exit code 0 when the check passes, 1 when it fails, 2 on usage
or input errors.
"""
from __future__ import annotations

import copy
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent  # plugin root (or the matriarch/ folder in a zip)

SEVERITIES = {"Blocker", "Major", "Nit"}
RESOLUTIONS = {"fixed", "contested", "action", "waived", "declined", "open"}


class InputError(Exception):
    pass


# ---------------------------------------------------------------- gate

SHA256 = re.compile(r"^[0-9a-f]{64}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KIND = {"spec": "spec", "doc": "spec", "prompt": "prompt", "tests": "tests",
        "subtask": "code", "task": "code", "pr": "code"}
# Panels added to a review point when they apply (core/review.md §1), and the points they go to.
ADDED_PANELS = {"sensitive": {"subtask", "task", "pr"},
                "port": {"spec", "subtask", "task", "pr"},
                "database": {"subtask", "task", "pr"}}


def check_record(record) -> None:
    if not isinstance(record, dict):
        raise InputError("the round record must be a JSON object")
    lenses = record.get("lenses")
    findings = record.get("findings") or []
    if record.get("point") not in set(KIND) | {"idea", "decision", "area_guide"}:
        raise InputError("round record needs 'point' (a review point such as spec, subtask, pr)")
    if record.get("mode", "standard") not in ("quick", "standard", "critical"):
        raise InputError("'mode' must be quick, standard or critical")
    for flag in ADDED_PANELS:
        if flag in record and not isinstance(record[flag], bool):
            raise InputError(f"'{flag}' must be true or false")
    if "settings_sha256" in record and not SHA256.match(str(record["settings_sha256"])):
        raise InputError("'settings_sha256' must be a 64-character lowercase hex SHA-256 (matriarch.py config)")
    if not SHA256.match(str(record.get("target_sha256", ""))):
        raise InputError("'target_sha256' must be a 64-character lowercase hex SHA-256 (matriarch.py sha256 <file>)")
    if not isinstance(lenses, list) or not lenses or not all(isinstance(l, dict) and l.get("name") for l in lenses):
        raise InputError("round record needs a non-empty 'lenses' list of objects with a 'name'")
    if not isinstance(findings, list) or not all(isinstance(f, dict) and f.get("id") for f in findings):
        raise InputError("'findings' must be a list of objects with an 'id'")
    for f in findings:
        res = f.get("resolution", "open")
        if f.get("severity") not in SEVERITIES:
            raise InputError(f"finding {f['id']}: severity must be one of {sorted(SEVERITIES)}")
        if res not in RESOLUTIONS:
            raise InputError(f"finding {f['id']}: resolution must be one of {sorted(RESOLUTIONS)}")
        if res == "waived" and not (f.get("owner") and f.get("reason") and f.get("decision")
                                    and DATE.match(str(f.get("review_by", "")))):
            raise InputError(f"finding {f['id']}: a waiver needs 'owner', 'reason', 'decision' (the Decisions row ID) "
                             "and 'review_by' (YYYY-MM-DD)")
        if res == "action" and not (f.get("owner") and f.get("where")):
            raise InputError(f"finding {f['id']}: an action needs 'owner' and 'where'")
        if res == "action" and f["severity"] == "Blocker":
            raise InputError(f"finding {f['id']}: a Blocker cannot be an action; fix, contest or waive it")
        if res == "declined" and f["severity"] != "Nit":
            raise InputError(f"finding {f['id']}: only a Nit can be declined; track a Major as an action")
    for l in lenses:
        if l.get("status") == "skipped" and not (l.get("reason") and l.get("owner")):
            raise InputError(f"lens {l['name']}: a skipped lens needs the owner's name and reason")


def expected_lenses(settings: dict, record: dict) -> list[str]:
    """The panel this round must have, from the effective settings and the task's mode."""
    point, mode = record["point"], record.get("mode", "standard")
    view = mode_views(settings)[mode]
    panel = list(view["panels"].get(point, []))
    overlay = settings["project"]["review"].get("modes", {}).get(mode, {})
    applies = {"sensitive": record.get("sensitive") or overlay.get("always_sensitive"),
               "port": record.get("port"), "database": record.get("database")}
    for extra, points in ADDED_PANELS.items():
        if applies[extra] and point in points:
            panel += [l for l in view["panels"].get(extra, []) if l not in panel]
    return panel


def gate(record: dict, settings: dict | None = None) -> dict:
    check_record(record)
    reasons: list[str] = []
    lenses = record["lenses"]
    findings = record.get("findings") or []
    by_name = {l["name"]: l for l in lenses}

    expected = expected_lenses(settings, record) if settings else []
    missing = [n for n in expected if n not in by_name]
    skipped = [l["name"] for l in lenses if l.get("status") == "skipped"]
    not_run = [l["name"] for l in lenses if l.get("status") not in ("completed", "skipped")]
    open_ = [f["id"] for f in findings if f.get("resolution", "open") == "open" and f["severity"] != "Blocker"]
    if record.get("target_changed_during_round"):
        reasons.append("the target changed while the lenses were reviewing it")
    if missing:
        reasons.append("required lenses missing from the round: " + ", ".join(missing))
    if not_run:
        reasons.append("lenses not run: " + ", ".join(not_run))
    if open_:
        reasons.append("findings still open: " + ", ".join(open_))
    result = {"expected_lenses": expected}
    if reasons:
        return {**result, "gate": "INCOMPLETE", "clean": False, "reasons": reasons}

    blockers = [f["id"] for f in findings if f["severity"] == "Blocker"
                and f.get("resolution", "open") not in ("fixed", "contested", "waived")]
    if blockers:
        return {**result, "gate": "FAIL", "clean": False, "reasons": ["open blockers: " + ", ".join(blockers)]}

    waived = [f["id"] for f in findings if f["resolution"] == "waived"]
    if waived or skipped:
        why = (["waived: " + ", ".join(waived)] if waived else []) + \
              (["lenses skipped by the owner: " + ", ".join(skipped)] if skipped else [])
        return {**result, "gate": "PASS_WITH_WAIVERS", "clean": False, "reasons": why}
    fixed = [f["id"] for f in findings if f["resolution"] == "fixed" and f["severity"] in ("Blocker", "Major")]
    recheck = ["fixed in this round, needs a new round on the changed target: " + ", ".join(fixed)] if fixed else []
    actions = [f["id"] for f in findings if f["resolution"] == "action"]
    if actions:
        return {**result, "gate": "PASS_WITH_ACTIONS", "clean": not fixed,
                "reasons": ["tracked actions: " + ", ".join(actions)] + recheck}
    return {**result, "gate": "PASS", "clean": not fixed, "reasons": recheck}


SERIES_FIELDS = (("point", None), ("mode", "standard"), ("sensitive", False), ("port", False), ("database", False))


def check_series(current: dict, previous: list[dict], paths: list[str]) -> dict:
    """The --previous records must be earlier rounds of the same review point, in
    order, with no round left out. Records are self-reported: this stops mistakes
    (wrong file, the same file twice, mixed points, a left-out round), not
    fabrication. paths: the current file first, then each --previous file."""
    seen: dict = {}
    for p in paths:
        key = Path(p).resolve()
        if key in seen:
            raise InputError(f"{p} is passed twice: pass each round of this review point once")
        seen[key] = p
    for rec in previous:
        check_record(rec)
    for field, default in SERIES_FIELDS:
        want = current.get(field, default)
        for i, rec in enumerate(previous, 1):
            have = rec.get(field, default)
            if have != want:
                if field == "port":
                    raise InputError(f"previous round {i} has port {have!r}; 'port' is set once per task "
                                     "(the Tasks row's Port) and every round of the task uses it")
                raise InputError(f"previous round {i} has {field} {have!r}; every round in a series must have "
                                 f"the same {field} ({want!r})")
    rounds = []
    if previous:
        for rec in [*previous, current]:
            n = rec.get("round")
            if not isinstance(n, int) or isinstance(n, bool) or n < 1:
                raise InputError("round records in a series need 'round' (1, 2, ...): see core/gate.md §5")
            rounds.append(n)
        for a, b in zip(rounds, rounds[1:]):
            if b != a + 1:
                if b > a + 1:
                    missing = ", ".join(str(n) for n in range(a + 1, b))
                    raise InputError(f"round {missing} is missing between {a} and {b}: pass every round of this "
                                     "review point in order")
                raise InputError(f"round {b} comes after round {a}: pass the earlier rounds in order, oldest first, "
                                 "and the current round last")
    elif isinstance(current.get("round"), int):
        rounds = [current["round"]]
    return {"rounds": rounds, "checked": [f for f, _ in SERIES_FIELDS] + (["round"] if previous else [])}


def move_on(current: dict, previous: list[dict], settings: dict) -> dict:
    """Clean rounds in a row on the same target version, against the number needed."""
    kind = KIND.get(current["point"])
    mode = current.get("mode", "standard")
    needed = mode_views(settings)[mode]["clean_rounds_needed"][kind] if kind else 1
    streak = 0
    for rec in [*previous, current][::-1]:
        if rec["target_sha256"] != current["target_sha256"]:
            break
        if not gate(rec, settings)["clean"]:
            break
        streak += 1
    return {"streak": streak, "needed": needed, "move_on": streak >= needed}


# ---------------------------------------------------------------- config

def validate(value, schema: dict, defs: dict, path: str, errors: list[str], layer: bool = False) -> None:
    """A small JSON Schema subset: the keywords settings/schema.json uses.
    layer=True checks one settings layer: conditional (if/then) rules are skipped,
    because a lower layer may supply the keys they need."""
    if "$ref" in schema:
        schema = defs[schema["$ref"].split("/")[-1]]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} is not one of {schema['enum']}")
        return
    t = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if t == "integer":
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{path}: must be an integer")
            return
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: must be at most {schema['maximum']}")
    elif t in types and not isinstance(value, types[t]):
        article = "an" if t[0] in "aeiou" else "a"
        hint = ""
        if t == "array" and isinstance(value, (str, int, float)) and not isinstance(value, bool):
            hint = f", for example {path.rsplit('.', 1)[-1]}: [{value}]"
        errors.append(f"{path}: must be {article} {t}{hint}")
        return
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: must not be empty" if schema["minLength"] == 1
                          else f"{path}: needs at least {schema['minLength']} characters")
        if "pattern" in schema and not re.search(schema["pattern"].replace("$", r"\Z") if schema["pattern"].endswith("$") else schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, list):
        if schema.get("uniqueItems") and len(set(json.dumps(v, default=str, sort_keys=True) for v in value)) != len(value):
            errors.append(f"{path}: items must be unique")
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: needs at least {schema['minItems']} items")
        for i, item in enumerate(value):
            validate(item, schema.get("items", {}), defs, f"{path}[{i}]", errors, layer)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in value:
            if not isinstance(key, str):
                errors.append(f"{path}.{key!r}: keys must be text")
        for key, sub in value.items():
            if key in props:
                validate(sub, props[key], defs, f"{path}.{key}", errors, layer)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{key}: unknown key")
            elif isinstance(schema.get("additionalProperties"), dict):
                validate(sub, schema["additionalProperties"], defs, f"{path}.{key}", errors, layer)
        if "if" in schema and not layer:
            probe: list[str] = []
            validate(value, schema["if"], defs, path, probe)
            if not probe:
                for req in schema["then"].get("required", []):
                    if req not in value:
                        errors.append(f"{path}.{req}: required here")
                validate(value, {k: v for k, v in schema["then"].items() if k != "required"}, defs, path, errors)
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{path}.{req}: required")


def merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = copy.deepcopy(base)
        for k, v in over.items():
            out[k] = merge(base.get(k), v) if k in base else copy.deepcopy(v)
        return out
    return copy.deepcopy(over)  # lists and scalars replace


TIER_RANK = {"fast": 0, "standard": 1, "strong": 2}


def mode_views(s):
    """The standard review settings and each mode merged over them."""
    review = s["project"]["review"]
    base = {k: review[k] for k in ("clean_rounds_needed", "panels")}
    views = {"standard": base}
    for name, overlay in review.get("modes", {}).items():
        views[name] = merge(base, {k: v for k, v in overlay.items() if k in base})
    return views


def _model_rank(order, name):
    """Position of a model in models.order (0 = strongest), or None if unknown.
    The longest matching name wins, so gpt-5-mini is not read as gpt-5."""
    name = (name or "").lower()
    hits = [(len(known), i) for i, known in enumerate(order) if known.lower() in name]
    return max(hits)[1] if hits else None


def _tiers_in_order(s):
    order = s["models"].get("order", [])
    for tiers in s["models"]["tiers"].values():
        ranks = [_model_rank(order, tiers.get(t)) for t in ("strong", "standard", "fast")]
        known = [r for r in ranks if r is not None]
        if known != sorted(known):
            return False
    return True


INVARIANTS = [
    ("models.tiers: in every tool, strong must be at least as strong as standard, and standard at least as strong as fast (see models.order)",
     _tiers_in_order),
    ("in every mode, the sensitive panel must include security",
     lambda s: all("security" in v["panels"]["sensitive"] for v in mode_views(s).values())),
    ("in every mode, every review panel needs at least one lens",
     lambda s: all(all(p for p in v["panels"].values()) for v in mode_views(s).values())),
    ("in every mode, every clean_rounds_needed value must be at least 1 and at most max_rounds",
     lambda s: all(1 <= n <= s["project"]["review"]["max_rounds"]
                   for v in mode_views(s).values() for n in v["clean_rounds_needed"].values())),
    ("models: lenses that can stop work (security, spec-compliance) must be in models.lenses.strong, with floor strong",
     lambda s: {"security", "spec-compliance"} <= set(s["models"]["lenses"]["strong"])
     and s["models"]["floor_for_strong_lenses"] == "strong"),
    ("models: the advisor tier must be at least the tier of every session it advises",
     lambda s: not s["models"]["advisor"]["enabled"]
     or all(TIER_RANK[s["models"]["advisor"]["tier"]] >= TIER_RANK[s["models"]["sessions"].get(x, "standard")]
            for x in s["models"]["advisor"]["for"])),
    ("quick mode panels must still include spec-compliance for subtask and security for task",
     lambda s: "spec-compliance" in s["project"]["review"]["modes"]["quick"]["panels"]["subtask"]
     and "security" in s["project"]["review"]["modes"]["quick"]["panels"]["task"]),
    ("lenses that can stop work may not be set to the fast tier",
     lambda s: not set(s["models"]["lenses"]["strong"]) & set(s["models"]["lenses"]["fast"])),
    ("confidential projects need external_review ask or deny and store_code_in_memory false",
     lambda s: s["project"]["confidentiality"]["level"] != "confidential"
     or (s["project"]["confidentiality"]["external_review"] != "allow"
         and not s["project"]["confidentiality"]["store_code_in_memory"])),
    ("a merge-commit or rebase merge is needed when commits are per sub-task and tests lock by commit",
     lambda s: not (s["project"]["commits"]["per_subtask"] and s["project"]["tests"]["lock"] == "commit"
                    and s["project"]["merge_method"] == "squash")),
]


WARNINGS = [
    ("schedule.tidy.reset is empty: the weekly tidy cannot be scheduled before your reset until you set it",
     lambda s: s["schedule"]["tidy"]["when"] != "before_reset" or bool(s["schedule"]["tidy"]["reset"])),
    ("memory.personal.url is empty: setup writes it after creating your personal page",
     lambda s: s["memory"]["personal"]["backend"] != "notion" or bool(s["memory"]["personal"].get("url"))),
]


def load_yaml(path: str) -> dict:
    try:
        import yaml  # noqa: PLC0415
    except ImportError:
        raise InputError("PyYAML is needed: pip install pyyaml")
    p = Path(path)
    if not p.is_file():
        raise InputError(f"no such file: {p}")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8-sig")) or {}
    except UnicodeDecodeError:
        raise InputError(f"{p}: not valid UTF-8")
    except OSError as e:
        raise InputError(f"{p}: cannot read: {e.strerror or e}")
    except yaml.YAMLError as e:
        raise InputError(f"{p}: not valid YAML: {e}")
    if not isinstance(data, dict):
        raise InputError(f"{p}: settings must be a mapping")
    try:
        json.dumps(data, default=str)
    except ValueError:
        raise InputError(f"{p}: a YAML alias refers to itself")
    return data


def normalize_remote(url: str) -> str | None:
    """A git remote as host/owner/name, without user, password, port, `.git` or a
    trailing `/`. Network remotes are lowercased (GitHub-style names ignore case);
    local paths and file:// keep their case."""
    url = (url or "").strip()
    if not url:
        return None
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*)://(.*)$", url)
    if m:
        if m.group(1).lower() == "file":
            path, network = m.group(2), False
        else:
            parts = urllib.parse.urlsplit(url)
            host, path, network = parts.hostname or "", parts.path, True
    else:
        scp = re.match(r"^(?:[^@/:]+@)?([^/:]+):(.*)$", url)
        if scp and not re.match(r"^[A-Za-z]:[\\/]", url):  # not a Windows drive
            host, path, network = scp.group(1), scp.group(2), True
        else:
            path, network = url, False
    path = re.sub(r"/+$", "", path)
    path = re.sub(r"\.git$", "", path)
    path = re.sub(r"/+$", "", path)
    if not network:
        return path or None
    path = path.lstrip("/")
    return f"{host}/{path}".lower() if path else host.lower() or None


def git_remote(cwd: Path) -> str | None:
    """origin of the repository that contains cwd, as host/owner/name, or None."""
    try:
        out = subprocess.run(["git", "-C", str(cwd), "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    url = out.stdout.strip()
    if out.returncode != 0 or not url:
        return None
    return normalize_remote(url)


def _pattern(pat: str) -> str:
    """A `repo` match pattern, normalized like a remote."""
    pat = str(pat).strip()
    norm = normalize_remote(pat) if ("://" in pat or re.match(r"^[^/]*:", pat)) else None
    if norm is None:
        norm = re.sub(r"/+$", "", re.sub(r"\.git$", "", re.sub(r"/+$", "", pat)))
    return norm.lower()


def which(projects: dict, cwd: Path) -> dict:
    """Pick the per-project entry for cwd: path first, then git remote. Never guesses."""
    cwd = cwd.expanduser().resolve()
    by_path = []
    def listed(entry, key):
        return list((entry.get("match") or {}).get(key) or [])
    for name, entry in projects.items():
        best = None
        for raw in listed(entry, "path"):
            if not str(raw).startswith(("/", "~")) and not re.match(r"^[A-Za-z]:[\\/]", str(raw)):
                raise InputError(f"projects.{name}.match.path {raw!r}: use a full path or one starting with ~")
            try:
                root = Path(str(raw)).expanduser().resolve()
            except (RuntimeError, ValueError, OSError) as e:
                raise InputError(f"projects.{name}.match.path {raw!r}: {e}")
            if _inside(cwd, root) and (best is None or len(root.parts) > best[0]):
                best = (len(root.parts), name, str(root))
        if best:  # one match per project: its deepest folder
            by_path.append(best)
    if by_path:
        by_path.sort(reverse=True)
        if len(by_path) > 1 and by_path[0][0] == by_path[1][0]:
            top = by_path[0][0]
            return {"project": None, "how": "ambiguous",
                    "candidates": sorted(n for d, n, _ in by_path if d == top), "remote": None}
        return {"project": by_path[0][1], "how": f"path {by_path[0][2]}", "remote": None}
    remote = git_remote(cwd)
    if remote:
        low = remote.lower()
        short = low.split("/", 1)[1] if "/" in low else low
        hits = sorted({name for name, entry in projects.items()
                       for pat in map(_pattern, listed(entry, "repo"))
                       if fnmatch.fnmatchcase(low, pat) or fnmatch.fnmatchcase(short, pat)})
        if len(hits) == 1:
            return {"project": hits[0], "how": f"repo {remote}", "remote": remote}
        if len(hits) > 1:
            return {"project": None, "how": "ambiguous", "candidates": hits, "remote": remote}
    return {"project": None, "how": "no match: ask the owner which project", "remote": remote}


def user_layer_errors(data: dict, schema: dict | None = None, defs: dict | None = None) -> list[str]:
    """Schema errors in a user settings file, as config reports them (layer mode)."""
    if schema is None:
        schema = json.loads((ROOT / "settings/schema.json").read_text())
        defs = schema.get("$defs", {})
    bad = [k for k in data if k not in ("user", "memory", "models", "schedule", "projects")]
    errors = [f"user file: {k} is not a user key" for k in bad]
    validate(data, schema, defs or {}, "user", errors, layer=True)
    return errors


def config(user: str | None, project: str | None, project_name: str | None = None,
           cwd: str | None = None) -> tuple[dict, bool]:
    schema = json.loads((ROOT / "settings/schema.json").read_text())
    defs = schema.get("$defs", {})
    defaults = load_yaml(str(ROOT / "settings/defaults.yaml"))
    errors: list[str] = []
    layers = {}
    if user:
        layers["user"] = load_yaml(user)
        errors += user_layer_errors(layers["user"], schema, defs)
    if project:
        layers["project"] = load_yaml(project)
        bad = [k for k in layers["project"] if k != "project"]
        errors += [f"project settings: {k} is not a project key" for k in bad]
    for name, data in layers.items():
        if name != "user":  # checked above
            validate(data, schema, defs, name, errors, layer=True)
    if errors:
        # Wrong types would break matching and merging; report what was found.
        return {"ok": False, "errors": errors, "warnings": [], "project_match": {},
                "sha256": None, "layers": layers, "effective": {}}, False
    effective = defaults
    if "user" in layers:
        effective = merge(effective, layers["user"])
    projects = effective.get("projects", {})
    if project_name:
        if project_name not in projects:
            errors.append(f"projects.{project_name}: no such entry in your user settings")
            match = {"project": None, "how": "named, not found"}
        else:
            match = {"project": project_name, "how": "named"}
    else:
        try:
            match = which(projects, Path(cwd or os.getcwd()))
        except InputError as e:
            errors.append(str(e))
            match = {"project": None, "how": "match rule unusable"}
    if match.get("project"):
        override = {k: v for k, v in projects[match["project"]].items() if k != "match"}
        effective = merge(effective, override)
    if "project" in layers:
        effective = merge(effective, layers["project"])
    # projects: entries are layers too; they were checked with the user file.
    validate({k: v for k, v in effective.items() if k != "projects"}, schema, defs, "effective", errors)
    if not errors:
        for text, check in INVARIANTS:
            try:
                ok = check(effective)
            except (KeyError, TypeError, ValueError):
                ok = False
            if not ok:
                errors.append(f"invariant: {text}")
    if not errors:
        errors += path_errors(effective)
    warnings = []
    for text, check in WARNINGS:
        try:
            if not check(effective):
                warnings.append(text)
        except (KeyError, TypeError):
            pass
    digest = hashlib.sha256(json.dumps(effective, sort_keys=True, default=str).encode()).hexdigest()
    return {"ok": not errors, "errors": errors, "warnings": warnings, "project_match": match,
            "sha256": digest, "layers": layers, "effective": effective}, not errors


def _inside(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def _git_root(path: Path) -> Path | None:
    for p in [path, *path.parents]:
        if (p / ".git").exists():
            return p
    return None


def path_errors(s: dict) -> list[str]:
    """Personal and central memory folders must stay apart (files backend)."""
    errs = []
    mem = s.get("memory", {})
    central, personal = mem.get("central", {}), mem.get("personal", {})
    home_mx = Path("~/.matriarch").expanduser().resolve()
    def usable(name, mem):
        if mem.get("backend") != "files" or not mem.get("path"):
            return None
        try:
            return Path(str(mem["path"])).expanduser().resolve()
        except (RuntimeError, ValueError, OSError) as e:
            errs.append(f"memory.{name}.path {mem['path']!r} cannot be used: {e}")
            return None
    cpath, ppath = usable("central", central), usable("personal", personal)
    for name, path in (("central", cpath), ("personal", ppath)):
        if path and _inside(path, home_mx):
            errs.append(f"memory.{name}.path must not be inside ~/.matriarch (review folders live there)")
    if cpath and ppath and (_inside(ppath, cpath) or _inside(cpath, ppath)):
        errs.append("memory.personal.path and memory.central.path must not contain each other")
    if ppath:
        try:
            root = _git_root(ppath)
        except OSError as e:
            errs.append(f"memory.personal.path {ppath} cannot be checked: {e.strerror or e}")
            root = None
        if root:
            errs.append(f"memory.personal.path is inside the git repository {root}; personal memory must not "
                        "be in a repository that can be pushed or searched")
    return errs


SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z_-])")),
    ("Anthropic or OpenAI key", re.compile(r"\bsk-(ant|proj)-[A-Za-z0-9_-]{20,}")),
    ("API key (sk-)", re.compile(r"\bsk-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}")),
    ("Stripe key", re.compile(r"\b[rs]k_(live|test)_[A-Za-z0-9]{20,}")),
    ("npm token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("Bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}=*")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
    ("credential in URL", re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^@\s/]+@")),
    ("secret assignment", re.compile(r"(?i)\b\w*(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\w*"
                                     r"['\"]?\s*[:=]\s*['\"]?(?!<|\$\{|\*{3}|x{3}|\.\.\.)[^\s'\"]{6,}")),
    # A bare token: or key: needs a value with a digit and a letter, 20+ characters.
    ("token or key assignment", re.compile(r"(?i)\b(token|key|credentials?|bearer)['\"]?\s*[:=]\s*['\"]?"
                                           r"(?!<|\$\{|\*{3}|x{3}|\.\.\.)(?=[^\s'\"]*\d)(?=[^\s'\"]*[A-Za-z])"
                                           r"(?P<v>[^\s'\"]{20,})")),
    ("email address", re.compile(r"\b[A-Za-z0-9._%+-]+@(?!example\.(com|org|test)\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    # Phone numbers are checked by phone_hit(): a pattern alone flags dates and long numbers.
]
PHONE_CANDIDATE = re.compile(r"(?<![\w.])\+?\(?\d[\d ()-]{7,16}\d(?![\w.])")
DATE_OR_TIME = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)|(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)")


def phone_hit(line: str) -> str | None:
    """A phone number in line, or None. Dates and times are removed first (for this
    check only). A candidate counts when it starts with `+`; or it has separators
    (space, `-`, brackets) and at least 3 digit groups; or it is 10 or 11 digits
    with no separators and starts with `0` (the national trunk-prefix form). A bare
    digit run in any other form is not flagged: a known miss."""
    for m in PHONE_CANDIDATE.finditer(DATE_OR_TIME.sub(" ", line)):
        cand = m.group(0)
        groups = re.findall(r"\d+", cand)
        digits = sum(len(g) for g in groups)
        if not 9 <= digits <= 15:
            continue
        if cand.startswith("+"):
            return cand
        if len(groups) >= 3 and re.search(r"[ ()-]", cand):
            return cand
        if len(groups) == 1 and digits in (10, 11) and cand.startswith("0"):
            return cand
    return None


def looks_like_identifier(value: str) -> bool:
    """A code name such as user_id_2024_primary_lookup: lowercase letters, digits and
    `_` only, at least two `_`, and at least two parts of 3 or more letters. Tokens
    with an underscore prefix (npm_, github_pat_, sk_live_) have their own patterns."""
    if not re.fullmatch(r"[a-z0-9_]+", value) or value.count("_") < 2:
        return False
    return sum(1 for part in value.split("_") if re.fullmatch(r"[a-z]{3,}", part)) >= 2


# A hit of these kinds is dropped when its value passes the check.
SKIP_VALUE = {"token or key assignment": looks_like_identifier}


def scan(files: list[str]) -> list[dict]:
    hits = []
    for name in files:
        path = Path(name)
        if not path.is_file():
            raise InputError(f"no such file: {path}")
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            found = []
            for kind, pattern in SECRET_PATTERNS:
                skip = SKIP_VALUE.get(kind)
                m = next((m for m in pattern.finditer(line) if not (skip and skip(m.group("v")))), None)
                if m:
                    found.append((kind, m.group(0)))
            phone = phone_hit(line)
            if phone:
                found.append(("phone number", phone))
            for kind, shown in found:
                hits.append({"file": str(path), "line": n, "kind": kind,
                             "match": shown[:4] + "…" if len(shown) > 4 else "…"})
    return hits


def export_check(to: str, files: list[str], approved_by: str | None, settings: dict) -> tuple[dict, bool]:
    conf = settings["project"]["confidentiality"]
    hits = scan(files)
    reasons = []
    if hits:
        reasons.append(f"{len(hits)} possible secret or personal data hit(s): remove or mask them first")
    if to == "external":
        if conf["external_review"] == "deny":
            reasons.append("project.confidentiality.external_review is deny")
        elif conf["external_review"] == "ask" and not approved_by:
            reasons.append("project.confidentiality.external_review is ask: rerun with --approved-by <owner> "
                           "after the owner says yes for these files and this tool")
    elif to == "memory":
        if not conf["store_code_in_memory"]:
            reasons.append("project.confidentiality.store_code_in_memory is false: put findings with file:line "
                           "in memory, keep code and full reports local")
    else:
        raise InputError("--to must be external or memory")
    ok = not reasons
    return {"allowed": ok, "to": to, "reasons": reasons, "hits": hits, "approved_by": approved_by}, ok


MIN_CLAUDE_CODE = (2, 1, 271)


def _run(cmd: list[str], cwd: Path | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, cwd=cwd)
        return r.returncode, (r.stdout or r.stderr).strip()
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def unreadable_rows(folder: Path) -> list[str]:
    """Rows under a files-backend folder that files_tool.py cannot read."""
    tool = ROOT / "core/backends/files_tool.py"
    code, out = _run([sys.executable, str(tool), "check", str(folder)])
    try:
        found = json.loads(out).get("unreadable_rows", {})
    except (ValueError, AttributeError):
        return []
    return [f"{f}: {why}" if not why.startswith(f) else why for f, why in found.items()]


def doctor(user: str | None, project: str | None, cwd: Path, no_user: bool = False) -> tuple[dict, bool]:
    """Local checks before using Matriarch. Memory checks need the connector and
    are done by the doctor skill."""
    checks: list[dict] = []

    def add(name, status, detail, fix=""):
        checks.append({"check": name, "status": status, "detail": detail, "fix": fix})

    v = sys.version_info
    add("python", "ok" if v >= (3, 10) else "fail", f"{v.major}.{v.minor}.{v.micro}",
        "" if v >= (3, 10) else "install Python 3.10 or later")
    try:
        import yaml  # noqa: F401, PLC0415
        add("pyyaml", "ok", "installed")
    except ImportError:
        add("pyyaml", "fail", "missing", "pip install pyyaml")

    code, out = _run(["git", "--version"])
    add("git", "ok" if code == 0 else "fail", out if code == 0 else "not found", "" if code == 0 else "install git")
    code, out = _run(["gh", "--version"])
    add("gh (GitHub CLI)", "ok" if code == 0 else "warn", (out.splitlines() or ["gh"])[0] if code == 0 else "not found",
        "" if code == 0 else "needed by review to post and to merge with the SHA guard: install gh and run gh auth login")
    if code == 0:
        code, _ = _run(["gh", "auth", "status"])
        add("gh sign-in", "ok" if code == 0 else "warn", "signed in" if code == 0 else "not signed in",
            "" if code == 0 else "run gh auth login")
    code, out = _run(["claude", "--version"])
    if code == 0:
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
        ver = tuple(int(x) for x in m.groups()) if m else None
        good = ver is not None and ver >= MIN_CLAUDE_CODE
        add("claude (Claude Code)", "ok" if good else "warn", out,
            "" if good else "update Claude Code to 2.1.271 or later for read-only goldfish agents")
    else:
        add("claude (Claude Code)", "warn", "not found", "only needed for Claude Code sessions and claude -p goldfish")
    code, out = _run(["codex", "--version"])
    add("codex", "ok" if code == 0 else "warn", out if code == 0 else "not found",
        "" if code == 0 else "optional: a second model for cross-model goldfish")

    explicit = user or os.environ.get("MATRIARCH_CONFIG")
    user_file = explicit or str(Path("~/.matriarch/config.yaml").expanduser())
    if no_user:
        add("user settings", "info", "--no-user: defaults only")
        user_file = None
    elif explicit and not Path(user_file).is_file():
        add("user settings", "fail", f"{user_file} not found",
            "check the --user path" if user else "check $MATRIARCH_CONFIG")
        user_file = None
    elif not Path(user_file).is_file():  # the default file is optional
        add("user settings", "warn", f"{user_file} not found: defaults apply",
            "run setup, or create it with the settings dashboard")
        user_file = None
    elif user_file and not os.access(user_file, os.R_OK):
        add("user settings", "fail", f"{user_file} cannot be read", "check the file's permissions")
    else:
        add("user settings", "ok", user_file)
    try:
        result, ok = config(user_file, project, None, str(cwd))
    except (InputError, OSError, KeyError, TypeError, AttributeError, ValueError, RuntimeError) as e:
        result, ok = {"errors": [str(e)], "warnings": [], "project_match": {}, "effective": {}}, False
    add("settings valid", "ok" if ok else "fail", "; ".join(result["errors"]) or "schema and invariants pass",
        "" if ok else "fix the listed keys (settings dashboard or matriarch.py config)")
    for w in result.get("warnings", []):
        add("settings warning", "warn", w, "set it in your user settings, or run setup")
    match = result.get("project_match") or {}
    if match.get("project"):
        add("project here", "ok", f"{match['project']} ({match['how']})")
    else:
        add("project here", "warn", match.get("how", "unknown"),
            "name the project when you start a session, or add a projects: entry with a match rule")

    eff = result.get("effective") or {}
    for which_mem in ("central", "personal"):
        mem = eff.get("memory", {}).get(which_mem, {})
        if mem.get("backend") == "files":
            try:
                path = Path(str(mem.get("path") or "")).expanduser()
                exists = bool(mem.get("path")) and path.is_dir()
            except (RuntimeError, ValueError, OSError):
                path, exists = Path(str(mem.get("path"))), False
            add(f"{which_mem} memory folder", "ok" if exists else "fail", str(path) if mem.get("path") else "path empty",
                "" if exists else f"create the folder or fix memory.{which_mem}.path")
            if exists:
                bad = unreadable_rows(path)
                if bad:
                    add(f"{which_mem} memory rows", "warn", f"{len(bad)} row(s) cannot be read: " + "; ".join(bad[:5]),
                        "open each file and save it as UTF-8, or check its permissions; queries skip these rows")
        elif mem.get("backend") == "notion":
            add(f"{which_mem} memory", "info", "notion: not checked here; the doctor skill checks it through the connector")

    code, top = _run(["git", "rev-parse", "--show-toplevel"], cwd)
    if code == 0:
        _, branch = _run(["git", "branch", "--show-current"], cwd)
        _, dirty = _run(["git", "status", "--porcelain"], cwd)
        add("repository", "ok" if not dirty else "warn", f"{top} on {branch or '(detached)'}"
            + ("" if not dirty else f", {len(dirty.splitlines())} uncommitted change(s)"),
            "" if not dirty else "commit or stash before plan or exec")
    else:
        add("repository", "warn", "not inside a git repository", "fine for discuss and status; plan and exec need the repository")

    failed = any(c["status"] == "fail" for c in checks)  # statuses: ok, info, warn, fail
    return {"ok": not failed, "checks": checks}, not failed


# ---------------------------------------------------------------- main

def parse_opts(args: list[str], names: set[str], flags: frozenset = frozenset()) -> tuple[dict, list[str]]:
    opts, rest = {}, []
    while args:
        if args[0] in flags:
            opts[args[0]] = True
            args = args[1:]
        elif args[0] in names:
            if len(args) < 2:
                raise InputError(f"{args[0]} needs a value")
            if args[0] == "--previous":
                opts.setdefault("--previous", []).append(args[1])
            else:
                opts[args[0]] = args[1]
            args = args[2:]
        elif args[0].startswith("--"):
            raise InputError(f"unknown option {args[0]}")
        else:
            rest.append(args[0])
            args = args[1:]
    return opts, rest


USER_FLAGS = frozenset({"--no-user"})
PROJECT_FLAGS = frozenset({"--no-user", "--no-project"})


def user_file(opts: dict) -> str | None:
    """The user settings file: --user, then $MATRIARCH_CONFIG, then
    ~/.matriarch/config.yaml when it exists, else none. --no-user: none."""
    if opts.get("--no-user"):
        if opts.get("--user"):
            raise InputError("--user and --no-user cannot be used together")
        return None
    if opts.get("--user"):
        return opts["--user"]
    env = os.environ.get("MATRIARCH_CONFIG")
    if env:
        return env
    home = Path("~/.matriarch/config.yaml").expanduser()
    return str(home) if home.is_file() else None


def project_file(opts: dict, cmd: str) -> str | None:
    """gate and export need the project layer named on purpose."""
    if opts.get("--project") and opts.get("--no-project"):
        raise InputError("--project and --no-project cannot be used together")
    if not opts.get("--project") and not opts.get("--no-project"):
        raise InputError(f"{cmd} needs --project <hub settings as YAML> or --no-project")
    return opts.get("--project")


def shown_path(path: str) -> str:
    """A path for output, with the home folder shown as ~."""
    home = str(Path.home())
    full = str(Path(path).expanduser().resolve())
    if home not in ("", "/") and (full == home or full.startswith(home + os.sep)):
        return "~" + full[len(home):]
    return full


def settings_used(result: dict, user: str | None, project: str | None) -> dict:
    """Which settings a result used: the SHA-256 of the effective settings and its layers."""
    layers = ["defaults"]
    if user:
        layers.append("user:" + shown_path(user))
    match = result.get("project_match") or {}
    if match.get("project"):
        layers.append(f"projects.{match['project']} ({match.get('how', '').split(' ', 1)[0]})")
    if project:
        layers.append("project:" + Path(project).name)
    return {"sha256": result["sha256"], "layers": layers}


def effective_settings(user: str | None, project: str | None, name: str | None = None,
                       cwd: str | None = None) -> tuple[dict, dict]:
    result, ok = config(user, project, name, cwd)
    if not ok:
        raise InputError("settings are invalid: " + "; ".join(result["errors"]))
    return result["effective"], settings_used(result, user, project)


def read_json(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv: list[str]) -> int:
    cmd, args = (argv[1], argv[2:]) if len(argv) > 1 else ("", [])
    try:
        if cmd == "gate":
            opts, rest = parse_opts(args, {"--user", "--project", "--previous", "--project-name", "--cwd", "--target"},
                                    PROJECT_FLAGS)
            if len(rest) != 1:
                raise InputError("gate takes one round record")
            user, project = user_file(opts), project_file(opts, "gate")
            settings, used = effective_settings(user, project, opts.get("--project-name"), opts.get("--cwd"))
            current = read_json(rest[0])
            previous = [read_json(f) for f in opts.get("--previous", [])]
            check_record(current)
            if "round" in current and (not isinstance(current["round"], int) or isinstance(current["round"], bool)
                                       or current["round"] < 1):
                raise InputError("'round' must be a whole number, 1 or more")
            series = check_series(current, previous, [rest[0], *opts.get("--previous", [])])
            series["target"] = "not given"
            if opts.get("--target"):
                actual = hashlib.sha256(Path(opts["--target"]).read_bytes()).hexdigest()
                if actual != current["target_sha256"]:
                    raise InputError(f"--target {opts['--target']} has SHA-256 {actual}, but the round record says "
                                     f"{current['target_sha256']}: the record is not about this file")
                series["target"] = "checked"
            if "settings_sha256" in current and current["settings_sha256"] != used["sha256"]:
                raise InputError(f"the round record was written with settings {current['settings_sha256']}, but "
                                 f"these settings are {used['sha256']}: use the same --user, --project and project")
            result = gate(current, settings)
            result.update(move_on(current, previous, settings))
            result["series"] = series
            result["settings"] = used
            ok = result["move_on"]
        elif cmd == "config":
            opts, rest = parse_opts(args, {"--user", "--project", "--project-name", "--cwd"}, USER_FLAGS)
            if rest:
                raise InputError(f"unexpected argument {rest[0]!r}")
            result, ok = config(user_file(opts), opts.get("--project"),
                                opts.get("--project-name"), opts.get("--cwd"))
        elif cmd == "doctor":
            opts, rest = parse_opts(args, {"--user", "--project", "--cwd"}, USER_FLAGS)
            if rest:
                raise InputError(f"unexpected argument {rest[0]!r}")
            result, ok = doctor(opts.get("--user"), opts.get("--project"), Path(opts.get("--cwd") or os.getcwd()),
                                no_user=bool(opts.get("--no-user")))
        elif cmd == "which":
            opts, rest = parse_opts(args, {"--user", "--cwd"}, USER_FLAGS)
            if rest:
                raise InputError(f"unexpected argument {rest[0]!r}")
            projects = {}
            user = user_file(opts)
            if user:
                data = load_yaml(user)
                errors = user_layer_errors(data)
                if errors:  # the same check config uses, so the two never disagree
                    raise InputError("; ".join(errors))
                projects = data.get("projects", {})
            result = which(projects, Path(opts.get("--cwd") or os.getcwd()))
            ok = bool(result["project"])
        elif cmd == "scan":
            if not args:
                raise InputError("scan takes one or more files")
            hits = scan(args)
            result, ok = {"clean": not hits, "hits": hits}, not hits
        elif cmd == "export":
            opts, rest = parse_opts(args, {"--to", "--approved-by", "--user", "--project", "--project-name", "--cwd"},
                                    PROJECT_FLAGS)
            if not rest or "--to" not in opts:
                raise InputError("export --to external|memory (--project F | --no-project) [--approved-by NAME] <files>")
            user, project = user_file(opts), project_file(opts, "export")
            settings, used = effective_settings(user, project, opts.get("--project-name"), opts.get("--cwd"))
            result, ok = export_check(opts["--to"], rest, opts.get("--approved-by"), settings)
            result["settings"] = used
        elif cmd == "sha256" and len(args) == 1:
            result, ok = {"sha256": hashlib.sha256(Path(args[0]).read_bytes()).hexdigest()}, True
        else:
            print(__doc__)
            return 2
    except (InputError, json.JSONDecodeError, OSError, KeyError, TypeError, AttributeError, ValueError, RuntimeError) as e:
        print(json.dumps({"error": str(e)}))
        return 2
    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    try:
        print(text)
    except UnicodeEncodeError:
        print(json.dumps(result, ensure_ascii=True, indent=2, default=str))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
