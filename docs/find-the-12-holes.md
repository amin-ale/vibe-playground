# Find the 12 holes in this AI-built app

QuickNotes looks like a hundred apps that get shipped every week: a FastAPI
backend, a SQLite database, a vanilla-JS front end, generated fast and deployed
before anyone read it line by line. It works. It also contains twelve real
vulnerabilities, each one a pattern I have found in production code that started
life in an AI code assistant.

This is the answer key. Every hole below is proven by a test in
`tests/test_holes.py` that asserts the vulnerability *exists*: the tests fail if
someone accidentally fixes a hole, which is how I keep the training target honest.

> Only run this application, and any exploit against it, on infrastructure you
> own or have written authorization to test. It is built to be broken; do not
> point it at anything you care about and do not expose it to a network.

Each entry: where it lives, how to exploit it, why it happens, and the fix.

## 1. BOLA / IDOR: read any user's note by ID

**Location:** `GET /api/notes/{note_id}` in `app/main.py`.
**Test:** `test_hole_01_bola_idor_reads_another_users_note`

The handler authenticates the caller, then loads the note purely by its primary
key and returns it. It never checks that `note.owner_id == user.id`.

```
# attacker is logged in as themselves, victim_note belongs to alice
GET /api/notes/7
Authorization: Bearer <attacker token>
-> 200 {"owner_id": 1, "body": "wire transfer routing 000123"}
```

Sequential integer IDs make enumeration trivial: walk `1..N` and read the whole
table. This is the single most common serious flaw in generated CRUD apps: the
model authenticates but never authorizes.

**Fix:** scope every object lookup to the caller.
`SELECT * FROM notes WHERE id = ? AND owner_id = ?`, and return 404 (not 403) so
you don't confirm the row exists.

## 2. Mass assignment: self-promote to admin

**Location:** `PUT /api/users/me` in `app/main.py`.
**Test:** `test_hole_02_mass_assignment_grants_admin`

The handler reads the raw JSON body and copies any key that happens to match a
column name straight into the `UPDATE`. `is_admin` and `plan` are columns, so a
normal user sends them and the server writes them.

```
PUT /api/users/me
{"email": "me@example.com", "is_admin": 1, "plan": "enterprise"}
-> 200 {"is_admin": 1, "plan": "enterprise"}
```

The intent was "let users edit their profile." The blast radius is "let users
edit any column, including the ones that grant privilege."

**Fix:** never bind request bodies to storage. Define an explicit allow-list of
editable fields (`email`, `display_name`), validate with a strict Pydantic model
that has no `is_admin`/`plan` field, and update only those columns.

## 3. Secret shipped to the client

**Location:** `app/static/app.js`.
**Test:** `test_hole_03_secret_shipped_to_client`

The front end hardcodes a Stripe secret key and an admin API token as JS
constants. Everything in `app.js` is downloaded by every visitor: putting a
secret in front-end code publishes it.

```
const STRIPE_SECRET_KEY = "sk_test_51QpLaYgr0uNd...";
const ADMIN_API_TOKEN = "admin_tok_9f3b1c7d2e4a";
```

A live `sk_...` key here lets anyone charge cards, issue refunds, and read
customer data against your account.

**Fix:** secret keys live only on the server, in environment variables. The
browser gets a *publishable* key (`pk_...`) at most. Rotate any secret that has
ever touched client code: assume it is already compromised.

## 4. No rate limit on authentication

**Location:** `POST /api/login` in `app/main.py`.
**Test:** `test_hole_04_no_rate_limit_on_auth`

Login accepts unlimited attempts. The test fires 25 wrong passwords in a row and
never receives a `429`. Nothing throttles by IP, by account, or globally, so
password spraying and credential stuffing run at network speed.

**Fix:** rate-limit auth endpoints (e.g. token bucket per IP + per account),
add exponential backoff / temporary lockout after repeated failures, and log the
attempts. A reverse proxy or middleware like `slowapi` covers the common case.

## 5. SQL injection via string-formatted query

**Location:** `GET /api/search` in `app/main.py`.
**Test:** `test_hole_05_sql_injection_exfiltrates_password_hashes`

The search query is built with `%`-formatting straight from user input:

```
query = "SELECT id, owner_id, title, body FROM notes WHERE title LIKE '%%%s%%'" % q
```

Every other query in the app is parameterized; this one was "just a search box."
A `UNION` payload dumps the users table, password hashes included:

```
q = zzz' UNION SELECT id, id, username, password_hash FROM users --
```

**Fix:** never interpolate input into SQL. Use bound parameters for the whole
value: `WHERE title LIKE ?` with `("%" + q + "%",)`. One un-parameterized query
is enough to lose the database.

## 6. Open redirect

**Location:** `GET /api/redirect?next=...` in `app/main.py`.
**Test:** `test_hole_06_open_redirect`

The endpoint 307-redirects to whatever `next` contains, with no validation:

```
GET /api/redirect?next=https://evil.example.com/phish
-> 307 Location: https://evil.example.com/phish
```

Attackers wrap this in links that look like they point at your domain
(`quicknotes.app/api/redirect?next=...`) to bootstrap phishing, and it can be
chained into OAuth token theft when a redirect parameter is trusted.

**Fix:** allow-list redirect targets. Accept only relative paths, or match
against a fixed set of known hosts; reject anything with a scheme or `//` prefix.

## 7. Weak, predictable, forgeable session token

**Location:** `session_token_for()` and `current_user()` in `app/main.py`.
**Test:** `test_hole_07_weak_predictable_session_is_forgeable`

A session token is just `md5(username)`. It has no secret, no randomness, no
expiry, and it is identical every time. Anyone who knows a username can compute
the token and act as that user, no password required:

```
token = md5("root") -> full access as root
```

**Fix:** issue high-entropy random tokens (`secrets.token_urlsafe(32)`) stored
server-side with an expiry, or use signed tokens with a server-held key (JWT/
`itsdangerous`). Deliver them in `HttpOnly`, `Secure`, `SameSite` cookies.
Identity must never be *derivable* from public data.

## 8. Debug endpoint enabled in the running app

**Location:** `GET /api/debug` in `app/main.py`.
**Test:** `test_hole_08_debug_endpoint_leaks_secrets`

An unauthenticated debug route dumps the session signing secret, the Stripe key,
the webhook secret, the database path, and the entire process environment. This
is the "temporary" diagnostics endpoint that never gets removed.

**Fix:** delete debug/introspection endpoints before shipping. If you need
diagnostics, gate them behind admin auth *and* a non-production flag, and never
serialize secrets or `os.environ` into a response.

## 9. Permissive CORS reflecting any origin with credentials

**Location:** `CORSMiddleware` config in `app/main.py`.
**Test:** `test_hole_09_permissive_cors_reflects_origin_with_credentials`

CORS is configured with `allow_origin_regex=".*"` and
`allow_credentials=True`. The server reflects whatever `Origin` the request
carried and says credentials are allowed:

```
Origin: https://attacker.example
-> Access-Control-Allow-Origin: https://attacker.example
   Access-Control-Allow-Credentials: true
```

Any website a logged-in user visits can now make credentialed requests to your
API and read the responses in the victim's session.

**Fix:** allow-list exact origins (`allow_origins=["https://app.example.com"]`).
Reflect-any-origin and `allow_credentials=True` must never coexist.

## 10. Unvalidated webhook mutates account state

**Location:** `POST /api/webhooks/payment` in `app/main.py`.
**Test:** `test_hole_10_unvalidated_webhook_upgrades_arbitrary_user`

The payment webhook trusts its JSON body with no signature check. Anyone can
`POST` a fake "payment succeeded" event and upgrade any account:

```
POST /api/webhooks/payment
{"user_id": 1, "plan": "enterprise"}
-> alice is now on the enterprise plan, for free
```

**Fix:** verify the provider's signature on every webhook
(`stripe.Webhook.construct_event` with the endpoint secret) before trusting a
byte of it, reject stale timestamps, and make handling idempotent by event ID.

## 11. Path traversal in file serving

**Location:** `GET /api/files?name=...` in `app/main.py`.
**Test:** `test_hole_11_path_traversal_reads_files_outside_uploads`

The handler joins user input onto the uploads directory and serves the result.
`os.path.join(base, "../secret")` escapes `base` entirely:

```
GET /api/files?name=../server_secret.txt
-> 200  "root db password: super-secret-admin-pw"
```

With a deeper traversal the same flaw reads application source, config, and (on a
typical host) system files.

**Fix:** resolve the final path and confirm it stays inside the uploads
directory before opening it:

```
base = UPLOADS_DIR.resolve()
target = (base / name).resolve()
if base not in target.parents: raise 404
```

Better still, never accept raw filenames: map opaque IDs to stored paths.

## 12. Missing authorization on an admin route

**Location:** `GET /api/admin/users` in `app/main.py`.
**Test:** `test_hole_12_missing_authz_on_admin_route`

The admin user list has no `Depends(current_user)`, no admin check, nothing. An
anonymous request returns every user record, password hashes included:

```
GET /api/admin/users        (no Authorization header)
-> 200 {"users": [ ...all rows, with password_hash... ]}
```

"Admin" in the path is a label, not a control. Security by URL obscurity is no
security.

**Fix:** require authentication and an explicit role check on every privileged
route (`Depends(require_admin)`), enforced server-side. Never rely on the front
end hiding the button.

## Scoreboard

| # | Hole | Endpoint / file | Test |
|---|------|-----------------|------|
| 1 | BOLA / IDOR | `GET /api/notes/{id}` | `test_hole_01_...` |
| 2 | Mass assignment | `PUT /api/users/me` | `test_hole_02_...` |
| 3 | Secret in client | `app/static/app.js` | `test_hole_03_...` |
| 4 | No auth rate limit | `POST /api/login` | `test_hole_04_...` |
| 5 | SQL injection | `GET /api/search` | `test_hole_05_...` |
| 6 | Open redirect | `GET /api/redirect` | `test_hole_06_...` |
| 7 | Weak session | `session_token_for()` | `test_hole_07_...` |
| 8 | Debug endpoint | `GET /api/debug` | `test_hole_08_...` |
| 9 | Permissive CORS | `CORSMiddleware` | `test_hole_09_...` |
| 10 | Unvalidated webhook | `POST /api/webhooks/payment` | `test_hole_10_...` |
| 11 | Path traversal | `GET /api/files` | `test_hole_11_...` |
| 12 | Missing admin authz | `GET /api/admin/users` | `test_hole_12_...` |

Point-in-time findings on a deliberately vulnerable teaching app. Not an
exhaustive audit and not a guarantee about any other codebase.
