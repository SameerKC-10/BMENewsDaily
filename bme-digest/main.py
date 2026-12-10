import json
import os
import random
import re
import time
from pathlib import Path
import trafilatura
import socket
socket.setdefaulttimeout(20)

import feedparser
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError

import smtplib
from email.message import EmailMessage
from trafilatura.settings import use_config

fetch_config = use_config()
fetch_config.set("DEFAULT", "DOWNLOAD_TIMEOUT", "15")

load_dotenv()

# Pick a current Flash model name from aistudio.google.com and put it here
MODEL = "gemini-3.5-flash-lite"#
 

FEEDS = [
    "https://www.nature.com/natbiomedeng.rss",
    "https://medicalxpress.com/rss-feed/biomedical-technology-news/",
    "https://www.frontiersin.org/journals/medical-engineering/rss"
]

SENT_FILE = Path("sent.json")
MAX_TRIES = 8  # how many articles to try before giving up for the day

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(timeout=60000),
)

PROMPT = """You are helping a biomedical engineering student learn about industry.
Read this article and decide whether it describes a specific disease or
medical condition AND a specific engineered/technological solution to it
(a device, material, algorithm, therapy platform, etc.).

Reject funding news, opinion pieces, pure biology findings with no tech
solution, and anything too vague to summarise.

Return ONLY JSON in this exact shape:
{{
  "is_relevant": true or false,
  "disease": "name of the condition",
  "disease_background": "3-4 sentences: what the condition is, who it affects, and why current treatment falls short",
  "solution": "short name of the technology",
  "how_it_works": "6-8 sentences explaining the mechanism step by step, assuming a first-year biomedical engineering student as the reader",
  "key_results": "specific findings, numbers or outcomes reported, or 'unclear' if none are stated",
  "limitations": "caveats, risks or open questions mentioned or clearly implied",
  "next_steps": "what has to happen before this reaches patients",
  "maturity": "lab prototype | animal study | clinical trial | approved/on market | unclear",
  "why_it_matters": "2-3 sentences on the industry significance",
  "key_terms": ["term: one-line definition", "term: one-line definition", "term: one-line definition"]
}}

Rules:
- Use only information in the text below. If something isn't stated, write "unclear" rather than guessing.
- Put everything in your own words. Do not copy sentences from the article.
- Distinguish clearly between what the article reports and general background knowledge.

TITLE: {title}
TEXT: {text}
"""


# ---------- fetching ----------
def clean_html(text):
    return re.sub(r"<[^>]+>", "", text).strip()


def fetch_articles():
    items = []
    for url in FEEDS:
        feed = feedparser.parse(url)
        print(f"{url}: {len(feed.entries)} entries")
        for e in feed.entries:
            items.append({
                "title": e.get("title", ""),
                "link": e.get("link", ""),
                "summary": clean_html(e.get("summary", "")),
            })
    return items

def get_full_text(article):
    """Try to download the full article; fall back to the RSS snippet."""
    try:
        downloaded = trafilatura.fetch_url(article["link"], config=fetch_config)
        if downloaded:
            text = trafilatura.extract(downloaded)
            if text and len(text) > 500:
                return text[:12000]  # cap length to stay within free-tier limits
    except Exception as e:
        print(f"  Full-text fetch failed: {e}")
    print("  Using RSS snippet only (full text unavailable)")
    return article["summary"]

TECH_WORDS = {
    "device", "implant", "sensor", "wearable", "nanoparticle", "scaffold",
    "biomaterial", "hydrogel", "algorithm", "machine learning", "AI",
    "prosthe", "stimulat", "microneedle", "bioprint", "3D-print", "catheter",
    "CRISPR", "organoid", "biosensor", "imaging", "robot", "patch", "chip",
    "engineered", "platform", "delivery system",
}

def looks_technical(article):
    blob = (article["title"] + " " + article["summary"]).lower()
    return any(w.lower() in blob for w in TECH_WORDS)

# ---------- history ----------
def load_sent():
    if SENT_FILE.exists():
        return set(json.loads(SENT_FILE.read_text()))
    return set()


def save_sent(sent):
    SENT_FILE.write_text(json.dumps(sorted(sent), indent=2))


# ---------- summarising ----------
def summarise(article, retries=3):
    prompt = PROMPT.format(title=article["title"], text=article["text"])
    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                ),
            )
            return json.loads(response.text)
        except APIError as e:
            if e.code in (429, 503) and attempt < retries - 1:
                wait = 10 * (attempt + 1)
                print(f"API busy ({e.code}), retrying in {wait}s...")
                time.sleep(wait)
            else:
                print(f"API error: {e}")
                return None
        except json.JSONDecodeError:
            print("Model returned invalid JSON, skipping.")
            return None
    return None

def send_email(article, r):
    terms = "\n".join(f"- {t}" for t in r.get("key_terms", []))
    body = f"""Today's biomedical engineering pick

DISEASE: {r['disease']}
{r['disease_background']}

SOLUTION: {r['solution']}

HOW IT WORKS
{r['how_it_works']}

KEY RESULTS
{r['key_results']}

LIMITATIONS
{r['limitations']}

NEXT STEPS
{r['next_steps']}

MATURITY: {r['maturity']}

WHY IT MATTERS
{r['why_it_matters']}

KEY TERMS
{terms}

READ THE ORIGINAL
{article['link']}

(AI-generated summary. Check the source before relying on details.)
"""
    msg = EmailMessage()
    msg["Subject"] = f"BME pick: {r['solution'][:60]}"
    msg["From"] = os.getenv("EMAIL_ADDRESS")
    msg["To"] = os.getenv("EMAIL_TO")
    msg.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.getenv("EMAIL_ADDRESS"), os.getenv("EMAIL_APP_PASSWORD"))
        s.send_message(msg)
    print("Email sent.")
# ---------- main ----------
if __name__ == "__main__":
    articles = fetch_articles()
    sent = load_sent()

    fresh = [a for a in articles if a["link"] and a["link"] not in sent and looks_technical(a)]
    random.shuffle(fresh)

    winner = None
    for article in fresh[:MAX_TRIES]:
        print(f"\nTrying: {article['title']}")
        print("  fetching full text...")
        article["text"] = get_full_text(article)
        print(f"  got {len(article['text'])} characters, asking Gemini...")
        result = summarise(article)
        if result is None:
            print("  -> API FAILURE (not a rejection), skipping")
            time.sleep(5)
            continue
        print("  Gemini responded.")
        if result is not None:
            sent.add(article["link"])  # only mark as seen if the model actually judged it
        if result and result.get("is_relevant"):
            winner = (article, result)
            break
        print("  -> not relevant, moving on")

    save_sent(sent)

    if winner is None:
        print("\nNo suitable article found today.")
    else:
        article, r = winner
        print(f"Picked: {article['title']}")
        send_email(article, r)