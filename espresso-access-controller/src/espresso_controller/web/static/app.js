const statusLine = document.getElementById("statusLine");
const stateEl = document.getElementById("state");
const cardEl = document.getElementById("card");
const powerEl = document.getElementById("power");
const remainingEl = document.getElementById("remaining");
const identityEl = document.getElementById("identity");
const errorEl = document.getElementById("error");

const pinInput = document.getElementById("pinInput");
const authButton = document.getElementById("authButton");
const start3 = document.getElementById("start3");
const start5 = document.getElementById("start5");
const stopButton = document.getElementById("stop");

let pendingAuth = false;

function setStatusText(data) {
  if (data.state === "AUTHENTICATING") statusLine.textContent = "Authenticating";
  else if (!data.card_present) statusLine.textContent = "Insert smartcard";
  else if (data.state === "CARD_PRESENT") statusLine.textContent = "Card detected";
  else if (data.state === "AUTHORIZED") statusLine.textContent = "Authentication succeeded";
  else if (data.state === "POWER_ACTIVE") statusLine.textContent = "Power active";
  else if (data.state === "ERROR") statusLine.textContent = "System error";
  else statusLine.textContent = "Ready";
}

async function refreshStatus() {
  const response = await fetch("/api/status", { cache: "no-store" });
  const data = await response.json();

  stateEl.textContent = data.state;
  cardEl.textContent = data.card_present ? "Detected" : "No";
  powerEl.textContent = data.power_active ? "On" : "Off";
  remainingEl.textContent = String(data.remaining_session_seconds || 0);
  identityEl.textContent = data.authenticated_subject || "-";
  errorEl.textContent = data.error || "-";

  setStatusText(data);

  const canStart = data.state === "AUTHORIZED" && !data.power_active;
  start3.disabled = !canStart;
  start5.disabled = !canStart;
  stopButton.disabled = !data.power_active;
}

async function authenticate() {
  if (pendingAuth) return;

  const pin = pinInput.value;
  if (!pin) {
    statusLine.textContent = "Enter PIN";
    return;
  }

  pendingAuth = true;
  authButton.disabled = true;
  statusLine.textContent = "Authenticating";

  try {
    const response = await fetch("/api/authenticate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin })
    });

    if (!response.ok) {
      statusLine.textContent = "Authentication failed";
    } else {
      statusLine.textContent = "Authentication succeeded";
    }
  } catch {
    statusLine.textContent = "System error";
  } finally {
    pinInput.value = "";
    pendingAuth = false;
    authButton.disabled = false;
    await refreshStatus();
  }
}

async function startSession(durationSeconds) {
  try {
    const response = await fetch("/api/session/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ duration_seconds: durationSeconds })
    });
    if (!response.ok) {
      statusLine.textContent = "Unable to start session";
    }
  } finally {
    await refreshStatus();
  }
}

async function stopSession() {
  try {
    await fetch("/api/session/stop", { method: "POST" });
  } finally {
    await refreshStatus();
  }
}

authButton.addEventListener("click", authenticate);
start3.addEventListener("click", () => startSession(180));
start5.addEventListener("click", () => startSession(300));
stopButton.addEventListener("click", stopSession);

setInterval(refreshStatus, 1000);
refreshStatus().catch(() => {
  statusLine.textContent = "System error";
});
