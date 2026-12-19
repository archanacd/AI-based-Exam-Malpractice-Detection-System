console.log("PROCTORING FILE EXECUTED");
(function () {
  const config = window.EXAM_CONFIG;
  if (!config) return;

  const video = document.getElementById("webcam");
  const canvas = document.getElementById("captureCanvas");
  const ctx = canvas ? canvas.getContext("2d", { willReadFrequently: true }) : null;
  const camStatus = document.getElementById("camStatus");
  const faceStatusEl = document.getElementById("faceStatus");
  const faceCountEl = document.getElementById("faceCount");
  const mlRiskEl = document.getElementById("mlRisk");
  const alertLog = document.getElementById("alertLog");
  const timerEl = document.getElementById("timer");
  const examForm = document.getElementById("examForm");

  let isSubmitting = false;
  let proctorInterval = null;
  const lastAlertTimes = {};
  const ALERT_COOLDOWN_MS = 10000;
  const lastClientEventTimes = {};
  const CLIENT_EVENT_DEBOUNCE_MS = 5000;

  // Countdown timer
  let remainingSeconds = config.durationMinutes * 60;
  const timerInterval = setInterval(() => {
    remainingSeconds -= 1;
    if (remainingSeconds <= 0) {
      clearInterval(timerInterval);
      if (!isSubmitting) {
        isSubmitting = true;
        examForm.submit();
      }
      return;
    }
    const mins = Math.floor(remainingSeconds / 60);
    const secs = remainingSeconds % 60;
    timerEl.textContent = `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }, 1000);

  examForm.addEventListener("submit", () => {
    isSubmitting = true;
    if (proctorInterval) clearInterval(proctorInterval);
  });

  function appendAlert(alert) {
    const key = alert.event_type || "general";
    const now = Date.now();
    if (lastAlertTimes[key] && now - lastAlertTimes[key] < ALERT_COOLDOWN_MS) {
      return;
    }
    lastAlertTimes[key] = now;

    if (alertLog.querySelector("p")) {
      alertLog.innerHTML = "";
    }
    const item = document.createElement("div");
    item.className = "alert-item";
    const time = new Date().toLocaleTimeString();
    item.textContent = `[${time}] ${alert.details}`;
    alertLog.prepend(item);
  }

  async function sendFrame() {
    console.log("[PROCTOR STAGE 3A] sendFrame() called", {
      isSubmitting,
      readyState: video ? video.readyState : null,
      width: video ? video.videoWidth : null,
      height: video ? video.videoHeight : null,
    });
    if (isSubmitting || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;

    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    const frameData = canvas.toDataURL("image/jpeg", 0.7);
    console.log("[PROCTOR STAGE 3B] Frame captured:", {
      width: canvas.width,
      height: canvas.height,
      bytes: frameData.length,
    });

    try {
      const response = await fetch(config.analyzeUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: config.sessionId,
          frame: frameData,
        }),
      });

      const data = await response.json();
      console.log("[PROCTOR STAGE 4] API response:", {
        url: config.analyzeUrl,
        status: response.status,
        data,
      });

      if (!response.ok) {
        if (faceStatusEl && data.face_status) {
          faceStatusEl.textContent = data.face_status;
          faceStatusEl.style.color = "#dc2626";
        }
        return;
      }

      faceCountEl.textContent = data.face_count;
      if (faceStatusEl && data.face_status) {
        faceStatusEl.textContent = data.face_status;
        faceStatusEl.style.color = data.face_count === 1 ? "#16a34a" : "#dc2626";
        faceStatusEl.style.fontWeight = "600";
      }
      mlRiskEl.textContent = `${Math.round((data.ml_risk_probability || 0) * 100)}%`;

      if (Array.isArray(data.alerts)) {
        data.alerts.forEach(appendAlert);
      }
    } catch (err) {
      console.error("Proctoring frame analysis error:", err);
    }
  }

  async function startProctoring() {
    console.log("[PROCTOR INIT] Starting AI proctoring...");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      console.error("[PROCTOR INIT] Failed: navigator.mediaDevices.getUserMedia not supported.");
      camStatus.textContent = "Webcam API not supported in this browser.";
      camStatus.style.color = "#dc2626";
      if (faceStatusEl) {
        faceStatusEl.textContent = "Camera Unavailable";
        faceStatusEl.style.color = "#dc2626";
      }
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
        audio: false,
      });

      const videoTrack = stream.getVideoTracks()[0];
      console.log("[PROCTOR STAGE 1] Camera track:", {
        readyState: videoTrack ? videoTrack.readyState : null,
        enabled: videoTrack ? videoTrack.enabled : null,
        settings: videoTrack ? videoTrack.getSettings() : null,
      });
      if (!videoTrack || videoTrack.readyState !== "live" || !videoTrack.enabled) {
        camStatus.textContent = "Camera track not live.";
        camStatus.style.color = "#dc2626";
        if (faceStatusEl) {
          faceStatusEl.textContent = "CAMERA_UNAVAILABLE";
          faceStatusEl.style.color = "#dc2626";
        }
        return;
      }

      video.autoplay = true;
      video.muted = true;
      video.playsInline = true;
      video.srcObject = stream;

      try {
        await video.play();
        console.log("[PROCTOR STAGE 2] Video preview:", {
          hasSrcObject: Boolean(video.srcObject),
          readyState: video.readyState,
          videoWidth: video.videoWidth,
          videoHeight: video.videoHeight,
        });
      } catch (playErr) {
        console.warn("[PROCTOR STAGE 2] video.play() warning:", playErr);
      }

      camStatus.textContent = "Active";
      camStatus.style.color = "#16a34a";

      videoTrack.onended = () => {
        camStatus.textContent = "Camera disconnected.";
        camStatus.style.color = "#dc2626";
        if (faceStatusEl) faceStatusEl.textContent = "CAMERA_UNAVAILABLE";
        appendAlert({ event_type: "camera_disconnected", details: "Webcam stream disconnected." });
      };

      sendFrame();
      proctorInterval = setInterval(sendFrame, 3000);
      console.log("[PROCTOR INIT] AI proctoring started successfully.");
    } catch (err) {
      console.error("[PROCTOR INIT] Failed to start AI proctoring:", err);
      camStatus.textContent = "Permission denied or camera unavailable.";
      camStatus.style.color = "#dc2626";
      if (faceStatusEl) {
        faceStatusEl.textContent = "Camera Unavailable";
        faceStatusEl.style.color = "#dc2626";
      }
      appendAlert({ event_type: "camera_unavailable", details: "Webcam access denied or unavailable." });
    }
  }

  async function reportClientEvent(eventType, details) {
    if (isSubmitting || !config.eventUrl) return;
    const now = Date.now();
    if (lastClientEventTimes[eventType] && now - lastClientEventTimes[eventType] < CLIENT_EVENT_DEBOUNCE_MS) {
      return;
    }
    lastClientEventTimes[eventType] = now;

    appendAlert({ event_type: eventType, details });

    try {
      await fetch(config.eventUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: config.sessionId,
          event_type: eventType,
          details,
        }),
      });
    } catch (err) {
      console.warn("Failed to report client proctoring event:", err);
    }
  }

  function handleScreenshotShortcut(e) {
    const isPrintScreen = e.key === "PrintScreen" || e.code === "PrintScreen";
    const isCtrlShiftS = e.ctrlKey && e.shiftKey && (e.key === "S" || e.key === "s");
    const isWinShiftS = e.metaKey && e.shiftKey && (e.key === "S" || e.key === "s");
    const isMacScreenshot = e.metaKey && e.shiftKey && (e.key === "3" || e.key === "4" || e.key === "5");

    if (isPrintScreen || isCtrlShiftS || isWinShiftS || isMacScreenshot) {
      const activity = isPrintScreen ? "PrintScreen" : (isCtrlShiftS ? "Ctrl + Shift + S" : "OS Screenshot Shortcut");
      const msg = `SCREENSHOT ATTEMPT DETECTED | Student: ${config.studentName || "Student"} | Activity: ${activity} | Exam: ${config.examTitle || "Exam"} | Time: ${new Date().toLocaleTimeString()}`;
      reportClientEvent("SCREENSHOT_ATTEMPT", msg);
    }
  }

  window.addEventListener("keydown", handleScreenshotShortcut);
  window.addEventListener("keyup", (e) => {
    if (e.key === "PrintScreen" || e.code === "PrintScreen") {
      const msg = `SCREENSHOT ATTEMPT DETECTED | Student: ${config.studentName || "Student"} | Activity: PrintScreen | Exam: ${config.examTitle || "Exam"} | Time: ${new Date().toLocaleTimeString()}`;
      reportClientEvent("SCREENSHOT_ATTEMPT", msg);
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      reportClientEvent("EXAM_TAB_HIDDEN", `EXAM TAB HIDDEN | Student: ${config.studentName || "Student"} | Exam: ${config.examTitle || "Exam"} | Time: ${new Date().toLocaleTimeString()}`);
    } else {
      reportClientEvent("EXAM_TAB_VISIBLE", `EXAM TAB VISIBLE | Student: ${config.studentName || "Student"} | Exam: ${config.examTitle || "Exam"} | Time: ${new Date().toLocaleTimeString()}`);
    }
  });

  window.addEventListener("blur", () => {
    const msg = `EXAM WINDOW LOST FOCUS | Student: ${config.studentName || "Student"} | Activity: Student switched away from the examination window. | Exam: ${config.examTitle || "Exam"} | Time: ${new Date().toLocaleTimeString()}`;
    reportClientEvent("EXAM_WINDOW_LOST_FOCUS", msg);
  });

  window.addEventListener("focus", () => {
    reportClientEvent("EXAM_WINDOW_FOCUS_RESTORED", `EXAM WINDOW FOCUS RESTORED | Student: ${config.studentName || "Student"} | Exam: ${config.examTitle || "Exam"} | Time: ${new Date().toLocaleTimeString()}`);
  });

  window.startProctoring = startProctoring;
  startProctoring();
})();
