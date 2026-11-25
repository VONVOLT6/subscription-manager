"""Views.

The application is small enough for one blueprint. Each view does three
things: validate input, call the database module, render a template. No SQL is
built by string concatenation with user data anywhere — every value reaches
MySQL as a bound parameter.
"""

from __future__ import annotations

from datetime import date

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

from subscription_app import ocr, security, uploads
from subscription_app.db import check_connection, execute, fetch_all, fetch_one, get_cursor
from subscription_app.extract import extract
from subscription_app.helpers import days_until, login_required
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

        cursor.execute(
            """
            SELECT
                DATE_FORMAT(renewal_date, '%%b') AS month_name,
                COALESCE(SUM(monthly_cost), 0) AS total
            FROM subscriptions
            WHERE user_id = %s
              AND renewal_date BETWEEN CURDATE()
                                   AND DATE_ADD(CURDATE(), INTERVAL 6 MONTH)
            GROUP BY YEAR(renewal_date), MONTH(renewal_date),
                     DATE_FORMAT(renewal_date, '%%b')
            ORDER BY YEAR(renewal_date), MONTH(renewal_date)
            """,
            (user_id,),
        )
        trend_rows = cursor.fetchall()

    return {
        "chart_labels": [row["category_name"] for row in chart_rows],
        "chart_values": [float(row["total"]) for row in chart_rows],
        "status_labels": [row["payment_status"] for row in status_rows],
        "status_values": [int(row["total"]) for row in status_rows],
        "trend_labels": [row["month_name"] for row in trend_rows],
        "trend_values": [float(row["total"]) for row in trend_rows],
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
            flash(f"Welcome back, {user['username']}.", "success")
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

    return render_template(
        "dashboard.html",
        total_active=total_active,
        monthly_spending=monthly_spending,
        total_yearly=float(monthly_spending) * 12,
        upcoming_renewals=upcoming_renewals,
        recent_subscriptions=recent_subscriptions,
        chart_labels=analytics_data["chart_labels"],
        chart_values=analytics_data["chart_values"],
        days_until=days_until,
    )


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


def _category_id_for(name: str | None, categories: list[dict]) -> int | None:
    """Map a detected category name onto a real row id.

    Returns None when there is no match, so the form falls back to its first
    option rather than selecting a category that does not exist.
    """
    if not name:
        return None
    wanted = name.strip().lower()
    for category in categories:
        if category["category_name"].strip().lower() == wanted:
            return category["category_id"]
    return None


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
                title="Scan a screenshot",
                ocr_ready=ocr_ready,
                ocr_message=ocr_message,
                install_hint=hint,
                accept=uploads.ACCEPT_ATTRIBUTE,
                max_mb=uploads.MAX_UPLOAD_BYTES // (1024 * 1024),
            ),
            status,
        )

    if request.method == "GET":
        return scan_page()

    if not ocr_ready:
        flash(ocr_message, "danger")
        return scan_page(503, hint=ocr.INSTALL_HINT)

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
                title="Scan a screenshot",
                ocr_ready=ocr_ready,
                ocr_message=ocr_message,
                accept=uploads.ACCEPT_ATTRIBUTE,
                max_mb=uploads.MAX_UPLOAD_BYTES // (1024 * 1024),
                scan=result,
            ),
            200,
        )

    previous = fetch_one(
        """
        SELECT s.service_name, i.created_at
        FROM scan_imports i
        JOIN subscriptions s ON i.subscription_id = s.subscription_id
        WHERE i.user_id = %s AND i.image_sha256 = %s AND i.accepted = TRUE
        ORDER BY i.created_at DESC
        LIMIT 1
        """,
        (session["user_id"], digest),
    )
    if previous:
        flash(
            f"You have scanned this same image before, and saved it as "
            f"{previous['service_name']}. Saving again will create a second "
            "subscription.",
            "warning",
        )

    categories = get_categories()
    return render_template(
        "subscription_form.html",
        title="Check the scanned details",
        subscription={
            "service_name": result.service_name.value or "",
            "category_id": _category_id_for(result.category_name.value, categories),
            "monthly_cost": result.monthly_cost.value or "",
            "renewal_date": result.renewal_date.value,
            "payment_status": result.payment_status.value or "Active",
            "notes": "",
        },
        categories=categories,
        form_action=url_for("main.add_subscription"),
        scan=result,
        scan_id=scan_id,
    )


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
            cursor.execute(
                """
                INSERT INTO subscriptions
                    (user_id, category_id, service_name, monthly_cost,
                     renewal_date, payment_status, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    session["user_id"],
                    cleaned["category_id"],
                    cleaned["service_name"],
                    cleaned["monthly_cost"],
                    cleaned["renewal_date"],
                    cleaned["payment_status"],
                    cleaned["notes"],
                ),
            )
            # Captured here, not read later: lastrowid changes with the
            # very next INSERT, so after the payment row it would be the
            # payment id.
            subscription_id = cursor.lastrowid

            cursor.execute(
                """
                INSERT INTO payments
                    (subscription_id, amount, payment_date, payment_status)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    subscription_id,
                    cleaned["monthly_cost"],
                    date.today(),
                    cleaned["payment_status"],
                ),
            )

            # Linking the scan is part of the same transaction. If it were a
            # separate statement afterwards, a failure between the two would
            # leave a subscription whose origin cannot be traced.
            if scan_id is not None:
                cursor.execute(
                    """
                    UPDATE scan_imports
                    SET accepted = TRUE, subscription_id = %s
                    WHERE scan_id = %s AND user_id = %s
                    """,
                    (subscription_id, scan_id, session["user_id"]),
                )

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
