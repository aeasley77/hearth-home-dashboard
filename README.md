# Hearth — Home Dashboard

A personal household dashboard for a spare monitor. **Version 0.1: working local MVP.** Built with Python 3.10+, standard-library HTTP server, SQLite, HTML, CSS, and plain JavaScript. No Node, database server, API key, or Python packages are required.

![Hearth favicon](static/favicon.svg)

## Included today

- Large 12-hour clock and date in the home's selected time zone.
- Current conditions and 5-day forecast from [Open-Meteo](https://open-meteo.com/en/docs). A 15-minute server-side cache avoids repeated API requests. If the weather service fails, the UI clearly says so; older cached results are labeled as such.
- Local upcoming calendar events: add and delete events with dates, times and color categories.
- Optional read-only Google Calendar sync for the primary calendar. Recurring instances are expanded by Google's API and shown alongside local events.
- Household reminders: create, check off, delete, categorize, and optionally assign a due date.
- Uncompleted reminders remain in the dashboard list until checked; completed reminders stay available below them with a checkmark and can be reopened.
- Responsive interface, designed for a 1920×1080 monitor and usable from a phone on the same network.
- Settings dialog to change the dashboard name and city. Location search uses the Open-Meteo geocoding API.
- Seven selectable dashboard themes: Standard plus classic and showpiece versions of Outdoors / Bottomland, Elder Scrolls / Nordic, and Fallout / Pip-Boy. The selected theme is saved across devices in SQLite.
- SQLite storage in `data/dashboard.sqlite3`; the directory is created when the server starts. It will not be included in Git thanks to `.gitignore`.

**Recurring household reminders, smart-home devices and dashboard user authentication are not included.** Google Calendar sync is optional and read-only; manual events continue to be stored in SQLite on this device.

## Quick start (development computer)

1. Install Python 3.10 or newer.
2. Open a terminal inside this folder.
3. Run:

   ```bash
   python server.py
   ```

4. Open **http://127.0.0.1:5000** in a browser.
5. Click the **gear** to set your dashboard name, theme, and city. The initial weather location (Charlotte, NC) is an **example**, not a detected home location.
6. Click **Add event** or **Add reminder** to start using the dashboard.

Stop the server with `Ctrl+C`. Changes to the SQLite file persist between restarts.

## Connect Google Calendar (optional)

1. In Google Cloud, create a project in **Personal** mode for your own Google account, enable the Google Calendar API, and create an OAuth client ID for a **Desktop app**. Personal mode is limited to its creator and avoids the seven-day refresh-token expiry that applies to External apps left in Testing. See Google's [App Audience guidance](https://support.google.com/cloud/answer/15549945).
2. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the environment used to start `server.py`. For example, in macOS/Linux:

   ```bash
   export GOOGLE_CLIENT_ID='your-client-id.apps.googleusercontent.com'
   export GOOGLE_CLIENT_SECRET='your-client-secret'
   python server.py
   ```

   PowerShell:

   ```powershell
   $env:GOOGLE_CLIENT_ID = 'your-client-id.apps.googleusercontent.com'
   $env:GOOGLE_CLIENT_SECRET = 'your-client-secret'
   python server.py
   ```

3. On the same computer that runs the dashboard server, visit `http://127.0.0.1:5000`, open the gear settings, and choose **Connect Google Calendar**. Sign in with the same Google account that created the Personal mode project and approve read-only access to events on calendars you own. Hearth currently reads only your primary calendar.
4. The refresh token is stored in `data/google-calendar-token.json` with owner-only file permissions on supported systems. The file and database are ignored by Git. Do not share or commit them.

The dashboard syncs your primary calendar, including recurring occurrences for the next 45 days. All-day events are labeled. Events from Google are marked and cannot be edited or deleted from Hearth; local events remain editable. A successful sync is cached for five minutes. If Google is unavailable, the dashboard keeps the last successful set of fetched events and reports the previous sync time in settings.

OAuth connection must be started from a browser on the server computer because Google's loopback callback returns to `127.0.0.1`. The dashboard's LAN mode is still unauthenticated; anyone on the trusted LAN can edit local reminders and events. Do not expose it to the public internet.

## Show it on other devices inside the house

### Browser support

The minimum supported browser is Safari 12, including iOS 12.5.8 on older iPads. Current Safari, Chrome, Firefox, and Chromium remain supported. The frontend avoids APIs and CSS features missing from Safari 12, including optional chaining, `replaceChildren()`, `Object.fromEntries()`, CSS `clamp()`, and Flexbox `gap`; the existing visual spacing uses child margins as a fallback. On tablet-sized screens, Hearth also disables expensive blur effects and fixed texture scrolling to reduce repaint work. No frontend polyfill or third-party dependency is required.

The compatibility target is the browser engine and available memory, not a special backend mode. The existing Python API, SQLite schema, systemd install, and any external Docker deployment can continue using the same endpoints and data.

On iOS 12, the standalone-app metadata lets Hearth hide Safari's URL and toolbar after it is saved to the Home Screen. In Safari, open the dashboard, tap Share, choose **Add to Home Screen**, then launch Hearth from its new icon. Opening the LAN URL directly in Safari still shows Safari's controls.

By default the app listens **only on your own computer**. To make it accessible from a phone or another machine on your **trusted home network**, set the server host to `0.0.0.0`:

macOS / Linux:

```bash
DASHBOARD_HOST=0.0.0.0 python server.py
```

PowerShell:

```powershell
$env:DASHBOARD_HOST = "0.0.0.0"
python server.py
```

Then open `http://YOUR_MINI_PC_LAN_IP:5000` on the phone. You may need to allow inbound TCP port 5000 in your PC firewall. **Do not port-forward this server, expose it to the public internet, or run it on untrusted Wi-Fi.** It deliberately lacks accounts, HTTPS, and production security. Future work can add an authenticated reverse proxy if remote access becomes important.

## Put it on the 24-inch Dell monitor

Once a Linux mini PC or Raspberry Pi has a graphical desktop with Chromium:

1. Configure the OS to sign in to a limited user account automatically if you want unattended startup.
2. Start `python server.py` on boot (a systemd service is a reasonable choice).
3. In the user's graphical session, run `scripts/run-kiosk.sh` to open Chromium full-screen.
4. Optionally enable auto-power-on after power loss in BIOS, and schedule monitor blanking overnight.

The dashboard does **not** need any internet access to show local reminders and events, but weather and city lookup do need it. The backend and browser can run on the same mini PC.

For a Proxmox LXC install, see [`deploy/PROXMOX-LXC.md`](deploy/PROXMOX-LXC.md). The service unit and installer are in `deploy/`.

## Project structure

```text
home-dashboard/
├── server.py             # API, weather, geocoding, SQLite
├── static/
│   ├── index.html        # dashboard markup + forms
│   ├── style.css         # styling + mobile responsive layout
│   ├── app.js            # rendering, time, API calls, form handling
│   └── favicon.svg
├── scripts/run-kiosk.sh  # full-screen Chromium launcher
├── tests/test_server.py  # API and persistence integration tests
├── AGENTS.md             # instructions for Codex
├── CODEX_HANDOFF.md      # backlog and next steps
└── data/                 # generated runtime database (gitignored)
```

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Basic server check |
| GET | `/api/dashboard` | Aggregated dashboard data and weather |
| GET | `/api/settings` | Saved home settings |
| PATCH | `/api/settings` | Update home name or selected city |
| GET | `/api/locations?q=...` | Open-Meteo city search |
| GET, POST | `/api/tasks` | Retrieve/add reminders |
| PATCH, DELETE | `/api/tasks/<id>` | Check off/delete reminder |
| GET, POST | `/api/events` | Retrieve/add calendar events |
| DELETE | `/api/events/<id>` | Delete calendar event |

API request bodies for writes use `application/json`. Each handler validates relevant fields before parameterized SQLite writes.

## Tests

Run without dependencies:

```bash
python -m unittest discover -s tests -v
node --check static/app.js  # optional: if you have Node installed
```

## Limitations and practical notes

- Google Calendar is optional and connects with a server-side OAuth refresh token; OAuth client credentials and the token never go to the browser.
- There is no password or HTTPS: keep it on localhost or a trusted isolated LAN.
- One user on the LAN can edit/delete the household tasks and events. Do not store sensitive information.
- Date/time fields for local events are stored in the home's *local wall-clock time*, not UTC. If you change the home time zone after adding events, those existing entries retain the same local times. This is intentional for a single-household screen, and should be revisited for multi-timezone integration.
- Daily weather values come from a third party; API access requires a network connection. The app does not need a paid API key for ordinary personal use, subject to Open-Meteo's terms.
- The SQLite database is your household data. Back up the `data` folder occasionally after stopping the server.
- Don't copy `.env` or your database into a public repository.
