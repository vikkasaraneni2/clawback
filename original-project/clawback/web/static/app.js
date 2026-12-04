"use strict";
const $ = (id) => document.getElementById(id);
const node = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};
const money = (n) =>
  n === null || n === undefined
    ? "—"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(n / 100);
let state = null,
  poll = null,
  approval = null,
  busy = false;
async function api(path, options = {}) {
  const headers = { "X-Clawback": "1", ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const response = await fetch(path, { ...options, headers });
  let body;
  try {
    body = await response.json();
  } catch {
    throw new Error(
      "The app did not return a readable response. Please try again.",
    );
  }
  if (!response.ok)
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : "Please check the submitted fields.",
    );
  return body;
}
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  setTimeout(() => ($("toast").hidden = true), 5500);
}
function clear(e) {
  e.replaceChildren();
  return e;
}
function showWorkspace() {
  $("intro").hidden = true;
  $("examples").hidden = true;
  $("workspace").hidden = false;
  $("reset-button").hidden = false;
}
async function refresh() {
  state = await api("/api/state");
  render();
  return state;
}
function startPolling() {
  if (poll) clearInterval(poll);
  poll = setInterval(async () => {
    try {
      await refresh();
      if (state.status !== "running") {
        clearInterval(poll);
        poll = null;
      }
    } catch (e) {
      clearInterval(poll);
      poll = null;
      toast(e.message);
    }
  }, 700);
}
async function run() {
  if (busy) return;
  busy = true;
  showWorkspace();
  $("progress").hidden = false;
  $("results").hidden = true;
  $("error").hidden = true;
  $("review-heading").textContent = "Reading your documents";
  try {
    await api("/api/run", { method: "POST" });
    await refresh();
    startPolling();
  } catch (e) {
    $("error").textContent = e.message;
    $("error").hidden = false;
    $("progress").hidden = true;
  } finally {
    busy = false;
  }
}
async function upload(files) {
  if (!files.length) return;
  const data = new FormData();
  for (const file of files) data.append("files", file);
  $("run-button").disabled = true;
  try {
    await api("/api/upload", { method: "POST", body: data });
    clear($("file-list"));
    for (const file of files) {
      const li = node("li", "", file.name);
      li.append(node("span", "subtle", `${Math.ceil(file.size / 1024)} KB`));
      $("file-list").append(li);
    }
    $("run-button").disabled = false;
    toast("Documents added. Ready for review.");
  } catch (e) {
    toast(e.message);
  }
}
$("dropzone").addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    $("files").click();
  }
});
$("files").addEventListener("change", (e) => upload([...e.target.files]));
for (const kind of ["dragenter", "dragover"])
  $("dropzone").addEventListener(kind, (e) => {
    e.preventDefault();
    $("dropzone").classList.add("drag");
  });
for (const kind of ["dragleave", "drop"])
  $("dropzone").addEventListener(kind, (e) => {
    e.preventDefault();
    $("dropzone").classList.remove("drag");
  });
$("dropzone").addEventListener("drop", (e) =>
  upload([...e.dataTransfer.files]),
);
$("run-button").addEventListener("click", run);
async function reset() {
  try {
    await api("/api/session", { method: "DELETE" });
    location.reload();
  } catch (e) {
    toast(e.message);
  }
}
$("reset-button").onclick = reset;
$("delete-button").onclick = reset;
for (const button of document.querySelectorAll("[data-close]"))
  button.onclick = () => button.closest("dialog").close();
function info(title, paras) {
  $("info-title").textContent = title;
  clear($("info-content"));
  for (const p of paras) $("info-content").append(node("p", "", p));
  $("info-dialog").showModal();
}
$("how-button").onclick = () =>
  info("A careful second look", [
    "Add one current itemized bill and the matching explanation of benefits from your insurer. The app reads the visible pages and checks which documents belong together.",
    "It checks dates, repeated entries, payments and arithmetic before comparing the bill with your remaining patient share. Missing or conflicting information is shown explicitly.",
    "Review the source evidence and correct any reading that needs attention. You can download a review packet and a draft billing inquiry.",
  ]);
$("privacy-button").onclick = () =>
  info("Your documents", [
    "Files are processed by this app and held in your session. Inactive sessions expire after 30 minutes; Delete my session removes your access and clears the session. Temporary OCR files may be used while reading a document.",
    "When a model is configured, it receives workflow status and available questions. Uploaded pages, names, claim identifiers, medical codes and prices are not sent to the planning model.",
    "The outbox is a sandbox. No email, fax, provider contact or payment is made. Downloaded files are your responsibility to keep private.",
  ]);
function render() {
  const working = state.status === "running";
  if (state.documents.length || state.status !== "empty") showWorkspace();
  $("progress").hidden = !working;
  $("numbers-button").disabled =
    working || !state.documents.some((d) => d.facts);
  $("pdf-button").hidden = working || !state.report;
  $("results").hidden = working || !state.report;
  $("error").hidden = !state.error;
  $("error").textContent = state.error || "";
  clear($("activity-list"));
  for (const ev of state.events) {
    const li = node("li");
    li.append(
      node("strong", "", ev.label),
      document.createTextNode(ev.detail ? ` — ${ev.detail}` : ""),
    );
    $("activity-list").append(li);
  }
  if (working) {
    const last = state.events.at(-1);
    $("progress-title").textContent = last?.label || "Reading your documents";
    $("progress-detail").textContent =
      last?.detail || "Checking the visible pages and the supplied facts.";
    return;
  }
  if (!state.report) {
    if (state.status === "error")
      $("review-heading").textContent = "The review needs another try";
    return;
  }
  const r = state.report;
  $("review-heading").textContent = "Your bill, explained";
  const verdict = clear($("verdict"));
  verdict.className = `verdict${r.status === "ready" ? "" : " review"}`;
  verdict.append(
    node(
      "p",
      "category",
      r.status === "ready" ? "Balance comparison" : "More evidence needed",
    ),
    node("h2", "", r.title),
    node("p", "", r.summary),
  );
  renderQuestion(r);
  renderBalance(r);
  renderFindings(r);
  renderChecks(r);
  renderDocuments();
  $("next-title").textContent = r.amount
    ? "Ask billing to reconcile the difference"
    : r.status === "ready"
      ? "Keep the record"
      : "Get the missing information";
  $("next-copy").textContent = r.next_action;
  $("letter-button").hidden = !state.draft;
  let mode =
    state.mode === "model"
      ? "Model-guided review with local document checks."
      : state.mode === "fallback"
        ? "Local checks completed after the model could not finish."
        : "Local document checks. No model was used.";
  $("mode-note").textContent =
    `${mode} Completed in ${state.usage.elapsed_s.toFixed(1)} seconds.`;
  clear($("scope"));
  for (const text of r.limitations) $("scope").append(node("p", "", text));
  for (const source of r.reference_sources) {
    const p = node("p");
    const a = node("a", "", source.title);
    a.href = source.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    p.append(a);
    $("scope").append(p);
  }
  approval = null;
}
function renderQuestion(r) {
  const box = clear($("question-panel"));
  if (!r.questions.length) return;
  const q =
    r.questions.find((q) => q.key === state.question_key) || r.questions[0];
  const section = node("section", "question");
  section.append(node("h3", "", q.title), node("p", "", q.detail));
  const actions = node("div", "action-row");
  if (q.choices.length) {
    for (const option of q.choices) {
      const button = node("button", "secondary", option.label);
      button.onclick = () => answer(q.key, option.value);
      actions.append(button);
    }
  } else {
    const input = node("input");
    input.inputMode = "decimal";
    input.placeholder = "0.00";
    input.setAttribute("aria-label", "Payments already made in dollars");
    const button = node("button", "primary", "Confirm amount");
    button.onclick = () => answer(q.key, input.value);
    actions.append(input, button);
  }
  if (q.key === "amounts_reviewed") {
    const button = node("button", "text-button", "Open extracted numbers");
    button.onclick = openNumbers;
    actions.prepend(button);
  }
  section.append(actions);
  box.append(section);
}
async function answer(key, value) {
  try {
    await api("/api/answer", {
      method: "POST",
      body: { key, value, revision: state.revision },
    });
    await refresh();
    startPolling();
  } catch (e) {
    toast(e.message);
  }
}
function renderBalance(r) {
  const c = r.reconciliation;
  $("balance-panel").hidden = !c;
  if (!c) return;
  const box = clear($("balance-rows"));
  for (const [label, value, cls] of [
    ["Insurer’s patient responsibility", c.eob_responsibility, ""],
    ["Already paid toward this bill", -c.patient_paid, ""],
    ["Remaining patient share", c.remaining, "total"],
    ["The provider’s current bill", c.bill_balance, ""],
    ["Difference to explain", c.difference, "difference"],
  ]) {
    const row = node("div", `balance-row ${cls}`);
    row.append(node("span", "", label), node("span", "money", money(value)));
    box.append(row);
  }
  $("balance-assumptions").textContent = c.assumptions.length
    ? c.assumptions.join(" ")
    : "Calculated from the matching claim and the payments listed on your bill. This is a document comparison, not a refund promise.";
}
function renderFindings(r) {
  const box = clear($("findings"));
  if (!r.findings.length) {
    box.append(
      node(
        "p",
        "subtle",
        "No separate issue was found in the checks available. The scope of this review is listed on the right.",
      ),
    );
    return;
  }
  for (const f of r.findings) {
    const card = node("article", "finding");
    const top = node("div", "finding-top");
    top.append(
      node("h3", "", f.title),
      node(
        "span",
        `finding-label ${f.level}`,
        f.level === "discrepancy"
          ? "Document difference"
          : f.level === "review"
            ? "Needs explanation"
            : "For reference",
      ),
    );
    card.append(top, node("p", "", f.explanation), node("p", "", f.action));
    if (f.evidence.length) {
      const button = node(
        "button",
        "evidence-link",
        "Show the source evidence",
      );
      button.onclick = () => openEvidence(f.evidence, f.title);
      card.append(button);
    }
    box.append(card);
  }
}
function renderChecks(r) {
  const box = clear($("checks"));
  for (const c of r.checks) {
    const row = node("div", "check");
    const passed = c.status === "passed";
    row.append(
      node(
        "span",
        `check-symbol${passed ? "" : " review"}`,
        passed ? "✓" : "!",
      ),
    );
    const detail = node("div");
    detail.append(node("strong", "", c.label), node("p", "", c.detail));
    row.append(detail);
    box.append(row);
  }
}
function renderDocuments() {
  const box = clear($("documents"));
  for (const d of state.documents) {
    const button = node("button", "doc-button", d.filename);
    button.append(
      node(
        "span",
        "",
        `${d.facts?.kind === "eob" ? "Insurance statement" : d.facts?.kind === "bill" ? "Provider bill" : "Document"} · ${d.pages} page${d.pages === 1 ? "" : "s"}`,
      ),
    );
    button.onclick = () => openDocument(d);
    box.append(button);
    for (const w of d.warnings)
      if (["hidden_text", "injection_text", "metadata_text"].includes(w.code))
        box.append(node("p", "subtle", w.message));
  }
}
function openDocument(d) {
  const refs = [];
  for (let page = 0; page < d.pages; page++)
    refs.push({
      doc_id: d.id,
      page,
      bbox: [0, 0, 0, 0],
      text: "Original visible page.",
    });
  openEvidence(refs, d.filename);
}
function openEvidence(refs, title) {
  $("evidence-title").textContent = title;
  const tabs = clear($("evidence-tabs"));
  refs.forEach((ref, index) => {
    const d = state.documents.find((x) => x.id === ref.doc_id);
    const button = node(
      "button",
      "secondary",
      `${d?.facts?.kind === "eob" ? "Insurance" : "Bill"} · page ${ref.page + 1} · source ${index + 1}`,
    );
    button.onclick = () => drawEvidence(ref);
    tabs.append(button);
  });
  $("evidence-dialog").showModal();
  drawEvidence(refs[0]);
}
function drawEvidence(ref) {
  $("evidence-text").textContent =
    (ref.source === "user"
      ? "This value includes a correction you made. Original reading: "
      : "") + ref.text;
  const image = new Image();
  image.onload = () => {
    const canvas = $("evidence-canvas");
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(image, 0, 0);
    const [x0, y0, x1, y1] = ref.bbox;
    if (x1 > x0) {
      ctx.fillStyle = "rgba(214,161,72,0.18)";
      ctx.strokeStyle = "#a96918";
      ctx.lineWidth = 2;
      ctx.fillRect(
        x0 * canvas.width,
        y0 * canvas.height,
        (x1 - x0) * canvas.width,
        (y1 - y0) * canvas.height,
      );
      ctx.strokeRect(
        x0 * canvas.width,
        y0 * canvas.height,
        (x1 - x0) * canvas.width,
        (y1 - y0) * canvas.height,
      );
    }
  };
  image.onerror = () => toast("The page preview is unavailable.");
  image.src = `/api/documents/${encodeURIComponent(ref.doc_id)}/page/${ref.page}.png`;
}
function fieldInput(doc, line, field, value) {
  const input = node("input");
  input.dataset.doc = doc;
  input.dataset.line = line || "";
  input.dataset.field = field;
  input.value =
    value === null || value === undefined
      ? ""
      : field === "date"
        ? value
        : field === "units"
          ? String(value)
          : (value / 100).toFixed(2);
  input.dataset.original = input.value;
  input.setAttribute("aria-label", field.replaceAll("_", " "));
  if (field === "date") input.type = "date";
  else input.inputMode = "decimal";
  return input;
}
function openNumbers() {
  const box = clear($("numbers-fields"));
  for (const d of state.documents) {
    if (!d.facts) continue;
    const f = d.facts;
    const section = node("section", "numbers-doc");
    const h = node("h3", "", d.filename);
    const source = node("button", "evidence-link", "View original");
    source.type = "button";
    source.onclick = () => openDocument(d);
    section.append(h, source);
    const table = node("table", "numbers-table");
    for (const key of f.kind === "bill"
      ? [
          "date",
          "total",
          "balance",
          "insurance_paid",
          "adjustments",
          "patient_paid",
        ]
      : ["date", "responsibility"]) {
      const row = node("tr");
      row.append(node("td", "", key.replaceAll("_", " ")));
      const td = node("td");
      td.append(fieldInput(d.id, null, key, f[key]));
      row.append(td);
      table.append(row);
    }
    section.append(table);
    const scroll = node("div", "numbers-scroll");
    const lines = node("table", "numbers-table");
    const head = node("tr");
    for (const title of [
      "Service",
      "Date",
      "Quantity",
      "Charge",
      f.kind === "eob" ? "Patient share" : "Unit price",
    ])
      head.append(node("th", "", title));
    lines.append(head);
    for (const line of f.lines) {
      const row = node("tr");
      row.append(node("td", "", line.code || line.description));
      for (const key of [
        "date",
        "units",
        "charge",
        f.kind === "eob" ? "responsibility" : "unit_price",
      ]) {
        const cell = node("td");
        cell.append(fieldInput(d.id, line.id, key, line[key]));
        row.append(cell);
      }
      lines.append(row);
    }
    scroll.append(lines);
    section.append(scroll);
    if (f.issues.length) {
      for (const issue of f.issues) section.append(node("p", "subtle", issue));
    }
    box.append(section);
  }
  $("confirm-numbers").checked = false;
  $("numbers-error").textContent = "";
  $("numbers-dialog").showModal();
}
$("numbers-button").onclick = openNumbers;
$("numbers-form").onsubmit = async (e) => {
  e.preventDefault();
  const edits = [...$("numbers-fields").querySelectorAll("input")]
    .filter((x) => x.value !== x.dataset.original)
    .map((x) => ({
      doc_id: x.dataset.doc,
      line_id: x.dataset.line || null,
      field: x.dataset.field,
      value: x.value,
    }));
  try {
    await api("/api/review", {
      method: "POST",
      body: {
        edits,
        confirm: $("confirm-numbers").checked,
        revision: state.revision,
      },
    });
    $("numbers-dialog").close();
    await refresh();
    startPolling();
  } catch (error) {
    $("numbers-error").textContent = error.message;
  }
};
$("letter-button").onclick = () => {
  if (!state.draft) return;
  $("letter-text").textContent = state.draft.text;
  $("letter-recipient").textContent = `For: ${state.draft.recipient}`;
  $("letter-status").textContent =
    state.draft.status === "sent"
      ? "Saved to the sandbox outbox. Nothing was sent externally."
      : "";
  $("approve-button").textContent = "Approve sandbox copy";
  $("approve-button").disabled = state.draft.status === "sent";
  approval = null;
  $("letter-dialog").showModal();
};
$("approve-button").onclick = async () => {
  try {
    if (!approval) {
      const result = await api("/api/approve", {
        method: "POST",
        body: {
          payload_sha256: state.draft.payload_sha256,
          revision: state.revision,
        },
      });
      approval = result.token;
      $("approve-button").textContent = "Save approved copy";
      $("letter-status").textContent =
        "Approved. The next click saves this exact draft to the sandbox outbox.";
    } else {
      await api("/api/send", {
        method: "POST",
        body: { token: approval, revision: state.revision },
      });
      $("letter-status").textContent =
        "Saved to the sandbox outbox. Nothing was sent externally.";
      $("approve-button").disabled = true;
      state.draft.status = "sent";
      approval = null;
    }
  } catch (e) {
    $("letter-status").textContent = e.message;
  }
};
async function init() {
  try {
    await api("/api/meta");
    const samples = await api("/api/samples");
    for (const s of samples) {
      const button = node("button", "sample");
      button.append(
        node("span", "tag", s.tag),
        node("strong", "", s.title),
        node("p", "", s.description),
      );
      button.onclick = async () => {
        try {
          await api(`/api/samples/${encodeURIComponent(s.id)}`, {
            method: "POST",
          });
          await run();
        } catch (e) {
          toast(e.message);
        }
      };
      $("samples").append(button);
    }
    await refresh();
    if (state.status === "running") startPolling();
  } catch (e) {
    toast(e.message);
  }
}
init();
