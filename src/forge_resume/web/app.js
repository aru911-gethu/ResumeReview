"use strict";

// Minimal hash-routed UI. Plain DOM calls only; data is always set with textContent.

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(path + " " + res.status);
  return res.json();
}

function postJson(path, body) {
  return api(path, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body),
  });
}

function el(tag, attrs, text) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const key of Object.keys(attrs)) {
      node.setAttribute(key, attrs[key]);
    }
  }
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function root() {
  return document.getElementById("app");
}

function clearRoot() {
  root().textContent = "";
}

function setError(message) {
  const old = document.getElementById("error");
  if (old) old.remove();
  root().appendChild(el("p", {id: "error", class: "error"}, message));
}

function show(value) {
  return value === undefined || value === null ? "?" : String(value);
}

let currentUser = null;
let authMode = "login";

function showAuth() {
  document.getElementById("topbar").hidden = true;
  document.getElementById("app").hidden = true;
  document.getElementById("auth-screen").hidden = false;
  document.getElementById("auth-error").textContent = "";
  document.getElementById("auth-password").value = "";
}

function showApp(user) {
  currentUser = user;
  document.getElementById("user-info").textContent = user.username + " (" + user.role + ")";
  document.getElementById("topbar").hidden = false;
  document.getElementById("app").hidden = false;
  document.getElementById("auth-screen").hidden = true;
  route();
}

async function boot() {
  try {
    const res = await fetch("/api/auth/me");
    if (res.status === 401) {
      showAuth();
      return;
    }
    if (res.ok) {
      showApp(await res.json());
      return;
    }
    showAuth();
    document.getElementById("auth-error").textContent = "/api/auth/me " + res.status;
  } catch (err) {
    showAuth();
    document.getElementById("auth-error").textContent = err.message;
  }
}

function setAuthMode(mode) {
  authMode = mode;
  const isLogin = mode === "login";
  const label = isLogin ? "Log in" : "Sign up";
  document.getElementById("auth-title").textContent = label;
  document.getElementById("auth-submit").textContent = label;
  document.getElementById("auth-toggle").textContent = isLogin
    ? "Need an account? Sign up"
    : "Have an account? Log in";
  document.getElementById("auth-error").textContent = "";
}

function route() {
  if (currentUser === null) return;
  const hash = window.location.hash;
  const match = hash.match(/^#job\/(\d+)$/);
  let render = renderJobs;
  let arg = null;
  if (match) {
    render = renderJob;
    arg = Number(match[1]);
  } else if (hash === "#graph") {
    render = renderGraph;
  } else if (hash === "#upskill") {
    render = renderUpskill;
  } else if (hash === "#profile") {
    render = renderProfile;
  } else if (hash === "#workgraph") {
    render = renderWorkgraph;
  } else if (hash === "#settings") {
    render = renderSettings;
  }
  setActiveNav(hash);
  render(arg).catch((err) => {
    clearRoot();
    setError(err.message);
  });
}

function setActiveNav(hash) {
  const key = hash && hash.startsWith("#job/") ? "#jobs" : (hash || "#jobs");
  const links = document.querySelectorAll("#nav a");
  for (const link of links) {
    const target = link.getAttribute("href");
    if (target === key || (key === "" && target === "#jobs")) {
      link.classList.add("active");
    } else {
      link.classList.remove("active");
    }
  }
}

async function renderJobs() {
  clearRoot();
  const jdBox = el("textarea", {id: "jd"});
  const titleBox = el("input", {id: "title", placeholder: "Title"});
  const companyBox = el("input", {id: "company", placeholder: "Company"});
  const addBtn = el("button", {id: "add-btn"}, "Add");
  const list = el("ul", {id: "job-list"});
  root().appendChild(jdBox);
  root().appendChild(titleBox);
  root().appendChild(companyBox);
  root().appendChild(addBtn);
  root().appendChild(list);

  addBtn.addEventListener("click", async () => {
    if (jdBox.value.trim() === "") {
      setError("JD text required");
      return;
    }
    addBtn.disabled = true;
    try {
      await postJson("/api/jobs", {jd: jdBox.value, title: titleBox.value, company: companyBox.value});
      await renderJobs();
    } catch (err) {
      setError(err.message);
      addBtn.disabled = false;
    }
  });

  const jobs = await api("/api/jobs");
  for (const job of jobs) {
    const title = job.title || "Untitled";
    const link = el("a", {href: "#job/" + job.id}, title + " at " + job.company + " - fit " + job.fit + "%");
    const item = el("li", null);
    item.appendChild(link);
    list.appendChild(item);
  }
}

function isCovered(job, n) {
  const answers = (job.answers && job.answers.requirements) || [];
  return answers.some((a) => a.n === n && a.covered === true);
}

async function renderJob(id) {
  clearRoot();
  const job = await api("/api/jobs/" + id);
  root().appendChild(el("a", {href: "#jobs"}, "back"));
  root().appendChild(el("h2", null, (job.title || "Untitled") + " at " + job.company));
  root().appendChild(el("p", {id: "fit"}, "Fit: " + job.fit + "%"));

  const reqs = el("ul", {id: "reqs"});
  for (const r of job.requirements) {
    const item = el("li", null);
    item.appendChild(el("span", {class: "dot " + (isCovered(job, r.n) ? "covered" : "uncovered")}));
    item.appendChild(document.createTextNode(r.n + ". [" + r.kind + "] " + r.text));
    reqs.appendChild(item);
  }
  root().appendChild(reqs);

  const tailorBtn = el("button", {id: "tailor-btn"}, "Tailor");
  root().appendChild(tailorBtn);
  root().appendChild(el("div", {id: "units"}));
  if (job.units && job.units.length > 0) renderUnits(job.units);

  const history = [];
  const refineBox = el("div", {class: "refine"});
  const input = el("textarea", {id: "refine-input", placeholder: "Ask for a change"});
  const sendBtn = el("button", {id: "refine-btn"}, "Send");
  const reply = el("p", {id: "refine-reply"});
  const editList = el("ul", {id: "refine-edits"});
  refineBox.appendChild(input);
  refineBox.appendChild(sendBtn);
  refineBox.appendChild(reply);
  refineBox.appendChild(editList);
  root().appendChild(refineBox);

  const finalizeBtn = el("button", {id: "finalize-btn"}, "Finalize");
  const echoBtn = el("button", {id: "echo-btn"}, "Echo check");
  const echoList = el("ul", {id: "echo-list"});
  const interviewBtn = el("button", {id: "interview-btn"}, "Interview prep");
  root().appendChild(finalizeBtn);
  root().appendChild(echoBtn);
  root().appendChild(echoList);
  root().appendChild(interviewBtn);
  root().appendChild(el("div", {id: "interview"}));

  sendBtn.addEventListener("click", async () => {
    const request = input.value.trim();
    if (request === "") return;
    sendBtn.disabled = true;
    try {
      const body = await postJson("/api/jobs/" + id + "/refine", {request: request, history: history});
      reply.textContent = (body.declined ? "Declined: " : "") + body.reply;
      history.push({role: "user", content: request});
      history.push({role: "assistant", content: body.reply});
      renderUnits(body.units);
      input.value = "";
      editList.textContent = "";
      for (const edit of body.edits) {
        addEditLine(editList, id, edit);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      sendBtn.disabled = false;
    }
  });

  tailorBtn.addEventListener("click", async () => {
    tailorBtn.disabled = true;
    try {
      const units = await api("/api/jobs/" + id + "/tailor", {method: "POST"});
      renderUnits(units);
    } catch (err) {
      setError(err.message);
    } finally {
      tailorBtn.disabled = false;
    }
  });

  finalizeBtn.addEventListener("click", async () => {
    finalizeBtn.disabled = true;
    try {
      const path = "/api/jobs/" + id + "/finalize";
      const res = await fetch(path, {method: "POST"});
      if (!res.ok) throw new Error(path + " " + res.status);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = el("a", {href: url, download: "resume-" + id + ".docx"});
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      finalizeBtn.disabled = false;
    }
  });

  echoBtn.addEventListener("click", async () => {
    echoBtn.disabled = true;
    try {
      const words = await api("/api/jobs/" + id + "/echo");
      echoList.textContent = "";
      if (words.length === 0) {
        echoList.appendChild(el("li", null, "(none)"));
      } else {
        for (const word of words) {
          echoList.appendChild(el("li", null, word));
        }
      }
    } catch (err) {
      setError(err.message);
    } finally {
      echoBtn.disabled = false;
    }
  });

  interviewBtn.addEventListener("click", async () => {
    interviewBtn.disabled = true;
    try {
      const body = await api("/api/jobs/" + id + "/interview", {method: "POST"});
      const box = document.getElementById("interview");
      box.textContent = "";
      const stories = (body.star_stories || []).map((story) =>
        Object.keys(story).map((key) => key + ": " + story[key]).join(" | ")
      );
      box.appendChild(el("h3", null, "STAR stories"));
      box.appendChild(profileList("interview-stories", stories));
      box.appendChild(el("h3", null, "Likely questions"));
      box.appendChild(profileList("interview-questions", body.likely_questions || []));
      box.appendChild(el("h3", null, "Questions to ask"));
      box.appendChild(profileList("interview-ask", body.questions_to_ask || []));
    } catch (err) {
      setError(err.message);
    } finally {
      interviewBtn.disabled = false;
    }
  });
}

function addEditLine(list, id, edit) {
  const li = el("li", null);
  li.appendChild(el("span", null, edit.unit_id + " "));
  const undo = el("button", {class: "undo-btn"}, "Undo");
  undo.addEventListener("click", async () => {
    undo.disabled = true;
    try {
      await postJson("/api/jobs/" + id + "/unit", {unit_id: edit.unit_id, text: edit.previous_text});
      const job = await api("/api/jobs/" + id);
      renderUnits(job.units);
      li.remove();
    } catch (err) {
      setError(err.message);
      undo.disabled = false;
    }
  });
  li.appendChild(undo);
  list.appendChild(li);
}

function renderUnits(units) {
  const box = document.getElementById("units");
  box.textContent = "";
  for (const unit of units) {
    const div = el("div", {class: "unit"});
    div.appendChild(el("strong", null, unit.label));
    div.appendChild(el("p", null, unit.text));
    const serves = unit.serves && unit.serves.length > 0 ? "serves: " + unit.serves.join(", ") : "serves: none";
    div.appendChild(el("small", null, serves));
    if (unit.unverified && unit.unverified.length > 0) {
      div.appendChild(el("div", {class: "warning"}, "UNVERIFIED: " + unit.unverified.join("; ")));
    }
    box.appendChild(div);
  }
}

function graphList(id, items) {
  const ul = el("ul", {id: id});
  if (!items || items.length === 0) {
    ul.appendChild(el("li", null, "(none)"));
    return ul;
  }
  for (const item of items) {
    const jobs = Array.isArray(item.jobs) ? item.jobs.join(", ") : show(item.jobs);
    ul.appendChild(el("li", null, show(item.skill) + " - jobs: " + jobs + " - demand: " + show(item.demand)));
  }
  return ul;
}

async function renderGraph() {
  clearRoot();
  const body = await api("/api/graph");
  root().appendChild(el("h2", null, "Best at"));
  root().appendChild(graphList("graph-best", body.best_at));
  root().appendChild(el("h2", null, "Gaps"));
  root().appendChild(graphList("graph-gaps", body.gaps));
  root().appendChild(el("h2", null, "Learn next"));
  root().appendChild(graphList("graph-learn", body.learn_next));
}

async function renderUpskill() {
  clearRoot();
  const body = await api("/api/upskill");
  root().appendChild(el("h2", null, "Gaps"));
  root().appendChild(graphList("upskill-gaps", body.gaps));
  root().appendChild(el("h2", null, "Learn next"));
  root().appendChild(graphList("upskill-learn", body.learn_next));

  root().appendChild(el("h2", null, "Company research"));
  const input = el("input", {id: "company-input", placeholder: "Company name"});
  const researchBtn = el("button", {id: "research-btn"}, "Research");
  root().appendChild(input);
  root().appendChild(researchBtn);
  root().appendChild(el("div", {id: "research"}));

  researchBtn.addEventListener("click", async () => {
    const name = input.value.trim();
    if (name === "") return;
    researchBtn.disabled = true;
    try {
      const r = await api("/api/companies/" + encodeURIComponent(name) + "/research");
      const box = document.getElementById("research");
      box.textContent = "";
      box.appendChild(el("p", {id: "research-mission"}, show(r.mission)));
      box.appendChild(el("h3", null, "Recent news"));
      box.appendChild(profileList("research-news", r.recent_news || []));
      box.appendChild(el("h3", null, "Culture notes"));
      box.appendChild(profileList("research-culture", r.culture_notes || []));
      box.appendChild(el("h3", null, "Talking points"));
      box.appendChild(profileList("research-talking", r.talking_points || []));
    } catch (err) {
      setError(err.message);
    } finally {
      researchBtn.disabled = false;
    }
  });
}

function profileList(id, texts) {
  const ul = el("ul", {id: id});
  if (texts.length === 0) {
    ul.appendChild(el("li", null, "(none)"));
    return ul;
  }
  for (const text of texts) {
    ul.appendChild(el("li", null, text));
  }
  return ul;
}

function renderProfileView(profile) {
  const box = document.getElementById("profile-view");
  box.textContent = "";
  const basics = profile.basics;
  box.appendChild(el("p", {id: "profile-name"}, show(basics && basics.name)));
  box.appendChild(el("p", {id: "profile-headline"}, show(basics && basics.headline)));
  box.appendChild(profileList("profile-skills", profile.skills || []));
  const roles = (profile.experience || []).map((entry) => entry.role + " at " + entry.company);
  box.appendChild(profileList("profile-roles", roles));
}

async function renderProfile() {
  clearRoot();
  const input = el("textarea", {id: "resume-input", placeholder: "Paste your resume as text or Markdown"});
  const importBtn = el("button", {id: "import-btn"}, "Import");
  root().appendChild(el("h2", null, "Profile"));
  root().appendChild(input);
  root().appendChild(importBtn);
  root().appendChild(el("div", {id: "profile-view"}));

  importBtn.addEventListener("click", async () => {
    const text = input.value;
    if (text.trim() === "") return;
    importBtn.disabled = true;
    try {
      const profile = await postJson("/api/profile/import", {text: text});
      renderProfileView(profile);
    } catch (err) {
      setError(err.message);
    } finally {
      importBtn.disabled = false;
    }
  });

  const profile = await api("/api/profile");
  renderProfileView(profile);
}

async function renderWorkgraph() {
  clearRoot();
  const wg = await api("/api/workgraph");
  const questions = await api("/api/workgraph/questions");
  root().appendChild(el("h2", null, "Works"));
  const list = el("ul", {id: "wg-works"});
  if (!wg.works || wg.works.length === 0) {
    list.appendChild(el("li", null, "(none)"));
  } else {
    for (const work of wg.works) {
      list.appendChild(el("li", null, work.title + " (" + work.role + ")"));
    }
  }
  root().appendChild(list);

  root().appendChild(el("h2", null, "Questions"));
  const box = el("div", {id: "wg-questions"});
  if (questions.length === 0) {
    box.appendChild(el("p", null, "(no gaps)"));
  } else {
    for (const q of questions) {
      const div = el("div", {class: "wg-question"});
      div.appendChild(el("p", null, q.question));
      const input = el("input", {class: "wg-answer", placeholder: "Your answer"});
      const btn = el("button", null, "Answer");
      btn.addEventListener("click", async () => {
        const text = input.value.trim();
        if (text === "") return;
        btn.disabled = true;
        try {
          await postJson("/api/workgraph/answer", {work_id: q.work_id, kind: q.kind, text: text});
          await renderWorkgraph();
        } catch (err) {
          setError(err.message);
          btn.disabled = false;
        }
      });
      div.appendChild(input);
      div.appendChild(btn);
      box.appendChild(div);
    }
  }
  root().appendChild(box);
}

function settingsStatusText(s) {
  return "Backend: " + s.backend + " - Model: " + s.model + " - Key set: " + (s.has_key ? "yes" : "no");
}

async function renderSettings() {
  clearRoot();
  const wrap = el("div", {id: "settings-view"});
  wrap.appendChild(el("h2", null, "Settings"));
  root().appendChild(wrap);

  const settings = await api("/api/settings");
  const status = el("p", {id: "settings-status"}, settingsStatusText(settings));
  const select = el("select", {id: "settings-backend"});
  select.appendChild(el("option", {value: "api"}, "api"));
  if (currentUser && currentUser.role === "admin") {
    select.appendChild(el("option", {value: "subscription"}, "subscription"));
  }
  select.value = settings.backend;

  const modelSelect = el("select", {id: "settings-model"});
  for (const m of settings.models || []) {
    modelSelect.appendChild(el("option", {value: m}, m));
  }
  modelSelect.value = settings.model;

  const keyInput = el("input", {id: "settings-key", type: "password", placeholder: "Paste Anthropic API key", autocomplete: "off"});
  const saveBtn = el("button", {id: "settings-save"}, "Save");
  wrap.appendChild(status);
  wrap.appendChild(el("label", {for: "settings-backend"}, "Backend"));
  wrap.appendChild(select);
  wrap.appendChild(el("label", {for: "settings-model"}, "Model"));
  wrap.appendChild(modelSelect);
  wrap.appendChild(keyInput);
  wrap.appendChild(saveBtn);

  saveBtn.addEventListener("click", async () => {
    saveBtn.disabled = true;
    try {
      const body = {backend: select.value, model: modelSelect.value};
      const key = keyInput.value.trim();
      if (key !== "") body.api_key = key;
      const updated = await postJson("/api/settings", body);
      keyInput.value = "";
      status.textContent = settingsStatusText(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      saveBtn.disabled = false;
    }
  });
}

document.getElementById("auth-toggle").addEventListener("click", () => {
  setAuthMode(authMode === "login" ? "signup" : "login");
});

document.getElementById("auth-submit").addEventListener("click", async () => {
  const submit = document.getElementById("auth-submit");
  const errorBox = document.getElementById("auth-error");
  const path = authMode === "login" ? "/api/auth/login" : "/api/auth/signup";
  submit.disabled = true;
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        username: document.getElementById("auth-username").value,
        password: document.getElementById("auth-password").value,
      }),
    });
    if (res.ok) {
      document.getElementById("auth-password").value = "";
      showApp(await res.json());
      return;
    }
    let message = String(res.status);
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch (err) {
      // body is not JSON: keep the status code as the message
    }
    errorBox.textContent = message;
  } catch (err) {
    errorBox.textContent = err.message;
  } finally {
    submit.disabled = false;
  }
});

document.getElementById("logout-btn").addEventListener("click", async () => {
  try {
    await fetch("/api/auth/logout", {method: "POST"});
  } catch (err) {
    // ignore: the local session is cleared either way
  }
  currentUser = null;
  showAuth();
});

window.addEventListener("hashchange", route);
boot();
