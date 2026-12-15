#!/usr/bin/env python3
"""Validate every skill under plugins/*/skills/ and the plugin manifests."""
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
# Claude.ai uploads, the Skills API and the Agent Skills spec reject any other top-level key.
ALLOWED_FRONTMATTER_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}

errors: list[str] = []

# Files more than one skill ships. Each skill is zipped on its own, so it carries its own copy;
# the first path is the source, and every copy must match it byte for byte.
# None today. The skills that shared files live on the pending-org-verification branch.
SHARED_FILES: list[list[str]] = []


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


# Microsoft 365 Copilot packages (scripts/build_m365_package.py). One folder per plugin folder.
M365_DIR = ROOT / "packaging" / "microsoft-365"
M365_BUILD_OWNED = {"version", "agentSkills"}
M365_ICON_SIZES = {"color": (192, 192), "outline": (32, 32)}
M365_MAX_SKILL_CHARS = 20000  # Microsoft recommends a SKILL.md under 20,000 characters
GUID_RE = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


def png_size(path: Path):
    data = path.read_bytes()[:24]
    return struct.unpack(">II", data[16:24]) if data[:8] == b"\x89PNG\r\n\x1a\n" else None


def check_m365_packages(plugin_dirs: dict[str, Path]) -> None:
    """Check each Microsoft 365 template against the plugin it packages. The zip itself is checked at build time."""
    if not M365_DIR.is_dir():
        return
    for pack_dir in sorted(p for p in M365_DIR.iterdir() if p.is_dir()):
        template_path = pack_dir / "manifest.template.json"
        plugin_dir = plugin_dirs.get(pack_dir.name)
        if plugin_dir is None:
            fail(pack_dir, f"no plugin folder '{pack_dir.name}' in the marketplace for this package")
            continue
        if not template_path.is_file():
            fail(pack_dir, "has no manifest.template.json")
            continue
        template = check_json(template_path)
        for key in sorted(M365_BUILD_OWNED & set(template)):
            fail(template_path, f"sets `{key}`; the build fills it in from the plugin")
        if not GUID_RE.match(str(template.get("id", ""))):
            fail(template_path, "`id` must be a lowercase GUID (the Microsoft 365 app id)")
        if len(template.get("name", {}).get("short", "")) > 30:
            fail(template_path, "name.short is over 30 characters")
        for key, want in M365_ICON_SIZES.items():
            icon = pack_dir / template.get("icons", {}).get(key, f"{key}.png")
            if not icon.is_file():
                fail(icon, f"{key} icon is missing")
            elif png_size(icon) != want:
                fail(icon, f"{key} icon must be a {want[0]}x{want[1]} PNG")
        mcp_path = plugin_dir / ".mcp.json"
        servers = check_json(mcp_path).get("mcpServers", {}) if mcp_path.is_file() else {}
        for conn in template.get("agentConnectors", []):
            remote = conn.get("toolSource", {}).get("remoteMcpServer", {})
            if "mcpServerUrl" in remote or "referenceId" in remote.get("authorization", {}):
                fail(template_path, f"connector '{conn.get('id')}' sets mcpServerUrl or referenceId; the build fills them in")
            if conn.get("id") not in servers:
                fail(template_path, f"connector '{conn.get('id')}' has no server of that name in {mcp_path.relative_to(ROOT)}")
        for skill_md in sorted((plugin_dir / "skills").glob("*/SKILL.md")):
            size = len(skill_md.read_text(encoding="utf-8"))
            if size >= M365_MAX_SKILL_CHARS:
                fail(skill_md, f"{size} characters; Microsoft 365 Copilot recommends under {M365_MAX_SKILL_CHARS:,}")


def main() -> int:
    marketplace_path = ROOT / ".claude-plugin" / "marketplace.json"
    marketplace = check_json(marketplace_path)
    skill_owner: dict[str, str] = {}
    plugin_dirs: dict[str, Path] = {}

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
        plugin_dirs[plugin_dir.name] = plugin_dir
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

    check_m365_packages(plugin_dirs)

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
