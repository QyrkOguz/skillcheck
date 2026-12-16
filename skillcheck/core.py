"""Rules and checks for Agent Skill folders.

A skill is a directory containing a SKILL.md file that starts with YAML
frontmatter (at least `name` and `description`) followed by Markdown
instructions. This module parses that format without third-party
dependencies and reports problems as Findings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MIN_DESCRIPTION = 40
MAX_BODY_LINES = 500
MAX_FILE_BYTES = 5 * 1024 * 1024
RESERVED_WORDS = ("anthropic", "claude")
KNOWN_KEYS = {
    "name", "description", "license", "allowed-tools", "metadata",
    "version", "compatibility", "model", "disable-model-invocation",
    "argument-hint", "user-invocable", "when_to_use",
}
TRIGGER_HINTS = ("use when", "use this", "use for", "when the user", "trigger", "use it", "whenever")

SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github-token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")),
    ("anthropic-key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9]{32,}")),
    ("slack-token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]
# Markdown links and bare relative paths such as scripts/foo.py or reference/x.md
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
PATH_RE = re.compile(r"(?<![\w/.:-])((?:scripts|references?|assets|templates|examples)/[\w./-]+\.\w+)")


@dataclass
class Finding:
    severity: str  # "error" | "warning"
    rule: str
    message: str
    path: str
    line: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


class FrontmatterError(ValueError):
    pass


def _parse_scalar(raw: str):
    v = raw.strip()
    if not v:
        return ""
    if (v[0] == v[-1]) and v[0] in "\"'" and len(v) >= 2:
        inner = v[1:-1]
        return inner.replace("\\\"", "\"") if v[0] == '"' else inner.replace("''", "'")
    if v in ("true", "false"):
        return v == "true"
    if v.startswith("[") and v.endswith("]"):
        return [s.strip().strip("\"'") for s in v[1:-1].split(",") if s.strip()]
    # strip trailing comment
    if " #" in v:
        v = v.split(" #", 1)[0].rstrip()
    return v


def parse_frontmatter(text: str) -> tuple[dict, int, list[str]]:
    """Return (data, body_start_line, raw_keys_in_order).

    Supports the YAML subset used by skills: `key: value`, quoted strings,
    folded/literal blocks (`>`/`|`), inline lists and one level of nested
    mappings or `- item` lists.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise FrontmatterError("SKILL.md must start with '---' YAML frontmatter")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise FrontmatterError("frontmatter is not closed with '---'") from None

    data: dict = {}
    keys: list[str] = []
    i = 1
    while i < end:
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[0] in " \t":
            raise FrontmatterError(f"unexpected indentation on frontmatter line {i + 1}")
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:(.*)$", line)
        if not m:
            raise FrontmatterError(f"cannot parse frontmatter line {i + 1}: {line!r}")
        key, rest = m.group(1), m.group(2).strip()
        if key in data:
            raise FrontmatterError(f"duplicate frontmatter key '{key}'")
        keys.append(key)
        i += 1
        block: list[str] = []
        while i < end and (not lines[i].strip() or lines[i][0] in " \t"):
            block.append(lines[i])
            i += 1
        while block and not block[-1].strip():
            block.pop()
        if rest in (">", ">-", "|", "|-", ">+", "|+"):
            stripped = [b.strip() for b in block]
            data[key] = (" ".join(s for s in stripped if s) if rest.startswith(">") else "\n".join(stripped)).strip()
        elif rest == "" and block:
            items = [b.strip() for b in block if b.strip()]
            if all(it.startswith("- ") or it == "-" for it in items):
                data[key] = [_parse_scalar(it[1:]) for it in items]
            else:
                sub = {}
                for it in items:
                    sm = re.match(r"^([^:]+):(.*)$", it)
                    if sm:
                        sub[sm.group(1).strip()] = _parse_scalar(sm.group(2))
                data[key] = sub
        else:
            if block:  # plain multi-line scalar continuation
                rest = " ".join([rest] + [b.strip() for b in block if b.strip()])
            data[key] = _parse_scalar(rest)
    return data, end + 1, keys


def find_skills(paths: list[Path]) -> list[Path]:
    """Expand paths to the skill directories they contain."""
    found: list[Path] = []
    for p in paths:
        if p.is_file() and p.name == "SKILL.md":
            found.append(p.parent)
        elif p.is_dir():
            if (p / "SKILL.md").is_file():
                found.append(p)
            else:
                for f in sorted(p.rglob("SKILL.md")):
                    if not any(part.startswith(".") or part == "node_modules" for part in f.relative_to(p).parts[:-1]):
                        found.append(f.parent)
    seen, out = set(), []
    for d in found:
        r = d.resolve()
        if r not in seen:
            seen.add(r)
            out.append(d)
    return out


def check_skill(skill_dir: Path) -> list[Finding]:
    out: list[Finding] = []
    skill_md = skill_dir / "SKILL.md"
    rel = str(skill_md)

    def add(sev, rule, msg, line=0, path=rel):
        out.append(Finding(sev, rule, msg, path, line))

    try:
        text = skill_md.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        add("error", "encoding", "SKILL.md is not valid UTF-8")
        return out
    if text.startswith("﻿"):
        add("warning", "bom", "SKILL.md starts with a UTF-8 BOM; some loaders will not see the frontmatter")
        text = text[1:]

    try:
        fm, body_start, _keys = parse_frontmatter(text)
    except FrontmatterError as e:
        add("error", "frontmatter", str(e), 1)
        return out

    # --- name -------------------------------------------------------------
    name = fm.get("name")
    if not name:
        add("error", "name-missing", "frontmatter has no 'name'")
    elif not isinstance(name, str):
        add("error", "name-type", "'name' must be a string")
    else:
        if len(name) > MAX_NAME:
            add("error", "name-length", f"'name' is {len(name)} chars; max is {MAX_NAME}")
        if not NAME_RE.match(name):
            add("error", "name-format", f"'name' {name!r} must be lowercase letters, digits and single hyphens")
        for w in RESERVED_WORDS:
            if w in name:
                add("warning", "name-reserved", f"'name' contains reserved word {w!r}; some platforms reject it")
        if name != skill_dir.resolve().name:
            add("warning", "name-dir-mismatch", f"'name' {name!r} differs from directory name {skill_dir.resolve().name!r}")

    # --- description ------------------------------------------------------
    desc = fm.get("description")
    if not desc:
        add("error", "description-missing", "frontmatter has no 'description'; the agent cannot know when to load this skill")
    elif not isinstance(desc, str):
        add("error", "description-type", "'description' must be a string")
    else:
        if len(desc) > MAX_DESCRIPTION:
            add("error", "description-length", f"'description' is {len(desc)} chars; max is {MAX_DESCRIPTION}")
        if len(desc) < MIN_DESCRIPTION:
            add("warning", "description-short", f"'description' is only {len(desc)} chars; say what it does AND when to use it")
        if "<" in desc and ">" in desc and re.search(r"<[a-zA-Z/][^>]*>", desc):
            add("error", "description-xml", "'description' must not contain XML/HTML tags")
        low = desc.lower()
        if not any(h in low for h in TRIGGER_HINTS):
            add("warning", "description-trigger", "'description' does not say when to use the skill (e.g. 'Use when ...')")
        if re.match(r"^(i|i'm|i am|you|you can)\b", low):
            add("warning", "description-person", "write 'description' in the third person ('Extracts…'), not 'I'/'You'")

    for k in fm:
        if k not in KNOWN_KEYS:
            add("warning", "unknown-key", f"unknown frontmatter key '{k}'")

    at = fm.get("allowed-tools")
    if at is not None and not isinstance(at, (str, list)):
        add("error", "allowed-tools-type", "'allowed-tools' must be a string or list")

    # --- body -------------------------------------------------------------
    lines = text.splitlines()
    body = lines[body_start:]
    if not any(l.strip() for l in body):
        add("error", "body-empty", "SKILL.md has no instructions after the frontmatter")
    elif len(body) > MAX_BODY_LINES:
        add("warning", "body-long", f"SKILL.md body is {len(body)} lines; keep it under {MAX_BODY_LINES} and move detail to reference files")

    in_code = False
    for n, line in enumerate(body, start=body_start + 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
        refs = [m.group(1) for m in LINK_RE.finditer(line)]
        if not in_code:
            refs += [m.group(1) for m in PATH_RE.finditer(line)]
        for ref in refs:
            target = ref.split("#", 1)[0].split("?", 1)[0]
            if not target or re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("/"):
                continue
            if "\\" in ref:
                add("warning", "windows-path", f"use forward slashes in paths: {ref}", n)
                continue
            if not (skill_dir / target).exists():
                add("error", "broken-reference", f"referenced file does not exist: {target}", n)
        if "\\" in line and not in_code and re.search(r"\b(?:scripts|references?)\\\w", line):
            add("warning", "windows-path", "use forward slashes in paths", n)

    # --- other files ------------------------------------------------------
    for f in sorted(skill_dir.rglob("*")):
        if not f.is_file() or any(p.startswith(".git") for p in f.relative_to(skill_dir).parts):
            continue
        frel = str(f)
        size = f.stat().st_size
        if size > MAX_FILE_BYTES:
            add("warning", "large-file", f"file is {size // 1024} KiB; large files bloat the skill bundle", path=frel)
        if f.name in (".env", "credentials.json", "id_rsa", "id_ed25519"):
            add("error", "secret-file", f"skill bundles a likely secrets file: {f.name}", path=frel)
            continue
        if size > 1024 * 1024:
            continue
        try:
            content = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for ln, l in enumerate(content.splitlines(), 1):
            for label, rx in SECRET_PATTERNS:
                if rx.search(l):
                    add("error", "secret", f"possible {label} in file", ln, path=frel)
        if f.suffix in (".sh", ".py", ".js", ".ts") and f.parent.name == "scripts":
            if f.suffix == ".sh" and not content.startswith("#!"):
                add("warning", "script-shebang", "shell script has no shebang line", 1, path=frel)

    return out


def check_paths(paths: list[Path]) -> tuple[list[Path], list[Finding]]:
    skills = find_skills(paths)
    findings: list[Finding] = []
    names: dict[str, Path] = {}
    for s in skills:
        findings.extend(check_skill(s))
        try:
            fm, _, _ = parse_frontmatter((s / "SKILL.md").read_text(encoding="utf-8").lstrip("﻿"))
            n = fm.get("name")
            if isinstance(n, str) and n:
                if n in names:
                    findings.append(Finding("error", "name-duplicate",
                                            f"skill name {n!r} is also used by {names[n] / 'SKILL.md'}",
                                            str(s / "SKILL.md")))
                else:
                    names[n] = s
        except (FrontmatterError, UnicodeDecodeError):
            pass
    return skills, findings
