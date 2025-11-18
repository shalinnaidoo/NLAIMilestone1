const API_BASE = "http://127.0.0.1:8001";

const qInput = document.getElementById("question");
const askBtn = document.getElementById("askBtn");

const responseBox = document.getElementById("response");
const responseText = document.getElementById("responseText");
const respSourceLink = document.getElementById("respSourceLink");
const respLastUpdated = document.getElementById("respLastUpdated");
const loading = document.getElementById("loading");
const recentList = document.getElementById("recentList");

const RECENT_KEY = "mf-faq-recent";
const RECENT_LIMIT = 6;

function showError(msg) {
  responseText.textContent = msg || "Something went wrong.";
  respSourceLink.href = "#";
  respSourceLink.textContent = "Source";
  respLastUpdated.textContent = "";
  responseBox.classList.add("error");
  responseBox.hidden = false;
}

function showAnswer(payload) {
  responseText.textContent = payload.answer || "No answer.";
  if (payload.source_url) {
    respSourceLink.href = payload.source_url;
  } else {
    respSourceLink.removeAttribute("href");
  }
  respSourceLink.textContent = "Source";
  respLastUpdated.textContent = payload.last_updated ? `Last updated from sources: ${payload.last_updated}` : "";
  responseBox.classList.remove("error");
  responseBox.hidden = false;
}

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return await res.json();
}

function setLoading(state) {
  if (state) {
    loading.hidden = false;
    askBtn.setAttribute("disabled", "true");
  } else {
    loading.hidden = true;
    askBtn.removeAttribute("disabled");
  }
}

function loadRecent() {
  try {
    const arr = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(arr) ? arr : [];
  } catch { return []; }
}

function saveRecent(q) {
  const arr = loadRecent().filter(x => x !== q);
  arr.unshift(q);
  localStorage.setItem(RECENT_KEY, JSON.stringify(arr.slice(0, RECENT_LIMIT)));
}

function renderRecent() {
  const arr = loadRecent();
  recentList.innerHTML = "";
  arr.forEach(q => {
    const b = document.createElement("button");
    b.className = "chip";
    b.textContent = q.length > 60 ? q.slice(0, 57) + "..." : q;
    b.title = q;
    b.addEventListener("click", () => {
      qInput.value = q;
      askBtn.click();
    });
    recentList.appendChild(b);
  });
}

async function askQuestion() {
  const q = qInput.value.trim();
  if (!q) return;
  console.log("Asking:", q);
  setLoading(true);
  try {
    const url = `${API_BASE}/answer?q=${encodeURIComponent(q)}`;
    const data = await fetchJSON(url);
    showAnswer(data);
    saveRecent(q);
    renderRecent();
  } catch (e) {
    showError(e.message);
  } finally {
    setLoading(false);
  }
}

askBtn.addEventListener("click", async () => {
  console.log("Ask button clicked");
  askQuestion();
});

// Example chips
document.querySelectorAll(".chip, .example-item").forEach((el) => {
  el.addEventListener("click", () => {
    const q = el.getAttribute("data-q") || "";
    qInput.value = q;
    // Auto-ask to ensure a Fetch/XHR is issued
    askQuestion();
  });
});

// Submit on Enter
qInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    askQuestion();
  }
});

// Initial
renderRecent();
// Expose for manual testing in Console
window.__ask = askQuestion;


