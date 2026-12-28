#!/usr/bin/env python3
"""Build the Microsoft 365 Copilot package for each plugin that has one.

A plugin has a Microsoft 365 package when `packaging/microsoft-365/<plugin folder>/` holds a
`manifest.template.json` and the two icons (`color.png` 192x192, `outline.png` 32x32). The zip is
`<plugin name>-microsoft-365.zip`: `manifest.json` and the icons at its root, and the plugin's
skills under `skills/`, copied byte for byte from `plugins/<plugin>/skills/`.

The build fills in what has one source elsewhere, so the template never carries it:
  version        from the plugin's plugin.json
  agentSkills    one entry per skill folder, in name order
  mcpServerUrl   from the plugin's .mcp.json (the server named like the connector id)
  referenceId    the Teams Developer Portal OAuth registration ID, from --oauth-reference-id or
                 the M365_OAUTH_REFERENCE_ID environment variable. It is not committed.

Zips are reproducible: the same commit and reference ID give byte-identical files. After building,
the zip is checked against Microsoft's published plugin limits (see check_package below). Those
checks are offline and are not a substitute for Developer Portal validation.

Usage:
    build_m365_package.py --out dist --dry-run                    # CI on each PR: no reference ID
    build_m365_package.py --out dist --tag underwriting-v1.0.8    # release: one plugin, version checked

For a test build against a non-production server, pass --mcp-url, --app-id and --name-suffix on the
command line. Those values are never committed here: this repository is public and names only the
production endpoint (docs/VISION.md).
"""
import argparse
import hashlib
import json
import os
import re
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_skill_zips import (  # noqa: E402
    FIXED_TIME, BuildError, load_plugins, select_for_tag, skill_files, skills_of)

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging" / "microsoft-365"
DRY_RUN_REFERENCE_ID = "dry-run-not-for-upload"
GUID_RE = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
# Fields the build owns. The template must not set them, so they can't drift from their source.
BUILD_OWNED = {"version", "agentSkills"}
ALLOWED_ROOT = {"$schema", "manifestVersion", "version", "id", "developer", "name", "description",
                "icons", "accentColor", "agentSkills", "agentConnectors"}
AUTH_TYPES = {"None", "OAuthPluginVault", "ApiKeyPluginVault", "DynamicClientRegistration", "AzureKeyVault"}
ICON_SIZES = {"color": (192, 192), "outline": (32, 32)}
MAX_SKILL_CHARS = 20000  # Microsoft recommends a SKILL.md under 20,000 characters


def png_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", data[16:24])


def packaged_plugins(plugins):
    """(plugin name, version, plugin dir, packaging dir) for each plugin with a Microsoft 365 template."""
    return [(name, version, plugin_dir, PACKAGING / plugin_dir.name)
            for name, version, plugin_dir in plugins
            if (PACKAGING / plugin_dir.name / "manifest.template.json").is_file()]


def mcp_url(plugin_dir: Path, connector_id: str) -> str:
    servers = json.loads((plugin_dir / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    if connector_id not in servers:
        raise BuildError(f"{plugin_dir.name}/.mcp.json has no server '{connector_id}' for the connector of that id")
    return servers[connector_id]["url"]


def build_manifest(template: dict, version: str, plugin_dir: Path, reference_id: str, overrides: dict) -> dict:
    set_here = BUILD_OWNED & set(template)
    if set_here:
        raise BuildError(f"the template sets {sorted(set_here)}; the build fills those in")
    m = dict(template)
    m["version"] = version
    if overrides.get("app_id"):
        m["id"] = overrides["app_id"]
    if overrides.get("name_suffix"):
        m["name"] = {k: v + overrides["name_suffix"] for k, v in m["name"].items()}
    m["agentSkills"] = [{"folder": f"./skills/{s.name}"} for s in skills_of(plugin_dir)]
    connectors = []
    for c in template.get("agentConnectors", []):
        c = json.loads(json.dumps(c))
        remote = c["toolSource"]["remoteMcpServer"]
        if "mcpServerUrl" in remote or "referenceId" in remote.get("authorization", {}):
            raise BuildError(f"connector '{c['id']}': the template sets mcpServerUrl or referenceId; the build fills those in")
        remote["mcpServerUrl"] = overrides.get("mcp_url") or mcp_url(plugin_dir, c["id"])
        if remote["authorization"]["type"] != "None":
            remote["authorization"]["referenceId"] = reference_id
        # Keep the URL ahead of the authorization block, as Microsoft's samples write it.
        c["toolSource"]["remoteMcpServer"] = {"mcpServerUrl": remote.pop("mcpServerUrl"), **remote}
        connectors.append(c)
    m["agentConnectors"] = connectors
    order = ["$schema", "manifestVersion", "version", "id", "developer", "name", "description", "icons",
             "accentColor", "agentSkills", "agentConnectors"]
    return {k: m[k] for k in order if k in m} | {k: v for k, v in m.items() if k not in order}


def write_zip(out_path: Path, manifest: dict, pack_dir: Path, plugin_dir: Path) -> None:
    entries = [("manifest.json", (json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("ascii"))]
    for key in ("color", "outline"):
        name = manifest["icons"][key]
        entries.append((name, (pack_dir / name).read_bytes()))
    for skill_dir in skills_of(plugin_dir):
        for path in skill_files(skill_dir):
            entries.append((f"skills/{skill_dir.name}/{path.relative_to(skill_dir).as_posix()}", path.read_bytes()))
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)


def check_package(path: Path) -> list[str]:
    """Offline checks from Microsoft's plugin docs and the v1.29 manifest schema (read 2026-12-14)."""
    errors: list[str] = []

    def check(ok, msg):
        if not ok:
            errors.append(msg)

    z = zipfile.ZipFile(path)
    names = z.namelist()
    if "manifest.json" not in names:
        return ["manifest.json not at zip root"]
    raw = z.read("manifest.json")
    check(all(b < 128 for b in raw), "manifest.json is not ASCII only")
    m = json.loads(raw)
    for key in ["$schema", "manifestVersion", "version", "id", "developer", "name", "description", "icons", "accentColor"]:
        check(key in m, f"missing root field {key}")
    check(set(m) <= ALLOWED_ROOT, f"unexpected root fields {sorted(set(m) - ALLOWED_ROOT)}")
    check(m.get("manifestVersion") == "1.29", "manifestVersion is not 1.29")
    check(GUID_RE.match(str(m.get("id", ""))) is not None, "id is not a lowercase GUID")
    for k in ["name", "websiteUrl", "privacyUrl", "termsOfUseUrl"]:
        check(k in m.get("developer", {}), f"developer.{k} missing")
    check(len(m["developer"]["name"]) <= 32, "developer.name over 32 characters")
    check(len(m["name"]["short"]) <= 30, "name.short over 30 characters")
    check(len(m["name"].get("full", "")) <= 100, "name.full over 100 characters")
    check(len(m["description"]["short"]) <= 80, "description.short over 80 characters")
    check(len(m["description"]["full"]) <= 4000, "description.full over 4000 characters")

    for key, want in ICON_SIZES.items():
        f = m["icons"].get(key)
        check(f in names, f"icon {f} not in zip")
        if f in names:
            check(png_size(z.read(f)) == want, f"{f} is not a {want[0]}x{want[1]} PNG")

    skills = m.get("agentSkills", [])
    check(1 <= len(skills) <= 20, "needs 1 to 20 skills")
    folders = [s["folder"] for s in skills]
    check(len(set(folders)) == len(folders), "duplicate skill folders")
    for folder in folders:
        check(len(folder) <= 256, f"{folder}: path over 256 characters")
        rel = folder.removeprefix("./")
        md = rel + "/SKILL.md"
        check(md in names, f"{md} not in zip")
        if md not in names:
            continue
        text = z.read(md).decode("utf-8")
        fm = FRONTMATTER_RE.match(text)
        check(fm is not None, f"{md}: no YAML frontmatter")
        if fm:
            get = lambda k: (re.search(rf"^{k}:\s*(.*)$", fm.group(1), re.M) or [None, ""])[1].strip().strip('"')
            check(get("name") == rel.split("/")[-1], f"{md}: name does not match its folder")
        check(len(text) < MAX_SKILL_CHARS, f"{md}: {len(text)} characters (recommended under {MAX_SKILL_CHARS:,})")
        companions = [n for n in names if n.startswith(rel + "/") and n != md and not n.endswith("/")]
        check(len(companions) <= 20, f"{rel}: more than 20 companion files")
        sizes = [z.getinfo(n).file_size for n in companions]
        check(all(x <= 5_000_000 for x in sizes), f"{rel}: a companion file is over 5 MB")
        check(sum(sizes) <= 10_000_000, f"{rel}: companion files total over 10 MB")
        for n in companions:
            part = n[len(rel) + 1:]
            check(".." not in part and "\\" not in part, f"{n}: bad path")
            check(not any(p.startswith(".") for p in part.split("/")), f"{n}: hidden file")
            check(re.fullmatch(r"[A-Za-z0-9 _.!/-]+", part) is not None, f"{n}: unsafe characters in the path")

    conns = m.get("agentConnectors", [])
    check(len(conns) <= 10, "more than 10 connectors")
    for c in conns:
        check(c.get("id") and len(c["id"]) <= 64, "connector id missing or over 64 characters")
        check(c.get("displayName") and len(c["displayName"]) <= 128, "connector displayName missing or over 128 characters")
        src = c.get("toolSource", {})
        check(list(src) == ["remoteMcpServer"], "connector needs exactly one tool source, remoteMcpServer")
        r = src.get("remoteMcpServer", {})
        check(str(r.get("mcpServerUrl", "")).startswith("https://"), "mcpServerUrl is not https")
        auth = r.get("authorization", {"type": "None"})
        check(auth.get("type") in AUTH_TYPES, f"authorization type {auth.get('type')!r} is not one Microsoft accepts")
        check((auth.get("type") == "None") == ("referenceId" not in auth), "referenceId must be set unless the type is None")

    stray = [n for n in names if not (n in {"manifest.json", *m["icons"].values()} or n.startswith("skills/"))]
    check(not stray, f"unexpected files at the zip root: {stray}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, type=Path, help="output directory (created if missing)")
    parser.add_argument("--tag", help="release tag, for example underwriting-v1.0.8; builds only that plugin")
    parser.add_argument("--oauth-reference-id", default=os.environ.get("M365_OAUTH_REFERENCE_ID", ""),
                        help="Developer Portal OAuth registration ID (default: $M365_OAUTH_REFERENCE_ID)")
    parser.add_argument("--dry-run", action="store_true",
                        help="build with a placeholder reference ID and a -dry-run file name; for CI, not for upload")
    parser.add_argument("--app-id", help="test builds only: a different Microsoft 365 app id")
    parser.add_argument("--mcp-url", help="test builds only: a different MCP server URL")
    parser.add_argument("--name-suffix", help='test builds only: appended to the app name, for example " (Stage)"')
    args = parser.parse_args()

    reference_id = DRY_RUN_REFERENCE_ID if args.dry_run else args.oauth_reference_id.strip()
    if not reference_id:
        print("error: set M365_OAUTH_REFERENCE_ID or pass --oauth-reference-id (or --dry-run)", file=sys.stderr)
        return 1
    if args.app_id and not GUID_RE.match(args.app_id):
        print("error: --app-id must be a lowercase GUID", file=sys.stderr)
        return 1
    overrides = {"app_id": args.app_id, "mcp_url": args.mcp_url, "name_suffix": args.name_suffix}

    try:
        plugins = load_plugins()
        if args.tag:
            plugins = select_for_tag(plugins, args.tag)
        targets = packaged_plugins(plugins)
        if args.tag and not targets:
            print(f"{args.tag}: this plugin has no Microsoft 365 package; nothing built")
            return 0
        args.out.mkdir(parents=True, exist_ok=True)
        failed = False
        for plugin_name, version, plugin_dir, pack_dir in targets:
            template = json.loads((pack_dir / "manifest.template.json").read_text(encoding="utf-8"))
            manifest = build_manifest(template, version, plugin_dir, reference_id, overrides)
            suffix = "-dry-run" if args.dry_run else ""
            out_path = args.out / f"{plugin_name}-microsoft-365{suffix}.zip"
            write_zip(out_path, manifest, pack_dir, plugin_dir)
            problems = check_package(out_path)
            for p in problems:
                print(f"FAIL {out_path.name}: {p}", file=sys.stderr)
            if problems:
                failed = True
                out_path.unlink()
                continue
            digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
            # Join the skill zips' checksum file when the same directory holds one (the release does).
            sums = args.out / "SHA256SUMS"
            if sums.is_file() and not args.dry_run:
                lines = [l for l in sums.read_text(encoding="utf-8").splitlines(keepends=True)
                         if not l.rstrip().endswith(f"  {out_path.name}")]
                sums.write_text("".join(lines) + f"{digest}  {out_path.name}\n", encoding="utf-8")
            print(f"{out_path.name}  {version}  {len(manifest['agentSkills'])} skills  "
                  f"{out_path.stat().st_size} bytes  sha256 {digest}")
    except (BuildError, OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
