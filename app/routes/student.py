
import json
import random
from datetime import datetime

from flask import (
    Blueprint, flash, redirect, render_template,
    request, session, url_for, jsonify
)

from app.database import get_db
from app.routes.auth import login_required

student_bp = Blueprint("student", __name__, url_prefix="/student")


@student_bp.route("/dashboard")
@login_required(role="student")
def dashboard():
    """Student examination dashboard."""
    db = get_db()

    exams = db.execute(
        """
        SELECT e.*, COUNT(q.id) AS question_count
        FROM exams e
        LEFT JOIN questions q ON e.id = q.exam_id
        WHERE e.is_published = 1
        GROUP BY e.id
        ORDER BY e.id DESC
        """
    ).fetchall()

    past_sessions = db.execute(
        """
        SELECT s.*, e.title AS exam_title,
               (SELECT COUNT(*) FROM suspicious_events se
                WHERE se.session_id = s.id) AS alert_count
        FROM exam_sessions s
        JOIN exams e ON s.exam_id = e.id
        WHERE s.user_id = ?
        ORDER BY s.start_time DESC
        """,
        (session["user_id"],),
    ).fetchall()

    return render_template(
        "student_dashboard.html",
        exams=exams,
        past_sessions=past_sessions
    )


@student_bp.route("/exam/<int:exam_id>")
@login_required(role="student")
def take_exam(exam_id):
    """Create or resume an examination session."""

    db = get_db()

    exam = db.execute(
        "SELECT * FROM exams WHERE id = ? AND is_published = 1",
        (exam_id,)
    ).fetchone()

    if not exam:
        flash("Examination not found or not published.", "danger")
        return redirect(url_for("student.dashboard"))

    questions = db.execute(
        """
        SELECT id, question_text, option_a, option_b,
               option_c, option_d
        FROM questions
        WHERE exam_id = ?
        ORDER BY id ASC
        """,
        (exam_id,)
    ).fetchall()

    if not questions:
        flash("This examination has no questions yet.", "warning")
        return redirect(url_for("student.dashboard"))

    question_map = {q["id"]: q for q in questions}

    existing_session = db.execute(
        """
        SELECT id, question_order
        FROM exam_sessions
        WHERE user_id = ?
          AND exam_id = ?
          AND status = 'in_progress'
        ORDER BY id DESC
        LIMIT 1
        """,
        (session["user_id"], exam_id),
    ).fetchone()

    if existing_session and existing_session["question_order"]:
        session_id = existing_session["id"]
        ordered_ids = json.loads(existing_session["question_order"])

    else:
        ordered_ids = [q["id"] for q in questions]

        last_session = db.execute(
            """
            SELECT question_order
            FROM exam_sessions
            WHERE exam_id = ?
              AND question_order IS NOT NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (exam_id,),
        ).fetchone()

        last_order = (
            json.loads(last_session["question_order"])
            if last_session else None
        )

        for _ in range(5):
            random.shuffle(ordered_ids)
            if len(ordered_ids) <= 1 or ordered_ids != last_order:
                break

        order_json = json.dumps(ordered_ids)

        if existing_session:
            session_id = existing_session["id"]

            db.execute(
                """
                UPDATE exam_sessions
                SET question_order = ?, camera_verified_at = NULL
                WHERE id = ?
                """,
                (order_json, session_id),
            )

        else:
            cursor = db.execute(
                """
                INSERT INTO exam_sessions
                (user_id, exam_id, start_time, total_questions,
                 status, question_order)
                VALUES (?, ?, ?, ?, 'in_progress', ?)
                """,
                (
                    session["user_id"],
                    exam_id,
                    datetime.utcnow().isoformat(),
                    len(questions),
                    order_json,
                ),
            )

            session_id = cursor.lastrowid

        db.commit()

    ordered_questions = [
        question_map[qid]
        for qid in ordered_ids
        if qid in question_map
    ]

    return render_template(
        "exam.html",
        exam=exam,
        questions=ordered_questions,
        exam_session_id=session_id,
    )


@student_bp.route(
    "/exam/<int:exam_id>/verify-camera/<int:session_id>",
    methods=["POST"]
)
@login_required(role="student")
def verify_camera(exam_id, session_id):
    """Record successful browser camera verification."""

    data = request.get_json(silent=True) or {}

    if data.get("camera_active") is not True:
        return jsonify({
            "verified": False,
            "error": "A working camera is required."
        }), 400

    db = get_db()

    exam_session = db.execute(
        """
        SELECT id, status
        FROM exam_sessions
        WHERE id = ?
          AND exam_id = ?
          AND user_id = ?
        """,
        (session_id, exam_id, session["user_id"]),
    ).fetchone()

    if not exam_session or exam_session["status"] != "in_progress":
        return jsonify({
            "verified": False,
            "error": "Invalid or completed examination session."
        }), 400

    now = datetime.utcnow().isoformat()

    db.execute(
        """
        UPDATE exam_sessions
        SET camera_verified_at = ?
        WHERE id = ?
        """,
        (now, session_id),
    )

    db.commit()

    return jsonify({
        "verified": True,
        "message": "Camera verification successful."
    }), 200


@student_bp.route(
    "/exam/<int:exam_id>/submit/<int:session_id>",
    methods=["POST"]
)
@login_required(role="student")
def submit_exam(exam_id, session_id):
    """Grade and finalize an examination session."""

    db = get_db()

    exam_session = db.execute(
        """
        SELECT *
        FROM exam_sessions
        WHERE id = ?
          AND exam_id = ?
          AND user_id = ?
        """,
        (session_id, exam_id, session["user_id"]),
    ).fetchone()

    if not exam_session:
        flash("Invalid examination session.", "danger")
        return redirect(url_for("student.dashboard"))

    if exam_session["status"] == "completed":
        flash("This examination has already been submitted.", "info")
        return redirect(url_for("student.dashboard"))

    # Require camera verification before accepting submission.
    if not exam_session["camera_verified_at"]:
        flash(
            "Camera verification is required before submitting the examination.",
            "danger"
        )
        return redirect(
            url_for("student.take_exam", exam_id=exam_id)
        )

    questions = db.execute(
        """
        SELECT id, correct_option
        FROM questions
        WHERE exam_id = ?
        """,
        (exam_id,),
    ).fetchall()

    score = 0

    for q in questions:
        selected = request.form.get(
            f"question_{q['id']}", ""
        ).strip().upper()

        if selected == q["correct_option"].upper():
            score += 1

    events = db.execute(
        """
        SELECT severity
        FROM suspicious_events
        WHERE session_id = ?
        """,
        (session_id,),
    ).fetchall()

    severity_weights = {
        "low": 5.0,
        "medium": 15.0,
        "high": 30.0
    }

    risk_score = min(
        100.0,
        sum(
            severity_weights.get(
                e["severity"].lower(), 10.0
            )
            for e in events
        )
    )

    db.execute(
        """
        UPDATE exam_sessions
        SET end_time = ?,
            score = ?,
            total_questions = ?,
            status = 'completed',
            risk_score = ?
        WHERE id = ?
        """,
        (
            datetime.utcnow().isoformat(),
            score,
            len(questions),
            risk_score,
            session_id,
        ),
    )

    db.commit()

    flash(
        f"Exam submitted! You scored {score} out of {len(questions)}.",
        "success"
    )

    return redirect(url_for("student.dashboard"))
