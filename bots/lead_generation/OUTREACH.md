# Bolcash distributor discovery and Gmail

Use the Windows account and Python environment that run the existing Leads task. Close any previous review with **Finish review**. Keep the existing Brave key, Google Sheets credentials and Search Console login in place.

## 1. Check the installation

Open PowerShell and run the following after updating the repository.

```powershell
Set-Location "$HOME\repos_ind\bot_auto"
python -m pip install -r requirements-gmail.txt
python -m unittest tests.test_qualified_leads tests.test_acquisition tests.test_distributor_sources tests.test_outreach
python -m bots qualify --offline
```

The tests run against simulated data. Check that your previous decisions appear in **My reviews**, then click **Finish review**. If your existing review records are missing, check the Windows account and local data folder before proceeding.

## 2. Choose your discovery area

Try one run covering both states. This uses up to three Brave searches, with up to 20 results each.

```powershell
python -m bots qualify --region both --queries 3
```

Review **Distributor sites to verify** and **Manual checks**. The top five new sites are checked automatically. Open **Review business evidence** and **Check source** before saving a contact. A site match cannot establish buying intent or permission to contact someone. The review keeps the original Hyderabad starting list separate from regional search results.

After finishing the review, use the following command once to save the area and quota for your existing Leads task. Installation also performs a live search. Skip the trial above to avoid the second run.

```powershell
python -m bots qualify --install --region both --queries 3
```

Click **Finish review**. Installation checks the known runner and backup. It leaves the 07:15 Leads schedule and SEO task unchanged. A failed search or an unrecognized runner stops the upgrade. See the [Leads guide](README.md) for restoration.

| Value for --region | Search areas |
| --- | --- |
| hyderabad | Hyderabad and Secunderabad, the initial default |
| telangana | Hyderabad area, Warangal, Karimnagar, Nizamabad, Khammam, Nalgonda and Hanamkonda |
| andhra | Vijayawada, Visakhapatnam, Guntur, Tirupati, Kurnool, Rajahmundry, Nellore and Kakinada |
| both | All 15 areas in rotation. Three searches a day cover the list in five consecutive days. |

To switch back, use `python -m bots qualify --install --region hyderabad --queries 1`. Each search uses Brave quota. Repeating the same command on the same local day repeats the search topics. Only previous reviews and matched Gmail activity are remembered. Unsaved search results can reappear.

## 3. Connect the Gmail account used to send your emails

1. Open [Gmail API in Bolcash AI Bots](https://console.cloud.google.com/apis/library/gmail.googleapis.com?project=bolcash-ai-bots). Click **Enable** if needed.
2. Open [Google Auth Platform → Clients](https://console.cloud.google.com/auth/clients?project=bolcash-ai-bots). Click **Create client**. Select **Desktop app**, name it **Bolcash Leads** and click **Create**. Download its JSON file. If the app is in Testing, add the sending account under **Audience → Test users**.
3. In File Explorer, paste `%LOCALAPPDATA%\Bolcash` into the address bar. Move the downloaded file here and rename it `gmail_client.json`. Check that the filename has only one .json extension. Leave google_credentials.json and the SEO files unchanged. Keep all keys and tokens private.
4. Start in read-only mode. Choose the mailbox that actually sent the distributor emails. Check the account carefully because the first successful sync binds this local history to that account.

```powershell
python -m bots gmail setup
python -m bots gmail status
python -m bots qualify --offline
```

Compare **Gmail activity** with **Sent**. Look for the six starting companies. Check dates and any delivery reports individually before scheduling follow-ups. Missing activity is inconclusive. Different subjects, aliases, deleted messages, an unexpected sender or Gmail indexing delays can prevent matching. Save the correct public business email with its source in **Record my independent check** or **Update review and follow-up**. Then finish the review and run `python -m bots gmail sync`.

The scan looks for **Track retailer dues and collections with Bolcash**, known business domains, and matching addresses across Gmail, including Spam and Trash. A different outgoing message at a known company can also mark it contacted. A matching response in the original thread can mark it replied. Ambiguous responses, delivery failures and detected opt-outs stop draft preparation. Detection uses text and headers and can miss or misclassify replies. Check Gmail yourself. Record **Do not contact** for any opt-out and discard outstanding drafts manually.

The bot shows mail activity separately for companies you have not reviewed. It never marks a prospect qualified from email alone. Only reviewed businesses enter the sales totals. Existing demos, pilots, wins and losses retain their stage. The optional Sheets snapshot uses the same activity view and still requires explicit export approval.

## 4. Optional daily sync and unsent drafts

For a daily read-only sync before the Leads review, run `python -m bots gmail setup --daily-at 07:05`. To also allow draft creation, use the following command instead.

```powershell
python -m bots gmail setup --compose --daily-at 07:05
```

Windows registers **Bolcash Gmail review** for local time while signed in. The task runs sync only. Keep the repository and Python environment in place. It never creates drafts or sends mail on a timer.

Google's [Gmail permissions](https://developers.google.com/workspace/gmail/api/auth/scopes) include broad read access. The optional compose scope also permits sending. This bot uses it only to [create drafts](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create). Use only your own trusted OAuth project. If Google blocks authorization, check your selected account, OAuth audience, required scopes and project restrictions.

### Prepare a new introduction

1. Save a **Fit verified** or **Qualified** prospect in **Research** with a checked public role or brand email and a source link. A phone number alone cannot receive email. The bot supports one saved contact per company.
2. Place the five-minute demo at `$HOME\Downloads\Bolcash-Distributor-Demo.mp4` or supply `--video "C:\path\demo.mp4"` on both draft commands. Confirm the correct video and language yourself. The bot checks MP4 format and a 16 MB size limit.
3. Replace the example domain with a verified business domain. Preview locally first.

```powershell
$company = "replace-with-verified-domain.in"
python -m bots gmail draft $company
```

4. Check the recipient, campaign history and permission to contact this business. Only if appropriate, save one unsent Gmail draft.

```powershell
python -m bots gmail draft $company --create --confirm-permission
```

Open **Gmail → Drafts**. Check the recipient, company name, video, Play Store link and invitation to a full demo. You decide whether to send. After sending, run `python -m bots gmail sync` and reopen or refresh the review.

### Prepare a follow-up

Save **Next follow-up** on the company card. The date must be after the introduction and due by today. The following example works only if this company meets the checks.

```powershell
python -m bots gmail draft 10vdistributors.com --follow-up
```

The bot requires one matching sent introduction to the same single recipient, no other sent messages to that company, no detected reply or delivery issue, and no open draft or suppression. A follow-up omits the attachment. If the preview is correct and contact is permitted, run the following.

```powershell
python -m bots gmail draft 10vdistributors.com --follow-up --create --confirm-permission
```

Every creation requires a fresh Gmail sync. A reservation prevents repeated creation, including after a timeout or manually deleting a bot draft. Check Gmail Drafts and Sent before handling an uncertain result manually. Do not delete suppression data to retry.

## 5. Check status and protect data

```powershell
python -m bots gmail sync
Get-Content "$env:LOCALAPPDATA\Bolcash\Leads\gmail-status.txt"
Get-ScheduledTaskInfo -TaskName "Bolcash Gmail review"
```

The last command applies only if you scheduled sync. On a sign-in or token error, rerun setup with your chosen permissions. On a conflicting update, wait for it to finish. A scan over 1,000 unique matching messages stops without replacing the previous results.

The local folder `%LOCALAPPDATA%\Bolcash\Leads` contains reviews, selected contacts, activity dates, company domains, hashed mailbox identifiers and draft reservations. Protect these business records. Gmail tokens are encrypted using Windows DPAPI. The Desktop OAuth JSON and business records are ordinary local files. Gmail message bodies are processed in memory and are not archived. No private data belongs in Git.

To remove the daily Gmail task run `Unregister-ScheduledTask -TaskName "Bolcash Gmail review"`. To disconnect, remove Gmail access in [Google Account connections](https://myaccount.google.com/connections) and delete only the local gmail.dpapi token. Check whether Google groups other Bolcash authorizations under the same project before revoking access. Preserve the activity and review records so previous opt-outs remain visible.
