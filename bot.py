import os
import sys
import json
import hashlib
import requests
from bs4 import BeautifulSoup
from groq import Groq

GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
SEEN_JOBS_FILE = os.environ.get("SEEN_JOBS_FILE", "seen_jobs.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "de-AT,de;q=0.9,en;q=0.8",
}

KARRIERE_QUERIES = [
    "werkstudent",
    "working-student",
    "praktikum-informatik",
    "product-manager",
    "robotics",
    "vr",
    "internship-software",
    "software-entwickler",
]

STEPSTONE_QUERIES = [
    "werkstudent",
    "working-student",
    "praktikum-informatik",
    "product-manager",
    "robotics",
    "software-developer-internship",
]

def get_groq_client():
    return Groq(api_key=GROQ_API_KEY)


def load_seen_jobs():
    try:
        with open(SEEN_JOBS_FILE, "r") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen_jobs(seen):
    with open(SEEN_JOBS_FILE, "w") as f:
        json.dump(list(seen), f)


def job_id(link):
    return hashlib.md5(link.encode()).hexdigest()


def send_telegram(text):
    resp = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        data={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        },
    )
    if not resp.ok:
        print(f"Telegram error: {resp.status_code} {resp.text}", file=sys.stderr)


def scrape_karriere(query):
    url = f"https://www.karriere.at/jobs/{query}"
    jobs = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        items = soup.find_all(class_="m-jobsListItem")
        for item in items:
            title_el = item.find(class_="m-jobsListItem__titleLink")
            if not title_el:
                continue
            title = title_el.get_text(strip=True)
            link = title_el.get("href", "")
            if link and not link.startswith("http"):
                link = "https://www.karriere.at" + link

            company_el = item.find(class_="m-jobsListItem__companyName")
            company = company_el.get_text(strip=True) if company_el else "Unknown"

            location_els = item.find_all(class_="m-jobsListItem__location")
            location = ", ".join(el.get_text(strip=True) for el in location_els) or "Not specified"

            jobs.append({
                "title": title,
                "company": company,
                "location": location,
                "link": link,
                "source": "karriere.at",
            })
    except Exception as e:
        print(f"Error scraping karriere.at/{query}: {e}", file=sys.stderr)
    return jobs


def scrape_stepstone(query):
    url = f"https://www.stepstone.at/jobs/{query}/in-austria"
    jobs = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        items = soup.find_all("article", attrs={"data-at": "job-item"})
        for item in items:
            title_el = item.find(attrs={"data-at": "job-item-title"})
            if not title_el:
                continue
            title = title_el.get_text(strip=True)
            link = title_el.get("href", "")
            if link and not link.startswith("http"):
                link = "https://www.stepstone.at" + link

            company_el = item.find(attrs={"data-at": "job-item-company-name"})
            company = company_el.get_text(strip=True) if company_el else "Unknown"

            location_el = item.find(attrs={"data-at": "job-item-location"})
            location = location_el.get_text(strip=True) if location_el else "Not specified"

            jobs.append({
                "title": title,
                "company": company,
                "location": location,
                "link": link,
                "source": "stepstone.at",
            })
    except Exception as e:
        print(f"Error scraping stepstone.at/{query}: {e}", file=sys.stderr)
    return jobs


def ai_filter(job):
    prompt = f"""You are a job matching assistant. Evaluate this job for the candidate.

Candidate: MSc Computer Science student in Linz, Austria.
Target roles: Technical Internships, Working Student (Werkstudent), Product Management, Robotics, XR/VR, Software Engineering.
Tech stack: Python, C++, ROS 2, Unity, Machine Learning.

Rules:
- MATCH if the role fits the target roles AND is located anywhere in Austria.
- MATCH if the role fits AND is explicitly 100% remote within Europe.
- REJECT if the role requires 5+ years of experience (junior/entry roles only).
- REJECT if the role is outside Europe or not remote-friendly.

Job Title: {job['title']}
Company: {job['company']}
Location: {job['location']}
Source: {job['source']}

Reply ONLY in JSON:
{{"match": true/false, "reason": "one sentence why", "cover_letter": "If match=true, write a concise 3-sentence cover letter highlighting Python, C++, ROS 2, Unity experience. If false, empty string."}}"""

    try:
        resp = get_groq_client().chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        print(f"AI filter error for '{job['title']}': {e}", file=sys.stderr)
        return None


def scan_and_alert():
    seen = load_seen_jobs()
    all_jobs = []
    errors = []

    for query in KARRIERE_QUERIES:
        jobs = scrape_karriere(query)
        all_jobs.extend(jobs)
        print(f"karriere.at/{query}: {len(jobs)} jobs found")

    for query in STEPSTONE_QUERIES:
        jobs = scrape_stepstone(query)
        all_jobs.extend(jobs)
        print(f"stepstone.at/{query}: {len(jobs)} jobs found")

    # Deduplicate by link
    unique_jobs = {}
    for job in all_jobs:
        jid = job_id(job["link"])
        if jid not in unique_jobs:
            unique_jobs[jid] = job

    new_jobs = {jid: job for jid, job in unique_jobs.items() if jid not in seen}
    print(f"\nTotal: {len(all_jobs)} scraped, {len(unique_jobs)} unique, {len(new_jobs)} new")

    if not new_jobs:
        print("No new jobs found.")
        save_seen_jobs(seen)
        return

    matches = 0
    for jid, job in new_jobs.items():
        seen.add(jid)
        decision = ai_filter(job)
        if decision is None:
            errors.append(job["title"])
            continue

        if decision.get("match") is True:
            matches += 1
            msg = (
                f"*{job['title']}*\n"
                f"_{job['company']}_\n"
                f"{job['location']}\n"
                f"[Apply]({job['link']}) | {job['source']}\n\n"
                f"{decision.get('cover_letter', '')}"
            )
            send_telegram(msg)

    save_seen_jobs(seen)
    print(f"\nDone: {matches} matches sent to Telegram, {len(errors)} AI errors")

    if errors:
        print(f"Failed AI filter for: {', '.join(errors)}", file=sys.stderr)


if __name__ == "__main__":
    if not all([GROQ_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID]):
        print("ERROR: Missing required environment variables (GROQ_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)", file=sys.stderr)
        sys.exit(1)
    scan_and_alert()