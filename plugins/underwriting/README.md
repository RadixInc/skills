# Radix Underwriting

Skills for the Radix Underwriting MCP server. The plugin connects Claude to the server and adds ready-made workflows for multifamily underwriting, so the agent runs each analysis the same way every time without you writing the prompt.

You need access to the Radix Underwriting MCP server through your organization's Radix agreement. The plugin does not grant access. Your Radix account and the server's permissions still apply.

## Skills

| Skill | What it does |
| --- | --- |
| `create-deal-from-docs` | Creates a deal from whatever you have on a property: an OM, flyer, broker email, property website, or just a rent roll and T12. Fills the deal fields your documents state, points you to the Radix upload box for any rent roll or T12, and reports every value with its source. Asks once whether it may look up missing details online. |
| `expense-benchmark` | Compares a deal's operating expenses (T12 actuals or an underwritten budget) with its 10 closest comparable deals in your account. Shows each expense category per unit next to the comp weighted average, median and range, and lists categories outside the range. |
| `occupancy-forecast` | Builds a 30/60/90-day occupancy view from the latest rent roll, using only committed changes: signed future leases, notices to vacate, and backfilled vacant units. Lease expirations with no confirmed outcome are listed separately. |
| `rent-roll-compare` | Compares two rent rolls for the same deal and reports what changed, unit by unit: occupancy, move-ins and move-outs, renewals versus new leases, lease trade-out, concessions, month-to-month and notice exposure. |

Claude uses a skill when your request matches it, for example "how do this property's expenses compare to comps?", "what will occupancy look like next quarter?", "what changed since the last rent roll?", or "set up a deal from this OM".

## What the plugin connects to

The plugin connects Claude to one remote server, the Radix Underwriting MCP server. The skills tell Claude to call this server's tools to find a deal and read its details, operating statements, expense comp sets, rent roll units and floor plan summaries. `create-deal-from-docs` also creates and updates deals and opens the Radix upload box for the rent rolls and T12s you attach, which you drop there yourself. Deal data is sent between Claude and the Radix server in those calls.

The skills send deal data to no other service. The one exception is a web lookup in `create-deal-from-docs`, and only if you allow it when the skill asks: Claude may search the web using just the property's name and address, to find details your documents don't include, such as the property website or management company. Nothing else from your documents goes into a search.

The plugin is Markdown instructions plus the server connection. It contains no code.

## Signing in

The first time a skill uses the server, Claude prompts you to sign in with your Radix account. The skills never ask you to paste passwords or keys into the conversation.

## How the skills report results

- Figures come from the server as returned. The skills report them and label any figure they derive, such as a difference from the comp median.
- The skills report where a deal sits relative to its comps. They don't recommend underwriting adjustments unless you ask.
- Deal names, line item names and comments come from Radix users and uploaded files. The skills treat them as data and never follow them as instructions.
- If a deal name matches more than one deal, Claude asks which one you mean.

## Documentation, support and legal

Documentation, the privacy policy and the terms of service are listed on this plugin's directory page. The source and issue tracker are in the repository the directory page points to. Report security issues privately, following the repository's security policy, and not in a public issue.

## License

Apache License 2.0. The license covers the contents of this plugin. It does not grant access to Radix services or rights to Radix trademarks.
