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

# Minimum fit score (out of 10) a career job must have to be sent
MIN_FIT_SCORE = 7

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

# Detailed profile used by the LLM to score job fit.
# Plain English descriptions of what makes a job good or bad for this candidate.
CANDIDATE_PROFILE = """
ABOUT THE CANDIDATE:
MSc Science Computing student at IT:U Linz, Austria (2024–2026, currently enrolled).
Previously: BE Computer Science & Engineering with Data Science minor, Manipal University India (2020–2024).
Lives in Linz, Austria. Can work in Linz or fully remote within Europe.

LANGUAGES:
- German: A2 only (very basic — can handle greetings, simple tasks, not professional communication)
- English: C1 (fully proficient, can work in English-only teams)
IMPORTANT: Reject any job that requires German B1, B2, C1, or C2. Only German A2 or English-only roles are realistic.

WORK EXPERIENCE (what they've actually done):
1. Associate Product Manager — Zelta Tech (Mar 2024 – Mar 2025, remote)
   - Algo trading platform and Web3 gaming product for 50,000+ users
   - Owned the full product lifecycle end-to-end
   - Led KYC/AML compliance features, ran agile sprints
   - Did quantitative strategy coding in Python
   - This is real product management experience at a tech startup

2. Product Management Intern — Antino Labs (Jun 2023 – Jan 2024)
   - Conducted 50+ user interviews
   - Shipped an ERP system (14 modules) with an 8-person team
   - Revamped a job portal app from scratch

TECHNICAL SKILLS (honest assessment):
- Strong (can do this in a job today): Python, SQL, Product Management, Agile/Scrum, Figma, Jira, user research
- Good (enough for intern/student work): C/C++, Machine Learning basics, Data Analytics, ROS 2, Arduino, Unity (VR/AR)
- Certifications: IBM Data Analysis with Python, Oracle SQL, AWS ML Foundations

TARGET ROLES — RANKED BY REALISTIC CHANCE OF GETTING THE JOB:
1. Product Manager Intern / Werkstudent PM / APM Intern
   → BEST FIT. Has 2 years of real PM experience. Will stand out vs typical applicants.
2. Software Engineering Intern / Werkstudent SWE (Python, data, or ML focus)
   → STRONG FIT. Python/SQL/ML skills, CS degree background.
3. Data Science / Data Analytics Intern or Werkstudent
   → STRONG FIT. DS minor, IBM cert, Python/SQL, ML basics.
4. Robotics Engineering Intern (ROS 2 / embedded systems)
   → GOOD FIT. Has ROS 2 and Arduino experience from coursework.
5. XR/VR Developer Intern (Unity)
   → GOOD FIT. Unity experience, but limited professional projects in this domain.

WHAT MAKES A JOB ACHIEVABLE (score high):
- Title says: Werkstudent, Praktikum, Intern, Internship, Junior, Entry Level, Trainee, APM
- Role is in Product Management, Software Engineering, Data Science, ML, Robotics, or XR/VR
- English-speaking team, or German is explicitly not required / A2 is fine
- Company is a tech startup, scale-up, or software company
- Located in Austria (any city), or 100% remote in Europe
- Requires skills the candidate actually has: Python, SQL, PM experience, Agile, Figma, Jira, ML

WHAT MAKES A JOB UNREALISTIC (score low):
- Requires 2+ years of professional experience (student can't meet this)
- Requires German B1 or higher (hard blocker — candidate has A2 only)
- Senior, Lead, Manager, Director, Head, Principal titles (too senior)
- PhD required
- Roles in non-tech domains: nursing, law, accounting, sales, marketing, HR, logistics management
- Roles primarily in German with no English option
- Located outside Austria with no remote option
"""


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


def ai_score_career_batch(jobs):
    """Score each job 1-10 for how likely this candidate is to actually get it.
    Returns only jobs scoring >= MIN_FIT_SCORE, sorted highest score first.
    Each returned job has 'fit_score' (int) and 'fit_reason' (str) added."""
    if not jobs:
        return []
    job_list = "\n".join(
        f"{i+1}. \"{j['title']}\" at {j['company']} in {j['location']} ({j['source']})"
        for i, j in enumerate(jobs)
    )
    prompt = f"""You are a career advisor helping a student find jobs they can ACTUALLY GET — not just jobs that sound related.
Score each job from 1 to 10 based on how likely this specific candidate is to successfully get an interview and pass it.

CANDIDATE PROFILE:
{CANDIDATE_PROFILE}

HOW TO SCORE (be strict — most jobs should score 5 or below):
- 9–10: Near-perfect. Entry-level/student role, exact domain match, candidate has 80%+ of requirements, English OK or German not required, Austria/remote.
- 7–8: Good fit. Role matches core skills or target domain. Student/intern level. Candidate meets 60%+ of requirements. Language is manageable.
- 5–6: Partial fit. Some overlap but real gaps — e.g. requires intermediate German, or 1-2 years experience they don't have.
- 3–4: Weak fit. Mostly unrelated domain, or level is too senior, or language is a hard barrier.
- 1–2: No fit. Wrong field entirely, requires 5+ years, PhD, senior leadership, etc.

HARD DISQUALIFIERS — automatically score 3 or below regardless of title:
- Requires German B1, B2, C1, or C2 (candidate has A2 only — this is a real blocker)
- Requires 3+ years of professional experience
- Senior, Lead, Head, Director, Principal, Manager (non-entry titles)
- Outside Austria with no remote option
- Non-tech domains: nursing, law, accounting, HR, sales, physical trade roles (electrician, plumber, etc.)

COMMON TRAPS — do NOT score these highly just because they sound related:
- "Produktmanager" requiring 5+ years → score 2
- "Software Engineer" requiring German C1 → score 3
- "Data Scientist" requiring a PhD → score 2
- "Marketing Manager" at a tech company → score 3 (wrong role type)
- "Werkstudent Marketing" → score 4 (wrong domain)
- "Junior Developer" with no German requirement at a software company → score 8

JOBS TO EVALUATE:
{job_list}

Reply ONLY as a JSON object with a "jobs" array. Include ONLY jobs that score {MIN_FIT_SCORE} or higher.
Format: {{"jobs": [{{"index": 1, "score": 8, "reason": "Werkstudent PM at tech startup, English OK, matches PM background exactly"}}, ...]}}
If no jobs score {MIN_FIT_SCORE}+, return: {{"jobs": []}}"""

    try:
        resp = get_groq_client().chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        result = json.loads(resp.choices[0].message.content)
        items = result.get("jobs", result.get("matches", result.get("results", [])))

        scored_jobs = []
        for item in items:
            if not isinstance(item, dict):
                continue
            idx = item.get("index", 0) - 1
            score = item.get("score", 0)
            reason = item.get("reason", "")
            if 0 <= idx < len(jobs) and score >= MIN_FIT_SCORE:
                job = dict(jobs[idx])
                job["fit_score"] = score
                job["fit_reason"] = reason
                scored_jobs.append(job)

        scored_jobs.sort(key=lambda x: x["fit_score"], reverse=True)
        return scored_jobs
    except Exception as e:
        print(f"AI career scoring error: {e}", file=sys.stderr)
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
        f"{i+1}. \"{j['title']}\" at {j['company']} ({j['location']}). "
        f"Why they fit: {j.get('fit_reason', 'strong background match')}"
        for i, j in enumerate(jobs[:5])
    )
    prompt = f"""Write a SHORT 2-sentence cover letter for each job. Reference the specific skills/experience that make this candidate a fit.

CANDIDATE SUMMARY: MSc Computing student at IT:U Linz. 2 years PM experience (Zelta Tech algo trading + Antino ERP). Strong in Python, SQL, ML, Agile. Seeking Werkstudent/internship. English C1, German A2.

JOBS AND FIT CONTEXT:
{job_list}

Be direct and specific — mention the matching skills. Start with the strongest relevant experience.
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
    score = job.get("fit_score")
    reason = job.get("fit_reason", "")
    score_line = f" | Fit: {score}/10" if score else ""
    msg = (
        f"*CAREER*{score_line}\n"
        f"*{job['title']}*\n"
        f"_{job['company']}_\n"
        f"{job['location']}\n"
        f"[Apply]({job['link']}) | {job['source']}"
    )
    if reason:
        msg += f"\n_{reason}_"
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

    # Score career jobs — only those scoring MIN_FIT_SCORE+ are returned, sorted by score
    career_matches = []
    for i in range(0, len(career_list), BATCH_SIZE):
        batch = career_list[i:i + BATCH_SIZE]
        career_matches.extend(ai_score_career_batch(batch))
    career_matches.sort(key=lambda x: x.get("fit_score", 0), reverse=True)
    print(f"\nCareer matches (score >= {MIN_FIT_SCORE}): {len(career_matches)}")
    for j in career_matches:
        print(f"  [{j['fit_score']}/10] {j['title']} @ {j['company']} — {j['fit_reason']}")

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
    print(f"\nDone: {len(career_matches)} career + {len(odd_matches)} odd jobs sent to Telegram")


if __name__ == "__main__":
    if not all([GROQ_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID]):
        print("ERROR: Missing required environment variables", file=sys.stderr)
        sys.exit(1)
    scan_and_alert()
