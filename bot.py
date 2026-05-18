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

BATCH_SIZE = 10

CAREER_QUERIES_KARRIERE = [
    "werkstudent",
    "working-student",
    "praktikum-informatik",
    "product-manager",
    "robotics",
    "vr",
    "internship-software",
    "software-entwickler",
    "data-science-linz",
    "machine-learning",
]

CAREER_QUERIES_STEPSTONE = [
    "werkstudent",
    "working-student",
    "praktikum-informatik",
    "product-manager",
    "robotics",
    "software-developer-internship",
    "data-science",
]

ODD_JOB_QUERIES_KARRIERE = [
    "gastronomie-linz",
    "kellner-linz",
    "aushilfe-linz",
    "servicekraft-linz",
    "lager-linz",
    "studentenjob-linz",
]

ODD_JOB_QUERIES_STEPSTONE = [
    "kellner/in-linz",
    "gastronomie/in-linz",
    "aushilfe/in-linz",
    "studentenjob/in-linz",
    "servicekraft/in-linz",
]

CANDIDATE_PROFILE = """MSc Science Computing student at IT:U Linz, Austria. Born 2002, Indian, German A2, English C1.

CAREER BACKGROUND:
- Associate Product Manager at Zelta Tech (Mar 2024 - Mar 2025): Algo trading platform, quantitative strategy coder, Web3 gaming. Led end-to-end product lifecycle, KYC/AML compliance, agile implementation for 50k+ users.
- Product Management Intern at Antino (Jun 2023 - Jan 2024): Market research, 50+ user interviews, ERP system (14 modules, 8-member team), job portal app revamp.
- Education: BE Computer Science & Engineering (Data Science minor) from Manipal University.
- Tech: Python, C/C++, SQL, ROS 2, Arduino, Unity, Machine Learning, Data Analytics, Figma, Jira.
- Certs: IBM Data Analysis with Python, Oracle SQL, AWS ML Foundations.
- Target career roles: Product Management, Software Engineering, Data Science/ML, Robotics, XR/VR — internships or Werkstudent (working student) positions.

ODD JOB PROFILE:
- Reliable student seeking any part-time job (max 20h/week) in Linz to support living costs.
- Open to: cafe, restaurant, gastro, warehouse, retail, delivery, cleaning, service, kitchen help — anything."""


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
        for item in soup.find_all(class_="m-jobsListItem"):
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
            jobs.append({"title": title, "company": company, "location": location,
                         "link": link, "source": "karriere.at"})
    except Exception as e:
        print(f"Error scraping karriere.at/{query}: {e}", file=sys.stderr)
    return jobs


def scrape_stepstone(query):
    if "/" in query:
        url = f"https://www.stepstone.at/jobs/{query}"
    else:
        url = f"https://www.stepstone.at/jobs/{query}/in-austria"
    jobs = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for item in soup.find_all("article", attrs={"data-at": "job-item"}):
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
            jobs.append({"title": title, "company": company, "location": location,
                         "link": link, "source": "stepstone.at"})
    except Exception as e:
        print(f"Error scraping stepstone.at/{query}: {e}", file=sys.stderr)
    return jobs


def ai_filter_career_batch(jobs):
    if not jobs:
        return []
    job_list = "\n".join(
        f"{i+1}. \"{j['title']}\" at {j['company']} in {j['location']} ({j['source']})"
        for i, j in enumerate(jobs)
    )
    prompt = f"""You are a job matching assistant. Evaluate these jobs for the candidate in ONE pass.

{CANDIDATE_PROFILE}

RULES:
- MATCH if the role fits target career roles AND is in Austria.
- MATCH if the role fits AND is explicitly 100% remote in Europe.
- REJECT if it requires 5+ years experience (only junior/entry/intern/werkstudent).
- REJECT if outside Europe or not remote-friendly.
- REJECT if clearly unrelated (e.g. nursing, legal, accounting with no tech component).

JOBS:
{job_list}

Reply ONLY in JSON array. Each element: {{"index": 1, "match": true/false}}
Only include jobs where match=true. If none match, return empty array [].
Do NOT include cover letters — just the matching indices."""

    try:
        resp = get_groq_client().chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        result = json.loads(resp.choices[0].message.content)
        if isinstance(result, dict):
            result = result.get("matches", result.get("results", result.get("jobs", [])))
        matched_indices = set()
        for item in result:
            if isinstance(item, dict) and item.get("match") is True:
                matched_indices.add(item.get("index", 0) - 1)
            elif isinstance(item, int):
                matched_indices.add(item - 1)
        return [jobs[i] for i in matched_indices if 0 <= i < len(jobs)]
    except Exception as e:
        print(f"AI career filter error: {e}", file=sys.stderr)
        return []


def ai_filter_odd_batch(jobs):
    if not jobs:
        return []
    job_list = "\n".join(
        f"{i+1}. \"{j['title']}\" at {j['company']} in {j['location']}"
        for i, j in enumerate(jobs)
    )
    prompt = f"""Filter these jobs for a student in Linz looking for any part-time work (max 20h/week).

ACCEPT: Any job a student can do part-time in or near Linz — gastro, service, retail, warehouse, delivery, cleaning, kitchen, etc.
REJECT: Full-time only roles, roles requiring German C1+ (candidate has A2), roles requiring professional certifications/licenses.

JOBS:
{job_list}

Reply ONLY in JSON: {{"matches": [1, 5, 7]}} — list of matching job numbers. Empty array if none match."""

    try:
        resp = get_groq_client().chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        result = json.loads(resp.choices[0].message.content)
        indices = result.get("matches", [])
        return [jobs[i - 1] for i in indices if isinstance(i, int) and 0 < i <= len(jobs)]
    except Exception as e:
        print(f"AI odd job filter error: {e}", file=sys.stderr)
        return []


def generate_cover_letters(jobs):
    if not jobs:
        return {}
    job_list = "\n".join(
        f"{i+1}. \"{j['title']}\" at {j['company']} ({j['location']})"
        for i, j in enumerate(jobs[:5])
    )
    prompt = f"""Write a SHORT 2-sentence cover letter for each job. Candidate has Python, C++, ROS 2, Unity, ML, Product Management experience. MSc Computing student at IT:U Linz.

JOBS:
{job_list}

Reply ONLY in JSON: {{"1": "cover letter text", "2": "cover letter text"}}"""

    try:
        resp = get_groq_client().chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        print(f"Cover letter generation error: {e}", file=sys.stderr)
        return {}


def send_career_job(job, cover_letter=""):
    msg = (
        f"*CAREER*\n"
        f"*{job['title']}*\n"
        f"_{job['company']}_\n"
        f"{job['location']}\n"
        f"[Apply]({job['link']}) | {job['source']}"
    )
    if cover_letter:
        msg += f"\n\n{cover_letter}"
    send_telegram(msg)


def send_odd_job(job):
    msg = (
        f"*PART-TIME*\n"
        f"*{job['title']}*\n"
        f"_{job['company']}_\n"
        f"{job['location']}\n"
        f"[Apply]({job['link']}) | {job['source']}"
    )
    send_telegram(msg)


def collect_jobs(queries, scraper, label):
    all_jobs = []
    for query in queries:
        jobs = scraper(query)
        all_jobs.extend(jobs)
        print(f"  {label}/{query}: {len(jobs)}")
    return all_jobs


def deduplicate(jobs, seen):
    unique = {}
    for job in jobs:
        jid = job_id(job["link"])
        if jid not in unique and jid not in seen:
            unique[jid] = job
    return unique


def scan_and_alert():
    seen = load_seen_jobs()

    print("--- Career Jobs ---")
    career_jobs = []
    career_jobs.extend(collect_jobs(CAREER_QUERIES_KARRIERE, scrape_karriere, "karriere.at"))
    career_jobs.extend(collect_jobs(CAREER_QUERIES_STEPSTONE, scrape_stepstone, "stepstone.at"))
    new_career = deduplicate(career_jobs, seen)
    print(f"Career: {len(career_jobs)} scraped, {len(new_career)} new")

    print("\n--- Odd Jobs ---")
    odd_jobs = []
    odd_jobs.extend(collect_jobs(ODD_JOB_QUERIES_KARRIERE, scrape_karriere, "karriere.at"))
    odd_jobs.extend(collect_jobs(ODD_JOB_QUERIES_STEPSTONE, scrape_stepstone, "stepstone.at"))
    new_odd = deduplicate(odd_jobs, seen)
    print(f"Odd jobs: {len(odd_jobs)} scraped, {len(new_odd)} new")

    for jid in list(new_career.keys()) + list(new_odd.keys()):
        seen.add(jid)

    career_list = list(new_career.values())
    odd_list = list(new_odd.values())

    career_matches = []
    for i in range(0, len(career_list), BATCH_SIZE):
        batch = career_list[i:i + BATCH_SIZE]
        career_matches.extend(ai_filter_career_batch(batch))
    print(f"\nCareer matches: {len(career_matches)}")

    odd_matches = []
    for i in range(0, len(odd_list), BATCH_SIZE):
        batch = odd_list[i:i + BATCH_SIZE]
        odd_matches.extend(ai_filter_odd_batch(batch))
    print(f"Odd job matches: {len(odd_matches)}")

    cover_letters = {}
    if career_matches:
        for i in range(0, len(career_matches), 5):
            batch = career_matches[i:i + 5]
            letters = generate_cover_letters(batch)
            for idx_str, letter in letters.items():
                try:
                    real_idx = i + int(idx_str) - 1
                    cover_letters[real_idx] = letter
                except (ValueError, IndexError):
                    pass

    for idx, job in enumerate(career_matches):
        send_career_job(job, cover_letters.get(idx, ""))

    for job in odd_matches:
        send_odd_job(job)

    save_seen_jobs(seen)
    total = len(career_matches) + len(odd_matches)
    print(f"\nDone: {len(career_matches)} career + {len(odd_matches)} odd jobs sent to Telegram")


if __name__ == "__main__":
    if not all([GROQ_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID]):
        print("ERROR: Missing required environment variables", file=sys.stderr)
        sys.exit(1)
    scan_and_alert()
