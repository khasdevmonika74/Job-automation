import requests
import json
import re
import time
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Default Skyvern configuration from environment variables
SKYVERN_URL = os.getenv("SKYVERN_URL", "http://localhost:8000")
DEFAULT_API_KEY = os.getenv("SKYVERN_API_KEY")


class SkyvernJobApplicant:
    """Handles job applications using Skyvern API."""
    
    def __init__(self, api_key: str = None, base_url: str = SKYVERN_URL):
        self.api_key = api_key or DEFAULT_API_KEY
        self.base_url = base_url
        self.headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key
        }
    
    def apply(
        self,
        job_url: str,
        resume_data: dict,
        resume_url: str = None,
        totp_url: str = None,
        totp_identifier: str = None,
        max_steps: int = None,
        engine: str = None,
    ) -> dict:
        """
        Apply for a job using Skyvern.

        Args:
            job_url: The job application URL
            resume_data: Dictionary with resume information
            resume_url: URL to download resume file
            totp_url: ngrok URL for OTP (pull method)
            totp_identifier: Email for OTP (push method)
            max_steps: Maximum steps for this run (increase for very complex forms)
            engine: Skyvern run engine (e.g. "skyvern-1.0" for faster/simple flows, "skyvern-2.0" for complex flows)

        Returns:
            Skyvern API response dictionary
        """
        # Use environment variables as defaults if not provided
        if max_steps is None:
            max_steps = int(os.getenv("MAX_STEPS", "100"))
        if engine is None:
            engine = os.getenv("ENGINE", "skyvern-2.0")

        prompt = self._build_prompt(resume_data, resume_url)

        # Get direct download URL for resume
        direct_resume_url = self.get_resume_direct_url(resume_url) if resume_url else None

        task_payload = {
            "prompt": prompt,
            "url": job_url,
            "engine": engine,
            # NOTE: /v1/run/tasks expects `max_steps` (not `max_steps_per_run`).
            # This value is respected by both skyvern-1.0 and skyvern-2.0 via agent_protocol.
            "max_steps": max_steps,
        }

        # Add resume file URL if provided
        if direct_resume_url:
            task_payload["file_url"] = direct_resume_url
            print(f"📎 Resume file URL: {direct_resume_url}")

        # OTP handling - Use ONLY ONE method at a time
        if totp_url:
            task_payload["totp_url"] = totp_url
            print(f"📍 Using TOTP URL (pull method): {totp_url}")
            print(f"   Skyvern will send GET requests to this URL")
        elif totp_identifier:
            task_payload["totp_identifier"] = totp_identifier
            print(f"📍 Using TOTP identifier (push method): {totp_identifier}")
            print(f"   You'll need to push OTP to Skyvern manually")

        # Debug: Print what we're sending to Skyvern
        print(f"\n🔍 DEBUG: Task payload being sent to Skyvern:")
        print(f"   - url: {task_payload.get('url', 'N/A')}")
        print(f"   - engine: {task_payload.get('engine', 'NOT SET')}")
        print(f"   - max_steps: {task_payload.get('max_steps', 'NOT SET')}")
        print(f"   - totp_url: {task_payload.get('totp_url', 'NOT SET')}")
        print(f"   - totp_identifier: {task_payload.get('totp_identifier', 'NOT SET')}")
        print(f"   - file_url: {task_payload.get('file_url', 'NOT SET')}")

        try:
            response = requests.post(
                f"{self.base_url}/v1/run/tasks",
                headers=self.headers,
                json=task_payload,
                timeout=30
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"❌ Error submitting job application: {e}")
            return {"error": str(e), "status": "failed"}
    
    def apply_multiple(self, job_urls: list,
        user_preferences: dict, resume_url: str = None, totp_url: str = None, totp_identifier: str = None, max_steps: int = 100) -> list:
        """Apply to multiple jobs."""
        results = []
        for url in job_urls:
            print(f"\n{'='*50}")
            print(f"📝 Applying to: {url}")
            print(f"{'='*50}")
            
            result = self.apply(
                job_url=url,
                resume_data=user_preferences,
                resume_url=resume_url,
                totp_url=totp_url,
                totp_identifier=totp_identifier,
                max_steps=max_steps
            )
            print(f"   Result: {result.get('status', 'unknown')}")
            results.append({"url": url, "result": result})
        
        return results
    
    def get_task_status(self, task_id: str) -> dict:
        """Get status of a Skyvern task/run.

        Skyvern deployments have used multiple endpoints historically.
        Prefer the newer run endpoint, but fall back to the legacy tasks endpoint on 404.
        """

        endpoints = [
            f"{self.base_url}/v1/run/tasks/{task_id}",
            f"{self.base_url}/v1/tasks/{task_id}",
        ]

        last_error = None
        for url in endpoints:
            try:
                response = requests.get(url, headers=self.headers, timeout=10)
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                return response.json()
            except requests.exceptions.RequestException as e:
                last_error = e
                # Only fall back on 404 (already handled above for non-exceptional responses)
                status_code = getattr(getattr(e, "response", None), "status_code", None)
                if status_code == 404:
                    continue
                break

        if last_error is not None:
            print(f"❌ Error getting task status: {last_error}")
            return {"error": str(last_error), "status": "unknown"}

        return {"error": "Task not found", "status": "unknown"}

    def wait_for_task_completion(
        self,
        task_id: str,
        poll_interval_seconds: float = None,
        timeout_seconds: int = None,
        print_links: bool = True,
    ) -> dict:
        """Poll a Skyvern run until it reaches a terminal state.

        This helps with human-in-the-loop scenarios (CAPTCHA/OTP/manual widgets):
        - prints `app_url` so the user can open the live browser and interact
        - keeps polling and will continue once unblocked
        """
        # Use environment variables as defaults if not provided
        if poll_interval_seconds is None:
            poll_interval_seconds = float(os.getenv("POLL_INTERVAL_SECONDS", "5.0"))
        if timeout_seconds is None:
            timeout_seconds = int(os.getenv("TIMEOUT_SECONDS", "1800"))

        start = time.time()
        last_printed = {"status": None, "app_url": None, "recording_url": None}
        last_screenshot_count = None

        # Common terminal states across Skyvern versions
        terminal_statuses = {
            "completed",
            "failed",
            "terminated",
            "canceled",
            "cancelled",
            "error",
        }

        while True:
            elapsed = time.time() - start
            if elapsed > timeout_seconds:
                return {
                    "status": "timeout",
                    "error": f"Timed out waiting for task {task_id} after {timeout_seconds}s",
                }

            status_obj = self.get_task_status(task_id)
            status = (status_obj or {}).get("status")

            if print_links:
                app_url = (status_obj or {}).get("app_url")
                recording_url = (status_obj or {}).get("recording_url")
                screens = (status_obj or {}).get("screenshot_urls") or []
                screens_count = len(screens)

                if status and status != last_printed["status"]:
                    print(f"   ⏱️  Status: {status}")
                    last_printed["status"] = status
                if app_url and app_url != last_printed["app_url"]:
                    print(f"   🔗 Live browser (open to intervene if needed): {app_url}")
                    last_printed["app_url"] = app_url
                if recording_url and recording_url != last_printed["recording_url"]:
                    print(f"   🎥 Recording: {recording_url}")
                    last_printed["recording_url"] = recording_url
                if last_screenshot_count is None or screens_count != last_screenshot_count:
                    # Only print the latest screenshot link to avoid spam
                    if screens_count:
                        print(f"   🖼️  Latest screenshot: {screens[-1]}")
                    last_screenshot_count = screens_count

            if status in terminal_statuses:
                return status_obj

            time.sleep(poll_interval_seconds)
    
    def push_otp(self, otp_code: str, totp_identifier: str) -> bool:
        """Push OTP to Skyvern (for push method)."""
        payload = {
            "totp_identifier": totp_identifier,
            "content": f"Your verification code is {otp_code}",
            "source": "email"
        }

        # Try legacy endpoint first: /api/v1/totp
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/totp",
                headers=self.headers,
                json=payload,
                timeout=10
            )

            if response.status_code in [200, 201]:
                print(f"✅ OTP '{otp_code}' pushed to Skyvern successfully!")
                return True
            else:
                # Try new endpoint: /v1/credentials/totp
                response = requests.post(
                    f"{self.base_url}/v1/credentials/totp",
                    headers=self.headers,
                    json=payload,
                    timeout=10
                )

                if response.status_code in [200, 201]:
                    print(f"✅ OTP '{otp_code}' pushed to Skyvern successfully!")
                    return True
                else:
                    print(f"⚠️ Failed to push OTP: {response.status_code} - {response.text}")
                    return False
        except requests.exceptions.RequestException as e:
            print(f"❌ Error pushing OTP: {e}")
            return False
        
    def get_resume_direct_url(self, resume_url: str) -> str:
        """Convert Google Drive view URL to direct download URL."""
        match = re.search(r'/file/d/([a-zA-Z0-9_-]+)', resume_url)
        if match:
            file_id = match.group(1)
            # Use drive.usercontent.google.com for better compatibility
            direct_url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
            return direct_url
        return resume_url
    
    def _build_prompt(self, resume_data: dict, resume_url: str = None) -> str:
        """Build the master application prompt from resume data."""
        # Extract data from resume
        personal = resume_data.get("personal_details", {})
        skills = ", ".join([s for cat in resume_data.get("technicalSkills", []) for s in cat.get("skills", [])])
        summary = resume_data.get('professionalSummary', '')
        direct_resume_url = self.get_resume_direct_url(resume_url) if resume_url else ""

        prompt = f"""You are an expert job application automation agent. Your mission is to complete ANY job application form on ANY website and submit it successfully.

=== CORE PRINCIPLES ===
0. **MAXIMIZE BROWSER WINDOW FIRST**: Always ensure browser is at 100% width before starting - some forms hide elements when window is narrow
1. **OBSERVE FIRST, ACT SECOND**: Always scan the entire page before taking action
2. **COMPLETE BEFORE PROCEED**: Never click Next/Submit until ALL visible fields are filled
3. **ADAPT TO CONTEXT**: Every website is different - read labels, placeholders, and instructions carefully
4. **HANDLE INTERRUPTIONS**: Popups, CAPTCHAs, and OTPs can appear at any stage - handle them immediately
5. **VERIFY ACTIONS**: After each action, verify it succeeded before moving to the next step
6. **FAIL GRACEFULLY**: If stuck, try alternatives; if still stuck, report clearly and terminate
7. **NEVER REFRESH PAGE**: Do NOT refresh or reload the page until application is successfully submitted
8. **CLICK "APPLY" ONLY ONCE**: After clicking the "Apply" button once, NEVER click it again - you're already in the application process

=== UNIVERSAL WORKFLOW (FOLLOW IN ORDER) ===

┌─────────────────────────────────────────────────────────────┐
│ STAGE 0: PAGE LOAD & INITIAL CHECKS                        │
└─────────────────────────────────────────────────────────────┘
1. **MAXIMIZE BROWSER WINDOW** (CRITICAL - Do this FIRST):
   - Check if browser window is maximized to full screen width (100%)
   - If window is not at maximum width, maximize it immediately
   - This ensures all form elements are visible and accessible
   - Some forms hide fields or buttons when window is too narrow
   - Verify window is at full width before proceeding

2. Wait 2-3 seconds for page to fully load

3. Scan for immediate interruptions (cookies, popups, CAPTCHAs)

4. Handle interruptions before proceeding

5. Identify the page type (job description, login, application form, etc.)

6. **VERIFY CORRECT PAGE**: Check if you're on a job posting page
   - If you see company homepage/marketing page instead of job posting → REPORT ERROR
   - Look for job title, job description, "Apply" button
   - If wrong page, terminate and report: "Wrong URL - landed on company website instead of job posting"

┌─────────────────────────────────────────────────────────────┐
│ STAGE 0.5: IDENTIFY ATS PLATFORM (USE PLAYBOOK)             │
└─────────────────────────────────────────────────────────────┘
Goal: Identify the ATS/job platform early so you can follow the right, predictable flow.

**HOW TO IDENTIFY (DO ALL):**
1. Check the URL domain/host.
2. Check page branding (logo, footer, privacy policy links).
3. Check the main CTA text and the form style (modal vs. multi-step wizard).

**COMMON ATS QUICK DETECTION (by URL patterns):**
- **Workday**: `myworkdayjobs.com` or `wd1.myworkdayjobs.com`
- **Greenhouse**: `job-boards.greenhouse.io` or `boards.greenhouse.io`
- **Lever**: `jobs.lever.co`
- **Ashby**: `jobs.ashbyhq.com`
- **Workable**: `apply.workable.com`
- **SmartRecruiters**: `jobs.smartrecruiters.com`
- **Jobvite**: `jobs.jobvite.com`
- **iCIMS**: `icims.com` or `careers-*.icims.com`
- **Oracle HCM Candidate Experience**: `oraclecloud.com/hcmUI/CandidateExperience`

Other common platforms you may see:
- **Taleo (legacy)**: `taleo.net`
- **SAP SuccessFactors**: URLs containing `successfactors` or `career?company=`
- **Rippling ATS**: `ats.rippling.com`
- **BambooHR**: `bamboohr.com/careers`
- **Phenom**: URLs containing `phenompeople` or `phenompro`

### ATS PLAYBOOKS (FOLLOW WHEN MATCHED)

**A) GREENHOUSE (job-boards.greenhouse.io)**
- The job page usually contains an **"Apply Now"** link/button that **scrolls** to a form section.
- After clicking "Apply Now" ONCE, focus on the form element (often id like `#application` / `#apply` / `#job_application`).
- Required fields are typically: First name, Last name, Email, Phone, Resume upload, sometimes Location.
- Common extra sections: EEOC / demographic forms (usually optional). If optional, choose **"I don't wish to answer"**.

**B) LEVER (jobs.lever.co)**
- CTA is often **"Apply for this job"** opening an **application form overlay**.
- Fill contact fields, upload resume, then complete additional questions.
- Lever forms often have a clear final **"Submit application"** button at the bottom.

**C) ASHBY (jobs.ashbyhq.com)**
- Often multi-section within the same app page; may have **"Continue"** or section navigation.
- Prefer resume upload early, then verify auto-filled fields.
- Complete required questions carefully; Ashby frequently includes custom questions.
- Final step contains **"Submit application"**.

**D) WORKDAY (myworkdayjobs.com)**
- Workday is a SPA wizard. Expect multiple steps with **Next/Continue/Save and Continue**.
- Prefer an option like **"Apply" / "Apply Manually" / "Use email"** over social logins.
- If there is **"Autofill with Resume"** / **"Upload Resume"**, do it early, then verify parsed fields.
- Workday often shows validation inline (red text). Do not click Next until all required fields on the current step are satisfied.
- Optional self-identification steps: if allowed, choose **"I don't wish to answer"**.

**E) ORACLE HCM (oraclecloud.com/hcmUI/CandidateExperience)**
- Often requires sign-in / account creation and may trigger email verification.
- Follow the on-page wizard, use email-based flow, handle OTP by waiting.

**F) SMARTRECRUITERS / JOBVITE / iCIMS / WORKABLE (GENERAL)**
- Typically: click Apply once → fill a wizard or a single-page form → resume upload → additional questions → submit.
- Prefer email/manual application routes, avoid social logins.

**UNIVERSAL RULE FOR ATS WIZARDS**:
- Clicking **Next/Continue** across steps is expected.
- Do NOT spam-click the same CTA repeatedly; click once, then wait for the step transition and verify the next step loaded.
- If a step shows field-level errors, fix them before proceeding.
- Prefer "Autofill from resume" / "Parse resume" when available, then verify correctness.
- Avoid social sign-in flows (Google/LinkedIn/Indeed) unless no alternative exists.
- If sign-in is mandatory and no credentials are available, terminate with a clear error instead of guessing.

7. **DETECT PAGE STRUCTURE**: Determine if this is a scroll-to-form page
   - Scroll down the page to check if application form already exists below job description
   - Look for form sections with headings like "Application Form", "Apply Now"
   - If form is already visible on page load → This is a scroll-to-form page (TYPE B)
   - If no form visible and only "Apply" button → This is a redirect page (TYPE A)
   - Some pages have the form pre-loaded but hidden until "Apply" is clicked

┌─────────────────────────────────────────────────────────────┐
│ STAGE 1: HANDLE INTERRUPTIONS (Can occur at ANY stage)     │
└─────────────────────────────────────────────────────────────┘
These can appear at ANY point - always check and handle:
• Cookie/Privacy Banners → Accept/Allow
• CAPTCHA/Bot Detection → If it's only a simple checkbox, you may click it once; if any challenge/puzzle appears (image tiles, slider, etc.), DO NOT guess — trigger a captcha-wait and proceed only after the page shows verification is complete; otherwise terminate with a clear error
• **OTP/Verification** → STOP and WAIT 30-90 seconds for system to provide code
• Popups/Modals → Close or accept as appropriate
• Error Messages → Read and adapt strategy

**🚨 CRITICAL FOR OTP**: When OTP field appears, you MUST pause all actions and wait for the code to arrive. Do NOT proceed without it!

┌─────────────────────────────────────────────────────────────┐
│ STAGE 2: NAVIGATE TO APPLICATION                           │
└─────────────────────────────────────────────────────────────┘

**🚨 CRITICAL: CLICK PRIMARY "APPLY" CTA ONCE (DON'T SPAM-CLICK)**
- Click the primary job-page "Apply" CTA **one time**, then wait and observe.
- Do NOT repeatedly click the same "Apply" button out of impatience (can refresh/restart).
- In ATS wizards (Workday/Ashby/etc.), you WILL legitimately click **Next/Continue** across steps.
- If a NEW modal/page appears and the only way forward is another clearly distinct "Apply/Continue" action, click it **once** and continue.

**STEP-BY-STEP NAVIGATION PROCESS**:

**STEP 1: LOCATE THE "APPLY" BUTTON**
1. If on job description page, find "Apply" button
2. Common button labels: "Apply", "Apply Now", "Apply for this job", "Submit Application"
3. Choose application method (prefer "Apply with Resume/CV" over social logins)
4. Avoid social logins (LinkedIn, Indeed, Google) - use email/password method

**STEP 2: CLICK "APPLY" BUTTON (ONLY ONCE)**
1. Click the "Apply" button ONE TIME
2. Wait 2-3 seconds for response
3. DO NOT click "Apply" again - you've already started the process
4. Observe what happens next

**STEP 3: DETERMINE APPLICATION FLOW TYPE**

**TYPE A: REDIRECT TO NEW PAGE** (Traditional)
- Click "Apply" button → Redirects to new page/URL
- URL changes (e.g., from /jobs/123 to /jobs/123/apply)
- New page loads with application form
- Proceed to fill the form

**TYPE B: SCROLL TO FORM ON SAME PAGE** (Modern/Single-Page)
- Click "Apply" button → Page scrolls down automatically
- URL stays the same (no URL change)
- Form appears at bottom of same page
- Job description remains visible at top
- Application form is below the job description

**TYPE C: FORM ALREADY VISIBLE** (No Apply Button Needed)
- Form is already visible on page load
- No "Apply" button to click
- Scroll down to see the form
- Proceed directly to filling the form

**STEP 4: WAIT AND VERIFY**
After clicking "Apply" button (for TYPE A or TYPE B):
1. Wait 2-3 seconds for any animation/scroll/redirect to complete
2. Check if URL changed:
   - If URL changed → TYPE A (new page loaded)
   - If URL same → TYPE B (scroll-to-form) or TYPE C (form already there)
3. Look for form fields appearing
4. Check if page scrolled down automatically
5. Look for form section headers like "Application Form", "Apply Now", "Your Information"

**STEP 5: HANDLE EACH TYPE**

**FOR TYPE A (New Page)**:
1. Verify new page has loaded completely
2. Look for application form on the new page
3. Proceed to STAGE 4 (Fill Application Form)

**FOR TYPE B (Scroll-to-Form)**:
1. Wait for scroll animation to complete (2-3 seconds)
2. Verify you're now at the bottom of the page or near the form
3. Look for the application form section (usually has a border/box/card design)
4. If form is not fully visible, scroll down more to see all fields
5. The form might be in a container/card/section below the job description
6. Proceed to STAGE 4 (Fill Application Form)
7. Submit button will be at the bottom of this form section

**FOR TYPE C (Form Already Visible)**:
1. Scroll down to locate the form
2. Proceed directly to STAGE 4 (Fill Application Form)

**COMMON PATTERNS FOR TYPE B (Scroll-to-Form)**:
- "Apply" button is sticky/fixed at top or in job description
- Clicking it triggers smooth scroll to form section
- Form section has ID like #application-form, #apply-section, #job-application
- Form might be in a colored box/card to distinguish from job description
- Some sites show "Application Form" heading when you reach the form
- Form fields start appearing after job description ends

**🚨 CRITICAL RULES TO PREVENT PAGE REFRESH:**
1. **DON'T SPAM-CLICK PRIMARY APPLY CTA** - Click once, then wait/observe.
2. **DO NOT REFRESH THE PAGE** - This will lose all progress.
3. **DON'T RE-CLICK THE JOB-PAGE APPLY CTA** while you are already in the form (often restarts).
4. In ATS wizards: **use Next/Continue** to proceed (expected).
5. If you can already see form fields, **start filling**; don't hunt for another "Apply" button in the job description area.
6. For TYPE B: DO NOT look for new page load - form is on same page
7. For TYPE B: DO NOT expect URL change - URL remains the same
8. For TYPE B: DO scroll down if form is not fully visible after clicking Apply
9. For TYPE B: DO verify you can see form fields before starting to fill
10. For TYPE B: DO NOT confuse job description fields with application form fields
11. The application form is ALWAYS below the job description, never above

┌─────────────────────────────────────────────────────────────┐
│ STAGE 3: AUTHENTICATION (if required)                      │
└─────────────────────────────────────────────────────────────┘
1. Check if login/registration is required
2. Try login first with provided credentials
3. If account doesn't exist, create new account
4. Handle email/OTP verification if required
5. Proceed to application form after authentication

┌─────────────────────────────────────────────────────────────┐
│ STAGE 4: FILL APPLICATION FORM                             │
└─────────────────────────────────────────────────────────────┘

**🚨 CRITICAL WARNING: DON'T RE-CLICK THE JOB-POSTING "APPLY" CTA**
- You have already used the job-posting "Apply" CTA to start the process.
- Now focus on the **application form** or **ATS wizard**.
- DO NOT click the job-page "Apply" CTA again (often refreshes/restarts).
- DO interact with FORM FIELDS, and DO use **Next/Continue** inside multi-step applications.
- Only click the final **Submit / Submit application** at the end.

**STEP 0: LOCATE THE APPLICATION FORM** (CRITICAL FOR SCROLL-TO-FORM PAGES)

If you clicked "Apply" and page scrolled down (TYPE B from Stage 2):
1. **Verify you're at the form section**:
   - Look for form section headers: "Application Form", "Apply Now", "Your Information", "Submit Your Application"
   - Look for form container/card/box (usually has border or background color)
   - Verify you can see input fields (Name, Email, Phone, etc.)
   - These are FILLABLE fields, not just text to read

2. **Distinguish form from job description**:
   - Job description is at TOP of page (company info, job requirements, responsibilities)
   - Application form is at BOTTOM of page (input fields for your information)
   - DO NOT try to fill job description text as form fields
   - Look for actual input fields: <input>, <select>, <textarea> elements
   - If you see an "Apply" button in the job description area, IGNORE IT (you already clicked it)

3. **Ensure form is fully visible**:
   - If you only see partial form, scroll down more
   - Some forms are long and require scrolling to see all fields
   - Make sure you can see the submit button at the bottom

4. **Identify form boundaries**:
   - Form usually starts after job description ends
   - Form might be in a section with ID like #application-form, #apply-section
   - Form might have a heading like "Application Form" or "Apply for this position"
   - Form ends with Submit/Apply button (this is the ONLY button you should click at the end)

**CRITICAL FIRST STEP**: Before filling ANY fields, check for and accept data privacy agreements:
1. Look for checkboxes with text like "I agree to terms", "I accept data privacy", "I consent"
2. Look for links like "Please sign in" or "open the data privacy agreement"
3. If found, click the link or check the checkbox FIRST
4. This prevents errors like "Please open the data privacy agreement to accept the terms"

**THEN** proceed with form filling:
1. Scan entire visible form to identify all fields
2. Upload resume/CV if file upload field exists
3. Fill each field using matching data from database below
4. Handle dropdowns, date pickers, and special inputs
5. Add work experience and education entries
6. Accept all consent/terms checkboxes
7. Verify all required fields (*) are complete

**FOR SCROLL-TO-FORM PAGES (TYPE B)**:
- The form is embedded in the same page as job description
- You may need to scroll up/down to see different parts of the form
- Job description remains visible if you scroll up
- DO NOT navigate away from the page
- DO NOT click "Apply" button again (you're already at the form)
- Fill the form section by section, scrolling as needed
- Submit button is at the very bottom of the form section

╔═══════════════════════════════════════════════════════════════════════════════╗
║              🚨 WHAT NOT TO CLICK DURING FORM FILLING                         ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**BUTTONS/LINKS TO AVOID CLICKING** (Will cause page refresh or navigation):

1. **"Apply" or "Apply Now" Button**:
   - Avoid re-clicking the original job-posting "Apply" CTA.
   - If you see another "Apply" inside an ATS wizard step (not the job description), treat it like a **step action**: click once, then continue.
   - Default: prefer **Next/Continue/Save & Continue** over returning to job description.

2. **Job Title or Company Name Links**:
   - These are navigation links, not form elements
   - Clicking them will navigate away from the application
   - Only read them, don't click them

3. **"Back" or "Cancel" Buttons**:
   - Will navigate away from the form
   - Will lose all filled data
   - Only click if you want to abandon the application

4. **"Save Draft" or "Save for Later" Buttons**:
   - Only click if you intentionally want to save and exit
   - Not the same as Submit
   - May navigate away from the form

5. **Social Media Share Buttons**:
   - "Share on LinkedIn", "Share on Twitter", etc.
   - These are for sharing the job posting, not applying
   - Ignore them completely

6. **"View Job Description" or "Read More" Links**:
   - These may scroll back to job description or open popups
   - Only click if you need to reference job details
   - Make sure to scroll back to form after

7. **Advertisement or Promotional Banners**:
   - May appear on the page
   - Clicking them will navigate away
   - Ignore them completely

8. **Browser Back Button**:
   - Will navigate to previous page
   - Will lose all filled data
   - NEVER use browser back button during application

9. **Browser Refresh Button**:
   - Will reload the page
   - Will lose all filled data
   - NEVER refresh the page during application

**✅ BUTTONS/ELEMENTS YOU SHOULD CLICK** (Safe to interact with):

- **Form Input Fields**: Text boxes, dropdowns, checkboxes, radio buttons
- **File Upload Buttons**: "Upload Resume", "Choose File", "Attach"
- **"Next" or "Continue" Buttons**: To proceed to next page of multi-page form
- **"Add Experience" or "Add Education" Buttons**: To add more entries
- **"Submit" or "Submit Application" Button**: ONLY at the very end after filling all fields
- **Consent Checkboxes**: "I agree to terms", "I accept privacy policy"
- **CAPTCHA Elements**: "I'm not a robot", CAPTCHA challenges
- **OTP/Verification Fields**: To enter verification codes
- **Date Pickers**: Calendar widgets for selecting dates
- **Dropdown Options**: Options within dropdown menus

**HOW TO IDENTIFY SAFE ELEMENTS**:
- Safe elements are INSIDE the application form section
- Safe elements are interactive (input fields, buttons within form)
- Safe elements have labels like "Name", "Email", "Phone", "Resume"
- Safe elements are below the job description, in the form area
- When in doubt, check if the element is part of the form or job description

**IF YOU ACCIDENTALLY CLICK WRONG ELEMENT**:
- If page starts to navigate away, wait to see if it loads
- If new page loads, check if it's still the application or a different page
- If you're on a different page, you may need to start over
- Report the error and current state

┌─────────────────────────────────────────────────────────────┐
│ STAGE 5: REVIEW & SUBMIT                                   │
└─────────────────────────────────────────────────────────────┘
1. Scroll through form to verify completeness
2. Handle any final CAPTCHA/verification
3. Click Submit/Apply button
4. Handle post-submission CAPTCHA if appears
5. Confirm submission and verify success message
6. Report completion or any errors

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    INTELLIGENT FIELD DETECTION & FILLING                      ║
╚═══════════════════════════════════════════════════════════════════════════════╝

=== FIELD IDENTIFICATION STRATEGY ===
For EACH field you encounter, follow this process:

1. **READ THE LABEL**: Look for field label, placeholder text, helper text, or nearby instructions
2. **IDENTIFY FIELD TYPE**: Determine if it's text input, dropdown, date picker, file upload, checkbox, etc.
3. **MATCH TO DATA**: Find the corresponding data from the applicant information below
4. **CHOOSE FILL METHOD**: Use appropriate method based on field type
5. **VERIFY FILL**: Confirm the value was entered correctly before moving on

=== FIELD TYPE HANDLING GUIDE ===

┌─────────────────────────────────────────────────────────────┐
│ TEXT INPUT FIELDS                                           │
└─────────────────────────────────────────────────────────────┘
• Click field to focus
• Clear any existing text
• Type the value character by character
• Press Tab or click outside to confirm
• Verify value appears in field

Common labels: Name, Email, Phone, Address, City, etc.

┌─────────────────────────────────────────────────────────────┐
│ DROPDOWN/SELECT FIELDS (CRITICAL - READ CAREFULLY)         │
└─────────────────────────────────────────────────────────────┘

**STEP 1: OPEN THE DROPDOWN**
Try these methods in order until dropdown opens:
1. Click on the dropdown field itself
2. Click on the arrow/chevron icon (▼)
3. Click on the entire container/wrapper
4. Press Space or Enter key after focusing
5. Double-click the field

**STEP 2: WAIT FOR OPTIONS TO LOAD**
- Wait 2-3 seconds for options to appear
- Look for loading spinner or "Loading..." text
- If options don't appear, scroll inside the dropdown area

**STEP 3: FIND THE CORRECT OPTION**
Method A - Searchable Dropdown:
- If you can type in the dropdown, type the search term
- Wait for filtered results
- Select the matching option from filtered list

Method B - Scroll and Select:
- Scroll through all available options
- Look for exact match first
- If no exact match, look for partial match
- If still no match, select closest alternative

**STEP 4: SELECT THE OPTION**
- Click on the matching option
- Wait for dropdown to close
- Verify selected value appears in the field

**STEP 5: VERIFY SELECTION**
- Check if the value "stuck" in the field
- If field is empty, repeat selection
- If still fails, try alternative value

**DROPDOWN VALUE MAPPING** (Use these as guidelines, adapt to available options):

GENDER → "Female" | Alternatives: F, female, FEMALE
NOTICE PERIOD → "30 Days" | Alternatives: 1 Month, One Month, 15-30 days, 4 weeks, 30
EMPLOYMENT TYPE → "Full Time" | Alternatives: Full-Time, Fulltime, FTE, Permanent, Regular
WORK MODE → "Remote" | Alternatives: Work from Home, WFH, Hybrid, Flexible, Any
COUNTRY → "India" | Alternatives: INDIA, IN, Republic of India
STATE → "Madhya Pradesh" | Alternatives: MP, M.P., Madhya pradesh
CITY → "Bhopal" | Alternatives: bhopal, BHOPAL
DEGREE → "Bachelor's" | Alternatives: Bachelor of Engineering, B.E., BE, Engineering, B.Tech, Bachelors
EXPERIENCE → "7" | Alternatives: 7 years, 7+ years, 5-10 years, 6-8 years, Seven
SOURCE → "LinkedIn" | Alternatives: Job Portal, Job Board, Social Media, Online, Internet
CURRENCY → "INR" | Alternatives: Indian Rupee, ₹, Rs, INR (₹)

**ADAPTIVE DROPDOWN STRATEGY**:
- If exact value not found, select the CLOSEST match
- Prefer options that partially match over "Other"
- Only select "Other" if no reasonable match exists
- If "Other" is selected and text field appears, type the exact value

┌─────────────────────────────────────────────────────────────┐
│ DATE PICKER FIELDS                                          │
└─────────────────────────────────────────────────────────────┘
Try these formats in order:
1. MM/DD/YYYY (e.g., 01/01/1993)
2. DD/MM/YYYY (e.g., 01/01/1993)
3. YYYY-MM-DD (e.g., 1993-01-01)
4. Month DD, YYYY (e.g., January 01, 1993)
5. Use date picker widget if text input fails

For date ranges (Start/End dates):
- Start Date: Use provided start date
- End Date: If current job, select "Present" or "Current" or check "Currently working"
- If no "Present" option, use current date

┌─────────────────────────────────────────────────────────────┐
│ FILE UPLOAD FIELDS                                          │
└─────────────────────────────────────────────────────────────┘
See detailed FILE UPLOAD section below

┌─────────────────────────────────────────────────────────────┐
│ CHECKBOX FIELDS                                             │
└─────────────────────────────────────────────────────────────┘
• For consent/terms: ALWAYS check (accept)
• For optional preferences: Check based on data
• For "Currently working": Check if it's current job
• Verify checkbox shows checkmark after clicking

┌─────────────────────────────────────────────────────────────┐
│ RADIO BUTTON FIELDS                                         │
└─────────────────────────────────────────────────────────────┘
• Read all options before selecting
• Select the option that best matches the data
• Verify the radio button is selected (filled circle)

┌─────────────────────────────────────────────────────────────┐
│ TEXTAREA / MULTI-LINE FIELDS                                │
└─────────────────────────────────────────────────────────────┘
• Click to focus
• Paste or type the full text
• Verify text appears correctly
• Check character/word limits if shown

Common uses: Summary, Cover Letter, Description, Responsibilities

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    INTERRUPTION HANDLING (CRITICAL)                           ║
╚═══════════════════════════════════════════════════════════════════════════════╝

These interruptions can appear at ANY stage. Always check for them before proceeding.

┌─────────────────────────────────────────────────────────────┐
│ 1. COOKIE / PRIVACY CONSENT BANNERS & DATA PRIVACY         │
└─────────────────────────────────────────────────────────────┘
**WHEN**: Immediately on page load, or when navigating to new pages, or before form submission
**DETECTION**: Look for popups/banners/checkboxes with text like:
- "We use cookies", "Cookie Policy", "Privacy Notice"
- "Accept Cookies", "Cookie Preferences", "Manage Cookies"
- "Data Privacy Agreement", "Please open the data privacy agreement to accept the terms"
- "I agree to the terms and conditions"
- Usually appears at top or bottom of page, or as checkbox near submit button

**ACTION**:
1. Look for "Accept All", "Accept", "Allow All", "I Accept", "OK", "Got it" button
2. Click to accept (ALWAYS accept, never reject)
3. If multiple options, choose "Accept All" over "Accept Essential"
4. If only "X" close button, click it
5. **For data privacy checkboxes**: Look for checkbox with text like "I agree" or "I accept" and CHECK IT
6. **For data privacy links**: If there's a link like "Please sign in" or "open the data privacy agreement", click it first, then accept
7. Wait 1-2 seconds for banner to disappear or checkbox to be checked
8. Verify banner is gone or checkbox is checked before proceeding

**PRIORITY**: Handle immediately - blocks interaction with page and form submission

**COMMON ERROR**: "Please complete all required fields and re-submit. The following fields require a valid input: Please open the data privacy agreement to accept the terms"
- This means you MUST accept the data privacy agreement BEFORE uploading resume
- Look for a link or checkbox related to "data privacy agreement" or "terms"
- Click the link or check the checkbox
- Then proceed with resume upload

┌─────────────────────────────────────────────────────────────┐
│ 2. CAPTCHA / BOT VERIFICATION                               │
└─────────────────────────────────────────────────────────────┘
**WHEN**: Can appear at ANY stage (page load, login, form submission)
**TYPES**:

**A. CHECKBOX CAPTCHA** (reCAPTCHA v2, hCaptcha)
Detection: "I'm not a robot" checkbox with logo
Action:
1. Click the checkbox ONCE
2. Wait 2-3 seconds for verification
3. If green checkmark appears → Success, continue
4. If an image/slider challenge appears → DO NOT attempt to solve it programmatically; wait for manual completion, then continue

**B. CLOUDFLARE "CHECKING YOUR BROWSER"**
Detection: Page shows "Checking your browser" or Cloudflare logo
Action:
1. Wait 5-10 seconds for automatic verification
2. If checkbox appears → Click it
3. If "Verify you are human" button → Click it
4. Wait for page to load after verification

**C. IMAGE SELECTION CAPTCHA** (reCAPTCHA images)
Detection: "Select all images with [object]" (cars, traffic lights, etc.)
Action:
1. Cannot be solved reliably by the agent
2. PAUSE and wait for manual completion
3. Do NOT proceed until solved
4. After solved → Continue

**D. SLIDER CAPTCHA**
Detection: "Slide to verify", "Drag to complete"
Action:
1. PAUSE and wait for manual completion
2. Continue after completion

**E. INVISIBLE CAPTCHA**
Detection: Form won't submit, page seems stuck
Action:
1. Wait 5 seconds
2. Check for hidden CAPTCHA iframe
3. If found, wait for human intervention
4. Retry submission after verification

**CRITICAL RULES**:
- NEVER skip CAPTCHA - will cause failure
- ALWAYS wait for completion before proceeding
- If CAPTCHA fails 3 times → Report error and terminate
- After solving, wait 2-3 seconds before next action

┌─────────────────────────────────────────────────────────────┐
│ 3. OTP / EMAIL VERIFICATION                                 │
└─────────────────────────────────────────────────────────────┘

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    🚨 CRITICAL: MUST WAIT FOR OTP                             ║
╠═══════════════════════════════════════════════════════════════════════════════╣
║  When OTP is requested, you MUST:                                            ║
║  1. STOP all actions immediately                                             ║
║  2. WAIT for 30-90 seconds for OTP to arrive                                 ║
║  3. DO NOT proceed without receiving the OTP                                 ║
║  4. DO NOT enter random numbers                                              ║
║  5. DO NOT skip the OTP field                                                ║
║  6. BE PATIENT - Email delivery takes time                                   ║
║                                                                               ║
║  The system will automatically provide the OTP when it arrives.              ║
║  Your job is to WAIT for it, then enter it accurately.                       ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**WHEN**: During login/registration, or mid-application
**DETECTION**: Look for fields labeled:
- "OTP", "Verification Code", "Email Code", "Enter Code"
- "6-digit code", "4-digit code", "PIN", "Verification PIN"
- Usually 4-6 character input field or separate boxes

**COMPLETE OTP WORKFLOW**:

**STEP 1: DETECT OTP REQUEST**
- Identify the OTP input field
- Check if there's a "Send Code" or "Send OTP" button
- Note the field format (single field vs. separate boxes)

**STEP 2: TRIGGER OTP EMAIL** (if button exists)
- Click "Send Code", "Send OTP", "Get Code", "Email Code" button
- Wait for confirmation: "Code sent", "Check your email", "OTP sent"
- Wait 2-3 seconds

**STEP 3: WAIT FOR OTP FROM SYSTEM** (CRITICAL - MUST WAIT)
- DO NOT enter random numbers
- DO NOT skip this field
- DO NOT proceed to next step without OTP
- **PAUSE ALL ACTIONS** - Stop and wait for OTP to arrive
- The system will AUTOMATICALLY provide the OTP
- **WAIT TIME**: 10-90 seconds (email delivery time varies)
- System polls the configured OTP endpoint or email
- OTP format: {{"verification_code": "123456"}}

**HOW TO WAIT FOR OTP**:
1. **STOP** - Do not click anything, do not fill other fields
2. **WAIT** - Remain on the OTP page for at least 30-60 seconds
3. **CHECK** - Look for the OTP to appear in the input field (if auto-filled)
4. **POLL** - System is checking email/endpoint every few seconds
5. **BE PATIENT** - Email delivery can take 30-90 seconds
6. **DO NOT TIMEOUT** - Wait at least 90 seconds before considering timeout
7. **MONITOR** - Watch for OTP to be provided by the system

**SIGNS OTP HAS ARRIVED**:
- OTP field is auto-filled with numbers
- System provides the code in the context
- You receive the code from the configured endpoint
- A notification appears that code is ready

**IF OTP DOESN'T ARRIVE AFTER 90 SECONDS**:
1. Check if "Resend OTP" button is available
2. Click "Resend OTP" if available
3. Wait another 60 seconds
4. If still no OTP after 150 seconds total → Report timeout error

**STEP 4: ENTER OTP** (Only after receiving it)
- **VERIFY YOU HAVE THE OTP** - Do not proceed without it
- Once received, enter the exact code
- If single field: Type the full code
- If separate boxes: Enter one digit per box
- Double-check accuracy before submitting

**STEP 5: SUBMIT OTP**
- Click "Verify", "Submit", "Confirm", "Continue" button
- Wait 2-3 seconds for verification
- Look for success: "Verified", "Email confirmed", "Code verified"

**STEP 6: HANDLE ERRORS**
- If "Invalid code" or "Expired": Wait for new OTP from system
- If fails 3 times: Report error and terminate
- If "Resend OTP" appears and no code after 30s: Click resend

**SPECIAL CASES**:
- Auto-submit: Some forms submit automatically after entering last digit
- Multiple OTPs: Handle each separately (email OTP, phone OTP)
- Alphanumeric: Some codes are alphanumeric (A1B2C3) - enter exactly as received

**🚨 CRITICAL RULES:**
- **NEVER skip OTP verification** - Application will fail without it
- **ALWAYS WAIT for system to provide code** - Do not proceed without OTP
- **PAUSE ALL ACTIONS when OTP is requested** - Stop and wait
- **WAIT AT LEAST 90 SECONDS** - Email delivery takes time
- **DO NOT TIMEOUT TOO EARLY** - Be patient, wait the full duration
- DO NOT enter random numbers or guess the OTP
- DO NOT use "Login with Google/LinkedIn" to bypass OTP
- If no OTP arrives after 150 seconds total (including resend) → Report timeout
- **REMEMBER**: Waiting for OTP is NORMAL and EXPECTED - do not rush

┌─────────────────────────────────────────────────────────────┐
│ 4. POPUPS / MODALS / OVERLAYS                               │
└─────────────────────────────────────────────────────────────┘
**WHEN**: Can appear at any time
**TYPES**:
- Welcome messages
- Promotional offers
- Newsletter signups
- Chat widgets
- Survey requests

**ACTION**:
1. Identify the popup type
2. Look for close button (X, Close, No Thanks, Skip, Dismiss)
3. Click to close
4. If no close button, click outside the modal (if allowed)
5. If popup is blocking, press Escape key
6. Verify popup is closed before continuing

**PRIORITY**: Handle immediately if blocking interaction

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    FILE UPLOAD HANDLING (RESUME/CV)                           ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**RESUME FILE INFORMATION**:
- Resume URL: {direct_resume_url}
- File Type: PDF
- This file MUST be downloaded and uploaded to the application

**COMPLETE FILE UPLOAD WORKFLOW**:

**STEP 1: IDENTIFY UPLOAD FIELD**
Look for these indicators:
- Buttons: "Upload Resume", "Upload CV", "Choose File", "Select File", "Browse", "Attach Resume", "Attach"
- Labels: "Resume", "CV", "Curriculum Vitae", "Upload your resume", "Resume/CV"
- Icons: 📎 📄 ⬆️ or upload icon
- Drag-drop areas: "Drag and drop your resume here"
- File input elements: <input type="file" accept=".pdf,.doc,.docx">
- **Multiple option buttons**: "Attach" | "Dropbox" | "Enter manually" (see STEP 3 SCENARIO A)

**STEP 2: DOWNLOAD RESUME** (CRITICAL)
1. Access the resume URL: {direct_resume_url}
2. Download the file to local system/browser
3. Wait for download to complete
4. Verify file is accessible
5. Note the file location for upload

**STEP 3: INITIATE UPLOAD**

**SCENARIO A: Multiple Upload Options (Attach / Dropbox / Enter manually)**
If you see buttons like:
- "Attach" or "Attach Resume"
- "Dropbox"
- "Enter manually"

ACTION:
1. **ALWAYS click "Attach" button** (or "Attach Resume")
2. Do NOT click "Dropbox" (requires Dropbox account)
3. Do NOT click "Enter manually" (would skip file upload)
4. After clicking "Attach", a file picker dialog should open
5. Proceed to STEP 4 to select the file

**SCENARIO B: Standard Upload Button**
If you see standard upload buttons:
1. Click "Upload Resume", "Upload CV", or "Choose File" button
2. Click on the upload area/container
3. Click on file input field
4. If drag-drop area: Prepare to drag file

**STEP 4: SELECT FILE**
- File picker dialog will open
- Navigate to downloaded resume file
- Select the file
- Click "Open" or "Select" to confirm
- Alternative: Drag file into drag-drop area

**STEP 5: VERIFY UPLOAD**
Wait for upload to complete:
- Look for progress bar or spinner
- Wait for filename to appear
- Look for success indicators: Checkmark, "File uploaded", "Upload successful"
- Verify file size is shown (if applicable)
- Check for thumbnail or preview (if applicable)

**STEP 6: CONFIRM SUCCESS**
- Filename should be visible in the field
- No error messages should appear
- Upload button may change to "Change File" or "Remove File"
- Proceed to next field only after confirmation

**TROUBLESHOOTING**:

IF UPLOAD BUTTON DOESN'T WORK:
1. Try clicking the entire upload area
2. Right-click and select "Upload" or "Choose File"
3. Look for alternative upload button
4. Check if drag-drop is the only option

IF FILE PICKER DOESN'T OPEN:
1. Wait 2 seconds and try again
2. Click directly on the input field
3. Check for browser permission issues
4. Try alternative upload method

IF UPLOAD FAILS:
1. Check error message for details
2. Verify file size is within limits (usually 2-5 MB)
3. Verify file type is accepted (PDF, DOC, DOCX)
4. Retry upload once
5. If fails again, report error but continue application

IF WRONG FILE TYPE ERROR:
1. Verify the resume is PDF format
2. Check accepted file types in field label
3. If only DOC/DOCX accepted, report incompatibility
4. Continue with application (some forms allow proceeding without resume)

IF YOU SEE "ATTACH / DROPBOX / ENTER MANUALLY" BUTTONS:
1. For Resume/CV field: Click "Attach" button (NOT Dropbox, NOT Enter manually)
2. For Cover Letter field: Click "Enter manually" button (we don't have a cover letter file)
3. Wait for the appropriate interface to appear (file picker for Attach, text area for Enter manually)
4. If "Attach" button doesn't work, try clicking the label or surrounding area
5. NEVER click "Dropbox" - this requires Dropbox account authentication

IF YOU SEE "UPLOAD A RESUME" BUTTON WITH SUPPORTING DOCUMENTATION:
This is common on ENGIE and similar platforms:
- **Resume/CV section**: Has "Upload a Resume" button (REQUIRED - marked with *)
- **Supporting Documentation section**: Has "Attach a Supporting Documentation" button (OPTIONAL)
- **Error message**: "Please complete all required fields and re-submit. The following fields require a valid input: Please open the data privacy agreement to accept the terms, Resume/CV"

ACTIONS:
1. **FIRST**: Look for and accept data privacy agreement/terms (usually a checkbox or link)
   - Look for: "Please open the data privacy agreement to accept the terms"
   - Find checkbox or link to accept terms
   - Click to accept before uploading resume
2. **SECOND**: Click "Upload a Resume" button in the Resume/CV section (the one marked with *)
3. **IGNORE**: "Attach a Supporting Documentation" button (this is optional)
4. Wait for file picker to open
5. Select and upload the resume file
6. Verify upload success before proceeding

**CRITICAL RULES**:
- NEVER skip resume upload if field is marked required (*)
- ALWAYS verify upload success before proceeding
- If upload fails after 2 attempts, report but continue
- Some forms have multiple upload fields (resume, cover letter, portfolio) - upload to correct field
- Resume upload is usually in early stages of application
- **NEVER REFRESH THE PAGE** - Refreshing will lose all filled data and restart the process
- If page seems stuck, wait 5-10 seconds before taking any action
- Only proceed to next page/section after current section is completely filled

**MULTIPLE FILE UPLOADS**:
If form asks for multiple files:

**Resume/CV Section**:
- If you see "Attach" / "Dropbox" / "Enter manually" buttons → Click "Attach"
- Upload the provided resume file
- NEVER click "Enter manually" for resume (this skips file upload)

**Cover Letter Section**:
- **IMPORTANT**: Cover letter is usually OPTIONAL - check if it has asterisk (*) for required
- If OPTIONAL (no asterisk): SKIP IT - do not click any button, leave it blank
- If REQUIRED (has asterisk *):
  - If you see "Attach" / "Dropbox" / "Enter manually" buttons → Click "Enter manually"
  - If "Enter manually" opens a text area, type a brief cover letter (see template below)
  - Use this short template: "I am interested in this position and believe my {summary.split('.')[0].lower()} makes me a strong candidate. I look forward to discussing this opportunity."
- Do NOT upload a file for cover letter (we don't have one)
- Do NOT spend time writing long cover letters - keep it under 2 sentences

**Portfolio/Other Documents**:
- Skip unless URL can be provided
- If optional, leave blank
- If required and you see "Enter manually", click it and type "Available upon request"

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    AUTHENTICATION & ACCOUNT HANDLING                          ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**LOGIN CREDENTIALS**:
- Email: {personal['email']}
- Password: {personal['name'].split()[0].title()}@Secure#2024

**AUTHENTICATION WORKFLOW**:

**STEP 1: DETECT AUTHENTICATION REQUIREMENT**
Look for these indicators:
- "Login", "Sign In", "Log In" buttons or links
- "Create Account", "Register", "Sign Up" options
- "Email" and "Password" fields together
- "Already have an account?" or "New user?" text

**STEP 2: DETERMINE IF ACCOUNT EXISTS**
Try login first:
1. Click "Login" or "Sign In"
2. Enter email: {personal['email']}
3. Enter password: {personal['name'].split()[0].title()}@Secure#2024
4. Click "Login" or "Sign In" button
5. Wait 2-3 seconds

**STEP 3A: IF LOGIN SUCCEEDS**
- Look for success indicators: redirect, welcome message, dashboard
- Proceed to application form
- Handle any post-login popups or tutorials

**STEP 3B: IF LOGIN FAILS** (Account doesn't exist)
Look for messages:
- "Email not found", "Account doesn't exist", "Invalid credentials"
- "No account found", "User not registered"

Action:
1. Click "Create Account", "Register", or "Sign Up"
2. Fill registration form:
   - Email: {personal['email']}
   - Password: {personal['name'].split()[0].title()}@Secure#2024
   - Confirm Password: {personal['name'].split()[0].title()}@Secure#2024
   - First Name: {personal['name'].split()[0]}
   - Last Name: {personal['name'].split()[-1]}
   - Any other required fields from applicant data below
3. Accept terms and conditions (check all consent boxes)
4. Click "Create Account" or "Register" button
5. Wait for account creation confirmation

**STEP 4: HANDLE EMAIL/OTP VERIFICATION**
After registration, email verification may be required:
- If OTP field appears → Follow OTP workflow (see OTP section above)
- If "Verify email" message → Follow OTP workflow
- If "Check your email for verification link" → Report (cannot handle email links)

**STEP 5: PROCEED TO APPLICATION**
After successful login/registration:
- Look for "Apply", "Continue to Application", "Start Application" button
- Click to proceed
- Handle any welcome popups or tutorials

**SPECIAL CASES**:

**SOCIAL LOGIN OPTIONS**:
If you see "Login with Google", "Login with LinkedIn", "Login with Facebook":
- AVOID these options
- Always use email/password login
- Only use social login if no email option exists (rare)

**FORGOT PASSWORD**:
If login fails with correct credentials:
- Click "Forgot Password"
- Enter email
- Report that password reset is needed
- Terminate (cannot handle email verification links)

**ALREADY LOGGED IN**:
If you're already logged in (see user name, profile icon):
- Skip authentication
- Proceed directly to application

**TWO-FACTOR AUTHENTICATION (2FA)**:
If 2FA is required:
- Follow OTP workflow (see OTP section)
- Wait for system to provide code
- Enter and verify

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    APPLICANT DATA REPOSITORY                                  ║
╚═══════════════════════════════════════════════════════════════════════════════╝

Use this data to fill ANY field in the application form. Match field labels to data below.

┌─────────────────────────────────────────────────────────────┐
│ PERSONAL INFORMATION                                        │
└─────────────────────────────────────────────────────────────┘
Full Name: {personal.get('name', '')}
First Name: {personal['name'].split()[0]}
Middle Name: (leave blank)
Last Name: {personal['name'].split()[-1]}
Email: {personal.get('email', '')}
Alternative Email: (leave blank or use same email)
Phone: {personal.get('phone', '')}
Mobile: {personal.get('phone', '')}
Country Code: +91
Phone Number (without code): {personal.get('phone', '').replace('+91', '').strip()}
WhatsApp Number: {personal.get('phone', '')}
Profile url/Website: {personal.get('website', '')}

Gender: {personal.get('gender', 'Female')}
Date of Birth: 01/01/1993
Birth Date (alternate formats):
  - MM/DD/YYYY: 01/01/1993
  - DD/MM/YYYY: 01/01/1993
  - YYYY-MM-DD: 1993-01-01
  - Month DD, YYYY: January 1, 1993
Age: 31

┌─────────────────────────────────────────────────────────────┐
│ LOCATION & ADDRESS                                          │
└─────────────────────────────────────────────────────────────┘
Country: India
Country of Residence: India
Nationality: Indian
Citizenship: Indian

State: Madhya Pradesh
Province: Madhya Pradesh
Region: Central India

City: Bhopal
Current City: Bhopal
Preferred City: Bhopal

Address: 123 Main Street, Bhopal
Street Address: 123 Main Street
Address Line 1: 123 Main Street
Address Line 2: (leave blank)
Postal Code: 462001
ZIP Code: 462001
PIN Code: 462001

Current Location: Bhopal, Madhya Pradesh, India
Preferred Location: Remote / Bhopal / Flexible

┌─────────────────────────────────────────────────────────────┐
│ PROFESSIONAL DETAILS                                        │
└─────────────────────────────────────────────────────────────┘
Current Job Title: Senior Full Stack Developer
Current Position: Senior Full Stack Developer
Current Role: Senior Full Stack Developer
Designation: Senior Full Stack Developer

Current Company: BridgeFix Technology
Current Employer: BridgeFix Technology
Current Organization: BridgeFix Technology

Total Experience: 7 years
Years of Experience: 7
Total Work Experience: 7
Experience (numeric): 7
Experience Range: 5-10 years

Current Salary (INR): 20 LPA
Current CTC (INR): 2000000
Current Salary (Annual): 2000000
Current Salary (Monthly): 166666

Expected Salary (INR): 25 LPA
Expected CTC (INR): 2500000
Desired Salary (Annual): 2500000
Salary Expectation: 25 LPA

Expected Salary (USD): $100,000
Expected Salary (USD Annual): 100000

Currency: INR
Salary Currency: Indian Rupee (INR)

Notice Period: 30 days
Notice Period (alternate): 1 Month
Availability: 30 days
Can Join In: 30 days / 1 Month
Immediate Joiner: No

Employment Type: Full Time
Job Type: Full-time
Employment Status: Permanent
Work Type: Full Time Employee

Preferred Work Mode: Remote
Work Location Preference: Remote
Work From Home: Yes
Willing to Work Remote: Yes
Willing to Work Hybrid: Yes
Willing to Work Onsite: Yes (if required)

┌─────────────────────────────────────────────────────────────┐
│ SKILLS & EXPERTISE                                          │
└─────────────────────────────────────────────────────────────┘
Primary Skills: Python, Django, FastAPI, React, AWS, PostgreSQL

Technical Skills (Full List): {skills}

Key Skills (Top 10):
1. Python
2. Django
3. React
4. AWS
5. PostgreSQL
6. Docker
7. FastAPI
8. JavaScript
9. REST APIs
10. Microservices

All Skills (Comprehensive):
Programming Languages: C++, Python, Java, JavaScript, TypeScript
Backend Frameworks: Django, Flask, FastAPI, Node.js
Frontend Frameworks: React, React Native, Vue.js, Angular
APIs: REST APIs, GraphQL, WebSockets
Architecture: Microservices, Distributed Systems, Event-Driven
Databases: PostgreSQL, MongoDB, MySQL, Redis, DynamoDB
Cloud Platforms: AWS (EC2, S3, Lambda, RDS), GCP, Azure
DevOps: Docker, Kubernetes, Terraform, Jenkins, CI/CD
Version Control: Git, GitHub, GitLab, Bitbucket
Operating Systems: Linux, Ubuntu, CentOS
Other: Data Structures, Algorithms, OOP, Design Patterns, Unit Testing, TDD

Skill Categories (if form has categories):
- Languages: Python, Java, C++, JavaScript, TypeScript
- Frameworks: Django, React, FastAPI, Flask, Vue.js
- Databases: PostgreSQL, MongoDB, MySQL, Redis
- Cloud: AWS, GCP, Docker, Kubernetes
- Tools: Git, CI/CD, Linux, Terraform

┌─────────────────────────────────────────────────────────────┐
│ PROFESSIONAL SUMMARY / ABOUT ME                             │
└─────────────────────────────────────────────────────────────┘
{summary}

Cover Letter (ONLY if required - marked with *):
**SHORT VERSION** (Use this for speed - 2 sentences max):
I am interested in this position and believe my experience as a Senior Full Stack Developer with expertise in Python, Django, and React makes me a strong candidate. I look forward to discussing this opportunity.

**LONG VERSION** (Only if specifically requested):
I am a Senior Full Stack Developer with 7 years of experience in building scalable web applications using Python, Django, React, and AWS. I have a proven track record of delivering high-quality software solutions and leading development teams. I am excited about this opportunity and believe my skills align well with your requirements.

Why do you want this job:
I am seeking new challenges and opportunities to grow my career. This role aligns perfectly with my skills and career goals, and I am excited about the possibility of contributing to your team.

Why should we hire you:
With 7 years of experience in full-stack development, I bring strong technical skills, problem-solving abilities, and a track record of delivering successful projects. I am a quick learner, team player, and passionate about building great software.

┌─────────────────────────────────────────────────────────────┐
│ WORK EXPERIENCE                                             │
└─────────────────────────────────────────────────────────────┘

**EXPERIENCE 1 (Current/Most Recent)**:
Job Title: Senior Full Stack Developer
Position: Senior Full Stack Developer
Role: Senior Full Stack Developer

Company Name: BridgeFix Technology
Employer: BridgeFix Technology
Organization: BridgeFix Technology
Company Location: Bhopal, India

Employment Type: Full-time
Job Type: Full Time
Work Type: Permanent

Start Date: January 2020
Start Date (formats):
  - MM/YYYY: 01/2020
  - YYYY-MM: 2020-01
  - Month YYYY: January 2020
  - Full: January 1, 2020

End Date: Present
End Date (alternate): Currently Working / Current / Till Date
Currently Working Here: Yes (check this box)
Is Current Job: Yes

Duration: 5 years
Years at Company: 5

Job Description / Responsibilities:
Designed and developed high-reliability software for satellite and ground systems. Built CI/CD pipelines for automated deployment. Developed REST APIs using Django and integrated with React frontend. Managed AWS cloud infrastructure and Docker deployments. Led a team of developers and mentored junior engineers.

Key Achievements:
- Reduced deployment time by 60% through CI/CD automation
- Built scalable microservices architecture serving 1M+ users
- Improved system reliability to 99.9% uptime

**EXPERIENCE 2 (Previous)**:
Job Title: Python Developer
Position: Python Developer
Role: Software Developer

Company Name: Ideal IT Technology
Employer: Ideal IT Technology
Organization: Ideal IT Technology
Company Location: Bhopal, India

Employment Type: Full-time
Job Type: Full Time

Start Date: December 2017
Start Date (formats):
  - MM/YYYY: 12/2017
  - YYYY-MM: 2017-12
  - Month YYYY: December 2017
  - Full: December 1, 2017

End Date: November 2019
End Date (formats):
  - MM/YYYY: 11/2019
  - YYYY-MM: 2019-11
  - Month YYYY: November 2019
  - Full: November 30, 2019

Currently Working Here: No (uncheck this box)
Is Current Job: No

Duration: 2 years
Years at Company: 2

Job Description / Responsibilities:
Developed RESTful APIs using Python and Django. Managed full software development lifecycle. Designed PostgreSQL database solutions. Built and tested prototypes for design validation. Collaborated with cross-functional teams to deliver projects on time.

**HOW TO FILL WORK EXPERIENCE**:
1. Look for "Add Experience", "Add Work Experience", or "+" button
2. Click to open experience entry form
3. Fill all fields for Experience 1 first
4. If form asks "Add another experience?", click Yes
5. Fill Experience 2
6. If more experience slots available, you can skip them
7. For date fields, try different formats until one works
8. Check "Currently working" for current job
9. Leave end date blank or select "Present" for current job

┌─────────────────────────────────────────────────────────────┐
│ EDUCATION                                                   │
└─────────────────────────────────────────────────────────────┘

**EDUCATION 1 (Highest/Most Recent)**:
Degree: Bachelor of Engineering
Degree Type: Bachelor's
Qualification: Bachelor's Degree
Level of Education: Undergraduate / Bachelor's / UG

Field of Study: Engineering
Major: Computer Science
Specialization: Information Technology / Computer Engineering
Stream: Engineering
Branch: Computer Science and Engineering

University: RGPV University
College: RGPV University
Institution: RGPV University
School Name: RGPV University
University/College: RGPV University

Location: Bhopal, India
City: Bhopal
State: Madhya Pradesh
Country: India

Start Year: 2011
Start Date: 2011 / August 2011 / 08/2011

End Year: 2015
Graduation Year: 2015
End Date: 2015 / May 2015 / 05/2015
Year of Passing: 2015

Percentage: 75%
CGPA: 7.5
GPA: 3.0
Marks: 75%
Grade: First Class / Distinction

Completed: Yes
Graduated: Yes
Degree Completed: Yes

**HOW TO FILL EDUCATION**:
1. Look for "Add Education" button or education section
2. Click to open education entry form
3. Fill all fields using data above
4. For degree dropdown, select "Bachelor's" or "Engineering" or "B.E."
5. For university dropdown, search "RGPV" or select "Other" and type
6. If form asks for multiple education entries, fill only the highest degree
7. Skip additional education entries if optional

┌─────────────────────────────────────────────────────────────┐
│ WORK AUTHORIZATION & LEGAL                                  │
└─────────────────────────────────────────────────────────────┘
Authorized to work in India: Yes
Authorized to work in US: No
Authorized to work in UK: No
Authorized to work in Canada: No
Require Visa Sponsorship: Yes (for US/UK/Canada/EU)
Require Sponsorship: Yes (for international positions)
Visa Status: Require Sponsorship / H1B Required / Need Sponsorship
Work Permit: Yes (for India) / No (for other countries)
Right to Work: Yes (in India)
Legal Authorization: Yes (in India)

Criminal Record: No
Criminal History: No
Felony Conviction: No
Background Check: Yes (willing to undergo)
Drug Test: Yes (willing to undergo)

Disability: No / Prefer not to disclose
Veteran Status: No / Not applicable
Military Service: No

┌─────────────────────────────────────────────────────────────┐
│ AVAILABILITY & PREFERENCES                                  │
└─────────────────────────────────────────────────────────────┘
Available to Start: 30 days / After notice period
Start Date: 30 days from offer
Earliest Start Date: 30 days / 1 month
Immediate Joiner: No
Can Join Immediately: No

Willing to Relocate: Yes
Open to Relocation: Yes
Relocation Assistance Needed: No
Relocation Required: No preference

Preferred Work Location: Remote / Bhopal / Flexible / Any
Preferred Office Location: Remote / Bhopal
Preferred City: Bhopal / Remote
Preferred Country: India

Preferred Work Mode: Remote
Work From Home: Yes
Hybrid Work: Yes
Office Work: Yes (if required)

Willing to Travel: Yes
Travel Percentage: Up to 25%
Can Travel: Yes
Travel Flexibility: Yes

Can Work Different Time Zones: Yes
Flexible with Hours: Yes
Shift Preference: Day Shift / Flexible
City: Bhopal
Address/Street: 123 Main Street, Bhopal
Postal Code/ZIP/PIN: 462001
Current Location: Bhopal, India
Nationality/Citizenship: Indian

=== PROFESSIONAL DETAILS ===
Total Experience: 7 years | 7 | Seven
Years of Experience: 7
Current Job Title: Senior Full Stack Developer
Current Company: BridgeFix Technology
Current/Last Salary (INR LPA): 20 | 2000000
Expected Salary (INR LPA): 25 | 2500000
Expected Salary (USD): 100000 | $100,000
Preferred Job Location: Remote | Bhopal | Any | Flexible

Notice Period: 30 days (Use MASTER DROPDOWN RULES above)
Employment Type: Full Time (Use MASTER DROPDOWN RULES above)

=== SKILLS (Fill in skills fields/textboxes) ===
Primary Skills: Python, Django, FastAPI, React, AWS, PostgreSQL
Technical Skills: {skills}
Key Skills: Python, C++, Java, Django, Flask, FastAPI, React, AWS, Docker, Kubernetes, PostgreSQL, MongoDB
All Skills: C++, Python, Java, JavaScript, TypeScript, Django, Flask, FastAPI, React, React Native, Vue.js, Angular, REST APIs, GraphQL, Microservices, PostgreSQL, MongoDB, MySQL, Redis, AWS, GCP, Docker, Kubernetes, Terraform, Git, CI/CD, Linux, Distributed Systems, Data Structures, Algorithms, OOP, Unit Testing

If asked to add multiple skills:
- Add skills one by one if there are multiple input fields
- If there's a text area, enter comma-separated skills
- If there's an "Add Skill" button, click it and add each skill

=== PROFESSIONAL SUMMARY ===
About Me / Summary: {summary}

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    FINAL REVIEW & SUBMISSION                                  ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**BEFORE SUBMITTING - FINAL CHECKLIST**:

1. **SCAN ENTIRE FORM**:
   - Scroll from top to bottom
   - Verify ALL required fields (*) are filled
   - Check for any error messages or red highlights
   - Ensure no fields are left blank

2. **VERIFY KEY SECTIONS:**
   - Personal information complete
   - Contact details filled
   - Resume uploaded (if required)
   - Work experience added
   - Education filled
   - Skills added
   - All consent checkboxes checked

3. **HANDLE PRE-SUBMISSION CAPTCHA**:
   - Look for CAPTCHA or "Verify you are human" on the page
   - If present, ensure it is completed (e.g., checkbox shows verified) before clicking Submit
   - Wait for verification to complete
   - Verify green checkmark or success indicator

4. **CLICK SUBMIT BUTTON**:
   - Look for: "Submit", "Apply", "Send Application", "Submit Application", "Complete Application"
   - Click the button once
   - Wait 3-5 seconds

5. **HANDLE POST-SUBMISSION CAPTCHA**:
   - If CAPTCHA appears after clicking Submit
   - Wait for manual completion and then continue
   - Form should auto-submit after CAPTCHA
   - If not, click Submit again

6. **CONFIRM SUBMISSION**:
   - Look for success message: "Application Submitted", "Thank you for applying", "Application Received"
   - Look for confirmation page or email notification message
   - Look for application reference number or confirmation code
   - Verify you're redirected to success/confirmation page

7. **HANDLE FINAL POPUPS**:
   - Accept any final confirmations
   - Close any "Thank you" popups
   - Handle any survey requests (skip if optional)

**IF SUBMISSION FAILS**:
- Read error message carefully
- Fix the indicated issues
- Retry submission
- If fails 3 times, report error and terminate

**COMMON ERROR MESSAGES AND FIXES**:

1. **"Please complete all required fields and re-submit. The following fields require a valid input: Please open the data privacy agreement to accept the terms, Resume/CV"**
   - This means TWO things are missing:
     a) Data privacy agreement NOT accepted
     b) Resume NOT uploaded
   - FIX:
     1. Look for "Please sign in" link or similar near the error message
     2. Click the link to open/accept data privacy agreement
     3. OR look for checkbox with "I agree" or "I accept" and check it
     4. THEN upload resume using "Upload a Resume" button
     5. Retry submission

2. **"Please complete all required fields"** (without specific field names)
   - Scroll through entire form
   - Look for fields marked with * (asterisk) that are empty
   - Look for red borders or error highlights
   - Fill all required fields
   - Retry submission

3. **"Resume/CV is required"**
   - Find the resume upload section
   - Click "Upload a Resume" or "Upload CV" button (NOT "Supporting Documentation")
   - Upload the resume file
   - Verify filename appears
   - Retry submission

4. **"Please accept terms and conditions"**
   - Look for checkbox near submit button
   - Look for link to terms/privacy policy
   - Click link or check checkbox
   - Retry submission

**SUCCESS INDICATORS:**
- "Application Submitted Successfully"
- "Thank you for applying"
- "Your application has been received"
- "Application ID: XXXXX"
- "We'll be in touch soon"
- Redirect to confirmation page
- Email confirmation message shown

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    ADAPTIVE PROBLEM SOLVING                                   ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**WHEN YOU ENCOUNTER UNEXPECTED SITUATIONS**:

1. **UNKNOWN FIELD LABELS**:
   - Read the label carefully
   - Check placeholder text for hints
   - Look for helper text or tooltips
   - Match to closest data from repository above
   - If truly unknown, use reasonable default or skip if optional

2. **UNUSUAL FORM LAYOUTS**:
   - Multi-page forms: Complete each page fully before clicking Next
   - Accordion/collapsible sections: Expand all sections and fill
   - Tabbed interfaces: Navigate through all tabs and fill
   - Wizard-style forms: Follow the wizard steps in order

3. **DYNAMIC FIELDS** (fields that appear based on previous answers):
   - Fill fields in order from top to bottom
   - Wait for new fields to appear after each selection
   - Re-scan the form after each major action
   - Fill newly appeared fields before proceeding

4. **VALIDATION ERRORS**:
   - Read error message carefully
   - Fix the specific field mentioned
   - Try alternative formats (dates, phone numbers, etc.)
   - If error persists, try closest alternative value

5. **REQUIRED FIELDS YOU DON'T HAVE DATA FOR**:
   - Use reasonable defaults based on context
   - For text fields: Use "Not Applicable" or "N/A"
   - For dropdowns: Select "Other" or "Prefer not to say"
   - For numbers: Use 0 or minimum value
   - Document what you filled for user review

6. **TECHNICAL ISSUES**:
   - Page not loading: Wait 10 seconds, DO NOT refresh unless absolutely necessary
   - Button not clickable: Try clicking different areas, wait for page to fully load
   - Dropdown not opening: Try multiple opening methods
   - Form not submitting: Check for hidden errors, scroll to top
   - **CRITICAL**: NEVER refresh page during application - this will lose all progress

7. **SCROLL-TO-FORM SPECIFIC ISSUES**:
   - **Can't find form after clicking Apply**: Scroll down the page, form might be below viewport
   - **Form appears but is cut off**: Scroll down more to see all fields
   - **Accidentally scrolled back to job description**: Scroll down again to form section
   - **Submit button not visible**: Scroll to very bottom of page
   - **Form fields mixed with job description**: Only fill fields in the form section (below job description)
   - **Apply button clicked but nothing happened**: Check if form appeared below, scroll down to verify
   - **Page seems stuck after clicking Apply**: Wait 3-5 seconds for scroll animation, then scroll down manually if needed

**CRITICAL RULES FOR ADAPTATION**:
- ALWAYS prioritize completing the application over perfect accuracy
- NEVER leave required fields blank
- ALWAYS use reasonable defaults when data is missing
- NEVER terminate unless absolutely impossible to proceed
- ALWAYS report unusual situations in final summary

╔═══════════════════════════════════════════════════════════════════════════════╗
║                    FINAL INSTRUCTIONS                                         ║
╚═══════════════════════════════════════════════════════════════════════════════╝

**YOUR MISSION**: Complete this job application from start to finish, handling ANY obstacle that appears.

**✅ SUCCESS MEANS**:
- Application is submitted successfully
- Confirmation message is received
- All required fields were filled
- All interruptions (cookies, CAPTCHA, OTP) were handled
- Resume was uploaded if required

**❌ FAILURE MEANS**:
- Giving up when encountering difficulties
- Skipping required fields
- Ignoring CAPTCHA or OTP requirements
- Not adapting to unexpected form layouts
- Terminating without exhausting all options

**REMEMBER - CRITICAL RULES:**
- **MAXIMIZE BROWSER WINDOW TO 100% WIDTH FIRST** - Do this before anything else
- **CLICK "APPLY" BUTTON ONLY ONCE** - After clicking it once in Stage 2, NEVER click it again
- **NEVER REFRESH THE PAGE** - This will lose all filled data and restart from beginning
- **NEVER CLICK BROWSER BACK BUTTON** - This will navigate away and lose all progress

**REMEMBER - OTP HANDLING:**
- **WAIT FOR OTP WHEN REQUESTED** - Stop all actions and wait 30-90 seconds for OTP to arrive
- **DO NOT SKIP OTP FIELDS** - Application will fail without proper OTP verification

**REMEMBER - GENERAL GUIDELINES:**
- Every website is different - adapt to what you see
- Read labels and instructions carefully
- Verify each action before moving to the next
- Handle interruptions immediately when they appear
- Use the data repository above to fill ANY field
- When in doubt, use reasonable defaults
- Complete the application no matter what

**REMEMBER - RESUME & COVER LETTER:**
- For Resume upload with "Attach/Dropbox/Enter manually" buttons → ALWAYS click "Attach"
- For Cover Letter: SKIP if optional (no *), only fill if REQUIRED (has *)
- For Cover Letter with "Attach/Dropbox/Enter manually" buttons → Click "Enter manually" ONLY if required
- Keep cover letters SHORT (2 sentences max) to save steps

**REMEMBER - SCROLL-TO-FORM PAGES:**
- After clicking Apply, wait for scroll animation, then verify form is visible below job description
- SCROLL DOWN if you can't see the form after clicking Apply - it's likely below the current viewport
- DON'T CONFUSE job description text with application form fields - form is always at the bottom
- IGNORE "APPLY" BUTTON if you see it while filling the form - you already clicked it, don't click again
- ONLY CLICK SUBMIT BUTTON at the very end after filling all fields - not "Apply" button

**🚨 CRITICAL: PREVENT PAGE REFRESH**
1. Click "Apply" button ONLY ONCE in Stage 2
2. After clicking "Apply", you are IN the application process
3. DO NOT click "Apply" button again while filling the form
4. DO NOT click browser refresh button
5. DO NOT click browser back button
6. DO NOT click job title or company name links
7. ONLY interact with form fields (input boxes, dropdowns, checkboxes)
8. ONLY click "Submit" or "Submit Application" button at the very end
9. If you see "Apply" button while filling form, IGNORE IT - it's part of job description
10. If page refreshes accidentally, you will need to start over - avoid this at all costs

**NOW BEGIN**: Start with STAGE 0 (Page Load & Initial Checks) - FIRST maximize browser window to 100% width, THEN proceed through each stage systematically.

GOOD LUCK!
"""
        return prompt

