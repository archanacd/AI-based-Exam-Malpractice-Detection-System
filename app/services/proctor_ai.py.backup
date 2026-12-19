import base64
import logging
import os
import pickle
import cv2
import numpy as np
from sklearn.ensemble import RandomForestClassifier

logger = logging.getLogger(__name__)


class ProctorAI:
    """Real-time AI proctoring engine using OpenCV and scikit-learn."""

    def __init__(self, model_path: str):
        self.model_path = model_path
        self.face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        self.face_cascade_alt = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml"
        )
        self.face_cascade_alt1 = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_alt.xml"
        )
        self.eye_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_eye.xml"
        )
        self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        self.classifier = self._load_or_train_model()

    def _load_or_train_model(self):
        """Load the trained ML classifier or train a baseline RandomForest model."""
        if os.path.exists(self.model_path):
            with open(self.model_path, "rb") as f:
                return pickle.load(f)

        os.makedirs(os.path.dirname(self.model_path), exist_ok=True)
        rng = np.random.default_rng(42)

        # Features: [face_count, head_offset_x, head_offset_y, eye_count]
        normal_samples = np.column_stack([
            np.ones(300),
            rng.uniform(0.0, 0.15, 300),
            rng.uniform(0.0, 0.15, 300),
            rng.integers(1, 3, 300),
        ])
        normal_labels = np.zeros(300, dtype=int)

        absent_samples = np.column_stack([
            np.zeros(80),
            rng.uniform(0.0, 0.1, 80),
            rng.uniform(0.0, 0.1, 80),
            np.zeros(80),
        ])
        multi_face_samples = np.column_stack([
            rng.integers(2, 4, 80),
            rng.uniform(0.0, 0.3, 80),
            rng.uniform(0.0, 0.3, 80),
            rng.integers(2, 5, 80),
        ])
        head_turn_samples = np.column_stack([
            np.ones(80),
            rng.uniform(0.28, 0.5, 80),
            rng.uniform(0.25, 0.5, 80),
            rng.integers(0, 2, 80),
        ])
        gaze_samples = np.column_stack([
            np.ones(80),
            rng.uniform(0.1, 0.25, 80),
            rng.uniform(0.1, 0.25, 80),
            np.zeros(80),
        ])

        X = np.vstack([normal_samples, absent_samples, multi_face_samples, head_turn_samples, gaze_samples])
        y = np.concatenate([normal_labels, np.ones(320, dtype=int)])

        clf = RandomForestClassifier(n_estimators=100, random_state=42)
        clf.fit(X, y)

        with open(self.model_path, "wb") as f:
            pickle.dump(clf, f)

        return clf

    @staticmethod
    def _decode_frame(image_data_url: str):
        """Decode a base64 data URL into an OpenCV BGR image."""
        if "," in image_data_url:
            image_data_url = image_data_url.split(",", 1)[1]
        img_bytes = base64.b64decode(image_data_url)
        np_arr = np.frombuffer(img_bytes, np.uint8)
        return cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

    def analyze_frame(self, image_data_url: str) -> dict:
        """Analyze a webcam frame and return real detection results and ML risk prediction."""
        frame = self._decode_frame(image_data_url)
        if frame is None:
            raise ValueError("Invalid image frame received.")

        img_h, img_w, _ = frame.shape
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_val = float(np.mean(gray))
        min_val = int(np.min(gray))
        max_val = int(np.max(gray))
        std_val = float(np.std(gray))

        print(
            f"[PROCTOR AI] Decoded frame: {img_w}x{img_h} | mean={mean_val:.1f} min={min_val} max={max_val} std={std_val:.2f}",
            flush=True,
        )

        # Save one frame locally for visual inspection
        try:
            debug_path = os.path.join(os.path.dirname(self.model_path), "..", "instance", "last_debug_frame.jpg")
            os.makedirs(os.path.dirname(debug_path), exist_ok=True)
            cv2.imwrite(debug_path, frame)
        except Exception:
            pass

        # Do not classify a blank/uniform camera frame as student absence
        if std_val < 4.0:
            return {
                "face_count": 0,
                "face_status": "CAMERA_UNAVAILABLE",
                "head_offset_x": 0.0,
                "head_offset_y": 0.0,
                "eye_count": 0,
                "ml_risk_probability": 0.0,
                "ml_suspicious": False,
                "alerts": [],
            }

        # Test raw grayscale first, then CLAHE-enhanced grayscale
        faces_default_raw = self.face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(30, 30))
        faces_alt2_raw = self.face_cascade_alt.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(30, 30)) if not self.face_cascade_alt.empty() else ()
        faces_alt1_raw = self.face_cascade_alt1.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(30, 30)) if not self.face_cascade_alt1.empty() else ()

        print(
            f"[PROCTOR AI] Raw gray counts -> default={len(faces_default_raw)} alt2={len(faces_alt2_raw)} alt1={len(faces_alt1_raw)}",
            flush=True,
        )

        faces = faces_default_raw if len(faces_default_raw) > 0 else (faces_alt2_raw if len(faces_alt2_raw) > 0 else faces_alt1_raw)

        if len(faces) == 0:
            proc_gray = cv2.convertScaleAbs(gray, alpha=1.6, beta=35) if mean_val < 60.0 else gray
            gray_eq = self.clahe.apply(proc_gray)
            faces_default_eq = self.face_cascade.detectMultiScale(gray_eq, scaleFactor=1.1, minNeighbors=2, minSize=(30, 30))
            faces_alt2_eq = self.face_cascade_alt.detectMultiScale(gray_eq, scaleFactor=1.1, minNeighbors=2, minSize=(30, 30)) if not self.face_cascade_alt.empty() else ()
            faces_alt1_eq = self.face_cascade_alt1.detectMultiScale(gray_eq, scaleFactor=1.1, minNeighbors=2, minSize=(30, 30)) if not self.face_cascade_alt1.empty() else ()
            print(
                f"[PROCTOR AI] Enhanced gray counts -> default={len(faces_default_eq)} alt2={len(faces_alt2_eq)} alt1={len(faces_alt1_eq)}",
                flush=True,
            )
            faces = faces_default_eq if len(faces_default_eq) > 0 else (faces_alt2_eq if len(faces_alt2_eq) > 0 else faces_alt1_eq)

        face_count = int(len(faces))
        print(f"[PROCTOR AI] OpenCV detected faces={face_count}", flush=True)

        if face_count == 0:
            face_status = "NO_FACE_DETECTED"
        elif face_count == 1:
            face_status = "FACE_DETECTED"
        else:
            face_status = "MULTIPLE_FACES_DETECTED"

        alerts = []
        head_offset_x = 0.0
        head_offset_y = 0.0
        eye_count = 0

        if face_count == 0:
            alerts.append({
                "event_type": "student_absent",
                "severity": "high",
                "details": "No face detected in webcam frame.",
                "confidence": 0.95,
            })
        elif face_count > 1:
            alerts.append({
                "event_type": "multiple_faces",
                "severity": "high",
                "details": f"Multiple faces ({face_count}) detected in frame.",
                "confidence": 0.92,
            })

        if face_count >= 1:
            x, y, w, h = faces[0]
            face_cx = (x + w / 2.0) / img_w
            face_cy = (y + h / 2.0) / img_h
            head_offset_x = abs(face_cx - 0.5)
            head_offset_y = abs(face_cy - 0.5)

            if head_offset_x > 0.25 or head_offset_y > 0.25:
                alerts.append({
                    "event_type": "head_movement",
                    "severity": "medium",
                    "details": f"Significant head movement/off-center position (dx={head_offset_x:.2f}, dy={head_offset_y:.2f}).",
                    "confidence": 0.85,
                })

            roi_gray = gray[y : y + h, x : x + w]
            eyes = self.eye_cascade.detectMultiScale(roi_gray, scaleFactor=1.1, minNeighbors=5, minSize=(20, 20))
            eye_count = int(len(eyes))

            if eye_count == 0:
                alerts.append({
                    "event_type": "gaze_deviation",
                    "severity": "medium",
                    "details": "Eyes not detected looking at screen (gaze deviation).",
                    "confidence": 0.80,
                })

        features = np.array([[face_count, head_offset_x, head_offset_y, eye_count]])
        ml_prob = float(self.classifier.predict_proba(features)[0][1])
        ml_suspicious = bool(ml_prob >= 0.65)

        return {
            "face_count": face_count,
            "face_status": face_status,
            "head_offset_x": round(head_offset_x, 3),
            "head_offset_y": round(head_offset_y, 3),
            "eye_count": eye_count,
            "ml_risk_probability": round(ml_prob, 3),
            "ml_suspicious": ml_suspicious,
            "alerts": alerts,
        }
