import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get(
        "SECRET_KEY",
        "local-development-key"
    )

    DATABASE_PATH = os.environ.get(
        "DATABASE_PATH",
        os.path.join(BASE_DIR, "instance", "exam_proctoring.db")
    )

    ML_MODEL_PATH = os.path.join(
        BASE_DIR,
        "models",
        "malpractice_classifier.pkl"
    )

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    EXAM_DURATION_MINUTES = 15