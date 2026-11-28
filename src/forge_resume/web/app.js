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

function route() {
  const hash = window.location.hash;
  const match = hash.match(/^#job\/(\d+)$/);
  let render = renderJobs;
  let arg = null;
  if (match) {
    render = renderJob;
    arg = Number(match[1]);
  } else if (hash === "#graph") {
    render = renderGraph;
  } else if (hash === "#profile") {
    render = renderProfile;
  }
  render(arg).catch((err) => {
    clearRoot();
    setError(err.message);
  });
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

window.addEventListener("hashchange", route);
route();
