# Using Bolcash with real data

## First run on Windows

Open PowerShell in the bot_auto folder. Use Python 3.12. If you already installed the requirements, you can start with the second command.

~~~powershell
python -m pip install -r requirements.txt
python -m bots live
python -m bots --db data/live.db serve
~~~

Open http://127.0.0.1:8787 and select **Operations → Sources** in the report. **Competitors** shows the public observations. **Video** shows recent uploads. **Marketing** contains draft posts. Stop the dashboard with Ctrl+C. To see a single section in PowerShell, use:

~~~powershell
python -m bots live --only competitors
python -m bots --db data/live.db show
~~~

Each live command writes a new report to `data/live.db`. The second command above only reads it. The `--only` filter changes terminal output, so include all your usual flags when refreshing the dashboard. `python -m bots run` still uses the original demo unless you supply a snapshot. Keep the demo, live and any standalone competitor databases separate. Use the same `--db data/live.db` before `propose`, `decide`, `lessons`, `render` and `serve` for the live workspace.

## What connects

| Bot section | Inputs and output |
|---|---|
| operations | Summarizes selected sources, incidents, website requests, support escalations and pilot tasks. Check coverage before interpreting any zero. |
| competitors | Vyapar, myBillBook and Bizom homepage keyword changes. New, changed and missing mentions are signals for review. They do not establish when a product feature launched. |
| monitoring | Bolcash public website availability, tracker service incidents and optional backend health. |
| seo | Checks home page title, H1, description and canonical tag. Add Search Console for actual queries and weekly changes. |
| marketing | Builds drafts with tagged links. Uses a recent YouTube upload for additional Facebook and group drafts. Obtain group permission before posting. |
| video | Uses the public channel feed or YouTube Data API to rank recent clips by cumulative views, track deltas and suggest a follow-up. The local renderer uses footage you supply. |
| leads | Website signups, business tracker research rows and optional Brave results. Search hits are unverified leads. |
| partners | Tracker rows marked partner and a separate Brave dealer and consultant search. |
| sales | Reviews CRM permission, WhatsApp inbound time, existing replies, language and withdrawals before drafting. |
| support | Redacted questions, approved answers, aggregate recent Play ratings and keyword counts. |
| pilots | Tracker dates and blockers produce a follow-up queue and day-seven repeat metrics. |
| learning | Uses tracked campaign assignments, observed outcomes and approved corrections. View totals never count as a pilot conversion. |

A bare `live` contacts the Bolcash site, its public YouTube feed and three competitor sites. No API key is required. To skip those requests, add `--no-public`. The standalone `python -m bots.competitor_intelligence.live_competitors` checks only the three competitor sites using `data/competitors-live.db`. Repeated runs in the same database give baseline, unchanged, changed or unavailable. An outage preserves the last successful comparison point.

## Add private sources one at a time

Set only the variables needed by the flags you use. Use a local secret manager or protected process environment. Do not paste keys into the repository, chat, screenshots or command history. No .env file is loaded automatically. Google access tokens expire and must be refreshed by your own credential provider. Use one read-only credential per service where possible. A subscription, permission or quota may be required. The examples assume the named variables are already set.

| Flag | Setup |
|---|---|
| `--tracker private/today.json` | Fresh redacted [Snapshot](bots/shared/models.py) export with `sample` false, ISO timestamp with timezone in `as_of` and `businesses` array. Use this or Sheets. |
| `--sheets` | Enable Sheets API. Set BOLCASH_SHEET_ID to the ID between /d/ and /edit, and SHEETS_ACCESS_TOKEN to an OAuth access token with spreadsheets.readonly scope and access to this private sheet. Use the four tabs below. |
| `--waitlist` | Set BOLCASH_WAITLIST_SQLITE to the local website database path or BOLCASH_WAITLIST_DSN to a restricted PostgreSQL reporting connection. Pick one. |
| `--whatsapp` | Requires a tracker and the three local settings below. Only imports previously authenticated events. |
| `--discover Hyderabad` | Set BRAVE_API_KEY for Brave Search. Also supports Secunderabad, Vijayawada, Visakhapatnam, Guntur, Warangal and Tirupati. Two queries, up to ten results each. |
| `--play` | Set PLAY_ACCESS_TOKEN for the Android Publisher API with androidpublisher scope and Play Console access to com.syntaro.aismartcashbook. One page of up to 100 recent reviews. No review replies. Private testing feedback may be absent. |
| `--youtube` | Use YOUTUBE_API_KEY with YouTube Data API v3 instead of the key-free feed. Optional BOLCASH_CHANNEL_ID override for this API only. Up to 20 public uploads. Counts may lag and older clips have had longer to collect views. |
| `--gsc` | GSC_ACCESS_TOKEN with webmasters.readonly scope and access to GSC_PROPERTY, default sc-domain:bolcash.com. Compares the top 500 query/page pairs across two seven-day windows. Missing older rows count as zero. |
| `--health` | BOLCASH_HEALTH_URL must be a trusted HTTPS JSON endpoint you administer returning {"status":"ok"}. Never include secrets in URLs. |
| `--ai` | OPENAI_API_KEY and BOLCASH_MODEL. Optional paid copywriting using a fixed example. No real customer messages go to the model. |

### Set up the tracker

In a new private Google spreadsheet create the following tabs. Copy the headers exactly. Keep unused tabs with their headers. The date and timestamp cells must be **Plain text**. Use YYYY-MM-DD for dates and ISO 8601 with offset for timestamps. Use checkboxes for booleans and numeric cells for counts. Leave optional cells empty. Avoid formulas and merged cells.

1. **Control** has four rows with no header. A1 is `mode`, B1 is `live`. A2 is `as_of`, B2 is the actual verified snapshot time including timezone. A3 is `campaign`, B3 is the campaign alias such as `route`. A4 is `slot`, B4 is a positive integer. Use a new slot per draft and reuse it on retries. Do not refresh the timestamp without checking the data.
2. **Businesses** uses the following tab-separated header. Keep one stable alias per business and retain all assignments, even closed cases.

~~~
id	kind	city	source	reps	credit	partner	stage	language	permission	inbound	message	replied	followup	reminder_done	installed	start	first	repeat	blocker	campaign	assigned	variant	complete
~~~

3. **Questions** uses this header. Redact all personal, account and payment details. Question text appears in the local report. Roles are owner, driver or salesman. Version aliases must begin with a letter.

~~~
id	role	version	language	question
~~~

4. **Services** uses this header. Use the observed numeric HTTP status, or zero for unreachable.

~~~
name	status	errors	crashes	backup_ok
~~~

Aliases begin with a letter and use 2–49 letters, numbers, underscores or hyphens. Use `research`, `launch`, `demo`, `booked`, `pilot` or `closed` for stage. Permission is `none`, `demo`, `pilot` or `withdrawn`. Language is en, te or hi. Never infer permission from a signup. Enter inbound and reply data from the actual conversation. `start` is day one of a pilot. Record dates for first successful use and a separate verified repeat. Supply campaign, assigned date and variant A or B together. Set complete only when the full 14-day observation window was tracked. See the [learning rules](README.md) before interpreting results. The program rejects demo, future and over-24-hour-old snapshots.

### Website and WhatsApp

The website reader selects only id, business_type, source and created_at for the latest 500 consenting waitlist_signup rows. It also needs read access to consent. No names or phone numbers are queried. WEB- aliases identify website rows. Deduplicate against the tracker manually. A home-demo request is not a booking. For PostgreSQL install `python -m pip install "psycopg[binary]>=3.2,<4"`. Use a read-only reporting role, TLS with a trusted root certificate and the database hostname. SQLite opens an existing file in read-only mode.

For WhatsApp set WA_PHONE_NUMBER_ID to your business number ID, WA_EVENTS to a protected local JSON Lines export and WA_ALIASES to a protected local JSON map from sender IDs as strings to business aliases. Each line must contain one original Cloud API event object previously authenticated by your webhook receiver. The importer does not listen for requests or verify signatures. Never feed it unauthenticated deliveries. Use only authorized exports, restrict local access and retain them only as needed. Keep all opt-outs in the CRM even when a sender later writes back. Unmapped senders hold the entire sales queue. No outbound messages or account changes occur. Check the actual conversation, permission, opt-outs and latest response again before manual contact.

### Run and troubleshoot

~~~powershell
python -m bots live --sheets --waitlist --whatsapp --play --gsc --health --discover Hyderabad
python -m bots --db data/live.db serve
~~~

Omit flags until you have connected their sources. A requested source error returns exit code 1 and a partial report identifying the unavailable source. Invalid tracker or WhatsApp data stops the run before a new report is saved. Check the report time after failures. A 401 or 403 can indicate missing credentials, expired tokens or insufficient provider permissions. A 429 indicates a quota or rate limit. Do not treat unavailable data as zero. Health incidents are reported separately. Data stays under data/ on your computer, including redacted tickets and business aliases. Protect this directory. The dashboard is for one operator on loopback only.

For daily execution use Windows Task Scheduler with the full path to your virtual environment's python.exe, arguments `-m bots live` plus the flags you configured and **Start in** set to the repository directory. Make the variables available to that Windows account and check token expiry. The existing daily.ps1 is for JSON snapshots. No schedule is installed by pulling the code.

For a video, record the suggested cash or dues flow on a test account. With FFmpeg and libass installed run `python -m bots --db data/live.db render private/route.mp4 private/preview.mp4`. Use a new output path. It creates a silent portrait video for review. No automatic posting, sending or production writes are enabled.
