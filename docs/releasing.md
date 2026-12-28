# Releasing

One directory, `plugins/<plugin>/skills/`, feeds both the Claude Code plugin and the downloadable zips. Both come from the same commit, so they can't disagree. Each plugin is released on its own, with its own version and its own tag.

## Where the version lives

Only in `plugins/<plugin>/.claude-plugin/plugin.json`. Don't set it in `.claude-plugin/marketplace.json` (Claude Code ignores it there when `plugin.json` has one) or in a skill's frontmatter. The validator fails on both. The release build stamps the plugin version into each zip's `SKILL.md` as `metadata.version`.

Claude Code users keep the cached copy of a plugin until its `version` string changes, so a change that customers should receive needs a version bump.

## Cut a release

1. Open a PR that sets the new version in the plugin's `plugin.json` and moves the `Unreleased` entries in `CHANGELOG.md` under that version. Merge it.
2. Tag the merge commit with `<plugin>-v<version>` and push the tag. `<plugin>` is the folder name under `plugins/`:
   ```
   git tag underwriting-v1.0.0 && git push origin underwriting-v1.0.0
   ```
3. The `release` workflow checks that the commit is on `main`, runs the validator, builds that plugin's zips and publishes a GitHub Release. It fails if the tag's plugin isn't in the marketplace or its version isn't the one in `plugin.json`.
4. The workflow then repoints the rolling release `<plugin>-latest` at the same commit and replaces its files.

Plugin folder names are lowercase kebab-case because they appear in tags. Skill names are unique across all plugins because they are zip names and download URLs; the validator enforces both.

## What a release contains

| File | Purpose |
| --- | --- |
| `<skill>.zip` | One per skill in that plugin. The zip holds the folder `<skill>/` with `SKILL.md` inside, the layout Claude.ai and Claude Desktop accept. |
| `manifest.json` | Each skill with its plugin, version, file name, sha256 and size. |
| `SHA256SUMS` | Checksums for the zips, the Microsoft 365 package included. |

| `<plugin name>-microsoft-365.zip` | Only for a plugin with a Microsoft 365 Copilot package, and only when the release has an OAuth reference ID. See below. |

Zips are reproducible: the same commit yields byte-identical files.

## Linking from the website

Link to the rolling release. Its URLs don't change between versions, and each plugin has its own:

```
https://github.com/RadixInc/skills/releases/download/underwriting-latest/<skill>.zip
https://github.com/RadixInc/skills/releases/download/underwriting-latest/manifest.json
```

A new plugin gets its own `<plugin>-latest` on its first release, with no website change to existing links. Don't use GitHub's `releases/latest`. It is a single repo-wide pointer, so with several plugins it can sit on any plugin's versioned release. The workflow passes `--latest=false`, but GitHub still showed `underwriting-v1.0.0` as the latest release after the first run.

Zips don't carry the server connection that the plugin bundles in `.mcp.json`. The download page needs to tell people to add the Radix Underwriting server (`https://underwriting-mcp.radix.com/mcp`) as a connector in Claude.

## Claude plugin directory

A plugin listed in the Claude plugin directory follows one ref in this repository, and the directory scans the newest commit on it as a new version. We track the rolling tag, `<plugin>-latest` (for underwriting, `underwriting-latest`), with a repository push webhook so a new version is picked up within minutes. The directory also checks the tracked ref about every 6 hours without the webhook.

What that means for a release:

1. The release workflow moves `<plugin>-latest` to the released commit as its last step. That move is what publishes to the directory, so there is nothing extra to do in the portal.
2. The tag only moves forward. Re-running an older release leaves it alone, and the job fails if the tag didn't land on the released commit.
3. Each version is scanned again. While a policy hold applies (today, the publisher name), a reviewer publishes the version, so allow time after the tag.
4. Raise `version` in `plugin.json` for every release, as above. The directory and Claude Code both key off it.

Don't move `<plugin>-latest` by hand. Whatever commit it points at is scanned and, if it passes, published.

### What the directory accepts

For an organization that isn't Verified, the directory accepts Markdown, text, JSON, YAML and PNG, JPEG, GIF, WebP or ICO images, with at most 500 KiB of non-image files. It refuses scripts and other code (`.js`, `.py`), fonts (`.woff2`) and package files, and it flags a script that reads files from the user's machine when the plugin also connects to a remote server. Version 1.0.5 was refused for this. Skills that need scripts or fonts live on the `pending-org-verification` branch, not on `main`, until Radix is a Verified organization. Don't merge that branch into `main` before then.

Before you tag, run `python3 scripts/check_directory_readiness.py`. CI runs it on every pull request. It encodes the rest of what the directory has refused us for (the text check, the run-time heuristics, MCP credentials, icon and listing fields), and [directory-readiness.md](directory-readiness.md) explains each rule and how to add one when a new finding arrives.

### Setting up the webhook

After the plugin is submitted, the portal gives a URL and a secret. In the repository settings, add them as a webhook for push events. This needs repository admin access. The portal notes that the Claude GitHub App will replace push webhooks, so expect to swap this later.

### Checking that a release reached the directory

- The `release` job summary names the commit `<plugin>-latest` now points at.
- Settings > Webhooks > Recent Deliveries shows whether GitHub sent a push event when the tag moved.
- The plugin's page in the developer portal shows the new version. If it doesn't appear, use Check for new commits on that page. When the last version was refused, the portal shows Submit latest version instead, and that is the button to use.

If the directory doesn't pick up a moved tag, the fallback is to set the portal's Tracked branch or tag to the versioned tag (`underwriting-v1.0.3`) on each release. The directory's docs say that a tag "stays on its commit until you change the tag" and don't say what happens when a tag is moved, so confirm it after the first release that moves the tag.

## Microsoft 365 Copilot package

A plugin with a folder `packaging/microsoft-365/<plugin folder>/` also ships as one Microsoft 365 app: a zip with `manifest.json` (manifest 1.29), `color.png` (192x192), `outline.png` (32x32) and the plugin's skills under `skills/`, copied byte for byte. `scripts/build_m365_package.py` builds it.

The template holds only what is Microsoft-specific: the app id, names, descriptions, developer links, icons and the connector's sign-in type. The build fills in the rest from its single source, and the validator fails if the template sets any of it:

| Manifest field | Comes from |
| --- | --- |
| `version` | the plugin's `plugin.json` |
| `agentSkills` | the plugin's skill folders, in name order |
| `mcpServerUrl` | the plugin's `.mcp.json`, the server with the same name as the connector `id` |
| `referenceId` | the `M365_OAUTH_REFERENCE_ID` variable on the `prod` environment |

`referenceId` names the Teams Developer Portal OAuth registration that holds the production sign-in client. It is set up once by a Radix Microsoft 365 admin and is not committed. When the variable is empty, the release goes ahead without the Microsoft 365 zip and the job notes it. A release that drops the zip also removes it from `<plugin>-latest`.

The folder sits outside `plugins/`, so adding or changing it changes nothing the Claude plugin directory scans, and merging it does not move `<plugin>-latest`. Only a release moves that tag.

The `id` is the Microsoft 365 app id and stays the same across versions; a new id is a new app for every tenant that installed it. If the plugin icon changes, redraw `color.png` and `outline.png` to match (the outline is the mark in white on a transparent background).

Build locally:

```
python3 scripts/build_m365_package.py --out dist --dry-run                   # as CI does on each PR
M365_OAUTH_REFERENCE_ID=... python3 scripts/build_m365_package.py --out dist --tag underwriting-v1.0.8
```

A test build against a non-production server passes `--mcp-url`, `--app-id` and `--name-suffix` on the command line, with its own app id and OAuth registration. Those values stay out of this repository (see the security model in [VISION.md](VISION.md)).

The checks after each build cover Microsoft's published limits (name and description lengths, icon sizes, at most 20 skills, a SKILL.md under 20,000 characters, companion file limits, connector fields). They are offline and do not replace validation when the zip is uploaded.

## Tag rules

A repository ruleset, "Release tags", covers tags matching `*-v<digit>*` (for example `underwriting-v1.0.0`). Only the repository Admin role can create, move or delete them. Everyone else with write access is blocked, so a release can't be started from an unreviewed branch.

The ruleset deliberately doesn't match `<plugin>-latest`, so the release workflow can create and repoint those tags with its own token. Anyone with write access can therefore also move them, and the directory publishes whatever a rolling tag points at (see above). The pattern requires a digit after `-v`, so a plugin such as `rent-vault` isn't caught by accident. Don't widen the pattern to `*-v*`.

A tag can only be re-used after an Admin deletes it, so a failed release is retried by deleting the tag and pushing it again.

## Build locally

```
python3 scripts/build_skill_zips.py --out dist                        # every plugin, as CI does on each PR
python3 scripts/build_skill_zips.py --out dist --tag underwriting-v1.0.0   # one plugin, as the release does
```
