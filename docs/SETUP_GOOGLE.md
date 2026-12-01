# Google Cloud and OAuth setup

About 15 minutes. You do the console clicks. Console steps follow Google's help pages as of
2026-12-01; labels may differ slightly.

## 1. Project and APIs

1. Open <https://console.cloud.google.com>, sign in with the Google account that **owns** the Brand
   Account, and create a project (for example `tube-maestro`).
2. Open the [API Library](https://console.developers.google.com/apis/library). With that project
   selected, search for and **Enable**:
   - **YouTube Data API v3**
   - **YouTube Analytics API**

You should not need billing for this. Don't create API keys or service accounts.

## 2. Consent screen

1. Open [Google Auth Platform](https://console.developers.google.com/auth/overview) and click
   **Get started**.
2. App name `Tube Maestro`, your support email.
3. Audience: **External**. Do not pick **Personal**: it can never be changed, and Google's docs
   don't say whether it works with a Brand Account.
4. Add your contact email and finish.
5. Optional: under [Data access](https://console.developers.google.com/auth/scopes), **Add or
   remove scopes**, add `.../auth/youtube.readonly` and `.../auth/yt-analytics.readonly`. Don't add
   write scopes yet.

## 3. Publishing status

The aim is **In production**. In **Testing**, the login expires every 7 days, which would also
break scheduled writes. The console keeps **Publish app** disabled until a homepage and a privacy
policy URL are set. This repository provides both through GitHub Pages.

1. On GitHub: repository **Settings** → **Pages**. Source **Deploy from a branch**, branch `main`,
   folder `/docs`, **Save**. Wait until <https://sidharthjuyal.github.io/tube-maestro/> loads.
2. In [Branding](https://console.developers.google.com/auth/branding) set:

   | Field | Value |
   |---|---|
   | App name | `Tube Maestro` |
   | User support email | your email |
   | Application home page | `https://sidharthjuyal.github.io/tube-maestro/` |
   | Privacy policy link | `https://sidharthjuyal.github.io/tube-maestro/privacy.html` |
   | Authorized domains | `sidharthjuyal.github.io` |
   | Developer contact | your email |

   Leave the logo empty, and save.
3. In [Audience](https://console.developers.google.com/auth/audience), click **Publish app**.

You do **not** need to submit for verification for your own use. Expect an "unverified app" warning
at login. If you logged in while in Testing, run `login` again after publishing.

**To start right away, or if publishing is refused:** stay in **Testing**, add the Google account
that owns the channel under **Test users**, and log in again weekly.

## 4. Desktop client

1. Open [Clients](https://console.developers.google.com/auth/clients), **Create client**.
2. Application type **Desktop app**, name `yt-hands`, **Create**.
3. **Download the JSON now.** The secret is shown only once. Save it outside this repository.

Google deletes OAuth clients that go unused for six months (with 30 days' notice).

## 5. Install and log in

**Fresh clone only.** Skip this if the `.venv` folder already exists. Use a terminal where no
virtual environment is active (run `deactivate` first), because `.venv` has no `pip`.

```powershell
python -m pip install --user uv
python -m uv sync
git config core.hooksPath .githooks
```

Find your channel ID: on YouTube, switch to your channel, then open
<https://www.youtube.com/account_advanced>. It starts with `UC`.

Run these from the repository folder, with or without `.venv` active (macOS and Linux: use
`.venv/bin/python`):

```powershell
.venv\Scripts\python.exe -m yt_hands init --channel-id UCxxxxxxxxxxxxxxxxxxxxxx
.venv\Scripts\python.exe -m yt_hands client import "C:\path\to\client_secret_....json"
Remove-Item "C:\path\to\client_secret_....json"
.venv\Scripts\python.exe -m yt_hands login
.venv\Scripts\python.exe -m yt_hands status --verify
```

Where a message says `yt-hands <command>`, run
`.venv\Scripts\python.exe -m yt_hands <command>`. The short `yt-hands.exe` launcher can be blocked
by Windows Application Control.

At login, the browser asks which account to use. **Pick the Brand Account channel**, not your
personal account. On the unverified-app screen, check that the app is yours, then continue through
the advanced option. Allow both permissions.

## Troubleshooting

| Message | Fix |
|---|---|
| `Channel mismatch` | Run `login` again and pick the other identity. Check the ID in `~/.yt-hands/profiles.yaml`. Nothing was stored. |
| `different permissions than requested` | Allow both read-only permissions. |
| `expired or was revoked` | Run `login` again. Weekly expiry means the app is still in Testing. |
| `API error 403` | Check both APIs are enabled in the same project as the client. |
| `Login failed: WSGITimeoutError` | The browser step took over 5 minutes. Retry. |

## Revoking access

- `.venv\Scripts\python.exe -m yt_hands logout` removes the local token only.
- Revoke at <https://myaccount.google.com/permissions> (switch to the Brand Account if the app is
  listed there). Expect this to end every token for the project.
