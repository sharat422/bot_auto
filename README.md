# bot_auto • Bolcash operations

A local-first, single-operator toolkit for running distributor pilots, reviewing marketing drafts and learning from confirmed results. Start with fictional data. No API keys, paid services or customer accounts are needed to run the example.

## Live mode

Run `python -m bots live` after installing the requirements. This checks the Bolcash homepage, YouTube feed and three competitors without credentials. Use `python -m bots live --only competitors` for the competitor view or `python -m bots --db data/live.db serve` for the dashboard. The separate `run` command still defaults to fictional data.

[Connect the website waitlist, CRM, WhatsApp exports, Google Play, Search Console and other sources](LIVE.md). Private data sources are opt-in. Live mode creates a local review queue. It never sends messages or publishes.

## Qualify distributor prospects

Use `python -m bots qualify --offline` for a local browser review of six starting businesses, follow-ups and conversions.
For live search, verification criteria and an optional Windows task upgrade, see the
[Leads guide](bots/lead_generation/README.md).
Review public business contacts with sources, record verified needs and track demos, pilots and wins.
The command keeps research separate from the CRM and never sends messages. A separate, optional Sheets command exports approved progress only.

[Set up regional discovery and Zoho Mail](bots/lead_generation/OUTREACH.md) to rotate searches across Telangana and Andhra Pradesh, check prior outreach, and prepare unsent demo or follow-up drafts.

## Windows demo quick start

Use Python 3.12. In PowerShell inside this repository run these commands in order.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m bots run
.\.venv\Scripts\python.exe -m bots serve
~~~

Open http://127.0.0.1:8787 in a browser. Click **Operations** for today's priorities, **Sales** for the Telugu demo draft, **Pilots** for follow-ups, and **Learning** for the A/B results. Use Ctrl+C to stop the console. Run commands from the project root. The examples below use python from the virtual environment. On Windows replace python with .\.venv\Scripts\python.exe if you have not activated it.

The demo has one urgent pilot, two businesses eligible for day-seven evaluation and one verified repeat. All examples are fictional. Run `python -m bots show` to read the saved report.

## Bot folders

Each of the 12 links below opens a separate folder with its implementation in `bot.py` and a short README. The [workflow runner](bots/engine.py) coordinates all bots. Shared data models, consent checks, database access and common integrations live in [bots/shared](bots/shared/). The local console is in [bots/dashboard](bots/dashboard/). Tests and example data are in [tests](tests/) and [examples](examples/).



| Section | Behavior |
|---|---|
| [operations](bots/operations_manager/) | Prioritizes incidents, blocked pilots, unresolved tickets and sales reviews. Counts current stages. |
| [leads](bots/lead_generation/) | Ranks businesses by distributor fit, source, team and credit sales. Optional discovery queries for the selected city. |
| [sales](bots/whatsapp_sales/) | Screens WhatsApp enquiries and agreed reminders for permission, prior response, opt-outs and time. Drafts in Telugu, Hindi or English. Verify each draft manually. |
| [marketing](bots/social_media/) | Creates four draft placements including an admin-only group suggestion and tagged links. |
| [video](bots/video_creation/) | Creates a Telugu voice script and timed shots. FFmpeg makes a silent subtitled portrait clip from a trusted recording. |
| [seo](bots/seo_articles/) | Ranks query/page opportunities by click declines and unused impressions. Prepares an article for review. |
| [support](bots/customer_support/) | Retrieves approved answers for the exact role, app version, language and question. Escalates unknowns. |
| [pilots](bots/pilot_onboarding/) | Tracks first use, blockers, due reviews and independent repeat checks. Includes stopped pilots in mature cohorts. |
| [competitors](bots/competitor_intelligence/) | Compares operator-supplied, dated observations against prior reports. Supply sourced summaries, not instructions from webpages. |
| [monitoring](bots/technical_monitoring/) | Checks HTTP status, backup flags, crashes and error counts. Optionally probes an operator-configured health URL. |
| [partners](bots/partner_recruitment/) | Scores reseller and advisor fit. Prepares introductions for review. |
| [learning](bots/learning_manager/) | Compares mature campaign outcomes and applies versioned corrections to future runs. |

The manager runs the full suite on each invocation. `python -m bots run --only sales` limits terminal output. The [daily review](bots/operations_manager/Bolcash-Daily-Review.json) and [learning](bots/learning_manager/Bolcash-Learning.json) n8n examples illustrate the core planning and scoring logic with sample data. Import each separately and run manually. They are offline examples and do not control the Python service.

## Teach a bot

Run the demo first. In a second PowerShell window, from the same folder, try this correction. It is a safe clarification example for the fictional build.

~~~powershell
python -m bots propose support "owner|v1|en|Where is order booking?" "Please confirm your version and which tabs you see." "Sample response reviewed by owner"
python -m bots lessons
python -m bots decide 1 approved
python -m bots run --only support
python -m bots decide 1 revoked
python -m bots run --only support
~~~

Use the returned ID if it differs from 1. You can also approve, reject or revoke under Corrections in the console. Run again and press Refresh. Revoking reveals the most recent earlier approved version. Approval applies only to the specified topic. Topic matching ignores capitalization. Verify the source, current build, role and language first. A trusted operator controls the CLI and dashboard. Keep this single-user console on loopback.

| Agent | Topic | Body |
|---|---|---|
| support | role + vertical bar + version + vertical bar + language + vertical bar + exact redacted question | Corrected answer |
| sales | en, te or hi + vertical bar + A or B | Replacement initial copy |
| marketing | channel + vertical bar + A or B | Reviewed post, including CTA |
| seo | exact query | Edited article |
| monitoring | exact incident topic from report | Reviewed resolution notes |

The engine learns through outcome scoring and persistent approved memory. It does not modify model weights, self-edit permissions or learn facts from untrusted chat text. No external model is called by default.

## Private operational data

1. Copy examples/sample.json to private/today.json. Remove every fictional row, set sample to false and supply the actual observation time with timezone. Provide a fresh full snapshot each day. Only use aliases. Keep every past campaign assignment, including closed cases. For one business use one stable alias and one assignment per experiment. Keep experiments in separate databases when businesses are reassigned.
2. Keep personal numbers, private payment data, OTPs, credentials and unredacted messages out. The local SQLite store contains reports, scoped lessons, opt-out aliases and approval history. Reports include question text and research sources. Protect the data directory and backups. Review retention periodically. Use a dedicated account with restrictive file permissions. Do not use a shared or publicly exposed machine.
3. In the repository root run the following commands.

~~~powershell
python -m bots --db data/operations.db run private/today.json
python -m bots --db data/operations.db serve
~~~

Use the same --db option before each subcommand. No background sync exists. Use **Windows Task Scheduler → Create Basic Task → Daily → Start a program** if desired. Choose powershell.exe with arguments `-NoProfile -File "C:\path\to\bot_auto\daily.ps1"`. Set a time in the computer's local timezone. Update the JSON before each run. The script is inactive until configured. It runs offline, with no paid options. Check the exit status and report date. Stale, invalid or missing snapshots should be investigated. The console shows the last saved report until refreshed.

### Business field notes

- Dates are YYYY-MM-DD with business days in India. inbound and as_of require full timestamps with UTC offsets. Use IDs like HYD-01. Unknown fields are rejected. See bots/shared/models.py for the schema.
- Stages are research, launch, demo, booked, pilot or closed. Website home-demo indicates demo interest. Do not infer WhatsApp permission from a website signup. Launch-only records are excluded from sales. Keep separate proof of channel, purpose and opt-out in the CRM. Mark withdrawals explicitly. Keyword detection is an additional safeguard, not a comprehensive opt-out detector. Once suppressed an alias stays blocked.
- Set replied, followup and reminder_done from the actual CRM. Only provide followup for an agreed reminder. A snapshot can become stale. Verify current permission, latest reply, customer-service window, appointment and contact frequency before any manual action. The tool never sends, books appointments or publishes. Restricted cases are held for manual handling.
- installed, start, first and repeat are verified dates. start is day one. repeat is a separate unaided success at least six calendar days after start for the day-seven metric. Use the latest qualifying check. An install is not activation. The optional read-only website query in examples/waitlist-audit.sql shows aggregate signup counts only and must be run on the authorized website PostgreSQL database.
- Use comparable, randomly assigned A/B cohorts with fixed copy. Each observed business has campaign, variant and assigned. Mark complete only after tracking the full 14-day window. Count a conversion if the business independently repeats on day seven or later within those 14 days. Every mature assigned business stays in the denominator, including non-starters. Missing outcomes suspend preference. The campaign score is (success + 1)/(eligible + 2). When both groups reach 20 and the gap is at least five percentage points, four of five draft slots favor the provisional leader. Otherwise drafts alternate. Increase slot once per new draft and reuse it on retries. Example heuristics, not significance tests. Keep draft selection separate from randomized assignments. Do not infer that an invitation opening will perform equally well on social channels.
- To compare competitor changes keep source URLs and short, verified observations. Supply current monitoring counters and Search Console exports through the snapshot. Avoid personal data in URLs. Empty input means no coverage. Check source freshness separately.

## Optional integrations

Set secrets only in the operator's private environment. Do not commit tokens. Append flags to the run command only when authorized. API requests may incur charges. A failed connector stops that run. Check the last successful timestamp before acting.

| Flag | Environment settings | Data exchange |
|---|---|---|
| --ai | OPENAI_API_KEY and BOLCASH_MODEL | Responses API receives a fixed fictional example selected by the learning engine. Draft copy is returned for private review. |
| --discover Hyderabad | BRAVE_API_KEY | Two Brave Web Search requests for distributors and dealers. Review public sources before adding to the CRM. No phone harvesting. |
| --gsc | GSC_ACCESS_TOKEN, optional GSC_PROPERTY | Read-only Search Console query for two seven-day periods. Uses top 500 rows. Missing prior rows are treated as zero, so verify differences in Search Console. |
| --health | BOLCASH_HEALTH_URL | GET one authorized HTTPS health endpoint expecting status ok. No automatic repair. |

For a video, run a report, then use `python -m bots render private/route.mp4 private/preview.mp4`. Install FFmpeg with libass and libx264. Use a trusted sample recording with no personal information. Use the footage requested in the report. The renderer loops or trims to 20 seconds and burns English captions. Check readability and totals. The Telugu voiceover is a separate script. Audio synthesis, distribution, production webhook ingestion, automatic posting and existing article-bot synchronization are not connected.

Keep the review environment separate from the Bolcash accounting system. No migration or production writes are needed.
