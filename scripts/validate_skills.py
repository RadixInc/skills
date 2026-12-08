#!/usr/bin/env python3
"""Validate every skill under plugins/*/skills/ and the plugin manifests."""
import json
import re
import sys
from fnmatch import fnmatchcase
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
# Claude.ai uploads, the Skills API and the Agent Skills spec reject any other top-level key.
ALLOWED_FRONTMATTER_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
APPROVALS_ADR = ROOT / "docs" / "adr" / "20261208-claude-approves-on-l2-and-l3-repos.md"
PROTECTED_APPROVAL_SAMPLES = [
    ".claude/approvals.yml",
    ".github/workflows/validate.yml",
    ".gitlab-ci.yml",
    ".circleci/config.yml",
    "Jenkinsfile",
    "AGENTS.md",
    "package.json",
    "npm-shrinkwrap.json",
    "pnpm-workspace.yaml",
    ".yarnrc.yml",
    "bun.lock",
    "bun.lockb",
    "deno.json",
    "deno.lock",
    "services/api/deno.lock",
    "auth/session.ts",
    "src/auth/session.ts",
    "Cargo.toml",
    "Cargo.lock",
    "Gemfile",
    "Gemfile.lock",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "composer.json",
    "composer.lock",
    "Pipfile",
    "Pipfile.lock",
    ".npmrc",
    ".env",
    ".env.local",
    "docker-compose.yml",
    "compose.yml",
    "compose.yaml",
    "deploy/compose.yml",
    "deploy/compose.yaml",
    "Makefile",
]
LOW_RISK_APPROVAL_SAMPLE = "plugins/underwriting/skills/rent-roll-compare/SKILL.md"

errors: list[str] = []


def parse_inline_verdict(text: str) -> dict[str, int | str]:
    match = re.search(r"verdict:\s*\{\s*claude:\s*(\w+),\s*seats:\s*(\d+)\s*\}", text)
    if not match:
        return {}
    return {"claude": match.group(1), "seats": int(match.group(2))}


def parse_approvals_policy(path: Path) -> list[dict]:
    rules: list[dict] = []
    current: dict | None = None
    collecting_paths = False

    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if line.startswith("  - purpose:"):
            current = {"paths": [], "override": []}
            rules.append(current)
            collecting_paths = False
            continue
        if current is None:
            continue
        if stripped.startswith("paths: ["):
            current["paths"] = re.findall(r'"([^"]+)"', stripped)
            collecting_paths = False
            continue
        if stripped == "paths:":
            current["paths"] = []
            collecting_paths = True
            continue
        if collecting_paths and line.startswith("      - "):
            current["paths"].append(stripped[2:].strip('"'))
            continue
        if collecting_paths and not line.startswith("      "):
            collecting_paths = False
        if stripped.startswith("verdict:"):
            current["verdict"] = parse_inline_verdict(stripped)
        elif stripped.startswith("- { if:"):
            current["override"].append(parse_inline_verdict(stripped))

    return rules


def path_matches(pattern: str, path: str) -> bool:
    path = path.lstrip("./")
    pattern = pattern.lstrip("./")
    return pattern == "**" or fnmatchcase(path, pattern)


def matching_rule(path: str, rules: list[dict]) -> dict | None:
    for rule in rules:
        if any(path_matches(pattern, path) for pattern in rule.get("paths", [])):
            return rule
    return None


def resolve_approvals_verdict(paths: list[str], rules: list[dict], claude_review_passed: bool) -> dict[str, int | str]:
    verdicts = []
    for path in paths:
        rule = matching_rule(path, rules)
        if not rule:
            return {}
        verdict = rule.get("verdict", {})
        if claude_review_passed and rule.get("override"):
            verdict = rule["override"][0]
        verdicts.append(verdict)

    claude = "comments" if any(verdict.get("claude") == "comments" for verdict in verdicts) else "approves"
    seats = max(int(verdict.get("seats", 0)) for verdict in verdicts)
    return {"claude": claude, "seats": seats}

# Files more than one skill ships. Each skill is zipped on its own, so it carries its own copy;
# the first path is the source, and every copy must match it byte for byte.
SHARED_FILES = [
    ["plugins/underwriting/skills/deal-data-blocks/scripts/blocks_lib.js",
     "plugins/underwriting/skills/offering-memorandum/scripts/blocks_lib.js"],
    ["plugins/underwriting/skills/deal-data-blocks/references/blocks-schema.md",
     "plugins/underwriting/skills/offering-memorandum/references/blocks-schema.md"],
    ["plugins/underwriting/skills/deal-data-blocks/references/block-catalog.md",
     "plugins/underwriting/skills/offering-memorandum/references/block-catalog.md"],
    ["plugins/underwriting/skills/deal-data-blocks/references/client-model.md",
     "plugins/underwriting/skills/offering-memorandum/references/client-model.md"],
    ["plugins/underwriting/skills/deal-data-blocks/references/brand-profile.md",
     "plugins/underwriting/skills/offering-memorandum/references/brand-profile.md"],
    ["plugins/underwriting/skills/deal-data-blocks/assets/brand-radix-default.json",
     "plugins/underwriting/skills/offering-memorandum/assets/brand-radix-default.json"],
]


def fail(path: Path, message: str) -> None:
    errors.append(f"{path.relative_to(ROOT)}: {message}")


def parse_frontmatter(block: str) -> dict[str, str]:
    """Read top-level `key: value` pairs, joining indented continuation lines.

    Covers plain, quoted and folded (`>` / `|`) scalars, which is all a skill needs.
    """
    meta: dict[str, str] = {}
    key = None
    for line in block.splitlines():
        if line[:1] in (" ", "\t") and key:
            meta[key] = f"{meta[key]} {line.strip()}".strip()
            continue
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not match:
            key = None
            continue
        key, value = match.group(1), match.group(2).strip()
        if value in (">", "|", ">-", "|-"):
            value = ""
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        meta[key] = value
    return meta


def check_skill(skill_md: Path) -> None:
    text = skill_md.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(text)
    if not match:
        fail(skill_md, "missing YAML frontmatter")
        return
    meta = parse_frontmatter(match.group(1))

    for key in sorted(set(meta) - ALLOWED_FRONTMATTER_KEYS):
        hint = " (the version comes from plugin.json and is stamped in at build time)" if key == "version" else ""
        fail(skill_md, f"frontmatter key '{key}' is not allowed; Claude.ai uploads reject it{hint}")

    name = meta.get("name")
    description = meta.get("description")
    folder = skill_md.parent.name

    if not isinstance(name, str) or not name:
        fail(skill_md, "frontmatter needs a `name`")
    else:
        if name != folder:
            fail(skill_md, f"name '{name}' does not match folder '{folder}'")
        if not NAME_RE.match(name) or len(name) > MAX_NAME:
            fail(skill_md, f"name '{name}' must be kebab-case and at most {MAX_NAME} characters")

    if not isinstance(description, str) or not description.strip():
        fail(skill_md, "frontmatter needs a `description`")
    elif len(description) > MAX_DESCRIPTION:
        fail(skill_md, f"description is {len(description)} characters, limit is {MAX_DESCRIPTION}")


def check_regular_files(skill_dir: Path) -> None:
    """Skills ship as zips, and a symlink would be read through to its target. Allow regular files only."""
    for path in sorted(skill_dir.rglob("*")):
        rel = path.relative_to(skill_dir)
        if any(part in {".DS_Store", "__pycache__"} for part in rel.parts):
            continue
        if path.is_symlink():
            fail(path, "is a symlink; skills may contain regular files only")
        elif not (path.is_file() or path.is_dir()):
            fail(path, "is not a regular file or folder")


def check_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(path, f"invalid JSON: {exc}")
        return {}


def check_approvals_policy() -> None:
    approvals_path = ROOT / ".claude" / "approvals.yml"
    if not approvals_path.is_file():
        return
    if not APPROVALS_ADR.is_file():
        fail(approvals_path, f"cites missing {APPROVALS_ADR.relative_to(ROOT)}")

    rules = parse_approvals_policy(approvals_path)
    if len(rules) != 2:
        fail(approvals_path, "expected protected-path rule plus catch-all rule")
        return

    protected_rule, catch_all_rule = rules
    if catch_all_rule.get("paths") != ["**"]:
        fail(approvals_path, "catch-all rule must come after the protected-path rule")
    if protected_rule.get("override"):
        fail(approvals_path, "protected-path rule must not have an approval override")

    expected_protected = {"claude": "comments", "seats": 2}
    expected_low_risk = {"claude": "approves", "seats": 1}

    for sample in PROTECTED_APPROVAL_SAMPLES:
        if resolve_approvals_verdict([sample], rules, claude_review_passed=True) != expected_protected:
            fail(approvals_path, f"protected sample '{sample}' must resolve to Claude comments and 2 seats")

    mixed_verdict = resolve_approvals_verdict(
        [LOW_RISK_APPROVAL_SAMPLE, "package.json"],
        rules,
        claude_review_passed=True,
    )
    if mixed_verdict != expected_protected:
        fail(approvals_path, "a PR touching package.json must resolve to Claude comments and 2 seats")

    auth_verdict = resolve_approvals_verdict(["auth/session.ts"], rules, claude_review_passed=True)
    if auth_verdict != expected_protected:
        fail(approvals_path, "a PR touching auth/ must resolve to Claude comments and 2 seats")

    low_risk_verdict = resolve_approvals_verdict([LOW_RISK_APPROVAL_SAMPLE], rules, claude_review_passed=True)
    if low_risk_verdict != expected_low_risk:
        fail(approvals_path, "low-risk paths with a passing Claude review must resolve to Claude approves and 1 seat")


def main() -> int:
    marketplace_path = ROOT / ".claude-plugin" / "marketplace.json"
    marketplace = check_json(marketplace_path)
    skill_owner: dict[str, str] = {}
    check_approvals_policy()

    for plugin in marketplace.get("plugins", []):
        plugin_dir = (ROOT / plugin.get("source", "")).resolve()
        if not plugin_dir.is_relative_to(ROOT):
            fail(marketplace_path, f"plugin '{plugin.get('name')}' source resolves outside the repository")
            continue
        manifest = plugin_dir / ".claude-plugin" / "plugin.json"
        if not manifest.is_file():
            fail(marketplace_path, f"plugin '{plugin.get('name')}' has no {manifest.relative_to(ROOT)}")
            continue
        meta = check_json(manifest)
        if meta.get("name") != plugin.get("name"):
            fail(manifest, "name does not match marketplace.json")
        # plugin.json is the only place a version lives. Claude Code ignores the marketplace
        # entry's version when plugin.json has one, and the docs say not to set both.
        if "version" in plugin:
            fail(marketplace_path, f"plugin '{plugin.get('name')}' sets a version; remove it, plugin.json owns the version")
        if not SEMVER_RE.match(str(meta.get("version", ""))):
            fail(manifest, "needs a `version` in MAJOR.MINOR.PATCH form")

        mcp = plugin_dir / ".mcp.json"
        if mcp.is_file():
            check_json(mcp)

        # The folder name is the plugin's slug in release tags (underwriting-v1.0.0).
        if not NAME_RE.match(plugin_dir.name):
            fail(manifest, f"plugin folder '{plugin_dir.name}' must be lowercase kebab-case; release tags use it")

        skills_dir = plugin_dir / "skills"
        for child in sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []:
            if child.is_symlink():
                fail(child, "is a symlink; skills may contain regular files only")
                continue
            if child.is_dir():
                check_regular_files(child)
                skill_md = child / "SKILL.md"
                if skill_md.is_file():
                    # Skill names become zip names and public download URLs, so they stay unique across plugins.
                    if child.name in skill_owner:
                        fail(skill_md, f"skill '{child.name}' also exists in plugin '{skill_owner[child.name]}'")
                    skill_owner[child.name] = plugin.get("name", plugin_dir.name)
                    check_skill(skill_md)
                else:
                    fail(child, "skill folder has no SKILL.md")

    for group in SHARED_FILES:
        source = ROOT / group[0]
        if not source.is_file():
            fail(source, "shared source file is missing")
            continue
        for copy in group[1:]:
            target = ROOT / copy
            if not target.is_file() or target.read_bytes() != source.read_bytes():
                fail(target, f"must be an exact copy of {group[0]}; edit the source and copy it over")

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
