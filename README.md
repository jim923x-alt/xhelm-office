# xhelm-office

xHelm is a bot office for small contractors: your bots sit in a sidebar, you chat with each one, and you can watch their tasks and routines. This repo is the early demo of that app, plus the ad landing page.

Everything in here runs on **made-up sample data** ("Sample Shop"). Hired bots, tasks and routines are simulated. Nothing is sent, bought, deleted or deployed.

## Run it locally

You need Python 3. No extra packages for the server itself.

```
echo "pick-a-passcode" > .passcode      # stays on your machine, ignored by git
chmod 600 .passcode
./start.sh web                          # serves on 127.0.0.1:3330
```

Then open [http://127.0.0.1:3330](http://127.0.0.1:3330). You'll be asked for the passcode you just chose. The app is at `/`, the landing page is at `/welcome`, and the older screen is at `/classic`.

`./start.sh` (without `web`) also starts a Cloudflare tunnel if you have `cloudflared` and a local `tunnel.yml`. That file is not in this repo.

## What's in it

| File / folder | What it is |
|---|---|
| `server.py` | Small web server (Python, no outside packages). Passcode gate, the pages, and the API |
| `chief.py` | The "Chief" bot. Takes each question and hands it to the right bot |
| `llm.py` | Model picker. Each shop brings their own AI key. Keys are stored encrypted on the machine, never in this repo |
| `office.py` | Sample shop data and bot, task and routine logic |
| `app.html` | The bot interface (sidebar, chat, tasks, routines, hire-a-bot card) |
| `welcome.html` | The ad landing page |
| `index.html` | The older "classic" screen |
| `build-src/` | Script and template that assemble `app.html` |
| `static/` | Logos and the sample-data screenshots used on the landing page |
| `hardtest/`, `modeltest/`, `tests/` | Test scripts (rules, edge cases, model picker, browser checks) |
| `MODEL_PICKER.md` | Notes on the model picker |

## Not in this repo (on purpose)

The passcode, the encrypted key store, tunnel credentials and config, runtime data, logs, backups, and test results. See `.gitignore`.

## Status

Early demo. Pricing on the landing page says "coming soon".
