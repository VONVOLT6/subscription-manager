# SubTrack — Subscription Management System

Track what you're subscribed to, what it costs per month, and what renews next.
Flask, MySQL, and server-rendered HTML — no JavaScript framework.

Built for a DBMS lab, then hardened: CSRF protection, input validation, a
one-command setup, and 288 tests.

---

## Run it

Two ways. Both end with the app on <http://localhost:5000>.

### With Docker (nothing else to install)

```bash
cp .env.example .env
python manage.py new-secret
docker compose up -d
pip install -r requirements.txt
python manage.py init-db
python app.py
```

### With a MySQL you already have

Put your credentials in `.env` (port `3306` rather than the `3307` the compose
file uses), then:

```bash
pip install -r requirements.txt
python manage.py init-db
python app.py
```

That gives an empty app with the five categories in place. Create an account
and a short tour shows you around on the first visit.

**Demo data is optional.** `python manage.py seed` adds seven sample accounts
with subscriptions (sign in as `student@example.com` / `password123`), which is
handy for a demonstration and nothing else; `init-db --seed` does both steps.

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
| `python manage.py init-db [--seed]` | Create the database, tables and categories |
| `python manage.py seed` | Load the optional demo accounts |
| `python manage.py new-secret` | Generate a `SECRET_KEY` into `.env` |
| `python manage.py reset-db` | Drop and rebuild (asks first) |

---

## What it does

- **Dashboard** — what you spend a month and a year, how much renews in the
  next seven days and what, the average subscription, where the money goes by
  category, and what you added last. A new account gets a welcome with both
  ways to start instead of a page of zeros.
- **Subscriptions** — add, edit, delete, and filter by name, category and
  status at once. Filters live in the URL, so a filtered view is bookmarkable.
- **Scan a screenshot** — upload a picture of a billing page, a payment email
  or a bank message, and it reads the service, price, billing period and
  renewal date out of it with Tesseract OCR. An annual price is converted to a
  monthly one. Nothing is saved automatically: you get the add form filled in,
  with each reading marked certain, likely or a guess, and the text it read
  shown underneath. See [Screenshot scanning](#screenshot-scanning).
- **Scan several at once** — up to twenty screenshots in one upload, reviewed
  as a list with a row per image, and saved together. See
  [Several screenshots at once](#several-screenshots-at-once).
- **Analytics** — spend by category, status breakdown, and a six-month renewal
  trend.
- **Renewal state** — overdue, due soon, or on track, computed from today.
- **A first-run tour** — a new account's first visit dims the screen and
  lights up each part of the app in turn (Scan, Add, Subscriptions, Analytics,
  the theme switch, Help) with a line on what it does. Tap the circle or press
  Next. It opens by itself once per account, recorded in the database, and
  Help can replay it.
- **Built-in help** — every feature and every failure mode explained inside the
  app, at `/help`. It is reachable signed out, because someone who cannot sign
  in is exactly who needs it.
- **`/healthz`** — JSON health check reporting on the database too, since a web
  server that answers while its database is unreachable is not healthy.

---

## The database

Five tables, third normal form.

```
users ──< subscriptions >── categories
    │          │    │
    │          │    └──< payments
    └──< scan_imports ───┘
```

- `users` — credentials, with a unique constraint on both username and email.
- `categories` — reference data, `ON DELETE RESTRICT` so a category in use
  cannot be removed out from under a subscription.
- `subscriptions` — the main entity. `ON DELETE CASCADE` from `users`, a
  `CHECK (monthly_cost >= 0)`, and an `ENUM` on payment status.
- `payments` — history per subscription, cascading from it.
- `scan_imports` — one row per screenshot scanned, whether or not it became a
  subscription. `ON DELETE SET NULL` on the subscription rather than `CASCADE`:
  deleting a subscription should not erase the record of where its numbers came
  from. It keeps the detected values and a SHA-256 of the image, and
  deliberately neither the image nor the OCR text — a billing screenshot
  carries card digits, addresses and email addresses the application has no
  need for once the fields are read.

`users.tour_completed_at` records when an account finished or skipped the
first-run tour; it stays NULL until then.

A database created before these existed needs the migrations in
`sql/migrations/`: `001_add_scan_imports.sql`, then
`002_add_tour_completed_at.sql`. Both are safe to run twice, and `manage.py
doctor` names whichever is missing.

Plus three indexes on the foreign keys and the renewal date, and two views
(`view_user_monthly_spending`, `view_upcoming_renewals`) that encapsulate the
aggregate queries the dashboard needs.

`sql/sample_queries.sql` holds the JOIN, GROUP BY and aggregate queries the lab
asked to demonstrate, runnable on their own.

---

## Screenshot scanning

Typing a subscription in by hand takes about thirty seconds, most of it copying
two numbers off a billing page. That is the kind of work a computer should do.

### Setting it up

Tesseract is a separate program, not a Python package, so `pip install` on its
own is not enough:

```bash
winget install UB-Mannheim.TesseractOCR
```

```bash
brew install tesseract
```

```bash
sudo apt install tesseract-ocr
```

The app looks for it on `PATH` and in the usual install locations. The Windows
installer does not add itself to `PATH`, so if yours ended up somewhere
unusual, point `TESSERACT_CMD` in `.env` at the full path of `tesseract.exe`.

**Nothing else breaks without it.** The scan page says what to install and
links to the manual form, `/healthz` reports OCR separately from the database
and still returns 200, and `manage.py doctor` warns rather than fails. This is
one optional feature, not a dependency of the application.

### What it reads

**A field is filled in only when its value is in the picture.** Anything the
picture does not show is left empty for you, rather than filled with a
sensible-looking default that reads as though the scan found it.

| Field | How |
|---|---|
| Service | Only when one of about 35 known services is named in the picture, Indian ones included (JioHotstar, SonyLIV, JioSaavn). An unrecognised name is left for you to type, never guessed from the layout. |
| Category | Never filled. A screenshot does not state one, so the form shows "Choose a category". |
| Price | A currency symbol beside a number, in either order. Otherwise, at lower confidence, a number written with its period (`119/month`, which is how a misread `₹` arrives) or next to the words "amount" or "total", and you are told no currency was read. A number that is part of a date is never taken for a price: "renews on 3 January" once produced a price of 3. |
| Billing period | Only when the picture says how often — monthly, quarterly, half-yearly, yearly or weekly. An annual price is divided into a monthly one, because that is what the table stores. With no period shown, the price goes in exactly as printed and you are told it may not be monthly. |
| Renewal date | Only a date the picture labels as the next charge: "next billing date", "renews on", "due on", "expires". A past payment or an unlabelled date is named in a warning instead of being filled in. Nine formats, from `15 December 2026` to `15.12.26`. |
| Status | Only when the screenshot says so, such as a cancellation or a failed payment. Otherwise the form shows "Choose a status". |

### Why it never saves on its own

OCR gets a digit wrong often enough that an automatic insert would quietly
corrupt a spending record, and a wrong number that looks deliberate is worse
than an empty field. So scanning can only ever produce a filled-in form.
`tests/test_scan_routes.py` asserts that no row reaches `subscriptions` or
`payments` while a scan runs.

Three judgements the parser has to make, each of which would be a silent bug if
it simply guessed:

- **Which date.** A billing page shows when you joined, when you last paid and
  when you next pay. Only a date the picture itself labels as the next charge
  is filled in — never one picked by position, never a "last payment" date,
  and never an unlabelled one, which could as easily be a charge already made.
  Get this wrong and every import lands a renewal date in the past.
- **Day first or month first.** `03/04/2026` is 3 April read day-first and
  4 March read month-first. It is read day-first, which is right for India and
  most non-US billing pages, but the confidence drops and the review screen
  calls it a guess.
- **Which currency.** `monthly_cost` has no currency column and every template
  prints `Rs.`, so `$2.99` saved as it stands would silently become ₹2.99.
  A non-rupee amount is flagged and left for you to convert.

### Several screenshots at once

Someone setting the app up has every subscription to enter, so the scan page
takes up to twenty images in one upload. Before anything is sent, the page
shows each one as a thumbnail that can be removed, and checks the count and
sizes. The images are read in parallel (Tesseract runs as a separate process
per image, so this is real parallelism; twenty take a few seconds) and shown as
a review list, one row per screenshot. A coloured line under each field shows
how sure the reading was, and "What was read" opens the evidence. The rules are
the single scan's, row by row. Category and status are left on "Choose"; a
toolbar fills either into every ticked row that is still empty, so twenty rows
are not forty dropdowns. Nothing is saved until you save.

- **All or nothing.** Every ticked row is validated, and if any has a problem,
  nothing is saved and that row is marked. Saving the good rows and sending
  back the bad one would turn "fix it and press save again" into duplicates of
  everything that had already gone in.
- **One bad file does not sink the batch.** A file that is not an image, or an
  image with nothing recognisable in it, is listed under "Not imported" with
  the reason, and the rest carry on.
- **Repeats are caught.** The same image twice in one batch starts unticked the
  second time, and an image saved in an earlier import is flagged.
- **Still nothing stored.** If saving fails validation the page has to be shown
  again, but the image and OCR text are long gone by then. So each row carries
  what the scan found as a small hidden field in the form itself. It is display
  only: what gets saved always comes from the editable inputs, so a tampered
  payload can change what its own page shows and nothing else.

`tests/test_batch.py` covers this, including three bugs deliberately put back
into the code to check the tests catch them: a partial save, a scan link not
scoped to its user, and a repeated image left ticked.

### Accuracy, honestly

Dark mode mattered more than anything else here. Tesseract is trained on dark
text on a light page and most phone apps are the opposite, so a dark screenshot
is inverted before being read. Small images are enlarged, and the EXIF rotation
is applied — a phone photo is usually stored sideways with a tag saying so, and
Tesseract ignores the tag.

There is no binarisation and no de-skewing. Both help with photographs of paper
and hurt on screenshots, which are already sharp, and screenshots are what this
feature is mostly given.

A screenshot of a billing page reads reliably. A photograph of a screen, at an
angle, in poor light, often does not — which is why the text it read is always
shown. A bad scan should be obvious, not mysterious.

### Upload safety

A file upload is the largest attack surface this app has, so the checks sit in
one module, `subscription_app/uploads.py`, that a view cannot forget to call:

- **Content, not the file name.** The bytes are decoded by Pillow, so a `.png`
  holding a shell script is refused. A file name is attacker-controlled text
  and decides nothing.
- **Pixel count before the decode.** A 2 KB PNG can declare 50,000 x 50,000
  pixels and cost gigabytes to decompress. The declared size is checked before
  anything is allocated, and a test replaces `Image.load` with a tripwire so
  that ordering cannot regress.
- **Nothing written to disk.** The image is decoded in memory, read and
  dropped. There is no upload directory to secure, to serve by accident, or to
  fill up.
- **The raised body limit applies to one route.** `MAX_CONTENT_LENGTH` is
  app-wide, and set to 50 MB for a batch of screenshots (each one still held to
  10 MB), so a `before_request` hook holds every other endpoint to 1 MB.
  Without it, every form in the application would accept a 50 MB POST.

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

213 tests, no MySQL needed — the database module is faked, so the real views,
validators, templates and CSRF handling are all exercised while only the driver
is stubbed. The OCR tests are the one exception: they render text into an
image, push it through Tesseract and parse what comes back, so something
actually proves the engine works rather than only the code around it. They skip
themselves when Tesseract is absent, and CI installs it so that they do not.

The suite is weighted towards the things that actually go wrong: every
CSRF path, that a forged delete does nothing, that a filter cannot smuggle SQL
in, that a rejected form does not discard what was typed, that an empty account
renders, and that a database outage produces a runnable command rather than a
traceback.

Real bugs found by writing the tests, all fixed. A `NULL` renewal date turned
a validation error into a 500. The `add_subscription` failure path had never
been exercised at all. `/ year` written with a space matched no billing period,
so annual prices went in unconverted and twelve times too high. An assumed
status of "Active" counted as a detected field, which left the "nothing
readable in this image" path unreachable. And the service-name fallback would
offer OCR punctuation noise as a service name.

---

## Design

Light by default, with a matching dark theme that follows the device setting
until you pick one with the button at the top (remembered per browser). Trust
blue for actions, green for money, amber and red only where something needs
attention. Every colour is a CSS token, so the dark theme is one block of
overrides rather than a second stylesheet.

- **Money in rupees, written the Indian way:** ₹1,23,456, in tabular figures so
  amounts in a column line up. Nothing is rounded to the rupee: ₹1,675.60
  stays ₹1,675.60, and a figure the app works out (an average) is given to the
  paisa. Amounts stay `Decimal` from MySQL to the page, never `float`.
- **Charts are HTML and CSS, not `<canvas>`:** they follow the theme, stay
  sharp at any zoom, never overlap their own labels, and a screen reader reads
  them as the lists they are.
- **A top bar on a computer, a tab bar on a phone,** with Scan in the middle.
- **No icon font, web font or CDN.** Icons are inline SVG; the app works with
  no internet connection at all.
- **Everything works without JavaScript.** Scripts add the theme switch,
  thumbnails, live counts and bulk fill; forms and validation never depend on
  them.

## Layout

```
app.py                     entry point
manage.py                  setup CLI: doctor, init-db, seed, new-secret
docker-compose.yml         MySQL 8.4, health-checked
sql/
├── schema.sql             tables, constraints, indexes, views
├── seed.sql               optional demo accounts
├── migrations/            for databases made by an older schema.sql
└── sample_queries.sql     the JOIN/GROUP BY/aggregate queries
subscription_app/
├── __init__.py            app factory, config, error handlers
├── db.py                  connections, context manager, error translation
├── security.py            CSRF
├── validators.py          form rules, testable in isolation
├── helpers.py             login_required, rupees, badge colours, dates
├── batch.py               scanning many screenshots: pure, tested helpers
├── routes.py              views
├── templates/             pages, plus _icons.html (inline SVG icons and badges)
└── static/                one stylesheet and one script, no build step
tests/                     288 tests
```

---

## Licence

MIT — see [LICENSE](LICENSE).
