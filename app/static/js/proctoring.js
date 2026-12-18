
document.addEventListener("DOMContentLoaded", () => {
    const config = window.EXAM_CONFIG;

    const video = document.getElementById("webcam");
    const canvas = document.getElementById("captureCanvas");
    const cameraStatus = document.getElementById("camStatus");
    const cameraMessage = document.getElementById("cameraMessage");

    const retryButton = document.getElementById("retryCamera");
    const startButton = document.getElementById("startExam");
    const reconnectButton = document.getElementById("reconnectCamera");

    const cameraGate = document.getElementById("cameraGate");
    const examArea = document.getElementById("examArea");
    const cameraWarning = document.getElementById("cameraWarning");

    const examForm = document.getElementById("examForm");
    const timerDisplay = document.getElementById("timer");

    const faceStatus = document.getElementById("faceStatus");
    const faceCount = document.getElementById("faceCount");
    const mlRisk = document.getElementById("mlRisk");
    const alertLog = document.getElementById("alertLog");

    const headDirection = document.getElementById("headDirection");
    const mouthMovement = document.getElementById("mouthMovement");
    const studentNameDisplay = document.getElementById("proctorStudentName");
    const liveCameraContainer = document.getElementById("liveCameraContainer");

    let cameraStream = null;
    let cameraTrack = null;
    let examStarted = false;
    let cameraReady = false;
    let cameraPaused = false;
    let isSubmitting = false;

    let remainingSeconds = Number(config.durationMinutes) * 60;
    let timerInterval = null;
    let frameInterval = null;

    const recentAlerts = new Map();

    const context = canvas.getContext("2d", {
        willReadFrequently: true
    });

    if (studentNameDisplay) {
        studentNameDisplay.textContent = config.studentName || "Student";
    }

    function updateTimerDisplay() {
        const minutes = Math.floor(remainingSeconds / 60);
        const seconds = remainingSeconds % 60;

        timerDisplay.textContent =
            String(minutes).padStart(2, "0") + ":" +
            String(seconds).padStart(2, "0");
    }

    updateTimerDisplay();

    function addAlert(message, eventType = "general") {
        const now = Date.now();
        const previous = recentAlerts.get(eventType) || 0;

        // Avoid repeatedly showing the same alert every 3 seconds.
        if (now - previous < 10000) {
            return;
        }

        recentAlerts.set(eventType, now);

        const item = document.createElement("p");
        const name = config.studentName || "Student";

        item.textContent =
            "[" + new Date().toLocaleTimeString() + "] " +
            name + ": " + message;

        if (alertLog.querySelector("p") &&
            alertLog.textContent.includes("No alerts detected")) {
            alertLog.innerHTML = "";
        }

        alertLog.prepend(item);

        // Keep the display manageable.
        while (alertLog.children.length > 30) {
            alertLog.removeChild(alertLog.lastChild);
        }
    }

    async function reportClientEvent(eventType, details) {
        try {
            await fetch(config.eventUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    session_id: config.sessionId,
                    event_type: eventType,
                    details: details || ""
                })
            });
        } catch (error) {
            console.error("Could not report event:", error);
        }
    }

    function stopFrameCapture() {
        if (frameInterval !== null) {
            clearInterval(frameInterval);
            frameInterval = null;
        }
    }

    function stopTimer() {
        if (timerInterval !== null) {
            clearInterval(timerInterval);
            timerInterval = null;
        }
    }

    function startTimer() {
        if (timerInterval !== null || cameraPaused || !examStarted) {
            return;
        }

        timerInterval = setInterval(() => {
            if (cameraPaused || isSubmitting) {
                return;
            }

            remainingSeconds--;
            updateTimerDisplay();

            if (remainingSeconds <= 0) {
                stopTimer();
                submitExamAutomatically();
            }
        }, 1000);
    }

    function startFrameCapture() {
        stopFrameCapture();

        frameInterval = setInterval(() => {
            if (examStarted && !cameraPaused && !isSubmitting) {
                sendFrame();
            }
        }, 3000);

        sendFrame();
    }

    
async function sendFrame(preflight = false) {
    if (!cameraStream || !cameraTrack ||
        cameraTrack.readyState !== "live" ||
        video.readyState < 2 ||
        video.videoWidth === 0 ||
        video.videoHeight === 0 ||
        cameraPaused || (!preflight && !examStarted) || isSubmitting) {
        return null;
    }

    try {
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;

        context.drawImage(video, 0, 0, canvas.width, canvas.height);

        const frame = canvas.toDataURL("image/jpeg", 0.75);

        const response = await fetch(config.analyzeUrl, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                session_id: config.sessionId,
                frame: frame
            })
        });

        const data = await response.json();

        if (!response.ok) {
            console.error("Frame analysis failed:", data);
            return null;
        }

        if (faceStatus) {
            faceStatus.textContent = data.face_status || "Analyzing";
        }

        if (faceCount) {
            faceCount.textContent =
                data.face_count !== undefined ? data.face_count : "-";
        }

        if (headDirection) {
            headDirection.textContent =
                data.head_direction || "Unknown";
        }

        if (mouthMovement) {
            const ratio = Number(data.mouth_ratio || 0);
            mouthMovement.textContent =
                ratio > 0.12 ? "Movement detected" : "No significant movement";
        }

        if (mlRisk) {
            const risk = data.ml_risk_probability;

            mlRisk.textContent =
                risk !== undefined
                    ? Math.round(Number(risk) * 100) + "%"
                    : "-";
        }

        if (Array.isArray(data.alerts)) {
            data.alerts.forEach(alert => {
                if (typeof alert === "string") {
                    addAlert(alert);
                    return;
                }

                const message =
                    alert.details ||
                    alert.message ||
                    alert.event_type ||
                    "Suspicious activity detected";

                addAlert(message, alert.event_type || message);
            });
        }

        return data;

    } catch (error) {
        console.error("Frame capture error:", error);
        return null;
    }
}


    async function requestCamera() {
        cameraReady = false;
        startButton.disabled = true;
        startButton.style.opacity = "0.5";

        cameraStatus.textContent = "Requesting camera permission...";
        cameraMessage.textContent =
            "Please allow camera access in your browser.";

        try {
            if (!navigator.mediaDevices ||
                !navigator.mediaDevices.getUserMedia) {
                throw new Error(
                    "Camera access is not supported. Use a supported browser and secure connection."
                );
            }

            if (cameraStream) {
                cameraStream.getTracks().forEach(track => track.stop());
                cameraStream = null;
            }

            cameraStream = await navigator.mediaDevices.getUserMedia({
                video: {
                    width: { ideal: 640 },
                    height: { ideal: 480 },
                    facingMode: "user"
                },
                audio: false
            });

            cameraTrack = cameraStream.getVideoTracks()[0];

            video.srcObject = cameraStream;
            await video.play();

            if (!cameraTrack || cameraTrack.readyState !== "live") {
                throw new Error("Camera is not active. Please try again.");
            }

            cameraReady = true;
            cameraStatus.textContent = "Active";
            cameraMessage.textContent =
                "Camera detected successfully. You can now start the examination.";

            startButton.disabled = false;
            startButton.style.opacity = "1";

            cameraTrack.onended = handleCameraDisconnect;

        } catch (error) {
            console.error("Camera error:", error);

            cameraReady = false;
            cameraStatus.textContent = "Unavailable";
            cameraMessage.textContent =
                "Camera access failed: " + error.message +
                ". Allow camera permission and try again.";

            startButton.disabled = true;
            startButton.style.opacity = "0.5";
        }
    }

    
async function startExam() {
    if (!cameraReady || !cameraTrack ||
        cameraTrack.readyState !== "live") {
        cameraMessage.textContent =
            "A working camera is required before starting the exam.";
        return;
    }

    startButton.disabled = true;
    cameraMessage.textContent =
        "Checking webcam and AI face detection...";

    try {
        // Send the first frame before starting the examination.
        const frameResult = await sendFrame(true);

        if (!frameResult || Number(frameResult.face_count) < 1) {
            throw new Error(
                "Your face was not detected. Keep your face visible and try again."
            );
        }

        cameraMessage.textContent =
            "Face detected. Verifying camera with the server...";

        const response = await fetch(config.verifyUrl, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                camera_active: true
            })
        });

        const data = await response.json();

        if (!response.ok || !data.verified) {
            throw new Error(
                data.message || "Camera verification failed."
            );
        }

        examStarted = true;
        cameraPaused = false;

        if (liveCameraContainer) {
            liveCameraContainer.appendChild(video);
            video.style.display = "block";
            video.style.width = "100%";
            video.style.maxWidth = "480px";
            video.style.borderRadius = "12px";
        }

        cameraGate.style.display = "none";
        examArea.style.display = "block";

        cameraStatus.textContent = "Active";

        addAlert(
            "Camera and AI face verification successful. Examination started.",
            "exam_started"
        );

        startTimer();
        startFrameCapture();

    } catch (error) {
        console.error("Verification error:", error);

        cameraMessage.textContent =
            "Verification failed: " + error.message;

        startButton.disabled = false;
    }
}


    async function handleCameraDisconnect() {
        if (!examStarted || cameraPaused || isSubmitting) {
            return;
        }

        cameraPaused = true;

        stopTimer();
        stopFrameCapture();

        cameraStatus.textContent = "Disconnected";
        cameraWarning.style.display = "block";

        setExamControlsDisabled(true);

        addAlert(
            "Camera disconnected. Examination paused.",
            "camera_disconnected"
        );

        await reportClientEvent(
            "CAMERA_DISCONNECTED",
            "Camera disconnected during examination."
        );
    }

    async function reconnectCamera() {
        reconnectButton.disabled = true;
        cameraStatus.textContent = "Reconnecting...";

        try {
            if (cameraStream) {
                cameraStream.getTracks().forEach(track => track.stop());
            }

            cameraStream = await navigator.mediaDevices.getUserMedia({
                video: {
                    width: { ideal: 640 },
                    height: { ideal: 480 },
                    facingMode: "user"
                },
                audio: false
            });

            cameraTrack = cameraStream.getVideoTracks()[0];
            video.srcObject = cameraStream;
            await video.play();

            if (!cameraTrack || cameraTrack.readyState !== "live") {
                throw new Error("Camera did not reconnect.");
            }

            cameraTrack.onended = handleCameraDisconnect;

            cameraPaused = false;
            cameraReady = true;

            cameraWarning.style.display = "none";
            cameraStatus.textContent = "Active";

            setExamControlsDisabled(false);

            addAlert(
                "Camera reconnected. Examination resumed.",
                "camera_reconnected"
            );

            await reportClientEvent(
                "CAMERA_RECONNECTED",
                "Camera reconnected during examination."
            );

            startTimer();
            startFrameCapture();

        } catch (error) {
            console.error("Reconnect error:", error);

            cameraStatus.textContent = "Disconnected";
            addAlert(
                "Camera reconnection failed. Please try again.",
                "camera_reconnect_failed"
            );

        } finally {
            reconnectButton.disabled = false;
        }
    }

    function submitExamAutomatically() {
        if (cameraPaused || isSubmitting) {
            return;
        }

        addAlert(
            "Time is over. Submitting examination.",
            "time_over"
        );

        isSubmitting = true;
        stopTimer();
        stopFrameCapture();

        examForm.submit();
    }

    if (examForm) {
        examForm.addEventListener("submit", event => {
            if (!examStarted || cameraPaused || isSubmitting) {
                event.preventDefault();
                alert(
                    "The examination cannot be submitted while camera verification is incomplete or the camera is disconnected."
                );
                return;
            }

            isSubmitting = true;
            stopTimer();
            stopFrameCapture();
        });
    }

    retryButton.addEventListener("click", requestCamera);
    startButton.addEventListener("click", startExam);
    reconnectButton.addEventListener("click", reconnectCamera);

    // Screenshot keyboard shortcuts.
    document.addEventListener("keydown", event => {
        const key = event.key.toLowerCase();

        if (
            event.key === "PrintScreen" ||
            (event.ctrlKey && event.shiftKey && ["s", "i"].includes(key)) ||
            (event.metaKey && event.shiftKey && ["3", "4", "5"].includes(key))
        ) {
            reportClientEvent(
                "SCREENSHOT_ATTEMPT",
                "Screenshot keyboard shortcut detected."
            );

            addAlert(
                "Screenshot shortcut detected.",
                "screenshot_attempt"
            );
        }
    });

    // Tab visibility detection.
    document.addEventListener("visibilitychange", () => {
        if (!examStarted || isSubmitting) return;

        if (document.hidden) {
            reportClientEvent(
                "EXAM_TAB_HIDDEN",
                "Exam tab became hidden."
            );

            addAlert("Exam tab hidden.", "tab_hidden");
        } else {
            reportClientEvent(
                "EXAM_TAB_VISIBLE",
                "Exam tab became visible."
            );

            addAlert("Exam tab visible again.", "tab_visible");
        }
    });

    // Window focus detection.
    window.addEventListener("blur", () => {
        if (!examStarted || isSubmitting) return;

        reportClientEvent(
            "EXAM_WINDOW_LOST_FOCUS",
            "Exam window lost focus."
        );

        addAlert("Exam window lost focus.", "window_blur");
    });

    window.addEventListener("focus", () => {
        if (!examStarted || isSubmitting) return;

        reportClientEvent(
            "EXAM_WINDOW_FOCUS_RESTORED",
            "Exam window focus restored."
        );
    });

    // Request camera permission on page load.
    requestCamera();

    window.startProctoring = requestCamera;
});
