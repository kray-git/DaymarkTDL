# Daymark · Intuitive Thoughtful Task Planning

A polished, responsive task planner built with plain HTML/CSS/JavaScript, Firebase Authentication, a Flask API, and Cloud Firestore. The static UI lives in `public/`; Vercel serves it as static assets while `app.py` is deployed as a Python Function. There is no frontend build step.

## What’s implemented

- Email/password sign-up and sign-in, email verification, password reset, and Google sign-in through Firebase Auth.
- Private, user-created lists with create, rename, and confirmed delete (deleting a list also deletes its tasks). New accounts start with no lists; each account can create up to 25.
- Lists are optional: a task can be created, edited, and completed with no list at all, and it then shows under the “No list” filter instead of a list tag. The API accepts a missing, blank, or `null` `listId` and stores `null`.
- Tasks can be simple unscheduled to-dos by default, or use the optional “Add a time window” toggle with calendar/time inputs. Schedules can be added or removed while editing.
- Anytime, Upcoming, Due, Missed, and Completed groups. Schedule-based groups are derived from each task’s optional time window.
- Due and Anytime tasks can be started inline. Scheduled countdowns use the saved end timestamp, so they survive refreshes and sign-outs without a background timer.
- Notes appear only after Start. The API independently enforces that rule; saved notes remain attached to the task.
- Completing an unstarted scheduled task requires explicit confirmation in the UI, and the API also rejects it unless the caller sends `force: true`. Unscheduled to-dos complete in the classic one-click flow.
- Analytics and profile tabs, responsive navigation, empty states, and an interactive demo that saves to this browser only.
- Firebase ID-token verification on every private API route, verified-email enforcement, and all Firestore paths scoped to the verified user ID.
- In-app sharing for user-created lists: owners invite an existing, email-verified Daymark account; recipients accept or decline invitations from Profile. No outbound invitation email is sent.
- Shared-list editors can create, edit, start, complete, reopen, and delete tasks in a shared list. List owners retain control of list rename/deletion, invitations, and membership.
- Sharing a list exposes its tasks and task notes to its members. Tasks without a list remain private to their creator. Each list has a combined maximum of 10 active members and pending invitations.

## Sharing lists

1. The owner opens the sharing control for one of their lists and enters the email address of an existing Daymark user. The target account must have verified its email.
2. The recipient signs in and accepts or declines the invitation from the Profile tab. Invitations are in-app only; this version does not send an email notification.
3. After acceptance, the shared list appears in the recipient’s workspace. The recipient can work with tasks and notes in that list. A member cannot rename or delete the owner’s list, manage its members, or move a shared task to another list.
4. The owner can revoke a pending invitation, remove a member, rename the list, or delete the list. A member can leave a shared list.

**Privacy note:** every task and note associated with a shared list is visible to its members. Unlisted tasks (tasks with no list) and tasks in other lists are not shared. Share only lists whose contents you intend to disclose. Membership and task access are checked by the Flask API; the browser does not access Firestore directly.

The sharing model preserves the existing `users/{uid}/lists` and `users/{uid}/tasks` paths. It adds owner-side membership/invitation records and recipient-side invitation/shared-list indexes; existing data does not need to be migrated. The API enforces access on every shared-list/task operation because the Firebase Admin SDK bypasses Firestore security rules. Firestore rules remain default-deny for direct browser access.

## Build sequence used

1. Set up the responsive visual system and UI shell first, including the mobile layout and account/verification screens.
2. Implement the task data rules and unit tests: group boundaries, schedule validation, countdown math, and analytics calculations.
3. Add local demo persistence so the complete UI can be explored without credentials.
4. Add Firebase Auth flows and the same-origin Flask API client.
5. Add Flask authorization, Firestore data operations, server-side ownership checks, and default-deny Firestore rules.
6. Add owner-managed list invitations, recipient acceptance, shared-list indexes, and server-enforced editor access.
7. Verify tests, Python/JavaScript syntax, static routes, sharing authorization, and the deployment/setup instructions.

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

The repository’s existing automated suite has several JavaScript tests and  Python tests to validate the implementations before deployment.

## Firebase setup

1. Create a Firebase project and a Web app. Enable **Authentication → Email/Password** and **Google** sign-in. Add the deployed `*.vercel.app` domain to Firebase Auth’s authorized domains.
2. Create a Firestore database. `firestore.rules` deliberately denies all direct client reads/writes. The app uses the Admin SDK only from Flask; server libraries bypass Firestore rules, so each API route verifies the Firebase ID token, checks `email_verified`, and enforces owner/member access to data below `users/{uid}`. No database rules change is needed for sharing.
3. The browser config is supplied through server environment variables and returned by `/api/public-config` at runtime. These Web SDK identifiers are public to app visitors by design, but staying out of the repository lets each fork configure its own Firebase project. Keep the Admin service-account JSON private. Email verification and password-reset messages use Firebase Auth’s built-in email delivery, so a third-party mail service is not needed for this first version.
4. Firestore is designed for the Spark free tier. The app does not require enabling billing, but usage must remain within Firebase’s current no-cost quotas. Avoid enabling paid-only backups or billing-based products without reviewing costs.

## Deploy to Vercel

1. Push this repository to a Git provider and import it into Vercel. Deploy from the repository root. Vercel serves files under `public/` as static assets and detects `app.py` as the Flask/Python Function entrypoint; no `public` rewrite or `app.static_folder` is configured.
2. Add these Vercel environment variables for Production (and Preview if desired):
   - `FIREBASE_PROJECT_ID`: your Firebase project ID.
   - `FIREBASE_SERVICE_ACCOUNT_JSON`: the complete service-account JSON value, stored as a **sensitive server-side** variable.
   - `FIREBASE_WEB_API_KEY`: the API key from your Firebase Web app config.
   - `FIREBASE_AUTH_DOMAIN`: normally `<project-id>.firebaseapp.com`.
   - `FIREBASE_WEB_APP_ID`: the Web app's `appId`.
   The first two are used server-side. The three `FIREBASE_WEB_*`/auth-domain values plus project ID are returned by `/api/public-config` for Firebase Auth initialization; they are public values, never put the service account in this endpoint.
3. Deploy, then add the exact Vercel domain in Firebase Auth’s authorized domains.
4. Verify `/api/health`, then `/api/health?deep=1` if anything looks off (see “Health checks” below). Sign up with an email, open the verification link, then confirm that lists/tasks appear after signing in. Test with two accounts to confirm isolation and the sharing flow: invite the second verified account, accept in Profile, then confirm that only the invited list and its tasks/notes are visible. Also test revoking membership.

## Codebase map

```text
app.py                         Vercel Flask entrypoint
backend/
  __init__.py                  Flask app and local static-file convenience
  auth.py                      Bearer-token verification + verified-email gate
  firebase_admin.py            Lazy, server-only Admin SDK setup
  routes/handlers.py            Firebase config, lists, tasks, sharing/invitations, notes, analytics, profile API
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


## Health checks

`/api/health` is public and always returns the service name plus whether the Admin SDK credentials loaded:

```json
{"ok": true, "service": "daymark-api", "firebaseAdmin": {"ready": true, "reason": "ready"}}
```

`/api/health?deep=1` additionally proves the credentials can actually *do* work, which is what token verification and Firestore writes need:

```json
{"ok": true, "service": "daymark-api",
 "firebaseAdmin": {"ready": true, "reason": "ready"},
 "firebaseAccess": {"admin": {"ready": true, "reason": "ready"},
                    "credential": {"ok": true}, "database": {"ok": true}}}
```

| `firebaseAccess.credential` | Meaning | Fix |
| --- | --- | --- |
| `{"ok": true}` | The private key signs, and Google accepts it. | Nothing to do. |
| `service-account-key-unreadable` | The `private_key` PEM is damaged, truncated, or missing its newlines. | Download a fresh key JSON and paste it again as one line. |
| `service-account-key-rejected` | Google refused the key (revoked, replaced, or wrong service account). | Create a new key for the `firebase-adminsdk` service account. |
| `google-unreachable` | The function could not reach Google from its network. | Retry; check regional/network restrictions. |

Failed API calls name their cause. A 401 carries a `reason` such as `token-expired`, `token-revoked`, `token-invalid`, `token-project-mismatch`, or `revocation-check-failed`; a 503 means the server itself is not connected to Firebase yet, with `reason` `service-account-key-rejected`, `service-account-json-missing`, `certificate-fetch-failed`, or `database-unreachable`. If Google’s revocation lookup is the only thing that fails, the request is still accepted (logged loudly) so the workspace keeps working.
