CHARALAMBIDES CHRISTIS LTD. - JOB OFFER GENERATOR WITH EMPLOYER APPROVAL

WINDOWS STARTUP
1. Extract this ZIP into a folder.
2. Open that folder in File Explorer.
3. Click the address bar, type cmd, and press Enter.
4. Run: py -m pip install -r requirements.txt
5. Run: py app.py
6. Open: http://127.0.0.1:5000
7. Keep the Command Prompt window open while using the website. Stop with Ctrl+C.

EMPLOYER REVIEW ACCOUNT - IMPORTANT
- On the first run, click "Set Up Employer Login".
- The company's genuinely authorized Director or HR representative must create this account personally, entering their own name, designation, username and a strong password (at least 12 characters).
- Do not create an employer reviewer account for a developer or anyone who has not been authorized by the company.
- After setup, the employer reviewer logs in using "Employer / HR Login" and reviews pending offers in the dashboard.
- The reviewer checks the details and clicks Approve Offer or Reject Offer. The app records the account name, designation, date/time and optional note.
- Only the logged-in reviewer account can approve or reject offers. Passwords are stored as password hashes.
- This is an internal workflow record. It does not independently verify a person's corporate authority, create a legal signature, issue a work permit, or replace company signing and statutory procedures. The employer must separately ensure that the account holder is authorized and complete any required signature/contract process.

DOCUMENT CLEANUP
- Salary amounts are stored and displayed in a consistent format (for example, €1,200 gross per month); duplicate “per month” wording is removed.
- The existing reviewer designation typo “HR MANAER” has been corrected to “HR MANAGER” in the included database. Existing offers and reference numbers are preserved.
- An editable authorization-letter draft is included in documents/Authorization_Letter_Web_Development_Recruitment.docx. The signature and company stamp area is intentionally left blank for the genuinely authorized company representative to complete.
- The company authorization letter supplied in documents/ authorizes CH JUNAID to generate and issue job offer letters and use the company's authorized stamp/signature process. The supplied signature and stamp artwork is included in the PDF after checkerboard background removal. The company must confirm these exact artwork files are the approved current versions before public issuance.

OFFER WORKFLOW
- Every newly generated offer is saved with ISSUED status and an issuance timestamp. The supplied authorization letter states that CH JUNAID is permitted to generate and issue offers on behalf of the company.
- The PDF displays a company-issued offer banner, QR reference verification, and the supplied authorized signature/stamp artwork. The QR verification page checks the matching application record only.
- After approval, the PDF displays the reviewer name, designation and Cyprus-local approval timestamp. The PDF explicitly states that reviewer approval is not a company signature, executed contract, work permit or immigration authorization. Required company signatures, final contract terms and statutory approvals must still be completed.
- Rejected offers remain in the database with their rejection decision and reviewer note.
- QR code contains only candidate name, offer date, passport number and reference number. The green tick is a visual indication only, not government or employer verification.

DATABASE
- job_offers.db stores offers, references, reviewer accounts and approval history fields.
- Keep a backup of job_offers.db before replacing application files or updating the app. Do not delete this database if you want to preserve existing records and reference numbers.
- Existing offers are migrated to PENDING when the new workflow columns are first added. Review old records before issuing anything.

SECURITY / DEPLOYMENT
- This starter app is configured for local use at 127.0.0.1. Do not expose it to the public internet as-is.
- Before public deployment, configure a stable random CHARALAMBIDES_SECRET_KEY environment variable, HTTPS, server access controls, backups, rate limiting and a production WSGI server. Restrict access to authorized employer staff only.
- The first-time setup page is available only while no reviewer account exists. Protect the machine and let only the authorized employer representative perform setup.

DEPENDENCIES
Flask>=3.0,<4.0
reportlab>=4.0,<5.0


RECENT CORRECTIONS
- Start date is optional and is no longer defaulted to the offer date. If left blank, the offer states that employment may begin only after required Cyprus permissions are granted and the date is agreed in writing.
- New reviewer timestamps use Europe/Nicosia local time; historical Pacific timestamps in the included database were converted to Cyprus local time.
- Missing accommodation, benefits and travel-ticket details are explicitly marked NOT PROVIDED / NOT CONFIRMED and must be completed by the employer before signing.
- A blank company signature/stamp area is retained for the genuinely authorized signatory. No signature or official stamp has been fabricated.
- Existing records with no verified start date have had the same-day joining date cleared rather than replaced with an invented date.

PDF LANGUAGE AND TIME ZONE
The generated employment offer PDF and website interface are in English. Cyprus-local timestamps are generated with the IANA time zone Europe/Nicosia and printed in the footer. Greek-capable DejaVu Sans fonts are bundled in static/.

PUBLIC OFFER VERIFICATION QR
----------------------------
The PDF QR now opens /verify/<reference-number> and the page displays only the
reference number, issue date, recorded application status, and Cyprus timestamp.
It does not expose passport numbers or other candidate personal details.

IMPORTANT: Before deploying this app on a public HTTPS server, set the
CHARALAMBIDES_PUBLIC_URL environment variable to the exact public base URL,
for example:
  Windows PowerShell: $env:CHARALAMBIDES_PUBLIC_URL = "https://your-real-domain.example"
  Linux/macOS: export CHARALAMBIDES_PUBLIC_URL="https://your-real-domain.example"
The example domain above is a placeholder. Do not use it as a real address.
If the app is run locally without this setting, QR links point to localhost and
will only work on the same computer. A public verification service requires a
real domain, HTTPS, hosting, and an employer-controlled database.

The verification page confirms only that a matching record exists in this
application's database. It does NOT independently verify the company, its
registration, signatory identity, signature/stamp authenticity, signed contract,
or Cyprus immigration/work authorization. Verify those independently.


RENDER DEPLOYMENT
-----------------
See RENDER_DEPLOYMENT_URDU.txt. Use the included render.yaml Blueprint with a persistent disk. The GitHub repository must be private because the bundled SQLite database contains personal records.
