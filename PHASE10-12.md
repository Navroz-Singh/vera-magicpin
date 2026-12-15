# Vera 0.12 • Windows deployment guide

**Use your existing Phase 9 project and Python 3.14 environment.** Stop any earlier development server, save your local edits, then merge this update into the folder containing `bot.py` and `judge_simulator.py`. Replace matching files. Keep the existing `.venv`, seeds, simulator and lockfile. Open this root in VS Code. Use PowerShell in that folder for each terminal. You can ignore older setup instructions that mention 3.12 or Docker.

## 1. Check the update

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m tools.test_phase 12 --through
```

Expect Python 3.14.x and 455 passing tests. If you have no environment, run `py -3.14 setup_phase1.py` first. If a package is missing from a 3.14 environment, run `.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements.lock`. No new package or paid API key is required to run the bot.

## 2. Start Vera in Terminal 1

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tools.public start
```

Enter your full name and contact email. Your name doubles as the team name. Both are visible to anyone who can reach the metadata endpoint. The launcher starts a single worker on port 8080. Open [local health](http://127.0.0.1:8080/v1/healthz) and [local metadata](http://127.0.0.1:8080/v1/metadata). Confirm four zero counts and your correct details. The bare root can return 404. Leave this terminal running.

## 3. Create a free HTTPS address in Terminal 2

The testing brief explicitly permits an ngrok tunnel. This path works while your laptop, internet connection, Vera and ngrok all stay on. Plug the laptop in, turn off automatic sleep while plugged in and leave the lid open. Allow for a delay between submission and evaluation. If you cannot keep it running, review the cloud alternative below.

1. [Sign up for ngrok](https://dashboard.ngrok.com/signup) and install the [Windows application](https://ngrok.com/download/windows). Reopen the terminal if needed.
2. Sign in to the [token page](https://dashboard.ngrok.com/get-started/your-authtoken). Run the displayed `ngrok config add-authtoken` command once on your own computer. Keep the token private. Never put it in a file you share, in chat or in the submission form.
3. Expose only the Vera process. Leave this terminal running as well.

```powershell
ngrok http http://127.0.0.1:8080 --inspect=false
```

Copy the HTTPS address beside **Forwarding**. The free tier includes one assigned development domain, 20,000 requests/month, 1 GB outbound/month and 4,000 requests/minute. Check your remaining quota. A browser may show a first-visit warning. Normal API clients do not see it. The next check uses a regular HTTP client without a bypass header. [Free limits](https://ngrok.com/docs/pricing-limits/free-plan-limits) · [CLI](https://ngrok.com/docs/agent/cli)

## 4. Verify the public URL in Terminal 3

**Only use verify on your own empty, unsubmitted bot.** It writes synthetic records and calls teardown. After submission use only status or monitor. Paste the real URL when asked, without a path.

```powershell
$url = Read-Host "Paste your HTTPS base URL"
.\.venv\Scripts\python.exe -X utf8 -m tools.public verify $url --before-submission
```

Wait for **PREFLIGHT PASSED**. The command checks TLS, JSON, the release fingerprint, metadata, duplicate events, YES, STOP, a changed appointment slot and fresh events after opt-out. It repeats the flows with the same IDs after clearing state. It clears the rehearsal again and checks for zero counts and continuous uptime after one minute. The local record in `reports/preflight.json` is a test record only.

## 5. Submit and keep the service online

1. Open the [official magicpin challenge](https://partners.magicpin.in/vera/ai-challenge) and select **Submit entry**. Provide your full name, email, phone and the HTTPS base URL. LinkedIn is optional. Omit `/v1`, `/healthz`, the local port and any trailing route.
2. Keep the confirmation or receipt and check your email. Start the read-only monitor in Terminal 3 using the same variable.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tools.public monitor $url
```

3. Leave the service online until evaluation ends. The monitor makes a GET every 60 seconds. Judge warmup should show 5 categories, 50 merchants, 200 customers and initially zero triggers. Three consecutive health failures can disqualify a slot. Investigate the first failure. Do not deploy, run another rehearsal, clear the store or restart a working process during judging.
4. After **confirmed completion**, stop the monitor and the tunnel with Ctrl+C in their own terminals. With Vera still running, execute the cleanup below in Terminal 3. Then stop Terminal 1 and restore your normal sleep settings.

```powershell
.\.venv\Scripts\python.exe -m vera.bootstrap.cleanup --confirmed-end
```

## Cloud alternative for a demo

[Render Free](https://render.com/docs/free) sleeps after 15 minutes without incoming traffic. Waking can take roughly a minute, exceeding the 30-second judge timeout. A restart wipes this bot’s memory. Use free Render for previews. For judging without your laptop, choose an instance that stays running during the entire evaluation and check charges first.

1. Generate a clean source folder with `.\.venv\Scripts\python.exe -m tools.public stage`. Keep the folder it prints as a recovery copy. If it already exists, reuse it after checking its fingerprint or move the previous copy aside.
2. Put **only its contents**, including `.python-version` and `deploy/runtime.lock`, at the root of a private GitHub repo. Confirm the repository includes `bot.py` at top level. Do not upload the challenge pack, reports, credentials or virtual environment.
3. In the [Render dashboard](https://dashboard.render.com/) choose **New → Web Service**, connect that repo and select **Python 3**. Select Free for a preview. Set the following fields, choose a single instance and turn off automatic deployments.

| Field | Value |
| --- | --- |
| Build command | `python -m pip install --require-hashes --only-binary=:all: -r deploy/runtime.lock && python -m pip check` |
| Start command | `python bot.py` |
| Health check path | `/v1/healthz` |
| VERA_BIND_ALL | `1` |
| VERA_PUBLIC | `1` |
| VERA_TEAM and VERA_MEMBER | Add two variables, both with your full name |
| VERA_EMAIL | Your public contact email |
| Python | `.python-version` selects 3.14. Keep Render's supplied PORT. |

4. Deploy. Use the printed `onrender.com` address in step 4 from your original local project. After a demo, suspend or remove the preview. [Render FastAPI](https://render.com/docs/deploy-fastapi) · [Python version](https://render.com/docs/python-version)

## Troubleshooting and recovery

| Symptom | Action |
| --- | --- |
| Port 8080 is occupied | Stop the earlier Vera process in its own window. Confirm the correct metadata before opening the tunnel. |
| 502, timeout or connection refused | Check local health, then check the forwarding address in Terminal 2. Leave a healthy bot running while restoring a disconnected tunnel. |
| Different build, warning page or redirect | Check the exact HTTPS base URL. Use the supplied launcher or `python bot.py`. A generic Uvicorn launch omits the build header. |
| Nonzero counts before verification | Use `.\.venv\Scripts\python.exe -m tools.public status $url`. If the host has already been submitted, leave its state alone. If it is your own failed, unsubmitted rehearsal, restart the local bot before rechecking. |
| Build or restart failure | Before submission, restore the saved native release folder and its runtime lock in a clean location. Restore the public variables, run `python bot.py` and verify again from the matching project. After submission a process restart cannot recover in-memory context. Record the outage and request a fresh warmup from the organizer. |

The challenge API has public write and reset routes. Share the address only with the judge and use synthetic inputs. Keep your provider account protected. You can review the [local checks and scoring guide](docs/release/checks.md) independently of deployment.
