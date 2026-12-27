// Voice recorder for the New Draft page: MediaRecorder → POST /drafts/transcribe → editable transcript.
(function () {
  const MAX_SECONDS = 90;
  const TYPES = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg"];
  const btn = document.getElementById("rec-btn");
  if (!btn) return;
  const label = document.getElementById("rec-label");
  const countdown = document.getElementById("countdown");
  const reel = document.getElementById("reel");
  const status = document.getElementById("rec-status");
  const hindi = document.documentElement.lang === "hi";
  const say = (en, hi) => (hindi ? hi + " (" + en + ")" : en);

  if (!window.MediaRecorder || !navigator.mediaDevices) {
    btn.disabled = true;
    status.textContent = say("Recording is not supported in this browser: type the facts instead.",
                             "इस ब्राउज़र में रिकॉर्डिंग संभव नहीं — तथ्य टाइप करें।");
    return;
  }
  const mimeType = TYPES.find((t) => MediaRecorder.isTypeSupported(t)) || "";
  let recorder = null, chunks = [], timer = null, left = MAX_SECONDS;

  // The red tape under the figure runs out as the seconds do.
  function setLeft(seconds) {
    left = seconds;
    countdown.textContent = left;
    if (reel) reel.style.transform = `scaleX(${left / MAX_SECONDS})`;
  }
  function stopTimer() { clearInterval(timer); timer = null; setLeft(MAX_SECONDS); }

  async function start() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      status.textContent = say("Microphone permission was denied: type the facts instead.",
                               "माइक्रोफ़ोन की अनुमति नहीं मिली — तथ्य टाइप करें।");
      return;
    }
    chunks = [];
    recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = () => { stream.getTracks().forEach((t) => t.stop()); upload(); };
    recorder.start();
    btn.setAttribute("aria-pressed", "true");
    label.textContent = say("Stop", "रोकें");
    status.textContent = say("Recording… speak the facts.", "रिकॉर्डिंग चालू है… तथ्य बोलें।");
    setLeft(MAX_SECONDS);
    timer = setInterval(() => {
      setLeft(left - 1);
      if (left <= 0) stop();
    }, 1000);
  }

  function stop() {
    stopTimer();
    if (recorder && recorder.state !== "inactive") recorder.stop();
    btn.setAttribute("aria-pressed", "false");
    label.textContent = say("Record facts", "तथ्य बोलें");
  }

  async function upload() {
    const type = recorder.mimeType || mimeType || "audio/webm";
    const ext = type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm";
    const form = new FormData();
    form.append("audio", new Blob(chunks, { type }), "facts." + ext);
    const box = document.getElementById("transcript");
    form.append("typed", box ? box.value : "");
    btn.disabled = true;
    status.textContent = say("Transcribing…", "लिखित रूप में बदला जा रहा है…");
    try {
      const r = await fetch("/drafts/transcribe", { method: "POST", body: form, headers: { "HX-Request": "true" } });
      if (r.status === 429) {
        status.textContent = say("Too many requests: wait a minute and try again.",
                                 "बहुत अधिक अनुरोध — एक मिनट रुककर फिर प्रयास करें।");
        return;
      }
      if (!r.ok) throw new Error("HTTP " + r.status);
      document.getElementById("transcript-box").outerHTML = await r.text();
      status.textContent = say("Check the text below, then extract facts.", "नीचे का पाठ जाँचें, फिर तथ्य निकालें।");
    } catch (e) {
      status.textContent = say("Could not transcribe: type the facts instead.",
                               "लिखित रूप में नहीं बदल सके — तथ्य टाइप करें।");
    } finally {
      btn.disabled = false;
    }
  }

  btn.addEventListener("click", () => (recorder && recorder.state === "recording" ? stop() : start()));
})();
