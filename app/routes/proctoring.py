
import traceback
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request, session

from app.database import get_db
from app.routes.auth import login_required
from app.services.proctor_ai import ProctorAI


proctoring_bp = Blueprint("proctoring", __name__, url_prefix="/api/proctor")

_proctor_ai = None
_consecutive_absent = {}


def get_proctor_ai():
    """Lazily initialize and return the ProctorAI singleton."""
    global _proctor_ai

    if _proctor_ai is None:
        _proctor_ai = ProctorAI(current_app.config["ML_MODEL_PATH"])

    return _proctor_ai


@proctoring_bp.route("/analyze", methods=["POST"])
@login_required(role="student")
def analyze_frame():
    """Analyze webcam frames and record AI alerts."""

    print("[PROCTOR ENDPOINT] /analyze called", flush=True)

    data = request.get_json(silent=True) or {}
    frame_data = data.get("frame")
    session_id = data.get("session_id")

    if not frame_data or not session_id:
        return jsonify({
            "face_count": 0,
            "face_status": "FRAME_NOT_RECEIVED",
            "ml_risk_probability": 0.0,
            "alerts": [],
        }), 400

    db = get_db()

    exam_session = db.execute(
        """
        SELECT id, status
        FROM exam_sessions
        WHERE id = ? AND user_id = ?
        """,
        (session_id, session["user_id"]),
    ).fetchone()

    if not exam_session or exam_session["status"] != "in_progress":
        return jsonify({
            "error": "Invalid or completed exam session"
        }), 400

    try:
        result = get_proctor_ai().analyze_frame(
            frame_data,
            session_id=session_id
        )

    except ValueError as exc:
        traceback.print_exc()

        return jsonify({
            "face_count": 0,
            "face_status": "FRAME_DECODE_ERROR",
            "ml_risk_probability": 0.0,
            "alerts": [],
            "error": str(exc),
        }), 400

    except Exception as exc:
        traceback.print_exc()

        return jsonify({
            "face_count": 0,
            "face_status": "DETECTION_ERROR",
            "ml_risk_probability": 0.0,
            "alerts": [],
            "error": str(exc),
        }), 500

    now_dt = datetime.utcnow()
    now = now_dt.isoformat()

    # Verify camera only after successful AI processing
    # and detection of at least one face.
    if (
        isinstance(result, dict)
        and isinstance(result.get("face_count"), (int, float))
        and result.get("face_count", 0) >= 1
        and result.get("face_status") not in (
            "CAMERA_UNAVAILABLE",
            "FRAME_NOT_RECEIVED",
            "FRAME_DECODE_ERROR",
            "DETECTION_ERROR",
        )
    ):
        db.execute(
            """
            UPDATE exam_sessions
            SET camera_verified_at = ?
            WHERE id = ?
              AND user_id = ?
              AND camera_verified_at IS NULL
              AND status = 'in_progress'
            """,
            (now, session_id, session["user_id"]),
        )
        db.commit()

    logged_any = False

    if result.get("face_status") == "CAMERA_UNAVAILABLE":
        _consecutive_absent[session_id] = 0

    elif result.get("face_count", 0) == 0:
        _consecutive_absent[session_id] = (
            _consecutive_absent.get(session_id, 0) + 1
        )

    else:
        _consecutive_absent[session_id] = 0

    for alert in result.get("alerts", []):

        if not isinstance(alert, dict):
            continue

        event_type = alert.get("event_type")

        if not event_type:
            continue

        if (
            event_type == "student_absent"
            and _consecutive_absent.get(session_id, 0) < 2
        ):
            continue

        recent = db.execute(
            """
            SELECT timestamp
            FROM suspicious_events
            WHERE session_id = ? AND event_type = ?
            ORDER BY id DESC LIMIT 1
            """,
            (session_id, event_type),
        ).fetchone()

        if recent:
            try:
                last_dt = datetime.fromisoformat(recent["timestamp"])

                if (now_dt - last_dt).total_seconds() < 10:
                    continue

            except (ValueError, TypeError):
                pass

        db.execute(
            """
            INSERT INTO suspicious_events
            (session_id, user_id, event_type, severity,
             details, confidence, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                session["user_id"],
                event_type,
                alert.get("severity", "low"),
                alert.get("details", "Suspicious activity detected"),
                alert.get("confidence", 0.0),
                now,
            ),
        )

        logged_any = True

    if logged_any:
        db.commit()

    return jsonify(result), 200


@proctoring_bp.route("/event", methods=["POST"])
@login_required(role="student")
def log_client_event():
    """Record browser-based proctoring events."""

    data = request.get_json(silent=True) or {}

    session_id = data.get("session_id")
    event_type = (data.get("event_type") or "").strip().upper()
    details = (data.get("details") or "").strip()

    allowed_events = {
        "SCREENSHOT_ATTEMPT": (
            "medium",
            "Possible screenshot attempt detected."
        ),
        "EXAM_WINDOW_LOST_FOCUS": (
            "low",
            "Student switched away from the examination window."
        ),
        "EXAM_WINDOW_FOCUS_RESTORED": (
            "low",
            "Student returned to the examination window."
        ),
        "EXAM_TAB_HIDDEN": (
            "low",
            "Examination tab became hidden or minimized."
        ),
        "EXAM_TAB_VISIBLE": (
            "low",
            "Examination tab became visible again."
        ),
        "CAMERA_DISCONNECTED": (
            "low",
            "Camera disconnected during the examination. Technical incident."
        ),
        "CAMERA_RECONNECTED": (
            "low",
            "Camera connection restored. Technical incident."
        ),
    }

    if not session_id or event_type not in allowed_events:
        return jsonify({
            "error": "Invalid session_id or event_type"
        }), 400

    db = get_db()

    exam_session = db.execute(
        """
        SELECT id, status
        FROM exam_sessions
        WHERE id = ? AND user_id = ?
        """,
        (session_id, session["user_id"]),
    ).fetchone()

    if not exam_session or exam_session["status"] != "in_progress":
        return jsonify({
            "error": "Invalid or completed exam session"
        }), 400

    severity, default_details = allowed_events[event_type]
    event_details = details or default_details

    now_dt = datetime.utcnow()
    now = now_dt.isoformat()

    recent = db.execute(
        """
        SELECT timestamp
        FROM suspicious_events
        WHERE session_id = ? AND event_type = ?
        ORDER BY id DESC LIMIT 1
        """,
        (session_id, event_type),
    ).fetchone()

    if recent:
        try:
            if (
                now_dt - datetime.fromisoformat(recent["timestamp"])
            ).total_seconds() < 5:
                return jsonify({
                    "logged": False,
                    "debounced": True
                }), 200

        except (ValueError, TypeError):
            pass

    db.execute(
        """
        INSERT INTO suspicious_events
        (session_id, user_id, event_type, severity,
         details, confidence, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            session["user_id"],
            event_type,
            severity,
            event_details,
            0.85,
            now,
        ),
    )

    db.commit()

    return jsonify({
        "logged": True,
        "event_type": event_type,
        "details": event_details
    }), 201
