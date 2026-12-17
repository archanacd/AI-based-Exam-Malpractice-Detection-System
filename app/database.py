import os
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash
from flask import current_app, g


def get_db():
    """Get a SQLite database connection for the current request."""
    if "db" not in g:
        db_path = current_app.config["DATABASE_PATH"]
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        g.db = sqlite3.connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(e=None):
    """Close the database connection at the end of the request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create database tables and seed initial data if empty."""
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            student_id TEXT UNIQUE,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL DEFAULT 15,
            total_marks INTEGER NOT NULL DEFAULT 10,
            is_published INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            exam_id INTEGER NOT NULL,
            question_text TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT NOT NULL,
            option_d TEXT NOT NULL,
            correct_option TEXT NOT NULL,
            FOREIGN KEY (exam_id) REFERENCES exams (id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS exam_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            exam_id INTEGER NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT,
            score INTEGER DEFAULT 0,
            total_questions INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'in_progress',
            risk_score REAL DEFAULT 0.0,
            question_order TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            FOREIGN KEY (exam_id) REFERENCES exams (id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS suspicious_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            details TEXT NOT NULL,
            confidence REAL DEFAULT 0.0,
            timestamp TEXT NOT NULL,
            FOREIGN KEY (session_id) REFERENCES exam_sessions (id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )

    # Ensure new columns exist on pre-existing databases
    exam_cols = [row["name"] for row in db.execute("PRAGMA table_info(exams)").fetchall()]
    if "total_marks" not in exam_cols:
        db.execute("ALTER TABLE exams ADD COLUMN total_marks INTEGER NOT NULL DEFAULT 10")
    if "is_published" not in exam_cols:
        db.execute("ALTER TABLE exams ADD COLUMN is_published INTEGER NOT NULL DEFAULT 1")

    cols = [row["name"] for row in db.execute("PRAGMA table_info(exam_sessions)").fetchall()]

    if "question_order" not in cols:
        db.execute("ALTER TABLE exam_sessions ADD COLUMN question_order TEXT")

    if "camera_verified_at" not in cols:
        db.execute("ALTER TABLE exam_sessions ADD COLUMN camera_verified_at TEXT")
    now = datetime.utcnow().isoformat()

    # Seed default admin if not present
    admin = db.execute(
        "SELECT id FROM users WHERE email = ?",
        ("admin@exam.edu",)
    ).fetchone()

    if not admin:
        admin_password = os.environ.get("ADMIN_PASSWORD")
        if not admin_password:
            raise RuntimeError("ADMIN_PASSWORD environment variable is required.")

        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role, student_id, created_at)
            VALUES (?, ?, ?, 'admin', 'ADMIN-001', ?)
            """,
            (
                "System Administrator",
                "admin@exam.edu",
                generate_password_hash(admin_password),
                now,
            ),
        )

    # Seed sample exam and questions if none exist
    exam = db.execute("SELECT id FROM exams LIMIT 1").fetchone()
    if not exam:
        cursor = db.execute(
            """
            INSERT INTO exams (title, description, duration_minutes, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                "AI & Machine Learning Fundamentals",
                "Assessment covering supervised learning, computer vision, neural networks, and model evaluation.",
                15,
                now,
            ),
        )
        exam_id = cursor.lastrowid
        sample_questions = [
            (
                "Which algorithm is commonly used for binary classification problems?",
                "K-Means Clustering",
                "Logistic Regression",
                "Principal Component Analysis",
                "Apriori",
                "B",
            ),
            (
                "What does OpenCV primarily stand for?",
                "Open Computer Vision",
                "Optical Control Vector",
                "Open Cognitive Verification",
                "Object Classification View",
                "A",
            ),
            (
                "In machine learning, what is overfitting?",
                "Model performs poorly on both training and test data",
                "Model learns training noise and fails to generalize to unseen data",
                "Model has too few parameters to capture patterns",
                "Model trains faster than expected",
                "B",
            ),
            (
                "Which metric is most appropriate for evaluating an imbalanced binary classifier?",
                "Accuracy alone",
                "Mean Squared Error",
                "F1-Score and ROC-AUC",
                "R-Squared",
                "C",
            ),
            (
                "What is the primary purpose of MediaPipe Face Mesh?",
                "Audio transcription",
                "Real-time 3D facial landmark estimation",
                "Text tokenization",
                "Database indexing",
                "B",
            ),
            (
                "Which activation function outputs values between 0 and 1?",
                "ReLU",
                "Tanh",
                "Sigmoid",
                "Leaky ReLU",
                "C",
            ),
            (
                "What does 'supervised learning' require during training?",
                "Unlabeled data only",
                "Labeled input-output pairs",
                "A reward signal from an environment",
                "No training data",
                "B",
            ),
            (
                "Which technique reduces dimensionality while preserving variance?",
                "PCA (Principal Component Analysis)",
                "Random Forest",
                "Gradient Boosting",
                "Naive Bayes",
                "A",
            ),
            (
                "In SQLite, which SQL command is used to retrieve data from a table?",
                "INSERT",
                "UPDATE",
                "SELECT",
                "DROP",
                "C",
            ),
            (
                "What is the role of a validation set in machine learning?",
                "To tune hyperparameters and prevent overfitting",
                "To replace the training set",
                "To store user passwords",
                "To deploy the model to production",
                "A",
            ),
        ]
        db.executemany(
            """
            INSERT INTO questions (exam_id, question_text, option_a, option_b, option_c, option_d, correct_option)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [(exam_id, *q) for q in sample_questions],
        )

    db.commit()
