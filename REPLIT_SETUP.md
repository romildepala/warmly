# Setting this up on Replit — checklist

Copy-paste steps. No agent needed; you're using Replit as a host.

## 1. Create the app
- replit.com → **Create App** → pick the blank **Python** template → name it `warmly`.

## 2. Get the files in
- Drag all the files from this folder into the Files pane,
  **or** upload `warmly-replit.zip` and run `unzip warmly-replit.zip` in the **Shell** tab.
- Make sure `.replit`, `main.py`, `app.py` etc. sit at the project root (not inside a subfolder).

## 3. Install dependencies
In the **Shell** tab:
```bash
pip install -r requirements.txt
```

## 4. Run it
- Hit **Run**. The included `.replit` + `main.py` start the server on port 8080.
- A webview opens showing the intake form. Copy the URL above the webview — that's
  your public dev URL.

## 5. Add Secrets (Tools → Secrets)
| Key | Value |
|---|---|
| `BASE_URL` | the URL from step 4, no trailing slash |
| `ORGANIZER_EMAIL` | the address invites come from |

Then **stop and re-run** (secrets are read at startup).

You can already test the full loop now: create a meeting between two of your own
email addresses — in dev mode the invite and cancellation emails print in the
**Console** instead of sending.

## 6. Turn on real email (Gmail)
On the Google account that will be the organiser:
- Enable 2-Step Verification → Google Account → Security → **App passwords** → create one.
- Add Secrets: `EMAIL_BACKEND` = `gmail`, `GMAIL_USER` = the address,
  `GMAIL_APP_PASSWORD` = the 16-character code. Re-run.
- Send a test meeting to yourself: you should receive a real calendar invite with
  the three vote links; voting No should land a cancellation in both inboxes.

## 7. Reminders
The 24h/2h nudges fire when something calls `POST /tasks/reminders`. Two easy options:
- A free external pinger (e.g. cron-job.org) hitting `BASE_URL/tasks/reminders` every 5 minutes, or
- A Replit **Scheduled Deployment** running `curl -X POST $BASE_URL/tasks/reminders`.

## 8. Deploy (when you want it always-on)
- Click **Deploy** → choose **Reserved VM** (this app needs to be always on; Autoscale
  sleeps and has an ephemeral disk).
- In the deploy config, confirm your Secrets carried over, then update `BASE_URL`
  to the deployed URL and redeploy.

⚠️ **SQLite gotcha**: on deployments, a redeploy can reset the `warmly.db` file.
Fine while testing; before real use, switch to Replit's built-in PostgreSQL —
the storage layer is isolated in `store.py` so it's a contained swap (ask Claude
for the Postgres version of `store.py` when you're ready).

## 9. Later (optional)
- **Real Meet links**: do the Google Cloud setup (project → enable Meet API → OAuth
  client → one-time consent for a refresh token), add the three `GOOGLE_*` secrets,
  and wire `meet_maps.mint_meet_link()` to `spaces.create`.
- **Maps autocomplete**: a Maps API key restricted to your URL, added to the form.

Until then, video meetings use a placeholder link and "place" uses typed text with
a keyless Google Maps directions link — both already work.
