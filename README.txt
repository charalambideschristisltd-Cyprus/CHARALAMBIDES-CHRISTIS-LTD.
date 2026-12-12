CHARALAMBIDES CHRISTIS LTD. JOB OFFER APP

DATABASE OPTIONS
- Production: set DATABASE_URL to the Neon PostgreSQL connection string. The app creates/uses public.offers and public.admins.
- Local development: when DATABASE_URL is absent, the app uses the local SQLite file job_offers.db.
- Render Free does not need a Persistent Disk or DB_DIR when Neon is configured.

DEPLOYMENT
See RENDER_DEPLOYMENT_URDU.txt for the Neon + Render Free deployment steps.

DATA MIGRATION
The Neon production branch was initialized with empty offers and admins tables. Existing SQLite records are not automatically copied. Passport numbers, dates of birth, offer history, and account hashes must only be migrated with explicit authorization and a secure transfer.

SECURITY
Keep the GitHub repository private. Never commit DATABASE_URL or share it in chat. Protect access to offer records and verification data.
