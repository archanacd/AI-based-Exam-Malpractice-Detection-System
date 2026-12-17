# AI-Based Online Examination Malpractice Detection System

A complete web application built with **Python, Flask, OpenCV, MediaPipe, scikit-learn, SQLite, HTML, CSS, and JavaScript** for real-time AI-powered online examination proctoring.

## Features
- **Student Registration & Login** with password hashing and role-based access control.
- **Student Examination Dashboard** showing available exams and past exam history.
- **Timed Online Examination** with multiple-choice questions and auto-submit on timeout.
- **Real-Time AI Proctoring** via webcam:
  - Face detection & student absence detection (MediaPipe Face Detection)
  - Multiple-face detection
  - Head movement monitoring (3D head pose estimation with `cv2.solvePnP`)
  - Gaze direction monitoring (MediaPipe Face Mesh iris landmarks)
  - Machine Learning risk scoring (`scikit-learn` RandomForestClassifier)
- **SQLite Persistence** for users, exams, questions, exam sessions, and suspicious events.
- **Admin Dashboard** with aggregate statistics, student exam reports, and detailed suspicious activity logs.

## Installation & Setup

1. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Run the application:**
   ```powershell
   python run.py
   ```

4. **Open in your browser:**
   Navigate to `http://127.0.0.1:5000`

## Administrator Account

The administrator password is configured securely
using the ADMIN_PASSWORD environment variable.
