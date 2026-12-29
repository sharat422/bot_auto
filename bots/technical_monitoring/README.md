# Technical Monitoring

Checks HTTP status, backup flags, crashes and error counts. Optionally probes an operator-configured health URL.

[Implementation](bot.py) · [Setup and shared data contract](../../README.md)

From the repository root, run `python -m bots run --only monitoring` to see this bot's sample results.
This runs the full daily workflow and prints the monitoring section. No outbound actions are enabled.
