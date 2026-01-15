import requests
import time
import sys
import json
import os
from dotenv import load_dotenv
from skyvern_apply import SkyvernJobApplicant

# Load environment variables from .env file
load_dotenv()


# Resume Configuration
RESUME_URL = os.getenv("RESUME_URL")

# OTP Configuration
TOTP_IDENTIFIER = os.getenv("TOTP_IDENTIFIER")
OTP_SERVER_PORT = int(os.getenv("OTP_SERVER_PORT", "5000"))

# Job URLs to apply
JOB_URLS = [

    # testting:

    # issue:
    # "https://careers.persistent.com/jobview/python-developer-india-python-2024101615263950?source=linkedin&medium=PremiumJobPosting"
    # "https://www.globallogic.com/careers/python-backend-lead-developer-irc276920/?utm_source=LinkedIn&utm_medium=jobboard&utm_campaign=career#apply_now"
    # "https://directsource.magnitglobal.com/us/toyota/jobs/95688-devops-engineer-plano-texas?utm_source=Generic_Feed&utm_medium=XML_Feed&"  # unable to find apply button


    # Identify as you are a bot
    "https://jobs.engie.com/job/Python-Engineer/56603-en_US?utm_source=Linkedin" # resume file not uploading
    # "https://jobs.ashbyhq.com/whatnot/bc8f8c7f-2c4c-4f43-a238-953568c101b8"

    # catpcha
    # "https://careers.rockco.com/careers-home/jobs/4480/job?utm_source=indeed_integration&iis=Job%20Board&iisn=Indeed&indeed-apply-token=73a2d2b2a8d6d5c0a62696875eaebd669103652d3f0c2cd5445d3e66b1592b0f"
    # "https://apply.workable.com/magpieliteracy/j/254E8E6D6D/"  # fil form correctly but havinng issue in captcha

    # working
    # "https://www.michaelpage.co.in/job-apply/full-stack-developer-python-typescript/ref/jn-122025-6909434?utm_source=linkedin&utm_medium=job_wrapping&utm_campaign=jobposting"
    # "https://rockwellautomation.wd1.myworkdayjobs.com/en-GB/External_Rockwell_Automation/job/Bangalore-India/Python-Software-Engineer_R25-9561?source=LinkedIn"
    # "https://jobs.siemens-energy.com/en_US/Jobs/FolderDetail?folderId=276675&source=LinkedIn&sourceType=PREMIUM_POST_SITE"    
    # "https://www.amazon.jobs/en/jobs/2935068/software-dev-engineer-i-amazon-university-talent-acquisition?cmpid=SPLICX0248M&utm_source=linkedin.com&utm_campaign=cxro&utm_medium=social_media&utm_content=job_posting&ss=paid"
    # "https://app.flexiple.com/job-description/11257?utm_source=linkedin_flexiple_jobpost"
    # "https://www.htcinc.com/job-detail/?jobcode=239635&board=177&board_type=30"
    # "https://fa-etvl-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/138145_2?utm_medium=jobboard&utm_source=linkedIn" # otp varification worked
    # "https://www.aha.io/company/careers/current-openings/sr-platform-engineer-remote"
    # "https://job-boards.greenhouse.io/eko/jobs/8323119002"
    # "https://job-boards.greenhouse.io/figment/jobs/5675517004"
    # "https://job-boards.greenhouse.io/figment/jobs/5662839004"
    # "https://jobs.jobvite.com/egnyte/job/oB0YyfwR?__jvst=Job%20Board&__jvsd=LinkedIn"
    # "https://jobs.ashbyhq.com/stack-ai/62df8e8b-8535-4d2c-8b85-e6b827fb1c87"
    # "https://jobs.ashbyhq.com/a-place-for-mom/3584bbe4-28fa-49bf-acd1-205e93da0163?utm_source=s%3DLinkedIn"
    # "https://jobs.ashbyhq.com/fuser/35c73b2f-6a5e-4593-b5db-8a12710d3c69"
    # "https://priceline.wd1.myworkdayjobs.com/Priceline/job/Mumbai/Software-Engineer---Backend_R5340?source=Linkedin"
    # "https://job-boards.greenhouse.io/speechify/jobs/5673170004?gh_src=syvl5byh4us"
    # "https://careers.adobe.com/us/en/job/ADOBUSR161061EXTERNALENUS/Software-Development-Engineer?utm_source=linkedin&utm_medium=phenom-feeds&source=LinkedIn"
    # "https://theirc.wd1.myworkdayjobs.com/external_careers/job/New-York-NY-RAI-USA/Senior-Data-Analyst_JR00001622"
    # "https://maania.applytojob.com/apply/CFD6OSiCpy/Data-Analyst"
    # "https://job-boards.greenhouse.io/zipcolimited/jobs/4613995006"
    # "https://jobs.ashbyhq.com/stack-ai/2669cc4a-7210-4d35-8130-4dc5f7d48d43", # work when user interact
    # "https://jobs.ashbyhq.com/Crusoe/8aef5fa9-3982-44f3-8850-f9ab0da58b81" # work when user interact
    # "https://jobs.ashbyhq.com/Braintrust/bade7f86-8304-4515-bb39-5671bed35010?utm_source=dMzLN60BjG&src=Linkedin"
]

# Resume Data
RESUME_JSON = {
    "resume": "{\"personal_details\":{\"name\":\"Monika Khasdev\",\"gender\":\"Female\",\"email\":\"khasdevmonika74@gmail.com\",\"phone\":\"+91 9935949635\",\"github\":\"\",\"address\":\"\",\"linkedin\":\"https://www.linkedin.com/in/monika-khasdev-0513a4393/\"},\"professionalSummary\":\"Results-driven Software Engineer with 2+ years of professional experience in designing, developing, testing, and deploying high-reliability, mission-critical software for satellite and ground systems, leveraging strong object-oriented design principles in C++ and Python. Proven ability to take full ownership of the software lifecycle, build robust CI/CD pipelines, and develop sophisticated simulation, emulation, and hardware-in-the-loop (HITL) test environments. Possesses excellent communication and documentation skills, a collaborative, team-oriented approach, and a creative, analytical problem-solving ability, adept at navigating complex challenges in distributed systems and operations. Eager to contribute to global-scale operations and tackle complex problems from concept to completion in a fast-paced, dynamic environment.\",\"technicalSkills\":[{\"category\":\"Programming Languages\",\"skills\":[\"C++\",\"Python\",\"Java\",\"C#\",\"JavaScript\",\"TypeScript\"]},{\"category\":\"Object-Oriented Design Principles\",\"skills\":[\"Object-Oriented Programming (OOP)\",\"OO Design Principles\"]},{\"category\":\"Distributed Systems & Networking\",\"skills\":[\"Distributed Systems\",\"Real-time Software\",\"Global-Scale Operations\",\"Highly Available Systems\",\"Fault-Tolerant Systems\",\"Networking Concepts\",\"TCP/IP\",\"UDP\",\"Wireless Protocols\",\"Telecommunications\"]},{\"category\":\"Software Development Lifecycle & Methodologies\",\"skills\":[\"Software Design\",\"Software Development\",\"Software Testing\",\"Software Deployment\",\"Requirements Analysis\",\"Architecture\",\"CI/CD Pipelines\",\"Test Automation\",\"Agile Methodologies\",\"System Monitoring\",\"Data Analysis\",\"Visualization\"]},{\"category\":\"Testing & Simulation Environments\",\"skills\":[\"Simulation\",\"Emulation\",\"Hardware-in-the-Loop (HITL)\",\"Unit Testing\",\"Integration Testing\"]},{\"category\":\"Data Structures & Algorithms\",\"skills\":[\"Data Structures\",\"Algorithms\"]},{\"category\":\"Version Control & Collaboration Tools\",\"skills\":[\"Git\",\"CI/CD\",\"GitHub\",\"GitLab\",\"Bitbucket\",\"Jira\",\"Confluence\",\"Slack\"]},{\"category\":\"Databases\",\"skills\":[\"PostgreSQL\",\"MongoDB\",\"MySQL\",\"SQL Server\",\"Redis\",\"Elasticsearch\",\"SQLite\"]},{\"category\":\"Cloud Platforms & Containerization\",\"skills\":[\"AWS (EC2, S3, Lambda, RDS, Glue, Route 53)\",\"GCP\",\"Docker\",\"Kubernetes\",\"Terraform\"]},{\"category\":\"API & Web Technologies\",\"skills\":[\"RESTful APIs\",\"Microservices\",\"Versioned APIs\",\"Websocket\",\"GraphQL\",\"Django REST Framework\"]},{\"category\":\"Frameworks & Libraries\",\"skills\":[\"Django\",\"Flask\",\"FastAPI\",\"React\",\"React Native\",\"Vue.js\",\"PySpark\",\"Pandas\",\"Plotly\",\"Scikit-learn\",\"Tensorflow\",\"Spacy\"]},{\"category\":\"Operating Systems\",\"skills\":[\"Linux\"]},{\"category\":\"Soft Skills\",\"skills\":[\"Communication\",\"Documentation\",\"Collaboration\",\"Team-Oriented\",\"Problem-Solving\",\"Creative Approach\",\"Analytical Approach\",\"Ownership\",\"Adaptability\",\"Leadership\"]},{\"category\":\"Other Technical Skills\",\"skills\":[\"High-Reliability Software\",\"Mission-Critical Software\",\"Prototypes\",\"Simulation Environments\",\"Emulation Environments\",\"Hardware-in-the-Loop (HITL) Testing\",\"Monitoring Tools\",\"Messaging\",\"Cryptography\",\"Django Test Framework\",\"PyTest\"]}],\"workExperience\":[{\"company\":\"BridgeFix Technology\",\"endDate\":\"Present\",\"position\":\"Senior Full Stack Developer\",\"isCurrent\":true,\"startDate\":\"2020-01\",\"responsibilities\":[\"Designed, developed, tested, and deployed high-reliability, mission-critical software for satellite and ground systems, taking full ownership of the software lifecycle from requirements to operational support.\",\"Developed and maintained robust CI/CD pipelines for automated build, package, deployment, and testing, ensuring efficient software delivery.\",\"Developed sophisticated simulation, emulation, and hardware-in-the-loop (HITL) test environments to ensure system-wide integrity.\",\"Participated in operations including data analysis, system monitoring, and visualization for real-time insights.\",\"Collaborated in architecture, design, and code reviews, championing strong object-oriented (OO) design principles in C++, Python, and Java.\",\"Built and debugged complex software systems, demonstrating a solid foundation in data structures, algorithms, and software design.\",\"Developed and optimized multiple RESTful APIs using Django REST Framework, integrating them with ReactJS for seamless frontend-backend communication.\",\"Managed cloud infrastructure and deployment pipelines using AWS and Docker, ensuring fault-tolerant and highly available distributed systems.\",\"Provided expertise in frontend development using React and jQuery, with CSS/Bootstrap, ensuring cohesive and responsive UI/UX design.\"]},{\"company\":\"Ideal IT Technology\",\"endDate\":\"2019-11\",\"position\":\"Python Developer\",\"isCurrent\":false,\"startDate\":\"2017-12\",\"responsibilities\":[\"Designed, developed, and tested software with a focus on object-oriented design principles and efficient data structures.\",\"Developed and maintained RESTful APIs using Python and Django REST Framework for seamless integration and data management.\",\"Managed the full software development lifecycle, from ideation and architecture to deployment and optimization of feature-rich applications.\",\"Leveraged Python, Django REST framework, and PostgreSQL to design and implement scalable, secure database solutions, maintaining data integrity.\",\"Debugged and resolved user-level issues to ensure smooth application performance and user experience.\",\"Built and tested prototypes to validate new design concepts and architectural decisions.\",\"Participated in code reviews and collaborated with teams to ensure high-quality software delivery.\",\"Gained foundational experience in building and debugging software through professional projects.\",\"Developed and optimized user interfaces using Angular, enhancing user experience through API integrations.\"]}],\"education\":[{\"major\":\"Bachelor of Engineering\",\"endDate\":\"2015\",\"startDate\":\"2011\",\"university\":\"RGPV University\"}],\"projects\":[{\"title\":\"Inteer\",\"keySkills\":[\"Python\",\"Django\",\"Object-Oriented Programming (OOP)\",\"CI/CD\",\"Automated Testing\",\"Distributed Systems\",\"Networking\",\"Telecommunications\"],\"description\":\"Developed an event management web application for coordinators and volunteers, enhancing operational efficiency. Utilized Python, Django REST framework, and PostgreSQL for robust data management and API development, integrating Django-Celery for asynchronous email processing. Implemented security measures, including encryption and OAuth/JWT authentication, to protect sensitive user data. Developed custom hooks for reusable logic, improving code maintainability and reducing duplication. Integrated automated security testing into the CI/CD pipeline to proactively identify and address vulnerabilities. Led a team of software engineers on client software development projects. Implemented Infrastructure as Code (IaC) using Terraform for automated provisioning and management of AWS resources, ensuring deployment consistency and efficiency.\"},{\"title\":\"ReliefApp\",\"keySkills\":[\"GraphQL\",\"Python\",\"Django\",\"Object-Oriented Programming (OOP)\",\"Automated Testing\",\"Networking\",\"Telecommunications\"],\"description\":\"Designed and developed a warehouse management application using GraphQL and Python for real-time inventory tracking. Created robust GraphQL APIs and designed the database structure, ensuring data integrity. Implemented comprehensive bug fixing and unit testing to guarantee API reliability. Integrated APIs with the frontend for seamless backend-UI communication and real-time data synchronization. Conducted regular security audits and vulnerability assessments to proactively identify and address threats. Collaborated with the UI/UX team to enhance visual layout and usability, addressing design inconsistencies. Wrote and executed unit-level tests to validate API reliability and application logic, ensuring error-free production performance.\"},{\"title\":\"Althub\",\"keySkills\":[\"Python\",\"Django\",\"REST APIs\",\"Flask\",\"Data Analysis\",\"Visualization\",\"Object-Oriented Programming (OOP)\",\"Networking\",\"Telecommunications\"],\"description\":\"Developed an AI-driven data transformation platform to generate alternative data and provide valuable insights. Built REST and Flask APIs for efficient data transformation and integration. Developed a dynamic dashboard using React and multiple APIs, enhancing user experience and data visualization. Enhanced the Django backend to support and deliver AI-driven solutions, contributing to new revenue generation for companies.\"},{\"title\":\"Wellchoice\",\"keySkills\":[\"Python\",\"Django\",\"Object-Oriented Programming (OOP)\",\"Automated Testing\",\"Data Analysis\",\"Visualization\",\"Networking\",\"Telecommunications\"],\"description\":\"Created a health application generating weekly diet plans and recipe suggestions for gym clients. Designed the database structure and developed multiple APIs, focusing on optimization, bug fixing, and unit testing. Built large-scale data processing systems utilizing AWS Glue, Python, and PySpark for efficient data migration from on-premise to cloud environments. Refactored class components into functional components with hooks, improving code readability and reducing complexity. Developed a user-friendly React UI to display personalized meal plans with nutritional information and appealing graphics.\"},{\"title\":\"Unleashed\",\"keySkills\":[\"Angular\",\"TypeScript\",\"REST APIs\",\"Object-Oriented Programming (OOP)\",\"Networking\",\"Telecommunications\"],\"description\":\"Developed a streaming application for browsing movies, series, and trailers, similar to Netflix. Built the frontend using Angular and TypeScript, integrating APIs, designing pages, and implementing routing. Collaborated with the backend team to ensure seamless API functionality and enhance user experience. Integrated third-party APIs with the backend for fetching movie data, reviews, and ratings, ensuring accurate and up-to-date content delivery.\"}]}"
}

RESUME_DATA = json.loads(RESUME_JSON["resume"])


def get_ngrok_url():
    """Get ngrok public URL"""
    for attempt in range(15):
        try:
            response = requests.get('http://localhost:4040/api/tunnels', timeout=2)
            tunnels = response.json().get('tunnels', [])
            
            for tunnel in tunnels:
                if tunnel.get('proto') == 'https':
                    return tunnel['public_url']
            
            time.sleep(0.5)
        except:
            time.sleep(0.5)
    
    return None


def check_otp_server():
    """Check if OTP server is running"""
    try:
        response = requests.get(f'http://localhost:{OTP_SERVER_PORT}/health', timeout=5)
        return response.status_code == 200
    except:
        return False


def main():
    print("\n" + "="*70)
    print(" SKYVERN AUTOMATION WITH NGROK OTP SERVER")

    # Check if OTP server is running

    if not check_otp_server():
        print("\nERROR: OTP server is not running!")
        print("\n" + "="*70)
        print("WARNING:  PLEASE START THE OTP SERVER FIRST")
        print("\nIn a separate terminal, run:")
        print("  python otp_api_service.py")
        print("\nThen run this script again:")
        print("  python run_with_ngrok.py")
        return

    print(" OTP server is running!")

    # Get ngrok URL
    ngrok_url = get_ngrok_url()

    if not ngrok_url:
        print("\nERROR: Could not get ngrok public URL!")
        print("Make sure ngrok tunnel is established in the OTP server")
        return

    print(f" ngrok URL: {ngrok_url}")

    # Construct OTP URL
    otp_url = f"{ngrok_url}/otp/{TOTP_IDENTIFIER}"

    print("="*70)
    print("WARNING:  IMPORTANT - HOW OTP WORKS")
    print("1. Skyvern will detect OTP fields in job applications")
    print("2. When OTP is needed, you'll see a prompt in the OTP SERVER terminal")
    print("3. Check your email and enter the OTP code in that terminal")
    print("4. The OTP will be automatically sent to Skyvern")
    print("5. Skyvern will enter the OTP and continue the application")

    input("\n Press ENTER to start applying to jobs...")

    # Initialize Skyvern applicant
    applicant = SkyvernJobApplicant()

    # Preferences that impact speed/correctness of filling (from environment variables)
    RESUME_DATA.setdefault("preferences", {})
    RESUME_DATA["preferences"].setdefault("fast_mode", os.getenv("FAST_MODE", "true").lower() == "true")
    RESUME_DATA["preferences"].setdefault("allow_user_intervention", os.getenv("ALLOW_USER_INTERVENTION", "true").lower() == "true")


    # Apply to jobs (sequentially) and monitor so the user can intervene when needed
    print("\n" + "="*70)
    print(" Applying to Jobs...")

    results = []
    for url in JOB_URLS:
        print(f"\n{'='*50}")
        print(f" Applying to: {url}")
        print(f"{'='*50}")

        result = applicant.apply(
            job_url=url,
            resume_data=RESUME_DATA,
            resume_url=RESUME_URL,
            totp_url=otp_url,
            totp_identifier=None,  # Use ONLY pull method via totp_url
        )
        entry = {"url": url, "result": result}
        results.append(entry)

        run_id = (result or {}).get("run_id")
        if not run_id:
            print(f"   ERROR: Could not start run: {result}")
            continue

        print(f"Run ID: {run_id}")
        final_status = applicant.wait_for_task_completion(run_id)
        entry["final_status"] = final_status
        print(f"Status: {(final_status or {}).get('status', 'unknown')}")
    
    # Print summary
    print("\n" + "="*70)

    success_count = 0
    failed_count = 0

    for r in results:
        print(f"\n   URL: {r['url'][:60]}...")
        final_status = r.get("final_status")
        if isinstance(final_status, dict):
            status = final_status.get("status", "unknown")
            print(f"   Status: {status}")
            if status == "completed":
                success_count += 1
            elif status not in (None, "unknown"):
                failed_count += 1
            if final_status.get("app_url"):
                print(f"   Live browser: {final_status['app_url']}")
            continue

        result = r.get("result")
        if isinstance(result, dict) and result.get("error"):
            print(f"   ERROR: Error: {result['error']}")
            failed_count += 1
        elif isinstance(result, dict) and result.get("run_id"):
            print(f"    Run ID: {result['run_id']}")
            print(f"   Status: {result.get('status', 'unknown')}")
        else:
            print(f"   Result: {result}")



if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nWARNING:  Process interrupted by user")
    except Exception as e:
        print(f"\nERROR: Fatal error: {e}")
        import traceback
        traceback.print_exc()

