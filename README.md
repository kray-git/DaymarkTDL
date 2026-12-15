# Daymark · Intuitive thoughtful task planning

A polished, responsive task planner built with plain HTML/CSS/JavaScript, Firebase Authentication, a Flask API, and Cloud Firestore. The static UI lives in `public/`; Vercel serves it as static assets while `app.py` is deployed as a Python Function. There is no frontend build step.

## What’s implemented

- Email/password sign-up and sign-in, email verification, password reset, and Google sign-in through Firebase Auth.
- Private, user-created lists with create, rename, and confirmed delete (deleting a list also deletes its tasks). New accounts start with no lists; each account can create up to 25.
- Tasks can be simple unscheduled to-dos by default, or use the optional “Add a time window” toggle with calendar/time inputs. Schedules can be added or removed while editing.
- Anytime, Upcoming, Due, Missed, and Completed groups. Schedule-based groups are derived from each task’s optional time window.
- Due and Anytime tasks can be started inline. Scheduled countdowns use the saved end timestamp, so they survive refreshes and sign-outs without a background timer.
- Notes appear only after Start. The API independently enforces that rule; saved notes remain attached to the task.
- Completing an unstarted scheduled task requires explicit confirmation in the UI, and the API also rejects it unless the caller sends `force: true`. Unscheduled to-dos complete in the classic one-click flow.
- Analytics and profile tabs, responsive navigation, empty states, and an interactive demo that saves to this browser only.
- Firebase ID-token verification on every private API route, verified-email enforcement, and all Firestore paths scoped to the verified user ID.

## Build sequence used

1. Set up the responsive visual system and UI shell first, including the mobile layout and account/verification screens.
2. Implement the task data rules and unit tests: group boundaries, schedule validation, countdown math, and analytics calculations.
3. Add local demo persistence so the complete UI can be explored without credentials.
4. Add Firebase Auth flows and the same-origin Flask API client.
5. Add Flask authorization, Firestore data operations, server-side ownership checks, and default-deny Firestore rules.
6. Verify tests, Python/JavaScript syntax, static routes, and the deployment/setup instructions.

## Run locally

Use Python 3.10+ and Node 18+ (for the JavaScript tests). Python dependencies are in `requirements.txt`.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

1. Copy `.env.example` to `.env` and fill in your Firebase project values. The web config is fetched at runtime from `/api/public-config`; local Flask loads these values from your shell environment (for example, `set -a && . ./.env && set +a`).
2. For live backend access, set `GOOGLE_APPLICATION_CREDENTIALS` to a Firebase Admin service-account JSON file outside this repository, and set `FIREBASE_PROJECT_ID`. Never commit or put that credential in `public/`.
3. Start the Flask app:

```bash
python -m flask --app app run --debug
```

Open `http://127.0.0.1:5000`. To explore the UI without Firebase, choose **Explore the interactive demo** (or open `http://127.0.0.1:5000/?demo=1` for a quick local preview). Demo data is stored in this browser’s local storage and is not sent to Firebase.

## Test and verify

```bash
npm test
python -m pytest -q tests/python
python -m compileall -q app.py backend tests/python
```

The current automated suite has 5 JavaScript tests and 19 Python tests. It covers task-group boundaries (including Anytime), optional/partial schedule validation, sorting/partitioning, date-time input conversion, countdown behavior, analytics, authentication and email verification gates, static/API health and public-config routes, per-account 25-list cap, standard completion for unscheduled items, and server-side note protection. The suite uses mocked Firebase token/Firestore data where appropriate; live Google sign-in, outgoing verification emails, and live Firestore writes require a configured Firebase project and are not simulated as successful.

## Firebase setup

1. Create a Firebase project and a Web app. Enable **Authentication → Email/Password** and **Google** sign-in. Add the deployed `*.vercel.app` domain to Firebase Auth’s authorized domains.
2. Create a Firestore database. `firestore.rules` deliberately denies all direct client reads/writes. The app uses the Admin SDK only from Flask; server libraries bypass Firestore rules, so each API route verifies the Firebase ID token, checks `email_verified`, and addresses data below `users/{uid}`.
3. The browser config is supplied through server environment variables and returned by `/api/public-config` at runtime. These Web SDK identifiers are public to app visitors by design, but staying out of the repository lets each fork configure its own Firebase project. Keep the Admin service-account JSON private. Email verification and password-reset messages use Firebase Auth’s built-in email delivery, so a third-party mail service is not needed for this first version.
4. Firestore is designed for the Spark free tier. The app does not require enabling billing, but usage must remain within Firebase’s current no-cost quotas. Avoid enabling paid-only backups or billing-based products without reviewing costs.

## Deploying on Vercel

1. Push this repository to a Git provider and import it into Vercel. Deploy from the repository root. Vercel serves files under `public/` as static assets and detects `app.py` as the Flask/Python Function entrypoint.

2. Add these Vercel environment variables for Production (and Preview if desired):
   - `FIREBASE_PROJECT_ID`: your Firebase project ID.
   - `FIREBASE_SERVICE_ACCOUNT_JSON`: the complete service-account JSON value, stored as a **sensitive server-side** variable.
   - `FIREBASE_WEB_API_KEY`: the API key from your Firebase Web app config.
   - `FIREBASE_AUTH_DOMAIN`: normally `<project-id>.firebaseapp.com`.
   - `FIREBASE_WEB_APP_ID`: the Web app's `appId`.
   The first two are used server-side. The three `FIREBASE_WEB_*`/auth-domain values plus project ID are returned by `/api/public-config` for Firebase Auth initialization; they are public values, never put the service account in this endpoint.
3. Deploy, then add the exact Vercel domain in Firebase Auth’s authorized domains.
4. Verify `/api/health`, sign up with an email, open the verification link, then confirm that lists/tasks appear after signing in. Test with two accounts to confirm isolation.


## Codebase

```text
app.py                         Vercel Flask entrypoint
backend/
  __init__.py                  Flask app and local static-file convenience
  auth.py                      Bearer-token verification + verified-email gate
  firebase_admin.py            Lazy, server-only Admin SDK setup
  routes/handlers.py            Public Firebase config plus lists, tasks, notes, analytics, profile API
  services/tasks_service.py    Schedule validation and task grouping rules
public/
  index.html                   Application markup and accessible dialogs
  css/styles.css               Responsive visual system and component styles
  js/app.js                    App state, views, and UI interactions
  js/auth.js                   Firebase browser Authentication
  js/api-client.js             ID-token authenticated requests
  js/domain.js                 Shared task/time formatting helpers
  js/demo-store.js             Browser-only demo persistence
  js/features/                 Analytics, notes, and task-group modules
  assets/mark.svg              Favicon
firestore.rules                Default-deny browser access
firebase.json                  Firebase CLI rules/emulator configuration
vercel.json                    Python Function settings
tests/                          JavaScript and Python unit tests
```