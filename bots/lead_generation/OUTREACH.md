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

To switch back, use `python -m bots qualify --install --region hyderabad --queries 1`. Each search uses Brave quota. Repeating the same command on the same local day repeats the search topics. Only previous reviews and matched Zoho Mail activity are remembered. Unsaved search results can reappear.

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

For a follow-up, save a **Next follow-up** date after the introduction. It must be due by today. The bot requires one matching single-recipient Zoho introduction with the subject **Track retailer dues and collections with Bolcash**, the same business mailbox and no detected reply, opt-out, conflicting activity, existing draft or delivery issue. The follow-up omits the video.

```powershell
python -m bots zoho draft $company --follow-up
```

After checking the preview and permission, save the follow-up draft.

```powershell
python -m bots zoho draft $company --follow-up --create --confirm-permission
```

A fresh sync runs before draft creation. If a save times out, check Zoho Drafts and Sent manually. A local reservation blocks repeated saves, even after deleting a bot-created draft. Keep the local history intact.

## 5. Check the daily task

```powershell
python -m bots zoho sync
Get-Content "$env:LOCALAPPDATA\Bolcash\Leads\zoho-status.txt"
Get-ScheduledTaskInfo -TaskName "Bolcash Zoho review"
```

The last command applies only to scheduled sync. Keep the repository and Python environment in place. The schedule only syncs activity. It cannot create or send messages.

Protect the local business records in `%LOCALAPPDATA%\Bolcash\Leads`. The activity file stores domain names, dates, hashed mailbox identifiers and draft reservations. Message bodies are processed in memory. The optional Sheets export still requires explicit approval for each company. To disconnect, remove the **Bolcash Zoho review** task, revoke the dedicated app password in Zoho and delete only the local `zoho.dpapi` credential file. Retain contact and suppression records.
