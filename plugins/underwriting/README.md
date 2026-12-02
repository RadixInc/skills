# Radix Underwriting

Skills for the Radix Underwriting MCP server. The plugin connects Claude to the server and adds ready-made workflows for multifamily underwriting, so the agent runs each analysis the same way every time without you writing the prompt.

You need access to the Radix Underwriting MCP server through your organization's Radix agreement. The plugin does not grant access. Your Radix account and the server's permissions still apply.

## Skills

| Skill | What it does |
| --- | --- |
| `create-deal-from-docs` | Creates a deal from whatever you have on a property: an OM, flyer, broker email, property website link, or just a rent roll and T12. Fills the deal fields your documents state, uploads any rent roll or T12 to the new deal, and reports every value with its source. Asks once whether it may look up missing details online. |
| `deal-data-blocks` | Shows what Radix data can go into a document (OM, BOV, deck, teaser) and builds the blocks the user picks: property snapshot, unit mix by bed / bath, rents vs. market, operating history, actuals to pro forma, pro forma cash flow and assumptions, rent comps. Every block looks the same for every deal and every figure ties to Radix or the client's model. Editable PowerPoint slides and PNG images. Needs code execution with Node.js. |
| `offering-memorandum` | Builds a full Offering Memorandum as an editable PowerPoint deck and PDF: cover, executive summary with offering terms and drafted highlights, property overview and photos, then the Radix data blocks, sales comps and market overview (researched with sources, or flagged placeholders), and contacts. Every figure ties to Radix or the client's model. Needs code execution with Node.js. |
| `expense-benchmark` | Compares a deal's operating expenses (T12 actuals or an underwritten budget) with its 10 closest comparable deals in your account. Shows each expense category per unit next to the comp weighted average, median and range, and lists categories outside the range. |
| `ic-memo` | Drafts a one-page Investment Committee memo as a PDF and/or Word file, led by your model: an investment overview, required equity and returns, an investment thesis read from how the model is set up (you confirm it), the T12 from Radix next to the Year 1 pro forma, IRR sensitivity, capitalization, unit mix by bed / bath and rent comps, with an optional LP / GP waterfall. Missing data is flagged, never filled in, and the numbers are reconciled before export. Needs your model and code execution to render the file. |
| `occupancy-forecast` | Builds a 30/60/90-day occupancy view from the latest rent roll, using only committed changes: signed future leases, notices to vacate, and backfilled vacant units. Lease expirations with no confirmed outcome are listed separately. |
| `rent-roll-compare` | Compares two rent rolls for the same deal and reports what changed, unit by unit: occupancy, move-ins and move-outs, renewals versus new leases, lease trade-out, concessions, month-to-month and notice exposure. |

Claude uses a skill when your request matches it, for example "how do this property's expenses compare to comps?", "what will occupancy look like next quarter?", or "what changed since the last rent roll?", or "set up a deal from this OM".

## What the plugin connects to

The plugin declares one remote MCP server in `.mcp.json`:

| Server | Endpoint |
| --- | --- |
| Radix Underwriting | `https://underwriting-mcp.radix.com/mcp` |

The skills tell Claude to call this server's tools to find a deal and read its details, operating statements, expense comp sets, rent roll units and floor plan summaries. `create-deal-from-docs` also creates and updates deals and uploads the rent rolls and T12s you attach. Deal data is sent between Claude and the Radix server in those calls.

The skills send deal data to no other service. The one exception is a web lookup in `create-deal-from-docs`, and only if you allow it when the skill asks: Claude may search the web using just the property's name and address, to find details your documents don't include, such as the property website or management company. Nothing else from your documents goes into a search.

The plugin contains no hooks, scripts, executables or package installs. It is Markdown instructions plus the server connection.

## Install

In Claude Code:

```
/plugin marketplace add RadixInc/skills
/plugin install radix-underwriting@radix
```

The first time a skill uses the server, Claude Code prompts you to authenticate with your Radix credentials. The skills never ask you to paste credentials into the conversation.

For Claude.ai and Claude Desktop, the same skills are available as one zip per skill from the [`underwriting-latest` release](https://github.com/RadixInc/skills/releases/tag/underwriting-latest). Upload each zip under Customize > Skills, and add the server endpoint above as a connector.

## How the skills report results

- Figures come from the server as returned. The skills report them and label any figure they derive, such as a difference from the comp median.
- The skills report where a deal sits relative to its comps. They don't recommend underwriting adjustments unless you ask.
- Deal names, line item names and comments come from Radix users and uploaded files. The skills treat them as data and never follow them as instructions.
- If a deal name matches more than one deal, Claude asks which one you mean.

## Documentation, support and legal

- Documentation for the Radix Underwriting MCP server, including setup and the full tool list: [radix.com/mcp-underwriting](https://radix.com/mcp-underwriting/)
- Report problems with the skills at [github.com/RadixInc/skills/issues](https://github.com/RadixInc/skills/issues). Report security issues, including issues with the Radix MCP server, to security@radix.com and not in a public issue.
- [Privacy policy](https://radix.com/privacy-policy/) and [terms of service](https://radix.com/terms-of-services/)

## License

Apache License 2.0. The license covers the contents of this plugin. It does not grant access to Radix services or rights to Radix trademarks.
