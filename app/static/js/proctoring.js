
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

    let cameraStream = null;
    let cameraTrack = null;
    let examStarted = false;
    let cameraReady = false;
    let cameraPaused = false;
    let isSubmitting = false;

    let remainingSeconds = Number(config.durationMinutes) * 60;
    let timerInterval = null;
    let frameInterval = null;

    const context = canvas.getContext("2d", {
        willReadFrequently: true
    });

    function updateTimerDisplay() {
        const minutes = Math.floor(remainingSeconds / 60);
        const seconds = remainingSeconds % 60;

        timerDisplay.textContent =
            String(minutes).padStart(2, "0") + ":" +
            String(seconds).padStart(2, "0");
    }

    updateTimerDisplay();

    function addAlert(message) {
        const item = document.createElement("p");
        item.textContent =
            "[" + new Date().toLocaleTimeString() + "] " + message;

        if (alertLog.querySelector("p") &&
            alertLog.textContent.includes("No alerts detected")) {
            alertLog.innerHTML = "";
        }

        alertLog.prepend(item);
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

    async function sendFrame() {
        if (!cameraStream || !cameraTrack ||
            cameraTrack.readyState !== "live" ||
            video.readyState < 2 ||
            video.videoWidth === 0 ||
            video.videoHeight === 0 ||
            cameraPaused || !examStarted || isSubmitting) {
            return;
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
                return;
            }

            if (faceStatus) {
                faceStatus.textContent = data.face_status || "Analyzing";
            }

            if (faceCount) {
                faceCount.textContent =
                    data.face_count !== undefined ? data.face_count : "-";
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
                    const message =
                        typeof alert === "string"
                            ? alert
                            : alert.message || alert.event_type || "Suspicious activity detected";

                    addAlert(message);
                });
            }

        } catch (error) {
            console.error("Frame capture error:", error);
        }
    }

    function setExamControlsDisabled(disabled) {
        if (!examForm) return;

        examForm.querySelectorAll("input, button").forEach(control => {
            control.disabled = disabled;
        });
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
                throw new Error("Camera access is not supported. Use a supported browser and a secure connection.");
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
                "Camera detected successfully. You can now verify and start the examination.";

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
        cameraMessage.textContent = "Verifying your camera...";

        try {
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
                throw new Error(data.message || "Camera verification failed.");
            }

            examStarted = true;
            cameraPaused = false;

            cameraGate.style.display = "none";
            examArea.style.display = "block";

            cameraStatus.textContent = "Active";
            addAlert("Camera verification successful. Examination started.");

            startTimer();
            startFrameCapture();

        } catch (error) {
            console.error("Verification error:", error);

            cameraMessage.textContent =
                "Verification failed: " + error.message +
                ". Please retry.";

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

        addAlert("Camera disconnected. Examination paused.");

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

            addAlert("Camera reconnected. Examination resumed.");

            await reportClientEvent(
                "CAMERA_RECONNECTED",
                "Camera reconnected during examination."
            );

            startTimer();
            startFrameCapture();

        } catch (error) {
            console.error("Reconnect error:", error);

            cameraStatus.textContent = "Disconnected";
            addAlert("Camera reconnection failed. Please try again.");

        } finally {
            reconnectButton.disabled = false;
        }
    }

    function submitExamAutomatically() {
        if (cameraPaused || isSubmitting) {
            return;
        }

        addAlert("Time is over. Submitting examination.");

        isSubmitting = true;
        stopTimer();
        stopFrameCapture();

        examForm.submit();
    }

    if (examForm) {
        examForm.addEventListener("submit", event => {
            if (!examStarted || cameraPaused || isSubmitting) {
                event.preventDefault();
                alert("The examination cannot be submitted while camera verification is incomplete or the camera is disconnected.");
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

    // Detect screenshot keyboard shortcuts.
    document.addEventListener("keydown", event => {
        const key = event.key.toLowerCase();

        if (
            (event.key === "PrintScreen") ||
            (event.ctrlKey && event.shiftKey && ["s", "i"].includes(key)) ||
            (event.metaKey && event.shiftKey && ["3", "4", "5"].includes(key))
        ) {
            reportClientEvent(
                "SCREENSHOT_ATTEMPT",
                "Screenshot keyboard shortcut detected."
            );

            addAlert("Screenshot shortcut detected.");
        }
    });

    // Detect when the exam tab is hidden.
    document.addEventListener("visibilitychange", () => {
        if (!examStarted || isSubmitting) return;

        if (document.hidden) {
            reportClientEvent(
                "EXAM_TAB_HIDDEN",
                "Exam tab became hidden."
            );

            addAlert("Exam tab hidden.");
        } else {
            reportClientEvent(
                "EXAM_TAB_VISIBLE",
                "Exam tab became visible."
            );

            addAlert("Exam tab visible again.");
        }
    });

    // Detect browser window focus changes.
    window.addEventListener("blur", () => {
        if (!examStarted || isSubmitting) return;

        reportClientEvent(
            "EXAM_WINDOW_LOST_FOCUS",
            "Exam window lost focus."
        );

        addAlert("Exam window lost focus.");
    });

    window.addEventListener("focus", () => {
        if (!examStarted || isSubmitting) return;

        reportClientEvent(
            "EXAM_WINDOW_FOCUS_RESTORED",
            "Exam window focus restored."
        );
    });

    // Ask for camera permission when the page loads.
    requestCamera();

    // Keep this function available for manual testing.
    window.startProctoring = requestCamera;
});
