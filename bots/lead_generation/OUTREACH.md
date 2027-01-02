# Bolcash distributor discovery and Zoho Mail

Use the Windows account and Python environment that run the existing Leads task. Close any previous review with **Finish review**. Keep the existing Brave key, Google Sheets credentials and Search Console login in place.

## 1. Check the installation

Open PowerShell and run the following after updating the repository.

```powershell
Set-Location "$HOME\repos_ind\bot_auto"
python -m pip install -r requirements.txt pywin32
python -m unittest tests.test_qualified_leads tests.test_acquisition tests.test_distributor_sources tests.test_outreach tests.test_zoho
python -m bots qualify --offline
```

The tests run against simulated data. Check that your previous decisions appear in **My reviews**, then click **Finish review**. If your existing review records are missing, check the Windows account and local data folder before proceeding.

## 2. Choose your discovery area

Try one run covering both states. This uses up to three Brave searches, with up to 20 results each.

```powershell
python -m bots qualify --region both --queries 3
```

Review **Distributor sites to verify** and the **Daily report**. Up to 60 new sites are checked automatically. See the [Phase 4 setup and draft queue](README.md) for details. Open **Review business evidence** and **Check source** before saving a contact. A site match cannot establish buying intent or permission to contact someone. The review keeps the original Hyderabad starting list separate from regional search results.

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

To switch back, use `python -m bots qualify --install --region hyderabad --queries 1`. Each search uses Brave quota. Repeating the same command on the same local day repeats the search topics. Reviewed companies and matched Zoho activity are excluded from the shortlist. Unsaved suggestions can repeat on the same day. Fingerprints suppress them on subsequent days for a 30-day window.

## 3. Connect Zoho Mail on Windows

Use your designated Bolcash Zoho mailbox. This version saves unsent messages to **Zoho Mail → Drafts**. You send them yourself from Zoho after reviewing the From address, recipient and content. The CLI no longer creates Gmail drafts. No Gmail API setup, SMTP password or Google Cloud client is needed for Zoho.

1. Sign in to [Zoho Mail](https://mail.zoho.com/) with the Bolcash mailbox. Open **Settings → Mail Accounts** and click the primary email address. Under **IMAP**, turn on **IMAP Access** and click **Save**. Check that **Inbox**, **Sent** and **Drafts** are visible to IMAP. Include archived messages if appropriate. If your plan or administrator prevents IMAP access, stop here and check with the mailbox administrator.
2. Look up the **Incoming IMAP server** in Zoho's **Server Configuration Details**. Copy the exact hostname shown for your account. It varies by region and account type. For example, some paid accounts use `imappro.zoho.com`. Enter the hostname alone. The bot uses TLS on port 993. [Zoho IMAP settings](https://www.zoho.com/mail/help/imap-access.html)
3. In [Zoho Accounts](https://accounts.zoho.com/), click **Security → App Passwords**. Generate one for **Bolcash Leads** and keep it private. This password can grant access to your mailbox. Enter it only at the hidden local prompt. Never share it in chat or save it in Git. [Zoho app password instructions](https://help.zoho.com/portal/en/kb/accounts/manage-your-zoho-account/articles/mfa-application-specific-passwords)
4. In PowerShell run the command below. The optional time schedules a sync just before the 07:15 Leads review while you are signed into Windows. Omit `--daily-at 07:05` for manual sync only.

```powershell
python -m bots zoho setup --daily-at 07:05
```

5. Enter the designated business email, then the incoming IMAP hostname, then paste the Zoho app password at the hidden prompt and press Enter. Only the intended address passes the local sender check. The Windows account stores the connection details encrypted with DPAPI after the first successful sync.
6. Check the result in PowerShell and in the review.

```powershell
python -m bots zoho status
python -m bots qualify --offline
```

Under **Zoho Mail activity**, compare the dates for the six starting companies with your actual **Sent** folder. Check which account sent each previous introduction. Messages sent from another mailbox may be missing. Record previous outreach in **Update review and follow-up → Sales stage → Contacted** before creating new introductions. Do not resend just because a company is missing from this view.

The bot searches the visible system folders Inbox, Sent, Drafts and, when available, Spam, Trash and Archive. It uses the previous introduction subject, business domains, known recipients and delivery notifications. It reads headers for Sent and Drafts and up to 64 KiB of matching inbound messages without marking them read. A scan over 1,000 matches stops. Custom folders, aliases, changed subjects and missing headers can cause missed matches. Check the actual mailbox before sending. Save opt-outs using **Do not contact** and discard any pending drafts for those recipients.

Existing Gmail history remains on your PC. Previous contacts and reservations from Gmail are held for manual review. Existing suppressions carry over. If you scheduled the old Gmail task, disable only that task after confirming Zoho sync works.

```powershell
Get-ScheduledTask -TaskName "Bolcash Gmail review" -ErrorAction SilentlyContinue | Disable-ScheduledTask
```

## 4. Create one reviewed Zoho draft

In the sales review save a **Fit verified** or **Qualified** business in **Research** with a checked public business email and a matching website source. A phone number alone cannot receive email. Confirm permission before preparing a message. The first email includes a Play Store link, a full-demo invitation and the five-minute video. Place your video at `$HOME\Downloads\Bolcash-Distributor-Demo.mp4`, or supply `--video "C:\path\demo.mp4"` on each introduction command. Check the video and language yourself. The MP4 size limit is 16 MB.

Preview locally using a verified business domain.

```powershell
$company = Read-Host "Verified company website domain"
python -m bots zoho draft $company
```

Check the preview and the recipient's history, then create the unsent draft only for an appropriate, permitted contact.

```powershell
python -m bots zoho draft $company --create --confirm-permission
```

Open **Zoho Mail → Drafts**. Check **From**, **To**, **Reply-To**, subject, video, link and signature. Make sure the sender is the designated Bolcash address. If anything is wrong, leave the message unsent. Click **Send** yourself when ready. Run `python -m bots zoho sync` after sending.

## 5. Intelligent sales follow-ups

### Upgrade your existing Windows tasks

Finish any open Leads review before updating. In PowerShell, run these commands from the project folder. You can keep your current Zoho setup, task times, search budget and area.

```powershell
Set-Location "$HOME\repos_ind\bot_auto"
git pull --ff-only origin main
python -m unittest tests.test_followups tests.test_zoho
python -m bots qualify --refresh-runner
python -m bots zoho sync --read-only
python -m bots zoho followups
python -m bots qualify --offline
```

The refresh updates the known standalone Leads runner and checks its original backup without calling Brave. If you have never installed the Leads upgrade, use section 2 instead. The existing Zoho task runs from the repository. A read-only sync updates the local history while leaving Zoho unchanged. The followups command reads the local snapshot without connecting. Check the last successful sync time.

### Work the queue

1. Open **Zoho follow-ups** in the distributor review. Check likely demo requests, pricing questions and pilot interest first. Verify the actual conversation in Zoho. These are estimates based on direct replies and keywords. An automatic response, unclear sender, missing thread, delivery issue or conflicting history pauses drafts. Custom folders and messages that cannot be matched may be missed.
2. For **No reply**, click the company name. In **Record my independent check** or **Update review and follow-up**, verify the business and save the exact public role or brand email from its own website. Choose **Contacted** for previous outreach. Save a customer group and any confirmed need to personalize the text. Existing contacts start with local previews only. A listing or sent message does not establish permission.
3. Leave **Next follow-up** empty for the standard schedule. A later date postpones preparation. Open **Review day 3 draft** or **Review day 7 draft** when due. Follow-ups have no attachment. The first is due three local calendar days after the introduction. The final one is due seven days after the introduction and at least four days after the first follow-up actually appears in Sent. A missed day carries forward. There is no third follow-up.
4. For automatic preparation, check **I have permission to follow up** for that verified business email and click **Save my review**. This approval is separate from Sheets export. The next regular sync prepares eligible messages in **Zoho Mail → Drafts**. To prepare them now, run `python -m bots zoho sync`. Uncheck the box and save to return to previews only. To prepare a single draft manually, leave the box unchecked and use the commands below.
5. Check **From**, **To**, **Reply-To**, content, permission, latest replies and Sent immediately before sending. Only the designated Bolcash Zoho account can create drafts. Click **Send** in Zoho yourself if approved. No command sends mail. Re-sync after sending. Keep the subject unchanged so the bot can recognize the sent template.
6. A reply ends the automated sequence. An opt-out or detected decline suppresses future drafts. Mark any missed refusal as **Do not contact**. Discard previously created drafts yourself. The bot never deletes or sends existing mail.

Only an exact single-recipient introduction with the subject **Track retailer dues and collections with Bolcash** starts a sequence. An extra manual email, different sender, mismatched recipient, missing message ID, existing draft or unrecognized follow-up blocks automatic continuation. Check these in Zoho. Never resend a message to make the tracking match. A reservation is saved before each Zoho write. Deleting a draft, losing the network during a save or repeating a sync cannot authorize a duplicate. Check Zoho manually if a reservation remains.

### Optional single draft

```powershell
$company = Read-Host "Verified company website domain"
python -m bots zoho draft $company --follow-up
```

After checking the preview and permission, save one unsent draft.

```powershell
python -m bots zoho draft $company --follow-up --create --confirm-permission
```

### Record outcomes and review results

In **My reviews → Update review and follow-up**, save **Demo booked**, **Demo completed**, **Installed**, **Pilot active**, **Won** or **Lost** as each happens. The existing qualification checks apply to demos, installs, pilots and wins. Save each actual milestone separately. History and cumulative milestone counts survive later stage changes on retained deals. Installations and conversions require your confirmation. No app telemetry is inferred from a click or reply.

Expand **Which follow-ups get positive replies?** to compare two versions for each day. The bot assigns a stable version per business and step. It counts only matching, reserved messages observed in Sent. A positive signal must come directly from that recipient in reply to that message during its first seven calendar dates. The figures exclude pending observation windows and count each sent step once. Holds, bounces and suppressions receive no positive credit. Changes to the body with the same subject still count under the original variant.

Once each version has at least five observed sends for a step, the higher smoothed positive rate (one extra positive and one extra negative) gets roughly 80% of new assignments for that step. Ties and smaller samples use an even split. These results are directional, especially for small groups. No external model receives customer data.

## 6. Check the daily task

```powershell
python -m bots zoho sync --read-only
Get-Content "$env:LOCALAPPDATA\Bolcash\Leads\zoho-status.txt"
Get-ScheduledTaskInfo -TaskName "Bolcash Zoho review"
```

The last command applies only to scheduled sync. Keep the repository and Python environment in place. The regular task syncs activity and creates only explicitly enabled, eligible unsent drafts. Keep the PC awake and signed in.

Protect the local business records in `%LOCALAPPDATA%\Bolcash\Leads`. The activity file stores domain names, dates, hashed mailbox identifiers, draft reservations, reply categories and template results. Message bodies are processed in memory. The optional Sheets export still requires explicit approval for each company. To disconnect, remove the **Bolcash Zoho review** task, revoke the dedicated app password in Zoho and delete only the local `zoho.dpapi` credential file. Retain contact and suppression records.
