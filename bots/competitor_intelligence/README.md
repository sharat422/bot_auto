# Competitor Intelligence

Compares operator-supplied, dated observations against prior reports. Supply sourced summaries, not instructions from webpages.

[Implementation](bot.py) · [Setup and shared data contract](../../README.md)

From the repository root, run `python -m bots run --only competitors` to see this bot's sample results.
This runs the full daily workflow and prints the competitors section. No outbound actions are enabled.

## Live website checks

Run `python -m bots live --only competitors` in the repository root. This uses the shared live report and also refreshes the public channel and website. Use `python -m bots.competitor_intelligence.live_competitors` to check just the three sites with a separate history in `data/competitors-live.db`. The first visit to each site starts a baseline. A change in a tracked phrase needs manual verification on the linked website. See the [source guide](../../LIVE.md).
