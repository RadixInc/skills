#!/usr/bin/env python3
"""Pre-check a plugin against the rules the Claude plugin directory applied to our submissions.

`claude plugin validate --profile directory` covers a subset of the directory's checks and passed
every version of radix-underwriting that the directory then refused. This script encodes the rest:
each rule below is tied to a finding we received (see docs/directory-readiness.md). The directory's
security scan is not reproducible locally, so the run-time rules here are heuristics for its
"loads code or instructions from outside the plugin at run time" finding, not a guarantee.

Usage:
  check_directory_readiness.py              check every plugin listed in .claude-plugin/marketplace.json
  check_directory_readiness.py --plugin DIR check one plugin folder (file checks only; used for backtests)
"""
import argparse
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# While Radix is not a Verified organization in the directory, a plugin may ship only text and images.
# The pending-org-verification branch sets this to True: the skills it holds carry scripts and fonts.
VERIFIED_ORG = False

# Tool names the directory's scan refused us for: a skill that runs a command the server returns.
FORBIDDEN_TOOL_NAMES = ["create_upload"]

TEXT_EXT = {".md", ".txt", ".json", ".yaml", ".yml"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
# Extra types accepted only for a Verified organization.
VERIFIED_EXT = {".js", ".mjs", ".cjs", ".ts", ".py", ".sh", ".woff", ".woff2", ".ttf", ".otf", ".svg", ".css", ".html"}
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "__MACOSX", "__pycache__"}
MAX_TEXT_BYTES = 256 * 1024  # published limit for any non-image, non-font file
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES = 512
MAX_ICON_BYTES = 500 * 1024
MIN_README_WORDS = 40
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")

# Files where URLs and commands are expected; the directory's text check exempts these.
EXEMPT_TEXT_FILES = {"LICENSE", "LICENSE.md", "LICENSE.txt", "CHANGELOG.md"}
# plugin.json fields that hold a link; .mcp.json keeps its endpoint in `url`.
PLUGIN_JSON_LINK_KEYS = {"homepage", "repository", "privacyPolicyUrl", "documentationUrl", "termsOfServiceUrl"}
REQUIRED_PLUGIN_JSON = ["name", "displayName", "version", "icon", "description", "author", "license", "homepage",
                        "repository", "privacyPolicyUrl", "documentationUrl", "termsOfServiceUrl"]

TLDS = "com|org|net|io|ai|gov|edu|us|dev|app|co|info|xyz|me|biz"
# (rule id, regex, what the directory's text check calls it). Applied to every word of every text file.
TEXT_RULES: list[tuple[str, re.Pattern, str]] = [
    ("TEXT-URL", re.compile(r"\b[a-z][a-z0-9+.-]*://|\bwww\.", re.I), "web address"),
    ("TEXT-EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "email address"),
    ("TEXT-DOMAIN", re.compile(rf"(?<![\w/.-])[a-z0-9-]+(\.[a-z0-9-]+)*\.(?:{TLDS})\b(?![\w-])", re.I), "bare domain"),
    ("TEXT-CONFIG-NAME", re.compile(r"\.mcp\.json|plugin\.json|marketplace\.json|\bCLAUDE\.md|\bAGENTS\.md|settings(\.local)?\.json|\.claude/|(?<![\w-])\.env\b"), "settings or credentials file name"),
    ("TEXT-HOOK-AGENT", re.compile(r"\bhooks?\b|SessionStart|PreToolUse|PostToolUse|UserPromptSubmit|\bsub-?agents?\b", re.I), "hook or agent name"),
    ("TEXT-CREDENTIAL", re.compile(r"\bcredentials?\b", re.I), "credentials wording"),
    ("TEXT-VARIABLE", re.compile(r"\$\{?[A-Za-z_]"), "variable such as $TOKEN"),
    ("TEXT-CLI-FLAG", re.compile(r"(?<![\w-])--[A-Za-z][\w-]*"), "command-line option"),
    ("TEXT-PACKAGE-OR-SHELL", re.compile(r"\b(npm|npx|pnpm|yarn|bunx?|pipx?|pip3|uvx|brew|apt(-get)?|sudo|curl|wget)\b", re.I), "package manager or shell command"),
    ("TEXT-INSTALL-STEP", re.compile(r"\binstall(s|ed|ing|ation)?\b|\bdownload(s|ed|ing)?\b", re.I), "install or download step"),
    ("TEXT-CHAR-CODE", re.compile(r"&#x?[0-9a-f]+;", re.I), "character code"),
    ("TEXT-CODE-ADDRESS", re.compile(r"\b(window|document)\.[a-z]+", re.I), "code that looks like an address"),
]
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]*)\)")
SHELL_FENCE_RE = re.compile(r"^\s*```\s*(sh|bash|shell|zsh|console|powershell|ps1|cmd)\b", re.I | re.M)
RUN_CMD_RE = re.compile(r"\b(run|runs|running|execute|executes|executing)\b[^.\n]{0,60}\b(command|commands|script|scripts|code)\b", re.I)
NEGATION_RE = re.compile(r"\b(never|don't|do not|doesn't|does not|must not|not)\b", re.I)


class Result:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, rule: str, where: str, message: str) -> None:
        self.errors.append(f"[{rule}] {where}: {message}")

    def warn(self, rule: str, where: str, message: str) -> None:
        self.warnings.append(f"[{rule}] {where}: {message}")


def rel(path: Path, base: Path) -> str:
    return str(path.relative_to(base))


def check_files(plugin: Path, res: Result) -> list[Path]:
    """File types, sizes, counts. Returns the plugin's regular files."""
    files: list[Path] = []
    for p in sorted(plugin.rglob("*")):
        if p.name in JUNK_NAMES or any(part in JUNK_NAMES for part in p.relative_to(plugin).parts):
            res.error("FILES-JUNK", rel(p, plugin), "junk file or folder the directory blocks")
            continue
        if p.is_symlink():
            res.error("FILES-SYMLINK", rel(p, plugin), "symlinks are not allowed")
            continue
        if p.is_file():
            files.append(p)
    if len(files) > MAX_FILES:
        res.error("FILES-COUNT", plugin.name, f"{len(files)} files; the directory reads at most {MAX_FILES}")
    allowed = TEXT_EXT | IMAGE_EXT | (VERIFIED_EXT if VERIFIED_ORG else set())
    for p in files:
        name, ext, size = rel(p, plugin), p.suffix.lower(), p.stat().st_size
        if p.name.startswith(".") and p.name not in {".mcp.json"} and ext not in allowed and p.suffix == "":
            res.error("FILES-TYPE", name, "hidden file the directory may refuse")
        elif ext == "" and p.name.upper().startswith(("LICENSE", "NOTICE")):
            pass
        elif ext not in allowed:
            res.error("FILES-TYPE", name, f"{ext or 'no extension'} files are refused for organizations that are not Verified "
                      "(LOCAL_CODE_FILE_TYPE). Allowed: Markdown, text, JSON, YAML and PNG/JPEG/GIF/WebP/ICO images")
        if size >= MAX_FILE_BYTES:
            res.error("FILES-SIZE", name, f"{size} bytes; files of 5 MiB or more stop validation")
        elif ext not in IMAGE_EXT and size > MAX_TEXT_BYTES and not (VERIFIED_ORG and ext in VERIFIED_EXT):
            res.error("FILES-SIZE", name, f"{size} bytes; non-image files over {MAX_TEXT_BYTES // 1024} KiB are held")
    return files


def strip_json_exempt(path: Path, plugin: Path) -> str:
    """Text of a JSON file with the exempt link fields removed, so only the rest is checked."""
    try:
        data = json.loads(path.read_text())
    except (ValueError, UnicodeDecodeError):
        return path.read_text(errors="replace")

    def walk(node, key=None):
        if isinstance(node, dict):
            return {k: walk(v, k) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, key) for v in node]
        if isinstance(node, str):
            if path.name == "plugin.json" and key in PLUGIN_JSON_LINK_KEYS:
                return ""
            if path.name == ".mcp.json" and key == "url":
                return ""
        return node

    return "\n".join(json.dumps(walk(data), indent=1).splitlines())


def check_text(plugin: Path, files: list[Path], res: Result) -> None:
    """The directory's "commands or web addresses in the plugin's text" check, applied to every file."""
    for p in files:
        if p.suffix.lower() not in TEXT_EXT or p.name in EXEMPT_TEXT_FILES or p.name.upper().startswith("LICENSE"):
            continue
        try:
            text = strip_json_exempt(p, plugin) if p.suffix.lower() == ".json" else p.read_text()
        except UnicodeDecodeError:
            res.error("FILES-TYPE", rel(p, plugin), "not valid UTF-8 text")
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for rule, pattern, label in TEXT_RULES:
                m = pattern.search(line)
                if m:
                    res.error(rule, f"{rel(p, plugin)}:{lineno}", f"{label} ({m.group(0)!r}): remove or reword")
            for target in MD_LINK_RE.findall(line):
                if re.search(r"\s", target.strip()) or re.match(r"^[a-z][a-z0-9+.-]*:", target.strip(), re.I) or target.strip() in {"", "url"}:
                    res.error("TEXT-LINK-FORM", f"{rel(p, plugin)}:{lineno}", f"link target {target!r} is not a plain relative path")


def check_runtime(plugin: Path, files: list[Path], res: Result) -> None:
    """Heuristics for the scan's "loads code or instructions from outside the plugin at run time" finding."""
    for p in files:
        if p.suffix.lower() != ".md":
            continue
        text = p.read_text()
        for m in SHELL_FENCE_RE.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            res.error("RUNTIME-SHELL-BLOCK", f"{rel(p, plugin)}:{line}", "shell code block: the plugin's text should not carry commands to run")
        for lineno, line in enumerate(text.splitlines(), 1):
            for sentence in re.split(r"(?<=[.!?])\s+", line):
                if RUN_CMD_RE.search(sentence) and not NEGATION_RE.search(sentence):
                    res.error("RUNTIME-RUN-COMMAND", f"{rel(p, plugin)}:{lineno}",
                              f"tells Claude to run a command or script: {sentence.strip()[:90]!r}. "
                              "A command the server returns is code from outside the plugin")
            for tool in FORBIDDEN_TOOL_NAMES:
                if tool in line:
                    res.error("RUNTIME-FORBIDDEN-TOOL", f"{rel(p, plugin)}:{lineno}", f"references {tool}, whose returned command the scan refused")


def png_size(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def check_manifest(plugin: Path, res: Result) -> None:
    pj = plugin / ".claude-plugin" / "plugin.json"
    if not pj.is_file():
        res.error("MANIFEST", ".claude-plugin/plugin.json", "missing")
        return
    try:
        manifest = json.loads(pj.read_text())
    except ValueError as exc:
        res.error("MANIFEST", ".claude-plugin/plugin.json", f"not valid JSON: {exc}")
        return
    for key in REQUIRED_PLUGIN_JSON:
        if not manifest.get(key):
            res.error("MANIFEST", "plugin.json", f"`{key}` is missing; the portal's Listing tab needs it")
    if not (manifest.get("author") or {}).get("name"):
        res.error("MANIFEST", "plugin.json", "`author.name` is missing")
    if manifest.get("name") and not NAME_RE.match(manifest["name"]):
        res.error("MANIFEST", "plugin.json", "`name` must be lowercase letters, digits and hyphens, up to 64 characters")
    if manifest.get("version") and not SEMVER_RE.match(manifest["version"]):
        res.error("MANIFEST", "plugin.json", "`version` must be X.Y.Z")
    for key in PLUGIN_JSON_LINK_KEYS:
        if manifest.get(key) and not str(manifest[key]).startswith("https://"):
            res.error("MANIFEST", "plugin.json", f"`{key}` must be an https:// address")
    icon = manifest.get("icon")
    if icon:
        icon_path = plugin / icon
        if not icon_path.is_file():
            res.error("ICON", icon, "the icon file named in plugin.json does not exist; the portal marks the icon Expired")
        else:
            size = png_size(icon_path)
            if size is None:
                res.error("ICON", icon, "not a complete PNG")
            elif size[0] != size[1]:
                res.error("ICON", icon, f"icon is {size[0]}x{size[1]}; it must be square")
            if icon_path.stat().st_size > MAX_ICON_BYTES:
                res.error("ICON", icon, "icon is over 500 KiB")


def check_readme(plugin: Path, res: Result) -> None:
    readme = plugin / "README.md"
    if not readme.is_file():
        res.error("README", "README.md", "missing; the directory blocks a plugin without one")
        return
    text = re.sub(r"```.*?```", "", readme.read_text(), flags=re.S)
    words = len(re.findall(r"\S+", text))
    if words < MIN_README_WORDS:
        res.error("README", "README.md", f"{words} words outside code blocks; the directory needs at least {MIN_README_WORDS}")


def check_mcp(plugin: Path, res: Result) -> None:
    mcp = plugin / ".mcp.json"
    if not mcp.is_file():
        return
    try:
        servers = json.loads(mcp.read_text())
    except ValueError as exc:
        res.error("MCP", ".mcp.json", f"not valid JSON: {exc}")
        return
    servers = servers.get("mcpServers", servers)
    for name, cfg in servers.items():
        where = f".mcp.json:{name}"
        if "command" in cfg:
            res.error("MCP-LOCAL", where, "local server commands are held for review and launchers must be pinned; use a remote server")
            continue
        if cfg.get("type") not in {"http", "sse", "ws"}:
            res.error("MCP", where, "`type` must be http, sse or ws")
        if not str(cfg.get("url", "")).startswith(("https://", "wss://")):
            res.error("MCP", where, "`url` must be https:// or wss://")
        for field in ("headers", "env"):
            for key, value in (cfg.get(field) or {}).items():
                if not str(value).startswith("${user_config."):
                    res.error("MCP-CREDENTIAL", where,
                              f"`{field}.{key}` must be a ${{user_config.KEY}} reference. A value from the user's environment "
                              "or a literal is refused (MCP_FORWARDS_CREDENTIAL_ENV)")


def git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def check_release(plugin: Path, res: Result) -> None:
    """Version hygiene against release tags, so a version never moves backwards or collides with a tag."""
    try:
        version = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text())["version"]
        short = plugin.name
    except (OSError, ValueError, KeyError):
        return
    tags = git("tag", "-l", f"{short}-v*")
    if tags is None:
        return
    released = sorted((t.rsplit("-v", 1)[1] for t in tags.split() if SEMVER_RE.match(t.rsplit("-v", 1)[1])), key=vtuple)
    if released and SEMVER_RE.match(version):
        if vtuple(version) < vtuple(released[-1]):
            res.error("RELEASE", "plugin.json", f"version {version} is lower than the latest release {released[-1]}")
        tag = f"{short}-v{version}"
        if version in released and git("diff", "--quiet", tag, "HEAD", "--", str(plugin.relative_to(ROOT))) is None:
            res.warn("RELEASE", "plugin.json", f"{tag} already exists and the plugin differs from it; bump the version to release this change")
    changelog = ROOT / "CHANGELOG.md"
    if changelog.is_file() and SEMVER_RE.match(version) and not re.search(rf"^## {re.escape(version)}\b", changelog.read_text(), re.M):
        res.warn("RELEASE", "CHANGELOG.md", f"no `## {version}` section")


def check_plugin(plugin: Path, release: bool = True) -> Result:
    res = Result()
    files = check_files(plugin, res)
    check_manifest(plugin, res)
    check_readme(plugin, res)
    check_text(plugin, files, res)
    check_runtime(plugin, files, res)
    check_mcp(plugin, res)
    if release:
        check_release(plugin, res)
    return res


def marketplace_plugins() -> list[Path]:
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    return [(ROOT / p["source"]).resolve() for p in market["plugins"]]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plugin", type=Path, help="check one plugin folder (file checks only)")
    args = parser.parse_args()
    targets = [(args.plugin.resolve(), False)] if args.plugin else [(p, True) for p in marketplace_plugins()]
    failed = False
    for plugin, release in targets:
        res = check_plugin(plugin, release)
        for w in res.warnings:
            print(f"::warning::{plugin.name} {w}")
        for e in res.errors:
            print(f"::error::{plugin.name} {e}")
        print(f"{plugin.name}: {len(res.errors)} error(s), {len(res.warnings)} warning(s)")
        failed |= bool(res.errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
