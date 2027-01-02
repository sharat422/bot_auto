# Lead Generation

Ranks businesses by distributor fit, source, team and credit sales. Optional discovery queries for the selected city.

[Implementation](bot.py) · [Setup and shared data contract](../../README.md)

From the repository root, run `python -m bots run --only leads` to see this bot's sample results.
This runs the full daily workflow and prints the leads section. No outbound actions are enabled.

## Distributor lead qualification

[Regional search and Zoho Mail setup](OUTREACH.md) covers the new area selector, inbox checks, local suppression and unsent drafts.

Run from the root of the repository in PowerShell with Python 3.12.
The review runs as a separate command so existing CRM and dashboard runs keep their behavior.

### Preview without an API key

```powershell
python -m bots qualify --offline
```

The page opens in your default browser. It shows six starting companies from public
business websites and your prior decisions. These are research suggestions. Verify
their details and interest directly. Click **Finish review** to exit. Closing only the
browser tab leaves the loopback session running for up to four hours. Ctrl+C also exits.

### Use the existing Windows Leads task

Use the same Windows account and Python environment as the original daily Leads
runner. Live mode needs `httpx`, `pywin32` and the protected Brave key previously saved
to `%LOCALAPPDATA%\Bolcash\Leads\brave.dpapi`. Keep credentials outside Git.

Install the Windows dependency in that environment if needed.

```powershell
python -m pip install pywin32
```

For standalone live previews, a private `BRAVE_API_KEY` environment variable
also works when there is no Windows key file. Never put it in the command line
or source code. The scheduled installer requires the protected key file.
Run a single live search without changing the scheduled task.

```powershell
python -m bots qualify
```

Finish the preview. To upgrade the existing 7:15 AM runner, run the following once.

```powershell
python -m bots qualify --install
```

The initial budget is one Brave Web Search request per live run, including installation.
After a successful search the installer checks the original runner, backs it up, and
updates the script used by the Windows task in place. It leaves the existing schedule
and the SEO bot alone. This command requires the original Bolcash daily Leads runner.
The earlier GitHub qualification runner and standalone helper can also be upgraded if its original backup is intact. A missing or edited runner stops installation. No second task is created.

To return to the previous runner, use the same version you installed.

```powershell
python -m bots qualify --restore
```

### Automatic customer verification

Close old reviews with **Finish review**. After pulling the new release on your Windows PC run these commands. The first command upgrades the already installed standalone Leads runner, preserving its backup, budget, region and task time. Skip it for a one-time check or if you have no scheduled Leads task.

```powershell
python -m bots qualify --refresh-runner
python -m bots zoho sync --read-only
python -m bots qualify --verify
```

The second command refreshes local mail history without creating drafts. The third opens **Customer verification** using public HTTPS pages and the local Zoho snapshot. It uses no Brave quota. The scheduled Leads review includes the same checks after upgrading. Use **--offline** for a review without any website checks.

1. In **Customer verification**, open **Source page** to compare the actual business email with Zoho Sent. Click **Review company and approve details**. Check the proposed business name, website, customer group, sales stage and previous mail dates.
2. For a new review, choose **Confirm fit using the checks below** only after checking each business fact. An address match alone cannot verify local distribution, buying intent, ownership or mailbox deliverability. Keep manually saved details if they are more accurate.
3. Check **I checked this email on the source page** to accept the suggested email and source together. Leave the contact dropdown unchanged. A saved phone number will be replaced only if you choose the proposed email. Click **Save my review**. Automatic drafts and Sheets export have separate checkboxes. Leave them unchecked unless approved. This command cannot write to Zoho or send a message.
4. After **Finish review**, run `python -m bots zoho followups` for updated local priorities.

The review checks up to six existing sites per run including starting companies, eligible earlier introductions and reviewed prospects missing an email. Larger queues rotate daily. Existing drafts, multiple prior sends, replies, held conversations and excluded businesses are skipped. Unavailable pages, conflicting recipients or ambiguous results may require manual checking. Unapproved suggestions expire with the review.

For new prospects, a unique role or brand mailbox requires business evidence. For a single prior Zoho introduction, the checker compares the published email with the locally stored recipient fingerprint. A named company-domain mailbox is offered only if it matches that introduction. The bot does not transmit the recipient or mail history to the website. A match can be reviewed on a partial site without granting business fit. The website and Zoho match must be checked by the operator. When local history changes during review, reload and compare it before saving. The normal fresh-mail checks and duplicate protections still apply before creating a draft.

### Find and verify customers

1. In PowerShell run `python -m bots qualify`. **Site matches** shows new sites with supporting evidence. **Manual checks** separates incomplete and unchecked sites. A search with no verified site matches is a valid result. **Starting companies** includes JasKaur, Pushkal, 10V, Ratan Impex, [Rozbasket](https://rozbasket.com/bulk) and [Nandanaaya](https://nandanaayaspices.com/). These six suggestions do not count as new discoveries.
2. Open a company card. Click **Check company site & contacts** if it has not already been checked. Review **Check source** on the company's website. Confirm the business identity and local retail supply before relying on a listing. A directory, software article or export office alone is insufficient.
3. Open **Record my independent check**. Enter the verified business name. Confirm the website and choose **Confirm fit using the checks below**. Check the three facts only when verified. Select a customer group. You can save one checked business contact with its source, or leave it blank. **Add a business contact manually** accepts an Indian business number or supported role/brand email and a matching HTTPS source page.
4. Leave **No problem confirmed yet** selected until the business confirms an issue. Leave the pilot box unchecked until a decision-maker agrees. Save with **Save my review**. A verified business is **Fit verified**. A confirmed need plus pilot agreement makes it **Qualified**.
5. In **My reviews**, use **Update review and follow-up** to record the current stage and **Next follow-up** date. Check **Follow-ups** daily for overdue and due items. These reminders appear in the local review. Drafts in English and Telugu are for permitted conversations only. The bot never sends messages or treats a public number as consent.
6. Record **Demo booked**, **Demo completed**, **Installed**, **Pilot active**, then **Won** when the business becomes a paying customer. Record **Lost** for a closed opportunity that did not convert. Closed records leave the reminder list. The win rate uses current won and lost records only. Stage changes have a dated history. After five closed deals in a group, a smoothed win rate helps order similar prospects within an evidence tier. It never qualifies a lead.
7. **Not a fit** hides future suggestions. **Do not contact** permanently blocks that domain in this review. Either removes the local contact, reminder, history and export approval. Use **Lost** if you want to retain a closed opportunity. Click **Finish review** when done.

### Search volume and website checks

The bot rotates through 12 topics. The default area is Hyderabad and Secunderabad. Choose a wider area with the regional setup above. A search checks up to 20 results per topic. It filters known directories, competitors, articles, jobs and exporter listings without local retail and operational signals. Search scores describe keyword matches. The strongest page per hostname is retained in memory. For a site match, one page must show a name consistent with its domain, direct supply evidence, geography, trade, consumer goods, retail customers and an operating signal. The bot excludes known publishers and directories, closed outlets, dealer recruitment, agencies, transport offers and business-sale listings. New prospects must pass this check to show automatically extracted contacts. Click **Review business evidence** to see why a business appeared, then check the public contact source. Short names, initials and different brand domains can require manual review. It is still a research suggestion.

The live run visits up to five new domains and up to six existing sites for evidence and public contact details. Further checks require a click. The checker uses HTTPS, checks robots rules, rejects nonpublic addresses and off-domain redirects, and examines up to three pages per domain. Restricted, large or JavaScript-only websites may require manual review. It looks for a narrow set of business mailboxes and labelled Indian telephone numbers. It cannot verify deliverability, ownership or buying intent. The offline command makes no network requests.

To try three Brave searches once, run `python -m bots qualify --queries 3`. Each additional search can use provider quota. To save that budget for future live runs use `python -m bots qualify --install --queries 3`. Return to one with `python -m bots qualify --install --queries 1`. On a provider failure, the bot keeps available results for this review and skips installation.

Earlier decisions load from `%LOCALAPPDATA%\Bolcash\Leads\reviews.json`. Saved reviews, selected public contacts, source links, stages and dates stay in this local plain-text file. Protect it like a private business record. Search responses and page bodies are never archived. Use one review window at a time. Scheduled runs write `status.txt`, previews write `qualification-status.txt` in the same folder. Review data survives runner restoration.

### Optional Google Sheets snapshot

This feature is separate from the existing four-tab tracker. There is no scheduled Google write. Only use a private, separate spreadsheet intended for the approved data.

1. Create an empty Google spreadsheet with a tab named **BolcashPipeline**. Give the existing Bolcash service account Editor access to that spreadsheet only. Keep the tracker permissions unchanged.
2. On the PC with the existing service account at `%LOCALAPPDATA%\Bolcash\google_credentials.json`, run `python -m pip install google-auth requests` if needed.
3. In the review, check **Include business and progress** only for verified companies you approve. Save each decision and finish the review.
4. Set the ID from the new spreadsheet URL and preview the count locally.

```powershell
$env:BOLCASH_PIPELINE_SHEET_ID = "REPLACE_WITH_SEPARATE_SPREADSHEET_ID"
python -m bots.lead_generation.pipeline_sheets
```

5. When ready to replace that managed snapshot run `python -m bots.lead_generation.pipeline_sheets --sync`. This exports approved names, domains, customer groups, qualification, needs, stages, follow-up and review dates. Phone numbers, emails, source pages, history and raw results are excluded. Re-run to reflect updates or withdrawn approvals, including removing all rows if none remain approved. A missing tab or manually changed snapshot stops the sync. Leave columns A–H under bot control. Keep your own notes on another tab.

### Tests

```powershell
python -m unittest tests.test_qualified_leads tests.test_acquisition tests.test_distributor_sources tests.test_outreach tests.test_verification -v
```

Tests use temporary files, synthetic websites and API responses, and a local HTTP server.
