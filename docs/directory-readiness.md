# Directory readiness

The Claude plugin directory checks every version we submit, and a refused version costs a release. CI runs `scripts/check_directory_readiness.py` on every pull request so the problems we already know about fail before a tag, not after.

## What runs where

| Check | Where | What it covers |
| --- | --- | --- |
| `claude plugin validate --strict` | CI, `claude-validate` job | Manifest and skill syntax and schema |
| `claude plugin validate --profile directory --strict` | CI, `claude-validate` job | The directory's own subset of its checks (README, license, name). Anthropic says the directory runs more. |
| `scripts/check_directory_readiness.py` | CI, `directory-readiness` job | Every finding below |
| `scripts/test_check_directory_readiness.py` | CI, `directory-readiness` job | Breaks a copy of the plugin in each past way and asserts the checker catches it, and asserts the shipped plugin is clean |
| The directory's security scan | Portal only | Cannot be run locally. The run-time rules below are heuristics for it. |

Anthropic documents no skill, GitHub Action or other CI integration for this. The only official local tool is `claude plugin validate`.

## The rules and where each came from

| Rule | What it flags | Finding it comes from |
| --- | --- | --- |
| `FILES-TYPE` | Anything that is not Markdown, text, JSON, YAML or an image (`.js`, `.py`, `.sh`, `.woff2`) | 1.0.5, `LOCAL_CODE_FILE_TYPE` |
| `FILES-SIZE`, `FILES-COUNT`, `FILES-JUNK`, `FILES-SYMLINK` | Non-image files over 256 KiB, more than 512 files, `.DS_Store` and similar, symlinks | Anthropic's pre-submission checklist |
| `TEXT-*` | In every text file: web addresses, bare domains, email addresses, config file names, hook and agent names, "credentials", `$VAR`, command-line options, package managers and shell commands, install or download steps, character codes, code that looks like an address, and links that are not plain relative paths | 1.0.7, "Commands or web addresses in the plugin's text" |
| `RUNTIME-RUN-COMMAND`, `RUNTIME-SHELL-BLOCK`, `RUNTIME-FORBIDDEN-TOOL` | Text that tells Claude to run a command or script, shell code blocks, any mention of `create_upload` | 1.0.6, "Loads code or instructions from outside the plugin at run time" (line 77 of `create-deal-from-docs`) |
| `MCP`, `MCP-CREDENTIAL`, `MCP-LOCAL` | Server `type` and `https://` URL, headers or env that are not `${user_config.KEY}`, local server commands | `MCP_FORWARDS_CREDENTIAL_ENV` and the checklist |
| `MANIFEST`, `ICON`, `README` | Required listing fields, a PNG icon that exists and is square, a README of at least 40 words | The portal's Listing tab (the icon showed as Expired) and the checklist |
| `RELEASE` | A version lower than the latest tag (error); a version that already has a tag while the plugin differs from it, and a version with no changelog section (warnings) | The 1.0.3 merge conflict |

The text rules apply to the plugin's own files. They exempt `LICENSE` and `CHANGELOG.md` inside the plugin, the link fields of `plugin.json` (`homepage`, `repository`, `privacyPolicyUrl`, `documentationUrl`, `termsOfServiceUrl`) and the `url` of each server in `.mcp.json`. The repository's top-level README, `docs/` and `SECURITY.md` are outside the plugin and aren't checked, which is why the install steps and endpoint live there.

## How trustworthy it is

- **It is stricter than the directory in places.** The directory's text check "matches words, so it can flag harmless text," and we don't know its exact patterns. The checker errs toward flagging. If it flags text the skill needs, reword it. If rewording isn't possible, say why in the appeal and relax the rule here with a test.
- **The docs lag the scan.** Anthropic's checklist says there is no check on URLs, emails or link forms. The portal refused 1.0.7 on exactly that, with exemptions the checklist doesn't list. Treat our findings as the source of truth and the checklist as a floor.
- **The scan is not deterministic.** Identical content passed on 1.0.4 and failed on 1.0.6. A clean run here lowers the risk. It doesn't remove it.
- **Backtest.** Run against the released trees, the checker flags 1.0.5 (script and font files), 1.0.6 (line 77 of `create-deal-from-docs`), and 1.0.7 (the README and the field guide), and passes 1.0.8. Reproduce it with `git archive <tag> plugins/underwriting | tar -x -C <dir>` and `check_directory_readiness.py --plugin <dir>/plugins/underwriting`.
- **Not checkable locally.** An icon the portal has deleted for not being reviewed in time shows as Expired on the Listing tab. Check the Listing tab before you submit.

## When the directory refuses something new

1. Copy the finding's title and the files it names into the pull request.
2. Add a rule to `check_directory_readiness.py` (or widen one) that flags the offending text, with a comment naming the finding.
3. Add a test in `test_check_directory_readiness.py` that reproduces it. Run the checker against the refused tag to confirm it now fails there.
4. Add the rule to the table above.

## While Radix is not a Verified organization

`VERIFIED_ORG` at the top of the script is `False`, so code and font files fail. The `pending-org-verification` branch holds skills with scripts and fonts; set it to `True` there. Merging that branch into `main` after verification brings the change with it.
