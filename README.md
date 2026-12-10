# BMENewsDaily

A Python script that emails you one biomedical engineering story every day.

It reads news feeds, finds an article about a specific disease **and** an engineered solution to it (a device, material, algorithm or therapy platform), asks Google's Gemini to summarise it for a first-year BME student, and sends the summary to your inbox. The aim is to learn what is happening in industry without having to go looking for it.

## Example email

```
Today's biomedical engineering pick

DISEASE: <condition>
<3-4 sentence background>

SOLUTION: <technology name>

HOW IT WORKS
<step-by-step mechanism>

KEY RESULTS / LIMITATIONS / NEXT STEPS
MATURITY: lab prototype | animal study | clinical trial | approved/on market | unclear
WHY IT MATTERS
KEY TERMS
READ THE ORIGINAL: <link>
```

## How it works

1. **Fetch.** Reads each RSS feed in `FEEDS` with `feedparser`.
2. **Filter.** Drops articles already listed in `sent.json`, then keeps only those whose title or summary contains engineering keywords (`looks_technical`). This saves API calls.
3. **Shuffle** the remaining articles and try up to `MAX_TRIES` of them.
4. **Get the text.** Downloads the full article with `trafilatura`, falling back to the RSS snippet if that fails.
5. **Judge and summarise.** Sends the article to Gemini with a prompt that returns structured JSON, including an `is_relevant` flag. Rejected articles are marked as seen. If the API fails (for example a 503), the article is *not* marked as seen, so it can be tried again later.
6. **Email.** The first relevant article is formatted and sent over Gmail SMTP.
7. **Save history** to `sent.json` so the same article is never sent twice.

## Tech stack

| Purpose | Tool |
|---|---|
| Language | Python 3 |
| Feed parsing | `feedparser` |
| Article text extraction | `trafilatura` |
| Summarising and judging | Google Gemini (`google-genai`) |
| Email | `smtplib` with Gmail (SSL, port 465) |
| Config | `python-dotenv` |
| Scheduling | GitHub Actions |

## Project structure

```
BMENewsDaily/
├── .github/workflows/daily.yml   # daily schedule
├── bme-digest/
│   ├── main.py                   # the script
│   ├── sent.json                 # links already judged (auto-generated)
│   └── .env                      # your secrets (never commit this)
├── requirements.txt
└── README.md
```

## Setup

### 1. Clone and install

```bash
git clone https://github.com/SameerKC-10/BMENewsDaily.git
cd BMENewsDaily
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
```

### 2. Get your keys

- **Gemini API key:** create one at [aistudio.google.com](https://aistudio.google.com).
- **Gmail app password:** turn on 2-Step Verification for your Google account, then create an app password. Use this instead of your normal password.

### 3. Create a `.env` file

Inside `bme-digest/`:

```
GEMINI_API_KEY=your_key_here
EMAIL_ADDRESS=you@gmail.com
EMAIL_TO=where_to_send@example.com
EMAIL_APP_PASSWORD=your_app_password
```

Make sure `.env` is listed in `.gitignore`.

### 4. Run it

```bash
cd bme-digest
python main.py
```

## Configuration

All settings are near the top of `main.py`:

| Setting | What it does |
|---|---|
| `MODELS` / `MODEL` | Gemini model name(s). Check [ai.google.dev](https://ai.google.dev/gemini-api/docs/models) for current names, since old ones get retired. |
| `FEEDS` | RSS feeds to read. Test a new URL with `feedparser` first; a bad URL silently returns 0 entries. |
| `MAX_TRIES` | How many articles to attempt per run. |
| `TECH_WORDS` | Keywords used by the pre-filter. |
| `PROMPT` | Defines what counts as relevant and what the summary contains. |

To list the models your key can use:

```python
from google import genai
import os
from dotenv import load_dotenv
load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
for m in client.models.list():
    print(m.name)
```

## Automating it with GitHub Actions

The workflow in `.github/workflows/daily.yml` runs the script on a schedule and commits `sent.json` back to the repo so articles don't repeat.

1. In your repo go to **Settings → Secrets and variables → Actions**.
2. Add four repository secrets: `GEMINI_API_KEY`, `EMAIL_ADDRESS`, `EMAIL_TO`, `EMAIL_APP_PASSWORD`.
3. Open the **Actions** tab and use **Run workflow** to test it manually.

GitHub cron times are in UTC, and scheduled runs can start a few minutes late.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `No module named trafilatura` | The package is missing or installed in a different Python. Activate your venv and run `pip install -r requirements.txt`. |
| `503 UNAVAILABLE` | The model is overloaded. This is temporary and not a bug. Use a less busy model, add fallback models, or run again later. |
| `404 NOT_FOUND` for the model | The model name has been retired. Pick a current one from the AI Studio model list. |
| `429` errors | Rate limit or free-tier quota. Slow down or lower `MAX_TRIES`. |
| `JSONDecodeError` on `sent.json` | The file is empty or corrupt. Delete it or replace its contents with `[]`. |
| `Input should be a valid string ... tuple` | A stray trailing comma after the model name, e.g. `MODEL = "name",`. Remove the comma. |
| "No suitable article found today" | Nothing in today's feeds passed the filter and Gemini's judgement. Try again later, or add more engineering-focused feeds. |

## Limitations

- Summaries are AI-generated and can contain mistakes. Always check the original source.
- Some publishers block automated downloads, in which case only the short RSS snippet is available.
- Journal feeds often contain review papers, which may be rejected because the prompt asks for one specific disease and one specific technology.

## Ideas for future work

- Fallback models and exponential backoff for API errors
- A "no pick today" email so silent failures are noticeable
- A second daily run with a "already sent today" check
- Weekly digest and topic preferences
- Saving past picks to a searchable archive

## License

See the `LICENSE` file.
