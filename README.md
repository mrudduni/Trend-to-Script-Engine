# Trend-to-Script Engine

Trend-to-Script is a Chrome Extension + FastAPI backend that:
- Scrapes live Instagram trend data by niche
- Ranks top posts by performance signals
- Generates short-form script ideas with Gemini
- Exports content briefs for production workflows

## Features

- Multi-niche trend research in one run
- Trend ranking with engagement/virality scoring
- Script generation for top trends
- Agent-style popup UI with progress + stats
- Markdown export and copy-all brief actions
- Robust fallback messaging when LLM quota/auth fails

## Tech Stack

- **Frontend:** Manifest V3 Chrome Extension (`popup.html`, `popup.js`, `popup.css`)
- **Backend:** FastAPI (`main.py`)
- **Trend Data:** Apify Instagram hashtag actor
- **LLM:** Gemini API

## Project Structure

```text
.
├─ main.py
├─ requirements.txt
├─ manifest.json
├─ popup.html / popup.js / popup.css
├─ extension/                  # clean folder to load in Chrome
├─ .env                        # local secrets (ignored by git)
└─ .gitignore
```

## Setup

### 1. Create and activate virtual environment

```powershell
python -m venv .vauto
.\.vauto\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

Create `.env` in project root:

```env
APIFY_TOKEN=your_apify_token
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
```

### 4. Start backend

```powershell
.\.vauto\Scripts\uvicorn.exe main:app --reload --port 8000
```

Health check:

- `http://localhost:8000/health`

## Load the Chrome Extension

1. Open `chrome://extensions`
2. Enable **Developer mode**
3. Click **Load unpacked**
4. Select the `extension/` folder

Use the popup to add niches, choose top trends count, and run trend research.

## Common Issues

### Gemini quota/auth errors
- Check billing/quota in your Gemini project
- Ensure `.env` has a valid `GEMINI_API_KEY`
- Restart backend after key change

### Proxy connectivity issues (`127.0.0.1:9`)
If network calls fail, clear broken proxy env vars before running:

```powershell
Remove-Item Env:ALL_PROXY -ErrorAction SilentlyContinue
Remove-Item Env:HTTP_PROXY -ErrorAction SilentlyContinue
Remove-Item Env:HTTPS_PROXY -ErrorAction SilentlyContinue
Remove-Item Env:GIT_HTTP_PROXY -ErrorAction SilentlyContinue
Remove-Item Env:GIT_HTTPS_PROXY -ErrorAction SilentlyContinue
```

## License

MIT (see `LICENSE`)
