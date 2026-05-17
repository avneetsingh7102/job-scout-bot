import os
import requests
from bs4 import BeautifulSoup
from groq import Groq
import json

# These pull the keys you gathered in Phase 1
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

client = Groq(api_key=GROQ_API_KEY)

def scan_and_alert():
    # We are using a basic search URL here as an example
    url = "https://www.karriere.at/jobs/product-manager" 
    headers = {"User-Agent": "Mozilla/5.0"}
    
    response = requests.get(url, headers=headers)
    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Grab the top few jobs on the page
    jobs = soup.find_all('div', class_='m-jobItem')[:3]
    
    for job in jobs:
        try:
            title = job.find('h2', class_='m-jobItem__title').text.strip()
            location = job.find('ul', class_='m-jobItem__locations').text.strip()
            link = job.find('a', class_='m-jobItem__link')['href']
            
            # Ask the AI if it's a match
            prompt = f"""
            Candidate is an MSc Computer Science student in Linz, Austria. 
            Target Roles: Technical Internships, Working Student (Werkstudent) positions, Product Management, Robotics, or XR/VR.
            
            Rule 1: If the job is located anywhere in Austria = MATCH.
            Rule 2: If the job is in Europe but outside Austria = MATCH ONLY IF explicitly 100% Remote.
            Rule 3: Reject everything else.
            
            Job Title: {title}
            Location: {location}
            
            Reply ONLY in JSON: {{"match": true/false, "cover_letter": "Write a punchy, 3-sentence dynamic cover letter tailored to the candidate's tech stack (Python, C++, ROS 2, Unity) if true, else leave empty."}}
            """
            
            ai_response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"}
            )
            
            decision = json.loads(ai_response.choices[0].message.content)
            
            # If the AI says it's a good job, text your phone
            if decision.get("match") is True:
                message = f"🎯 **{title}**\n📍 {location}\n🔗 {link}\n\n📝 **Cover Letter:**\n{decision.get('cover_letter')}"
                requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                    data={"chat_id": TELEGRAM_CHAT_ID, "text": message}
                )
        except Exception as e:
            pass # Ignore broken links

if __name__ == "__main__":
    scan_and_alert()