"""Views.

The application is small enough for one blueprint. Each view does three
things: validate input, call the database module, render a template. No SQL is
built by string concatenation with user data anywhere — every value reaches
MySQL as a bound parameter.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pymysql
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from subscription_app import batch, ocr, security, uploads
from subscription_app.db import check_connection, execute, fetch_all, fetch_one, get_cursor
from subscription_app.extract import extract
from subscription_app.helpers import days_until, login_required, renewal_months
from subscription_app.validators import validate_registration, validate_subscription

main = Blueprint("main", __name__)


# --------------------------------------------------------------- queries


def get_categories() -> list[dict]:
    return fetch_all(
        "SELECT category_id, category_name FROM categories ORDER BY category_name"
    )


def get_analytics_data(user_id: int) -> dict:
    """Collect the chart data shared by the dashboard and analytics pages.

    All three queries run on one connection. Opening a connection per query,
    as the previous version did, meant a single dashboard render used four.
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT c.category_name, COALESCE(SUM(s.monthly_cost), 0) AS total
            FROM categories c
            LEFT JOIN subscriptions s
              ON c.category_id = s.category_id
             AND s.user_id = %s
             AND s.payment_status = 'Active'
            GROUP BY c.category_id, c.category_name
            ORDER BY total DESC
            """,
            (user_id,),
        )
        chart_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT payment_status, COUNT(*) AS total
            FROM subscriptions
            WHERE user_id = %s
            GROUP BY payment_status
            ORDER BY FIELD(payment_status, 'Active', 'Expired', 'Cancelled')
            """,
            (user_id,),
        )
        status_rows = cursor.fetchall()

        # The rest of this month and the next five: six calendar months.
        cursor.execute(
            """
            SELECT
                YEAR(renewal_date) AS year,
                MONTH(renewal_date) AS month,
                COALESCE(SUM(monthly_cost), 0) AS total
            FROM subscriptions
            WHERE user_id = %s
              AND renewal_date BETWEEN CURDATE()
                                   AND LAST_DAY(DATE_ADD(CURDATE(), INTERVAL 5 MONTH))
            GROUP BY YEAR(renewal_date), MONTH(renewal_date)
            ORDER BY YEAR(renewal_date), MONTH(renewal_date)
            """,
            (user_id,),
        )
        trend_rows = cursor.fetchall()

    trend = renewal_months(trend_rows, date.today())

    return {
        "chart_labels": [row["category_name"] for row in chart_rows],
        # Decimal, as MySQL returns it: a float would turn 1675.60 into
        # 1675.5999999999999 on the way to the page.
        "chart_values": [Decimal(str(row["total"])) for row in chart_rows],
        "status_labels": [row["payment_status"] for row in status_rows],
        "status_values": [int(row["total"]) for row in status_rows],
        "trend_labels": [label for label, _ in trend],
        "trend_values": [value for _, value in trend],
    }


# ------------------------------------------------------------------ auth


@main.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("main.login"))


@main.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        cleaned, errors = validate_registration(
            request.form.get("username", ""),
            request.form.get("email", ""),
            request.form.get("password", ""),
        )
        if errors:
            for message in errors:
                flash(message, "danger")
            # Re-render with what they typed, rather than redirecting to a
            # blank form and making them start again.
            return render_template("register.html", form=cleaned), 400

        try:
            execute(
                "INSERT INTO users (username, email, password_hash) "
                "VALUES (%s, %s, %s)",
                (
                    cleaned["username"],
                    cleaned["email"],
                    generate_password_hash(request.form["password"]),
                ),
            )
        except pymysql.err.IntegrityError:
            # Only a uniqueness collision is handled here. The previous version
            # caught bare Exception and reported "already exists" for every
            # failure, including ones that were nothing of the sort.
            flash("That username or email is already registered.", "danger")
            return render_template("register.html", form=cleaned), 409

        flash("Account created. Please log in.", "success")
        return redirect(url_for("main.login"))

    return render_template("register.html", form={})


@main.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = fetch_one(
            "SELECT user_id, username, password_hash FROM users WHERE email = %s",
            (email,),
        )

        if user and check_password_hash(user["password_hash"], password):
            # Rotates the session id on login, so a token captured before
            # sign-in cannot be reused afterwards.
            session.clear()
            session["user_id"] = user["user_id"]
            session["username"] = user["username"]
            session.permanent = True
            # "Back" only for someone who has been here before: an account
            # that has not seen the first-run tour is signing in for the
            # first time.
            first_visit = _tour_pending(user["user_id"])
            flash(f"{'Welcome' if first_visit else 'Welcome back'}, {user['username']}.", "success")
            return redirect(url_for("main.dashboard"))

        # One message for both cases, so the form does not reveal which email
        # addresses have accounts.
        flash("Incorrect email or password.", "danger")
        return render_template("login.html", form={"email": email}), 401

    return render_template("login.html", form={})


@main.route("/logout", methods=["POST"])
def logout():
    """POST only.

    A GET logout can be triggered by any image tag pointing at the URL, which
    lets another site sign the user out without their involvement.
    """
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.login"))


# ------------------------------------------------------------- main pages


@main.route("/dashboard")
@login_required
def dashboard():
    user_id = session["user_id"]

    with get_cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS total_active FROM subscriptions "
            "WHERE user_id = %s AND payment_status = 'Active'",
            (user_id,),
        )
        total_active = cursor.fetchone()["total_active"]

        cursor.execute(
            "SELECT COALESCE(SUM(monthly_cost), 0) AS monthly_spending "
            "FROM subscriptions WHERE user_id = %s AND payment_status = 'Active'",
            (user_id,),
        )
        monthly_spending = cursor.fetchone()["monthly_spending"]

        cursor.execute(
            """
            SELECT s.*, c.category_name
            FROM subscriptions s
            JOIN categories c ON s.category_id = c.category_id
            WHERE s.user_id = %s
              AND s.payment_status = 'Active'
              AND s.renewal_date BETWEEN CURDATE()
                                     AND DATE_ADD(CURDATE(), INTERVAL 7 DAY)
            ORDER BY s.renewal_date ASC
            """,
            (user_id,),
        )
        upcoming_renewals = cursor.fetchall()

        cursor.execute(
            """
            SELECT s.*, c.category_name
            FROM subscriptions s
            JOIN categories c ON s.category_id = c.category_id
            WHERE s.user_id = %s
            ORDER BY s.created_at DESC
            LIMIT 5
            """,
            (user_id,),
        )
        recent_subscriptions = cursor.fetchall()

    analytics_data = get_analytics_data(user_id)
    monthly_spending = Decimal(str(monthly_spending or 0))

    return render_template(
        "dashboard.html",
        total_active=total_active,
        monthly_spending=monthly_spending,
        total_yearly=monthly_spending * 12,
        upcoming_renewals=upcoming_renewals,
        recent_subscriptions=recent_subscriptions,
        chart_labels=analytics_data["chart_labels"],
        chart_values=analytics_data["chart_values"],
        days_until=days_until,
        show_tour=_tour_pending(user_id),
    )


def _tour_pending(user_id: int) -> bool:
    """Whether this account has yet to see the first-run tour.

    A database made before migration 002 has no such column. That is no
    reason to break the dashboard, so it simply counts as "already seen".
    """
    try:
        row = fetch_one("SELECT tour_completed_at FROM users WHERE user_id = %s", (user_id,))
    except (pymysql.err.OperationalError, pymysql.err.ProgrammingError):
        return False
    return bool(row) and "tour_completed_at" in row and row["tour_completed_at"] is None


@main.route("/tour/complete", methods=["POST"])
@login_required
def complete_tour():
    """Record that the tour was finished or skipped, so it never opens again.

    Called by the page with the CSRF token in a header. Only the first call
    changes anything; replaying the tour from Help leaves the date alone.
    """
    try:
        execute(
            "UPDATE users SET tour_completed_at = CURRENT_TIMESTAMP "
            "WHERE user_id = %s AND tour_completed_at IS NULL",
            (session["user_id"],),
        )
    except (pymysql.err.OperationalError, pymysql.err.ProgrammingError):
        pass  # a database without migration 002: nothing to record
    return "", 204


@main.route("/analytics")
@login_required
def analytics():
    return render_template("analytics.html", **get_analytics_data(session["user_id"]))


@main.route("/subscriptions")
@login_required
def subscriptions():
    search = request.args.get("search", "").strip()
    category_id = request.args.get("category_id", "").strip()
    status = request.args.get("status", "").strip()

    # Filters are appended as bound parameters, never interpolated. The
    # column and operator text is fixed here in the source; only values vary.
    query = [
        "SELECT s.*, c.category_name",
        "FROM subscriptions s",
        "JOIN categories c ON s.category_id = c.category_id",
        "WHERE s.user_id = %s",
    ]
    params: list = [session["user_id"]]

    if search:
        query.append("AND s.service_name LIKE %s")
        # Escapes LIKE's own wildcards, so searching for "100%" does not match
        # everything beginning with "100".
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")

    if category_id.isdigit():
        query.append("AND s.category_id = %s")
        params.append(int(category_id))

    if status in ("Active", "Expired", "Cancelled"):
        query.append("AND s.payment_status = %s")
        params.append(status)

    query.append("ORDER BY s.renewal_date ASC")
    rows = fetch_all("\n".join(query), params)

    return render_template(
        "subscriptions.html",
        subscriptions=rows,
        categories=get_categories(),
        selected_search=search,
        selected_category=category_id,
        selected_status=status,
        days_until=days_until,
    )


# -------------------------------------------------------------- scanning


def _tesseract_cmd() -> str:
    return current_app.config.get("TESSERACT_CMD", "")


def _scan_id_from_form() -> int | None:
    """Read the scan this form came from, if any.

    Only the shape is checked here. Ownership is enforced by the UPDATE,
    which is scoped to the signed-in user, so a forged id matches no row
    instead of relabelling somebody else's scan.
    """
    raw = (request.form.get("scan_id") or "").strip()
    return int(raw) if raw.isdigit() else None


def _record_scan(user_id: int, digest: str, engine: str, result) -> int:
    """Save what the OCR read, before the user has confirmed any of it.

    Written at this point rather than after saving, so an import that the user
    abandons still leaves a trace of what was detected. That is the only way
    to tell later whether the detection is improving.
    """
    return execute(
        """
        INSERT INTO scan_imports
            (user_id, image_sha256, ocr_engine, detected_service,
             detected_amount, detected_currency, detected_period,
             detected_renewal_date, detected_status, fields_found)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            digest,
            engine[:60],
            result.service_name.value,
            result.monthly_cost.value,
            result.currency.value,
            result.period.value,
            result.renewal_date.value,
            result.payment_status.value,
            result.found_count,
        ),
    )


@main.route("/subscriptions/scan", methods=["GET", "POST"])
@login_required
def scan_subscription():
    """Read a subscription's details out of a screenshot.

    The result is never saved directly. OCR misreads a digit often enough
    that a wrong amount or renewal date would be worse than no feature at
    all, so this view ends by rendering the ordinary add form with the fields
    filled in and every reading labelled with how much to trust it. The
    existing validation and the existing save path then do their usual work.
    """
    ocr_ready, ocr_message = ocr.engine_status(_tesseract_cmd())

    def scan_page(status: int = 200, hint: str | None = None):
        # Always carry the install instructions when the engine is missing:
        # saying the feature is off without saying how to turn it on is the
        # kind of dead end this project's setup pages exist to avoid.
        if hint is None:
            hint = "" if ocr_ready else ocr.INSTALL_HINT
        return (
            render_template(
                "scan.html",
                title="Scan screenshots",
                ocr_ready=ocr_ready,
                ocr_message=ocr_message,
                install_hint=hint,
                accept=uploads.ACCEPT_ATTRIBUTE,
                max_mb=uploads.MAX_UPLOAD_BYTES // (1024 * 1024),
                max_batch=batch.MAX_BATCH,
                max_total_mb=batch.MAX_BATCH_BYTES // (1024 * 1024),
            ),
            status,
        )

    if request.method == "GET":
        return scan_page()

    if not ocr_ready:
        flash(ocr_message, "danger")
        return scan_page(503, hint=ocr.INSTALL_HINT)

    posted = [f for f in request.files.getlist("screenshot") if f and f.filename]
    if len(posted) > batch.MAX_BATCH:
        flash(
            f"That is {len(posted)} images. Choose up to {batch.MAX_BATCH} at a "
            "time, and scan the rest afterwards.",
            "danger",
        )
        return scan_page(400)
    if len(posted) > 1:
        return _scan_batch(posted, ocr_message)

    try:
        image, digest = uploads.load_image(request.files.get("screenshot"))
    except uploads.UploadRejected as exc:
        flash(str(exc), "danger")
        return scan_page(400)

    try:
        with image:
            text = ocr.image_to_text(image, _tesseract_cmd())
    except ocr.OcrUnavailable as exc:
        flash(str(exc), "danger")
        return scan_page(503, hint=exc.hint)

    result = extract(text)
    scan_id = _record_scan(session["user_id"], digest, ocr_message, result)

    if not result.found_anything:
        flash(
            "Nothing recognisable was found in that image. The text it did "
            "read is below — if it looks like nonsense, try a sharper or "
            "less cropped screenshot.",
            "warning",
        )
        return (
            render_template(
                "scan.html",
                title="Scan screenshots",
                ocr_ready=ocr_ready,
                ocr_message=ocr_message,
                accept=uploads.ACCEPT_ATTRIBUTE,
                max_mb=uploads.MAX_UPLOAD_BYTES // (1024 * 1024),
                scan=result,
            ),
            200,
        )

    previous = _previous_import(session["user_id"], digest)
    if previous:
        flash(
            f"You have scanned this same image before, and saved it as "
            f"{previous['service_name']}. Saving again will create a second "
            "subscription.",
            "warning",
        )

    # Only what was read from the image. Category is never in a picture, and
    # a status only sometimes is, so both are left unset and the form shows
    # an empty "Choose" option the person has to answer — rather than a
    # pre-selected value that looks as though the scan read it.
    return render_template(
        "subscription_form.html",
        title="Check the scanned details",
        subscription={
            "service_name": result.service_name.value or "",
            "category_id": None,
            "monthly_cost": result.monthly_cost.value or "",
            "renewal_date": result.renewal_date.value,
            "payment_status": result.payment_status.value or "",
            "notes": "",
        },
        categories=get_categories(),
        form_action=url_for("main.add_subscription"),
        scan=result,
        review=batch.review_of(result),
        scan_id=scan_id,
    )


def _previous_import(user_id: int, digest: str) -> dict | None:
    """The subscription an identical image was saved as before, if any."""
    return fetch_one(
        """
        SELECT s.service_name, i.created_at
        FROM scan_imports i
        JOIN subscriptions s ON i.subscription_id = s.subscription_id
        WHERE i.user_id = %s AND i.image_sha256 = %s AND i.accepted = TRUE
        ORDER BY i.created_at DESC
        LIMIT 1
        """,
        (user_id, digest),
    )


#: How many images are read at once. Tesseract runs as a separate process per
#: image, so this is real parallelism; more than four mostly adds contention
#: on a laptop.
OCR_WORKERS = 4


def _scan_batch(files: list, engine: str):
    """Read several screenshots and show them on one review page.

    A file that is not a usable image is reported on its own card and the
    rest carry on: one bad file in ten should not cost the other nine.
    Every image that is read gets a scan_imports row, as for a single scan.
    """
    user_id = session["user_id"]
    command = _tesseract_cmd()
    cards: list[batch.Card] = []
    loaded: dict[int, tuple] = {}

    for index, storage in enumerate(files):
        card = batch.Card(index=index, filename=batch.display_name(storage.filename, index))
        try:
            loaded[index] = uploads.load_image(storage)
        except uploads.UploadRejected as exc:
            card.rejected = str(exc)
            card.include = False
        cards.append(card)

    def read(item: tuple) -> str:
        image, _digest = item
        with image:
            return ocr.image_to_text(image, command)

    texts: dict[int, str] = {}
    if loaded:
        try:
            with ThreadPoolExecutor(max_workers=min(OCR_WORKERS, len(loaded))) as pool:
                texts = dict(zip(loaded, pool.map(read, loaded.values()), strict=True))
        except ocr.OcrUnavailable as exc:
            flash(str(exc), "danger")
            return (
                render_template(
                    "scan.html",
                    title="Scan screenshots",
                    ocr_ready=False,
                    ocr_message=str(exc),
                    install_hint=exc.hint,
                    accept=uploads.ACCEPT_ATTRIBUTE,
                    max_mb=uploads.MAX_UPLOAD_BYTES // (1024 * 1024),
                    max_batch=batch.MAX_BATCH,
                    max_total_mb=batch.MAX_BATCH_BYTES // (1024 * 1024),
                ),
                503,
            )

    first_seen: dict[str, str] = {}
    for card in cards:
        if card.index not in texts:
            continue
        digest = loaded[card.index][1]
        result = extract(texts[card.index])
        card.scan_id = _record_scan(user_id, digest, engine, result)
        card.review = batch.review_of(result)
        card.values = batch.form_values(result)
        if not result.found_anything:
            card.include = False
            card.text = result.text
            continue
        if digest in first_seen:
            # Ticking both would save the same subscription twice, so the
            # repeat starts unticked; the person can still tick it.
            card.include = False
            card.review["warnings"].insert(
                0, f"This is the same image as {first_seen[digest]}, so it starts unticked."
            )
        else:
            first_seen[digest] = card.filename
        previous = _previous_import(user_id, digest)
        if previous:
            card.review["warnings"].insert(
                0,
                f"You have scanned this image before and saved it as "
                f"{previous['service_name']}. Saving it again adds a second one.",
            )

    return render_template(
        "scan_batch.html",
        title="Check the scanned details",
        cards=cards,
        categories=get_categories(),
    )


@main.route("/subscriptions/scan/batch", methods=["POST"])
@login_required
def save_scan_batch():
    """Save every ticked card from a batch review, or none of them.

    All-or-nothing on purpose. If the good cards were saved while one bad card
    was sent back, correcting it and pressing save again would add every good
    card a second time.
    """
    form = request.form
    ticked = {value.strip() for value in form.getlist("include")}
    cards: list[batch.Card] = []
    to_save: list[tuple[batch.Card, dict]] = []

    for index in batch.posted_indices(form):
        card = batch.Card(
            index=index,
            filename=batch.display_name(form.get(batch.field_name(index, "filename")), index),
            scan_id=batch.scan_id_of(form, index),
            review=batch.decode_review(form.get(batch.field_name(index, "review"))),
            values=batch.card_form(form, index),
            include=str(index) in ticked,
            posted=True,
        )
        if card.include:
            cleaned, errors = validate_subscription(card.values)
            card.errors = errors
            to_save.append((card, cleaned))
        cards.append(card)

    def review_again(message: str):
        flash(message, "danger")
        return (
            render_template(
                "scan_batch.html",
                title="Check the scanned details",
                cards=cards,
                categories=get_categories(),
            ),
            400,
        )

    if not to_save:
        return review_again("Nothing was ticked, so nothing was saved. Tick the screenshots to keep.")
    problems = sum(1 for card, _ in to_save if card.errors)
    if problems:
        return review_again(
            f"Nothing has been saved yet: {problems} "
            f"{'row needs' if problems == 1 else 'rows need'} fixing first. "
            "They are marked below."
        )

    with get_cursor(commit=True) as cursor:
        for card, cleaned in to_save:
            _insert_subscription(cursor, session["user_id"], cleaned, card.scan_id)

    names = [cleaned["service_name"] for _, cleaned in to_save]
    flash(f"Added {len(names)} subscriptions: {', '.join(names)}.", "success")
    return redirect(url_for("main.subscriptions"))


def _insert_subscription(cursor, user_id: int, cleaned: dict, scan_id: int | None) -> int:
    """Write a subscription, its first payment, and its link to a scan.

    Runs on the caller's cursor so the caller decides the transaction: one
    subscription for the add form, a whole batch for a scan review.
    """
    cursor.execute(
        """
        INSERT INTO subscriptions
            (user_id, category_id, service_name, monthly_cost,
             renewal_date, payment_status, notes)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            cleaned["category_id"],
            cleaned["service_name"],
            cleaned["monthly_cost"],
            cleaned["renewal_date"],
            cleaned["payment_status"],
            cleaned["notes"],
        ),
    )
    # Captured here, not read later: lastrowid changes with the very next
    # INSERT, so after the payment row it would be the payment id.
    subscription_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO payments
            (subscription_id, amount, payment_date, payment_status)
        VALUES (%s, %s, %s, %s)
        """,
        (subscription_id, cleaned["monthly_cost"], date.today(), cleaned["payment_status"]),
    )

    # Same transaction: a failure between the two would leave a subscription
    # whose origin cannot be traced. Scoped to the user, so a forged scan id
    # matches nothing instead of relabelling somebody else's scan.
    if scan_id is not None:
        cursor.execute(
            """
            UPDATE scan_imports
            SET accepted = TRUE, subscription_id = %s
            WHERE scan_id = %s AND user_id = %s
            """,
            (subscription_id, scan_id, user_id),
        )
    return subscription_id


# ----------------------------------------------------------------- CRUD


@main.route("/subscriptions/add", methods=["GET", "POST"])
@login_required
def add_subscription():
    # Set when this form was filled in by scan_subscription. Carried through
    # the whole POST, including a failed validation, so a corrected save still
    # links back to the scan it came from.
    scan_id = _scan_id_from_form()

    if request.method == "POST":
        cleaned, errors = validate_subscription(request.form)
        if errors:
            for message in errors:
                flash(message, "danger")
            return (
                render_template(
                    "subscription_form.html",
                    title="Add Subscription",
                    subscription=cleaned,
                    categories=get_categories(),
                    scan_id=scan_id,
                ),
                400,
            )

        # The subscription and its first payment record are written together:
        # a subscription with no payment history is an inconsistent state, so
        # either both rows land or neither does.
        with get_cursor(commit=True) as cursor:
            _insert_subscription(cursor, session["user_id"], cleaned, scan_id)

        flash(f"Added {cleaned['service_name']}.", "success")
        return redirect(url_for("main.subscriptions"))

    return render_template(
        "subscription_form.html",
        title="Add Subscription",
        subscription=None,
        categories=get_categories(),
    )


@main.route("/subscriptions/<int:subscription_id>/edit", methods=["GET", "POST"])
@login_required
def edit_subscription(subscription_id: int):
    # Scoped to the signed-in user, so changing the id in the URL cannot reach
    # somebody else's row — it simply finds nothing.
    subscription = fetch_one(
        "SELECT * FROM subscriptions WHERE subscription_id = %s AND user_id = %s",
        (subscription_id, session["user_id"]),
    )
    if not subscription:
        flash("That subscription does not exist.", "danger")
        return redirect(url_for("main.subscriptions"))

    if request.method == "POST":
        cleaned, errors = validate_subscription(request.form)
        if errors:
            for message in errors:
                flash(message, "danger")
            return (
                render_template(
                    "subscription_form.html",
                    title="Edit Subscription",
                    subscription={**subscription, **cleaned},
                    categories=get_categories(),
                ),
                400,
            )

        execute(
            """
            UPDATE subscriptions
            SET category_id = %s, service_name = %s, monthly_cost = %s,
                renewal_date = %s, payment_status = %s, notes = %s
            WHERE subscription_id = %s AND user_id = %s
            """,
            (
                cleaned["category_id"],
                cleaned["service_name"],
                cleaned["monthly_cost"],
                cleaned["renewal_date"],
                cleaned["payment_status"],
                cleaned["notes"],
                subscription_id,
                session["user_id"],
            ),
        )
        flash(f"Updated {cleaned['service_name']}.", "success")
        return redirect(url_for("main.subscriptions"))

    return render_template(
        "subscription_form.html",
        title="Edit Subscription",
        subscription=subscription,
        categories=get_categories(),
    )


@main.route("/subscriptions/<int:subscription_id>/delete", methods=["POST"])
@login_required
def delete_subscription(subscription_id: int):
    subscription = fetch_one(
        "SELECT service_name FROM subscriptions "
        "WHERE subscription_id = %s AND user_id = %s",
        (subscription_id, session["user_id"]),
    )
    if not subscription:
        flash("That subscription does not exist.", "danger")
        return redirect(url_for("main.subscriptions"))

    execute(
        "DELETE FROM subscriptions WHERE subscription_id = %s AND user_id = %s",
        (subscription_id, session["user_id"]),
    )
    flash(f"Deleted {subscription['service_name']}.", "info")
    return redirect(url_for("main.subscriptions"))


# ----------------------------------------------------------- help, health


@main.route("/help")
def help_page():
    """The user guide, built into the app."""
    return render_template("help.html", title="Help")


@main.route("/healthz")
@security.exempt
def healthz():
    """Machine-readable health check.

    Reports on the database as well as the process, because a web server that
    answers while its database is unreachable is not actually healthy.

    OCR is reported too, but never affects the status code. Without Tesseract
    one optional feature is unavailable; the application still works, and a
    monitor should not page anyone over it.
    """
    ok, message = check_connection()
    ocr_ready, ocr_message = ocr.engine_status(_tesseract_cmd())
    return jsonify(
        status="ok" if ok else "degraded",
        database=message,
        ocr="available" if ocr_ready else "unavailable",
        ocr_detail=ocr_message,
    ), (200 if ok else 503)
