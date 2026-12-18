
import base64
import logging
import threading
from collections import deque

import cv2
import mediapipe as mp
import numpy as np

logger = logging.getLogger(__name__)


class ProctorAI:
    """Webcam proctoring using MediaPipe Face Mesh and OpenCV."""

    def __init__(self, model_path=None):
        self.face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )

        self.clahe = cv2.createCLAHE(
            clipLimit=2.0,
            tileGridSize=(8, 8)
        )

        self.face_mesh = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=True,
            max_num_faces=5,
            refine_landmarks=True,
            min_detection_confidence=0.5
        )

        self.lock = threading.RLock()
        self.session_states = {}

    @staticmethod
    def _decode_frame(image_data_url):
        if "," in image_data_url:
            image_data_url = image_data_url.split(",", 1)[1]

        img_bytes = base64.b64decode(image_data_url)
        np_arr = np.frombuffer(img_bytes, np.uint8)

        return cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

    def _get_state(self, session_id):
        key = str(session_id or "default")

        if key not in self.session_states:
            self.session_states[key] = {
                "mouth_history": deque(maxlen=8),
                "last_head_direction": "CENTER",
            }

        return self.session_states[key]

    @staticmethod
    def _estimate_head_direction(landmarks, width, height):
        """
        Estimate head orientation from facial landmarks.
        Angles are approximate behavioural indicators, not proof.
        """

        indices = [1, 152, 33, 263, 61, 291]

        image_points = np.array([
            [
                landmarks[i].x * width,
                landmarks[i].y * height
            ]
            for i in indices
        ], dtype=np.float64)

        model_points = np.array([
            (0.0, 0.0, 0.0),
            (0.0, -63.6, -12.5),
            (-43.3, 32.7, -26.0),
            (43.3, 32.7, -26.0),
            (-28.9, -28.9, -24.1),
            (28.9, -28.9, -24.1)
        ], dtype=np.float64)

        focal_length = float(width)
        camera_matrix = np.array([
            [focal_length, 0, width / 2],
            [0, focal_length, height / 2],
            [0, 0, 1]
        ], dtype=np.float64)

        distortion = np.zeros((4, 1))

        success, rotation_vector, _ = cv2.solvePnP(
            model_points,
            image_points,
            camera_matrix,
            distortion,
            flags=cv2.SOLVEPNP_ITERATIVE
        )

        if not success:
            return "UNKNOWN", 0.0, 0.0

        rotation_matrix, _ = cv2.Rodrigues(rotation_vector)
        angles = cv2.RQDecomp3x3(rotation_matrix)[0]

        pitch = float(angles[0])
        yaw = float(angles[1])

        if yaw > 18:
            direction = "RIGHT"
        elif yaw < -18:
            direction = "LEFT"
        elif pitch > 15:
            direction = "DOWN"
        elif pitch < -15:
            direction = "UP"
        else:
            direction = "CENTER"

        return direction, yaw, pitch

    @staticmethod
    def _mouth_ratio(landmarks):
        """
        Calculate approximate mouth opening ratio.
        This detects mouth movement, not actual speech.
        """

        upper = landmarks[13]
        lower = landmarks[14]
        left = landmarks[61]
        right = landmarks[291]

        vertical = np.linalg.norm([
            upper.x - lower.x,
            upper.y - lower.y
        ])

        horizontal = np.linalg.norm([
            left.x - right.x,
            left.y - right.y
        ])

        if horizontal < 0.0001:
            return 0.0

        return float(vertical / horizontal)

    def analyze_frame(self, image_data_url, session_id=None):
        frame = self._decode_frame(image_data_url)

        if frame is None:
            raise ValueError("Invalid webcam frame received.")

        height, width, _ = frame.shape
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        if float(np.std(gray)) < 4.0:
            return {
                "face_count": 0,
                "face_status": "CAMERA_UNAVAILABLE",
                "head_direction": "UNKNOWN",
                "head_offset_x": 0.0,
                "head_offset_y": 0.0,
                "eye_count": 0,
                "mouth_ratio": 0.0,
                "ml_risk_probability": 0.0,
                "ml_suspicious": False,
                "alerts": []
            }

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        with self.lock:
            results = self.face_mesh.process(rgb)

            state = self._get_state(session_id)

        mesh_faces = (
            results.multi_face_landmarks
            if results.multi_face_landmarks
            else []
        )

        # Use Haar detection as a fallback if Face Mesh finds no face.
        if not mesh_faces:
            enhanced = self.clahe.apply(gray)
            fallback_faces = self.face_cascade.detectMultiScale(
                enhanced,
                scaleFactor=1.1,
                minNeighbors=3,
                minSize=(30, 30)
            )
            face_count = len(fallback_faces)
        else:
            face_count = len(mesh_faces)

        alerts = []
        head_direction = "UNKNOWN"
        head_offset_x = 0.0
        head_offset_y = 0.0
        mouth_ratio = 0.0
        eye_count = 0

        if face_count == 0:
            face_status = "NO_FACE_DETECTED"

            alerts.append({
                "event_type": "student_absent",
                "severity": "high",
                "details": "No face detected in the webcam frame.",
                "confidence": 0.95
            })

        elif face_count > 1:
            face_status = "MULTIPLE_FACES_DETECTED"

            alerts.append({
                "event_type": "multiple_faces",
                "severity": "high",
                "details": (
                    f"{face_count} faces detected in the webcam frame."
                ),
                "confidence": 0.92
            })

        else:
            face_status = "FACE_DETECTED"

        if mesh_faces:
            landmarks = mesh_faces[0].landmark

            head_direction, yaw, pitch = (
                self._estimate_head_direction(
                    landmarks,
                    width,
                    height
                )
            )

            nose = landmarks[1]
            head_offset_x = abs(float(nose.x) - 0.5)
            head_offset_y = abs(float(nose.y) - 0.5)

            if head_direction not in ("CENTER", "UNKNOWN"):
                alerts.append({
                    "event_type": "head_direction",
                    "severity": "medium",
                    "details": (
                        f"Student head direction estimated as "
                        f"{head_direction} "
                        f"(yaw={yaw:.1f}, pitch={pitch:.1f})."
                    ),
                    "confidence": 0.80
                })

            # Approximate mouth movement tracking.
            mouth_ratio = self._mouth_ratio(landmarks)

            with self.lock:
                state["mouth_history"].append(mouth_ratio)

                history = list(state["mouth_history"])

            if len(history) >= 5:
                mouth_variation = max(history) - min(history)

                if mouth_variation > 0.08 and mouth_ratio > 0.12:
                    alerts.append({
                        "event_type": "possible_speaking",
                        "severity": "medium",
                        "details": (
                            "Repeated mouth movement detected. "
                            "Possible speaking activity; manual review "
                            "is recommended."
                        ),
                        "confidence": 0.70
                    })

        # A transparent heuristic indicator, not a trained or validated
        # malpractice probability. The legacy response key is retained
        # for compatibility with the existing frontend.
        risk_score = 0.0

        for alert in alerts:
            if alert["severity"] == "high":
                risk_score += 0.45
            elif alert["severity"] == "medium":
                risk_score += 0.20

        risk_score = min(risk_score, 1.0)

        return {
            "face_count": int(face_count),
            "face_status": face_status,
            "head_direction": head_direction,
            "head_offset_x": round(head_offset_x, 3),
            "head_offset_y": round(head_offset_y, 3),
            "eye_count": eye_count,
            "mouth_ratio": round(mouth_ratio, 3),
            "ml_risk_probability": round(risk_score, 3),
            "ml_suspicious": bool(risk_score >= 0.45),
            "alerts": alerts
        }
