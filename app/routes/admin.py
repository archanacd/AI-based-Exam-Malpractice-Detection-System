import csv
import io
from datetime import datetime
from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from app.database import get_db
from app.routes.auth import login_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _fetch_student_results(db, search_q="", exam_id="", status_filter=""):
    """Fetch student examination results with optional search and filters."""
    query = """
        SELECT s.*, u.full_name, u.email, u.student_id, e.title AS exam_title,
               (SELECT COUNT(*) FROM suspicious_events se WHERE se.session_id = s.id) AS alert_count
        FROM exam_sessions s
        JOIN users u ON s.user_id = u.id
        JOIN exams e ON s.exam_id = e.id
        WHERE 1=1
    """
    params = []

    if search_q:
        query += " AND (LOWER(u.full_name) LIKE ? OR LOWER(u.email) LIKE ?)"
        like_q = f"%{search_q.lower()}%"
        params.extend([like_q, like_q])

    if exam_id:
        query += " AND s.exam_id = ?"
        params.append(exam_id)

    if status_filter:
        query += " AND s.status = ?"
        params.append(status_filter)

    query += " ORDER BY s.start_time DESC"
    rows = db.execute(query, params).fetchall()

    results = []
    for r in rows:
        item = dict(r)
        total = item["total_questions"] or 0
        score = item["score"] or 0
        item["percentage"] = round((score / total) * 100, 1) if total > 0 else 0.0
        results.append(item)
    return results


def _build_activity_timeline(db, student_q="", exam_id="", event_type="", date_q=""):
    """Build a chronological timeline of real exam and proctoring events from SQLite."""
    timeline = []

    # 1. Exam started & completed events from exam_sessions
    sess_rows = db.execute(
        """
        SELECT s.id AS session_id, s.start_time, s.end_time, s.status, s.exam_id,
               u.full_name, u.student_id, e.title AS exam_title
        FROM exam_sessions s
        JOIN users u ON s.user_id = u.id
        JOIN exams e ON s.exam_id = e.id
        """
    ).fetchall()

    for s in sess_rows:
        if s["start_time"]:
            timeline.append({
                "session_id": s["session_id"],
                "student_name": s["full_name"],
                "student_id": s["student_id"],
                "exam_id": s["exam_id"],
                "exam_title": s["exam_title"],
                "event_type": "EXAM_STARTED",
                "level": "info",
                "description": "Student started the examination.",
                "timestamp": s["start_time"],
            })
        if s["end_time"]:
            timeline.append({
                "session_id": s["session_id"],
                "student_name": s["full_name"],
                "student_id": s["student_id"],
                "exam_id": s["exam_id"],
                "exam_title": s["exam_title"],
                "event_type": "EXAM_COMPLETED",
                "level": "info",
                "description": "Student completed and submitted the examination.",
                "timestamp": s["end_time"],
            })

    # 2. Proctoring events from suspicious_events
    ev_rows = db.execute(
        """
        SELECT se.*, u.full_name, u.student_id, s.exam_id, e.title AS exam_title
        FROM suspicious_events se
        JOIN users u ON se.user_id = u.id
        JOIN exam_sessions s ON se.session_id = s.id
        JOIN exams e ON s.exam_id = e.id
        """
    ).fetchall()

    for ev in ev_rows:
        sev = (ev["severity"] or "").lower()
        if sev == "high":
            level = "review"
        elif sev == "medium":
            level = "warning"
        else:
            level = "info"
        timeline.append({
            "session_id": ev["session_id"],
            "student_name": ev["full_name"],
            "student_id": ev["student_id"],
            "exam_id": ev["exam_id"],
            "exam_title": ev["exam_title"],
            "event_type": ev["event_type"].upper(),
            "level": level,
            "description": ev["details"],
            "timestamp": ev["timestamp"],
        })

    # Apply filters
    if student_q:
        sq = student_q.lower()
        timeline = [t for t in timeline if sq in t["student_name"].lower() or sq in (t["student_id"] or "").lower()]
    if exam_id:
        timeline = [t for t in timeline if str(t["exam_id"]) == str(exam_id)]
    if event_type:
        timeline = [t for t in timeline if t["event_type"] == event_type.upper()]
    if date_q:
        timeline = [t for t in timeline if (t["timestamp"] or "").startswith(date_q)]

    timeline.sort(key=lambda x: x["timestamp"] or "", reverse=True)
    return timeline


@admin_bp.route("/dashboard")
@login_required(role="admin")
def dashboard():
    """Admin dashboard showing student exam reports and suspicious activity logs."""
    db = get_db()

    search_q = request.args.get("q", "").strip()
    exam_id = request.args.get("exam_id", "").strip()
    status_filter = request.args.get("status", "").strip()

    all_results = _fetch_student_results(db, search_q=search_q, exam_id=exam_id, status_filter=status_filter)

    sessions = db.execute(
        """
        SELECT s.*, u.full_name, u.email, u.student_id, e.title AS exam_title,
               (SELECT COUNT(*) FROM suspicious_events se WHERE se.session_id = s.id) AS alert_count,
               (SELECT COUNT(*) FROM suspicious_events se WHERE se.session_id = s.id AND se.event_type = 'SCREENSHOT_ATTEMPT') AS screenshot_count,
               (SELECT COUNT(*) FROM suspicious_events se WHERE se.session_id = s.id AND se.event_type IN ('EXAM_WINDOW_LOST_FOCUS', 'EXAM_TAB_HIDDEN')) AS window_switch_count
        FROM exam_sessions s
        JOIN users u ON s.user_id = u.id
        JOIN exams e ON s.exam_id = e.id
        ORDER BY s.start_time DESC
        """
    ).fetchall()

    recent_events = db.execute(
        """
        SELECT se.*, u.full_name, u.student_id, e.title AS exam_title
        FROM suspicious_events se
        JOIN users u ON se.user_id = u.id
        JOIN exam_sessions s ON se.session_id = s.id
        JOIN exams e ON s.exam_id = e.id
        ORDER BY se.timestamp DESC
        LIMIT 50
        """
    ).fetchall()

    stats = {
        "total_students": db.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0],
        "total_sessions": db.execute("SELECT COUNT(*) FROM exam_sessions").fetchone()[0],
        "total_alerts": db.execute("SELECT COUNT(*) FROM suspicious_events").fetchone()[0],
        "high_risk_sessions": db.execute("SELECT COUNT(*) FROM exam_sessions WHERE risk_score >= 50").fetchone()[0],
    }

    exams = db.execute(
        """
        SELECT e.*, COUNT(q.id) AS question_count
        FROM exams e
        LEFT JOIN questions q ON e.id = q.exam_id
        GROUP BY e.id
        ORDER BY e.id DESC
        """
    ).fetchall()

    tl_student = request.args.get("tl_student", "").strip()
    tl_exam_id = request.args.get("tl_exam_id", "").strip()
    tl_event_type = request.args.get("tl_event_type", "").strip()
    tl_date = request.args.get("tl_date", "").strip()
    tl_page = max(1, request.args.get("tl_page", 1, type=int))
    per_page = 20

    full_timeline = _build_activity_timeline(
        db,
        student_q=tl_student,
        exam_id=tl_exam_id,
        event_type=tl_event_type,
        date_q=tl_date,
    )
    tl_total = len(full_timeline)
    tl_total_pages = max(1, (tl_total + per_page - 1) // per_page)
    tl_page = min(tl_page, tl_total_pages)
    start_idx = (tl_page - 1) * per_page
    timeline_events = full_timeline[start_idx : start_idx + per_page]

    return render_template(
        "admin_dashboard.html",
        sessions=sessions,
        recent_events=recent_events,
        stats=stats,
        exams=exams,
        all_results=all_results,
        search_q=search_q,
        exam_id=exam_id,
        status_filter=status_filter,
        timeline_events=timeline_events,
        tl_student=tl_student,
        tl_exam_id=tl_exam_id,
        tl_event_type=tl_event_type,
        tl_date=tl_date,
        tl_page=tl_page,
        tl_total_pages=tl_total_pages,
        tl_total=tl_total,
    )


@admin_bp.route("/results/export")
@login_required(role="admin")
def export_results_csv():
    """Export filtered student examination results as a CSV file."""
    db = get_db()
    search_q = request.args.get("q", "").strip()
    exam_id = request.args.get("exam_id", "").strip()
    status_filter = request.args.get("status", "").strip()

    results = _fetch_student_results(db, search_q=search_q, exam_id=exam_id, status_filter=status_filter)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Student Name",
        "Email",
        "Student ID",
        "Examination",
        "Obtained Marks",
        "Total Marks",
        "Percentage (%)",
        "Completion Status",
        "Proctoring Alerts",
    ])
    for r in results:
        writer.writerow([
            r["full_name"],
            r["email"],
            r["student_id"],
            r["exam_title"],
            r["score"],
            r["total_questions"],
            r["percentage"],
            r["status"],
            r["alert_count"],
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=student_exam_results.csv"},
    )


@admin_bp.route("/session/<int:session_id>")
@login_required(role="admin")
def session_detail(session_id):
    """Detailed report for a specific exam session."""
    db = get_db()
    exam_session = db.execute(
        """
        SELECT s.*, u.full_name, u.email, u.student_id, e.title AS exam_title
        FROM exam_sessions s
        JOIN users u ON s.user_id = u.id
        JOIN exams e ON s.exam_id = e.id
        WHERE s.id = ?
        """,
        (session_id,),
    ).fetchone()

    if not exam_session:
        flash("Exam session not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    events = db.execute(
        """
        SELECT * FROM suspicious_events
        WHERE session_id = ?
        ORDER BY timestamp DESC
        """,
        (session_id,),
    ).fetchall()

    return render_template("admin_session_detail.html", exam_session=exam_session, events=events)


@admin_bp.route("/exam/<int:exam_id>/questions")
@login_required(role="admin")
def exam_questions(exam_id):
    """View the original examination question set in its fixed order."""
    db = get_db()
    exam = db.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if not exam:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    questions = db.execute(
        "SELECT * FROM questions WHERE exam_id = ? ORDER BY id ASC",
        (exam_id,),
    ).fetchall()

    return render_template("admin_exam_questions.html", exam=exam, questions=questions)


@admin_bp.route("/exam/create", methods=["POST"])
@login_required(role="admin")
def create_exam():
    """Create a new examination."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    duration_minutes = request.form.get("duration_minutes", 15, type=int)
    total_marks = request.form.get("total_marks", 10, type=int)

    if not title or not description:
        flash("Examination title and description are required.", "danger")
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO exams (title, description, duration_minutes, total_marks, is_published, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (title, description, max(1, duration_minutes), max(1, total_marks), datetime.utcnow().isoformat()),
    )
    db.commit()
    flash(f"Examination '{title}' created as Draft. Add questions and publish when ready.", "success")
    return redirect(url_for("admin.exam_questions", exam_id=cursor.lastrowid))


@admin_bp.route("/exam/<int:exam_id>/toggle-publish", methods=["POST"])
@login_required(role="admin")
def toggle_publish(exam_id):
    """Publish or unpublish an examination."""
    db = get_db()
    exam = db.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if not exam:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    new_status = 0 if exam["is_published"] else 1
    db.execute("UPDATE exams SET is_published = ? WHERE id = ?", (new_status, exam_id))
    db.commit()
    state_label = "published" if new_status else "unpublished"
    flash(f"Examination '{exam['title']}' is now {state_label}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/exam/<int:exam_id>/questions/add", methods=["POST"])
@login_required(role="admin")
def add_question(exam_id):
    """Add a new multiple-choice question to an examination."""
    db = get_db()
    exam = db.execute("SELECT id FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if not exam:
        flash("Examination not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    question_text = request.form.get("question_text", "").strip()
    option_a = request.form.get("option_a", "").strip()
    option_b = request.form.get("option_b", "").strip()
    option_c = request.form.get("option_c", "").strip()
    option_d = request.form.get("option_d", "").strip()
    correct_option = request.form.get("correct_option", "").strip().upper()

    if not all([question_text, option_a, option_b, option_c, option_d]) or correct_option not in {"A", "B", "C", "D"}:
        flash("All question fields and a valid correct option (A-D) are required.", "danger")
        return redirect(url_for("admin.exam_questions", exam_id=exam_id))

    db.execute(
        """
        INSERT INTO questions (exam_id, question_text, option_a, option_b, option_c, option_d, correct_option)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (exam_id, question_text, option_a, option_b, option_c, option_d, correct_option),
    )
    db.commit()
    flash("Question added successfully.", "success")
    return redirect(url_for("admin.exam_questions", exam_id=exam_id))


@admin_bp.route("/questions/<int:question_id>/edit", methods=["POST"])
@login_required(role="admin")
def edit_question(question_id):
    """Edit an existing multiple-choice question."""
    db = get_db()
    question = db.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
    if not question:
        flash("Question not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    question_text = request.form.get("question_text", "").strip()
    option_a = request.form.get("option_a", "").strip()
    option_b = request.form.get("option_b", "").strip()
    option_c = request.form.get("option_c", "").strip()
    option_d = request.form.get("option_d", "").strip()
    correct_option = request.form.get("correct_option", "").strip().upper()

    if not all([question_text, option_a, option_b, option_c, option_d]) or correct_option not in {"A", "B", "C", "D"}:
        flash("All question fields and a valid correct option (A-D) are required.", "danger")
        return redirect(url_for("admin.exam_questions", exam_id=question["exam_id"]))

    db.execute(
        """
        UPDATE questions
        SET question_text = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?, correct_option = ?
        WHERE id = ?
        """,
        (question_text, option_a, option_b, option_c, option_d, correct_option, question_id),
    )
    db.commit()
    flash("Question updated successfully.", "success")
    return redirect(url_for("admin.exam_questions", exam_id=question["exam_id"]))


@admin_bp.route("/questions/<int:question_id>/delete", methods=["POST"])
@login_required(role="admin")
def delete_question(question_id):
    """Delete a question from an examination."""
    db = get_db()
    question = db.execute("SELECT exam_id FROM questions WHERE id = ?", (question_id,)).fetchone()
    if not question:
        flash("Question not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    db.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    db.commit()
    flash("Question deleted.", "info")
    return redirect(url_for("admin.exam_questions", exam_id=question["exam_id"]))
