# SubTrack — Subscription Management System

Track what you're subscribed to, what it costs per month, and what renews next.
Flask, MySQL, and server-rendered HTML — no JavaScript framework.

Built for a DBMS lab, then hardened: CSRF protection, input validation, a
one-command setup, and 90 tests.

---

## Run it

Two ways. Both end with the app on <http://localhost:5000>.

### With Docker (nothing else to install)

```bash
cp .env.example .env
python manage.py new-secret
docker compose up -d
pip install -r requirements.txt
python manage.py init-db --seed
python app.py
```

### With a MySQL you already have

Put your credentials in `.env` (port `3306` rather than the `3307` the compose
file uses), then:

```bash
pip install -r requirements.txt
python manage.py init-db --seed
python app.py
```

Sign in with the seeded account:

| Email | Password |
|---|---|
| `student@example.com` | `password123` |

**If anything goes wrong, run `python manage.py doctor`.** It checks the server,
the login, the database, the tables and the seed data in order, and tells you
which step failed and the exact command that fixes it. The app does the same
thing in the browser: a database that is down produces a page with the command
to run, not a stack trace.

---

## Setup commands

| Command | What it does |
|---|---|
| `python manage.py doctor` | Diagnose the setup, step by step |
| `python manage.py init-db [--seed]` | Create the database and tables |
| `python manage.py seed` | Load the demo data |
| `python manage.py new-secret` | Generate a `SECRET_KEY` into `.env` |
| `python manage.py reset-db` | Drop and rebuild (asks first) |

---

## What it does

- **Dashboard** — active count, monthly spend, yearly estimate, and anything
  renewing within seven days, plus spending by category.
- **Subscriptions** — add, edit, delete, and filter by name, category and
  status at once. Filters live in the URL, so a filtered view is bookmarkable.
- **Analytics** — spend by category, status breakdown, and a six-month renewal
  trend.
- **Renewal state** — overdue, due soon, or on track, computed from today.
- **Built-in help** — every feature and every failure mode explained inside the
  app, at `/help`. It is reachable signed out, because someone who cannot sign
  in is exactly who needs it.
- **`/healthz`** — JSON health check reporting on the database too, since a web
  server that answers while its database is unreachable is not healthy.

---

## The database

Four tables, third normal form.

```
users ──< subscriptions >── categories
              │
              └──< payments
```

- `users` — credentials, with a unique constraint on both username and email.
- `categories` — reference data, `ON DELETE RESTRICT` so a category in use
  cannot be removed out from under a subscription.
- `subscriptions` — the main entity. `ON DELETE CASCADE` from `users`, a
  `CHECK (monthly_cost >= 0)`, and an `ENUM` on payment status.
- `payments` — history per subscription, cascading from it.

Plus three indexes on the foreign keys and the renewal date, and two views
(`view_user_monthly_spending`, `view_upcoming_renewals`) that encapsulate the
aggregate queries the dashboard needs.

`sql/sample_queries.sql` holds the JOIN, GROUP BY and aggregate queries the lab
asked to demonstrate, runnable on their own.

---

## Security

The original passed the assignment, but would not have survived contact with a
real user. What changed:

| Issue | Fix |
|---|---|
| **No CSRF protection.** Any site could make a logged-in user's browser POST to `/subscriptions/1/delete` with a hidden form. | A per-session token on every state-changing form, enforced by a `before_request` hook — so protection is on by default and a new form cannot forget it. |
| **Logout was a GET.** An `<img src="/logout">` on any page would sign the user out. | POST only, with a token. |
| **Connections leaked on error.** Each view closed its connection on the last line, which was skipped whenever anything threw. MySQL's default limit is 151 connections. | A context manager that cannot be bypassed. |
| **No input validation.** A negative cost or a status outside the ENUM reached MySQL and came back as a 500. | A validation module, tested independently, that rejects bad input with a message beside the field — and keeps what the user typed. |
| **`except Exception` on register** reported "email already exists" for every possible failure, including ones that were nothing of the sort. | Catches `IntegrityError` only. |
| **Login revealed which emails had accounts** by giving different errors. | One message for both cases. |
| **No session hardening.** | `HttpOnly`, `SameSite=Lax`, `Secure` in production, plus `X-Frame-Options`, `X-Content-Type-Options` and `Referrer-Policy`. |
| **Session not rotated on login.** | `session.clear()` before the new session is populated. |
| `LIKE` **wildcards were not escaped**, so searching `100%` matched everything starting with `100`. | Escaped, with a test. |

Two things the original already did right, and which survived unchanged:
every query used bound parameters, and passwords were hashed with Werkzeug
rather than stored raw.

---

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

90 tests, no MySQL needed — the database module is faked, so the real views,
validators, templates and CSRF handling are all exercised while only the driver
is stubbed.

The suite is weighted towards the things that actually go wrong: every
CSRF path, that a forged delete does nothing, that a filter cannot smuggle SQL
in, that a rejected form does not discard what was typed, that an empty account
renders, and that a database outage produces a runnable command rather than a
traceback.

Two real bugs were found by writing them, both fixed:
a `NULL` renewal date turned a validation error into a 500, and the
`add_subscription` failure path had never been exercised at all.

---

## Layout

```
app.py                     entry point
manage.py                  setup CLI: doctor, init-db, seed, new-secret
docker-compose.yml         MySQL 8.4, health-checked
sql/
├── schema.sql             tables, constraints, indexes, views
├── seed.sql               demo data
└── sample_queries.sql     the JOIN/GROUP BY/aggregate queries
subscription_app/
├── __init__.py            app factory, config, error handlers
├── db.py                  connections, context manager, error translation
├── security.py            CSRF
├── validators.py          form rules, testable in isolation
├── helpers.py             login_required, date arithmetic
├── routes.py              views
├── templates/             including help.html and setup_required.html
└── static/
tests/                     90 tests
```

---

## Licence

MIT — see [LICENSE](LICENSE).
