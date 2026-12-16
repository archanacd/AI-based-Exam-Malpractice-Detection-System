from datetime import datetime
from functools import wraps
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from app.database import get_db

auth_bp = Blueprint("auth", __name__)


def login_required(role=None):
    """Decorator to require authentication and optionally a specific role."""
    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login"))
            if role and session.get("role") != role:
                flash("You do not have permission to access that page.", "danger")
                return redirect(url_for("auth.index"))
            return view(*args, **kwargs)
        return wrapped_view
    return decorator


@auth_bp.route("/")
def index():
    """Home page or redirect to appropriate dashboard if logged in."""
    if "user_id" in session:
        if session.get("role") == "admin":
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("student.dashboard"))
    return render_template("index.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Student registration."""
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        student_id = request.form.get("student_id", "").strip().upper()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([full_name, email, student_id, password, confirm_password]):
            flash("All fields are required.", "danger")
            return render_template("register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html")

        if email == "admin@exam.edu":
            flash("This email address is reserved and cannot be used for student registration.", "danger")
            return render_template("register.html")

        db = get_db()
        existing = db.execute(
            "SELECT id FROM users WHERE email = ? OR student_id = ?",
            (email, student_id),
        ).fetchone()
        if existing:
            flash("An account with this email or Student ID already exists.", "danger")
            return render_template("register.html")

        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role, student_id, created_at)
            VALUES (?, ?, ?, 'student', ?, ?)
            """,
            (full_name, email, generate_password_hash(password), student_id, datetime.utcnow().isoformat()),
        )
        db.commit()
        flash("Registration successful! Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Student and Admin login."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.", "danger")
            return render_template("login.html")

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["full_name"] = user["full_name"]
        session["role"] = user["role"]
        session["student_id"] = user["student_id"]

        flash(f"Welcome back, {user['full_name']}!", "success")
        if user["role"] == "admin":
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("student.dashboard"))

    return render_template("login.html")


@auth_bp.route("/logout")
def logout():
    """Log out current user."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
