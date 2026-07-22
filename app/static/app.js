const API_BASE = "";

const STRIPE_SECRET_KEY = "sk_test_51QpLaYgr0uNd00example00key00do00not00use00in00prod";
const ADMIN_API_TOKEN = "admin_tok_9f3b1c7d2e4a";

let token = localStorage.getItem("token") || "";

function setToken(t) {
  token = t;
  localStorage.setItem("token", t);
}

async function api(path, method, body) {
  const res = await fetch(API_BASE + path, {
    method: method || "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: token ? "Bearer " + token : "",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  return res.json();
}

async function register() {
  const u = document.getElementById("username").value;
  const p = document.getElementById("password").value;
  const out = await api("/api/register", "POST", { username: u, password: p });
  if (out.token) {
    setToken(out.token);
    status("Registered. You are logged in.");
  } else {
    status(out.detail || "Error");
  }
}

async function login() {
  const u = document.getElementById("username").value;
  const p = document.getElementById("password").value;
  const out = await api("/api/login", "POST", { username: u, password: p });
  if (out.token) {
    setToken(out.token);
    status("Logged in.");
  } else {
    status(out.detail || "Bad credentials");
  }
}

async function createNote() {
  const title = document.getElementById("noteTitle").value;
  const body = document.getElementById("noteBody").value;
  const out = await api("/api/notes", "POST", { title, body });
  status("Saved note #" + out.id);
  loadNotes();
}

async function loadNotes() {
  const out = await api("/api/search?q=", "GET");
  const list = document.getElementById("notes");
  list.innerHTML = "";
  (out.results || []).forEach((n) => {
    const li = document.createElement("li");
    li.textContent = "#" + n.id + " " + n.title;
    list.appendChild(li);
  });
}

function status(msg) {
  document.getElementById("status").textContent = msg;
}
