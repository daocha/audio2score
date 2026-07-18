const form = document.querySelector("#convert-form");
const dropZone = document.querySelector(".drop-zone");
const fileInput = document.querySelector("#mp3-file");
const fileLabel = document.querySelector("#file-label");
const jobIdInput = document.querySelector("#job-id");
const statusBox = document.querySelector("#status");
const downloadsBox = document.querySelector("#downloads");
const submitButton = document.querySelector("#submit-button");
let uploadedJob = restoreUploadedJob();

fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];
  if (!file) {
    return;
  }
  await uploadFile(file);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!uploadedJob) {
    const file = fileInput.files[0];
    if (file) {
      await uploadFile(file);
    }
  }
  const jobId = getUploadedJobId();
  await convertUploadedFile(jobId);
});

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("drag-over");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("drag-over");
});

dropZone.addEventListener("drop", async (event) => {
  event.preventDefault();
  dropZone.classList.remove("drag-over");
  const file = event.dataTransfer.files[0];
  if (!file) {
    return;
  }
  if (!file.name.toLowerCase().endsWith(".mp3")) {
    setStatus("Drop an MP3 file.", true);
    return;
  }
  await uploadFile(file);
});

async function uploadFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  setUploadedJob(null);
  downloadsBox.replaceChildren();
  fileLabel.textContent = file.name;
  setStatus("Uploading MP3. Choose options, then press Convert.", false);
  submitButton.disabled = true;

  try {
    const response = await fetch("/api/upload", {
      method: "POST",
      body: formData,
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "Upload failed.");
    }
    setUploadedJob(payload);
    setStatus(`${payload.filename} uploaded as job ${payload.job_id}. Choose options, then press Convert.`, false);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    submitButton.disabled = false;
  }
}

async function convertUploadedFile(jobId) {
  const formData = new FormData();
  if (jobId) {
    formData.append("job_id", jobId);
  }
  formData.append("notation", new FormData(form).get("notation"));
  formData.append("key_mode", new FormData(form).get("key_mode"));
  formData.append("transcription_backend", new FormData(form).get("transcription_backend"));
  formData.append("leading_rest_beats", new FormData(form).get("leading_rest_beats") || "0");
  const tempoOverride = new FormData(form).get("tempo_override_bpm");
  if (tempoOverride) {
    formData.append("tempo_override_bpm", tempoOverride);
  }
  const sourceKeyOverride = new FormData(form).get("source_key_override");
  if (sourceKeyOverride) {
    formData.append("source_key_override", sourceKeyOverride);
  }
  downloadsBox.replaceChildren();
  setStatus("Transcribing audio and rendering score files. This can take a few minutes.", false);
  submitButton.disabled = true;

  try {
    const response = await fetch("/api/convert", {
      method: "POST",
      body: formData,
    });
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "Conversion failed.");
    }
    renderDownloads(payload);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    submitButton.disabled = false;
  }
}

function renderDownloads(payload) {
  const transpose =
    payload.keyboard_transpose_semitones === 0
      ? "Original pitch"
      : `Set keyboard transpose to ${payload.keyboard_transpose_semitones > 0 ? "+" : ""}${payload.keyboard_transpose_semitones}`;
  const backend = payload.transcription_backend === "piano_high_resolution" ? "High-resolution piano" : "Basic Pitch";
  setStatus(`Detected ${payload.detected_key}, ${payload.tempo} BPM. ${transpose}. Backend: ${backend}.`, false);

  const links = payload.downloads.map((item) => {
    const link = document.createElement("a");
    link.className = "download-link";
    link.href = item.url;
    link.download = item.filename;
    link.textContent = item.filename;
    return link;
  });
  downloadsBox.replaceChildren(...links);
}

function setStatus(message, isError) {
  statusBox.textContent = message;
  statusBox.classList.toggle("error", isError);
}

function setUploadedJob(job) {
  uploadedJob = job;
  jobIdInput.value = job?.job_id || "";
  if (job) {
    sessionStorage.setItem("audio2score-uploaded-job", JSON.stringify(job));
  } else {
    sessionStorage.removeItem("audio2score-uploaded-job");
  }
}

function getUploadedJobId() {
  return uploadedJob?.job_id || jobIdInput.value || restoreUploadedJob()?.job_id || "";
}

function restoreUploadedJob() {
  try {
    const raw = sessionStorage.getItem("audio2score-uploaded-job");
    if (!raw) {
      return null;
    }
    const job = JSON.parse(raw);
    if (job?.job_id) {
      if (jobIdInput) {
        jobIdInput.value = job.job_id;
      }
      return job;
    }
  } catch {
    sessionStorage.removeItem("audio2score-uploaded-job");
  }
  return null;
}
