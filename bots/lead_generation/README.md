# Lead Generation

Ranks businesses by distributor fit, source, team and credit sales. Optional discovery queries for the selected city.

[Implementation](bot.py) · [Setup and shared data contract](../../README.md)

From the repository root, run `python -m bots run --only leads` to see this bot's sample results.
This runs the full daily workflow and prints the leads section. No outbound actions are enabled.

## Hyderabad lead qualification

Run from the root of the repository in PowerShell with Python 3.12.
The review runs as a separate command so existing CRM and dashboard runs keep their behavior.

### Preview without an API key

```powershell
python -m bots qualify --offline
```

The page opens in your default browser. It shows four starting companies from public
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

Each live invocation uses one Brave Web Search request, including installation.
After a successful search the installer checks the original runner, backs it up, and
updates the script used by the Windows task in place. It leaves the existing schedule
and the SEO bot alone. This command requires the original Bolcash daily Leads runner.
The previously released standalone qualification helper can also be upgraded if its original backup is intact. A missing or edited runner stops installation. No second task is created.

To return to the previous runner, use the same version you installed.

```powershell
python -m bots qualify --restore
```

### Review a business

1. Open its company website. Verify Hyderabad-area distribution, retail customers and a recurring workflow.
2. Select **Record my independent check**. Enter the independently verified business name and domain.
3. Choose the outcome. Confirmed operations alone give **Fit verified**. A confirmed problem and a decision-maker's agreement to discuss a pilot are both required for **Qualified**.
4. Use **Do not contact** to suppress a domain permanently in this review. **Not a fit** also removes a domain from future suggestions. Update other decisions under **My reviews**.

The search rotates seven topics by weekday and checks up to 20 results. Each page
needs evidence of geography, wholesale or distribution, and consumer goods.
Priority requires evidence of retail customers and at least one workflow.
The score measures matches to those signals. It cannot predict a purchase.
A search may produce no candidates. The strongest page per hostname is retained in memory.

Only your entered decisions go into `%LOCALAPPDATA%\Bolcash\Leads\reviews.json`.
Keep personal details out of that file. No messages are sent, no search results
are archived and no rows are written to Sheets or the CRM. Check `status.txt`
in the same directory for scheduled runs and `qualification-status.txt` for previews.

### Tests

```powershell
python -m unittest discover -s tests -p test_qualified_leads.py -v
```

Tests use a simulated search service, a loopback HTTP server, and temporary files.
