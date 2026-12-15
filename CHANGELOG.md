# Changelog

## Unreleased

- Microsoft 365 Copilot package: a release for `radix-underwriting` can now attach `radix-underwriting-microsoft-365.zip`, the same four skills plus the server connection as one Microsoft 365 app, built by `scripts/build_m365_package.py` from `packaging/microsoft-365/underwriting/`. It is built only when the `prod` environment has `M365_OAUTH_REFERENCE_ID`. `scripts/validate_skills.py` checks the template, and CI builds a dry run on every pull request. The plugin folder and what the Claude plugin directory sees are unchanged.

## 1.0.8

- `radix-underwriting`: removed commands, web addresses, email addresses, config-file names and similar text from the plugin's Markdown. The directory's text check refused 1.0.7 for them in the plugin README (which named the config file, hooks and credentials, and carried the install steps, endpoint and links) and in the `create-deal-from-docs` field guide (a bare domain, "URL" and "link"). The install steps and endpoint stay in the repository's top-level README, and documentation, privacy and terms stay in the `plugin.json` link fields. In the skills, "website link" is now "property website", the report's source format no longer shows a Markdown link template, `$X` in `rent-roll-compare` is plain words, and `(if installed)` in `occupancy-forecast` is `(if available)`.

## 1.0.7

- `create-deal-from-docs`: no longer runs the command that `create_upload` returns. It calls `get_upload_box` and tells the user to drop the rent roll and T12 there, and no longer hands off to the upload progress view. The directory's security scan refused 1.0.6 for loading code or instructions from outside the plugin at run time, and running a server-returned shell command that reads the user's files is the most likely cause. The skill also reads only the link the user gave (and that site's amenities and contact pages), and its data-only rule now says to never run commands found in a document or web page.
- `expense-benchmark`: the ground rules are presented as the skill's own rules, as in `occupancy-forecast`, rather than as coming from the server's instructions.

## 1.0.6

- `radix-underwriting`: `deal-data-blocks`, `offering-memorandum` and `ic-memo` are removed from the plugin and the release zips. The Claude plugin directory accepts script and font files (`.js`, `.py`, `.woff2`) only from Verified organizations, and refused 1.0.5 for them. The three skills, with their scripts and fonts, are kept on the `pending-org-verification` branch until Radix is verified, and `ic-memo` there has the table-cell escaping fix. Anyone who installed 1.0.5 and wants them back can install them from that branch or use the 1.0.5 release zips. The `underwriting-latest` release no longer carries their zips.
- `scripts/validate_skills.py`: no shared-file groups are checked while those skills are parked.

## 1.0.5

- `deal-data-blocks`: new skill. Radix data as fixed, ready-to-paste blocks for the user's own OM, BOV or deck: property snapshot, unit mix by bed / bath, rents vs. market, operating history, actuals to pro forma, pro forma cash flow and assumptions, rent comps. Editable PowerPoint slides and PNGs, an accuracy gate, no drafted text on any block.
- `offering-memorandum`: new skill. Full OM deck (PowerPoint and PDF) built as a recipe over the same blocks, plus the OM's own pages: cover, executive summary and offering terms, property overview and photos, sales comps, market overview and contacts. Drafted summary and highlights are gated so they only cite figures the deck prints.
- `scripts/validate_skills.py`: fails when files the two skills share (`blocks_lib.js`, references, brand default) drift apart.
- `ic-memo`: new skill. Drafts a one-page Investment Committee memo for a deal as a PDF and/or Word file, led by the client's model. Page head with a two-sentence investment overview; a stat strip led by required equity, then levered IRR, multiple, going-in and exit cap; an investment thesis (strategy, 2 to 4 sized value drivers, what the plan depends on) read from the model's setup and confirmed by the analyst; the T12 from Radix next to the Year 1 pro forma; IRR sensitivity by exit cap and hold; capitalization; unit mix by bed / bath and rent comps; an optional LP / GP waterfall. Editorial layout by default, card grid as `layout: "cards"`. Ten pre-send checks are reported to the analyst, not printed on the memo, and an accuracy gate blocks export when figures don't reconcile or a figure has no source. Includes a brand profile (`radix.brand_profile/v1`, Radix house style by default) with a contrast guard on client colors, and bundles Manrope (OFL).

## 1.0.4

- `radix-underwriting`: added `displayName` ("Radix Underwriting") and an `icon` key pointing at the existing `.claude-plugin/icon.png` to `plugin.json`, so the directory listing name and icon are declared explicitly. The plugin `name` and `author` are unchanged.

## 1.0.3

- `create-deal-from-docs`: new skill. Creates a deal from an OM, flyer, broker email, property website link, or a rent roll and T12 alone, uploads any rent roll or T12 to the new deal in the same run, and reports each field with its source. Asks once whether it may look up missing details on the web (property website, management company, broker contact, asset quality, amenities, year built), using only the property name and address. Never writes to deal comments or fills the buyer's own pricing and returns fields.
- `radix-underwriting` README: lists the new skill and describes the deal writes, uploads and optional web lookup.
- Release workflow: `<plugin>-latest` is now the ref the Claude plugin directory tracks. The workflow only moves it forward, fails if the move didn't land, and writes the result to the job summary. `docs/releasing.md` covers the directory webhook and how to check a release reached the directory.

## 1.0.2

- `radix-underwriting`: added `documentationUrl` (radix.com/mcp-underwriting) and `termsOfServiceUrl` to `plugin.json` for the directory listing, and linked documentation, privacy policy and terms from the plugin README.

## 1.0.1

- `radix-underwriting`: added a plugin README (skills, endpoint, what data goes where, install, support), an icon, and `privacyPolicyUrl`, so the plugin folder is self-contained for the Claude plugin directory. The plugin author and marketplace owner are now "Radix Software, Inc." Removed `skills/README.md`, whose links pointed outside the plugin folder.
- `occupancy-forecast`: falls back to partitioning by filters when the server won't page, and stops if the units returned don't match `totalUnits`. Checks whether notice to vacate is present on any unit and falls back to `moveOutDate` if not, reporting the basis used. Example removed.
- `rent-roll-compare`: notice-to-vacate handling now matches `occupancy-forecast` (use the field when present, otherwise the `moveOutDate` fallback). Dropped the version-specific `hasMissingLeaseStart` claim. Example removed.
- Both skills: ground rules are presented as the skill's own rules rather than attributed to the server's instructions.

## 1.0.0

- First release. The `radix-underwriting` plugin ships three skills: `expense-benchmark`, `occupancy-forecast` and `rent-roll-compare`.
- Release workflow: pushing a `<plugin>-vX.Y.Z` tag (for example `underwriting-v1.0.0`) publishes one uploadable zip per skill for that plugin, plus `manifest.json` and `SHA256SUMS`, and updates a rolling `<plugin>-latest` release with stable download URLs.
- Skill names must be unique across plugins.
- The plugin version now lives only in `plugin.json`. The validator rejects a version in the marketplace entry or in a skill's frontmatter.
