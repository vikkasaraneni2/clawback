const $ = (id) => document.getElementById(id);
const make = (tag, text, parent) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.append(node);
  return node;
};
const button = (text, parent, fn) => {
  const b = make("button", text, parent);
  b.onclick = fn;
  return b;
};
const money = (c) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    c / 100,
  );
// Parse a typed dollar amount into cents, checking the whole text first. Accepts 1234, 1234.5, 1,234.56,
// $1,234.56, -$20, $-20 and ($20.00). Rejects anything else (e.g. 10-0, 1,00, (5, --5), so nothing is
// silently stripped into a different number. Returns null when the text is not a valid amount.
const MONEY =
  /^(\()?\s*(-)?\s*\$?\s*(-)?\s*([1-9]\d{0,2}(?:,\d{3}){1,2}|\d{1,7})(?:\.(\d{1,2}))?\s*(\))?$/;
function parseMoney(text) {
  const m = MONEY.exec(String(text).trim());
  if (!m) return null;
  const [, open, minusA, minusB, whole, frac = "", close] = m;
  if (!open !== !close || [open, minusA, minusB].filter(Boolean).length > 1)
    return null;
  const cents =
    Number(whole.replace(/,/g, "")) * 100 + Number(frac.padEnd(2, "0"));
  return open || minusA || minusB ? -cents : cents;
}
// Model calls carry a short-lived token from /api/session. Without one they are refused and the
// review continues with the built-in reader and steps, as it does when the model is unavailable.
let sessionToken = null;
function apiToken() {
  if (!sessionToken)
    sessionToken = fetch("/api/session", {
      method: "POST",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(8000),
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => j?.token || null)
      .catch(() => null)
      .then((token) => {
        // Renew before the ten-minute expiry, and retry next time if none was issued.
        setTimeout(() => (sessionToken = null), token ? 8 * 60 * 1000 : 0);
        return token;
      });
  return sessionToken.then((token) =>
    token ? { "X-Clawback-Token": token } : {},
  );
}
const files = [null, null];
let engine,
  views = [],
  answers = {},
  sample = false,
  recorded = false,
  preparedSample = false,
  busy = false,
  demo = "difference",
  runId = 0,
  lastRun = null,
  lastChange = null,
  runController = null,
  reviewSequence = 0,
  reviewRoute = 0,
  completedReview = null;

// Only the route goes into history. Documents and results remain in this tab's memory.
function enterReviewRoute() {
  if (
    new URLSearchParams(location.search).get("view") !== "review" ||
    !history.state?.clawbackReview
  ) {
    reviewRoute = ++reviewSequence;
    history.pushState(
      { clawbackReview: reviewRoute },
      "",
      location.pathname + "?view=review",
    );
  } else reviewRoute = history.state.clawbackReview;
}

function showHome() {
  document.documentElement.removeAttribute("data-entrance");
  document.body.classList.remove("present");
  $("start").hidden = false;
  $("result").hidden = true;
  $("tracker").hidden = true;
  lock(false);
  status("");
  window.scrollTo({ top: 0, behavior: "instant" });
}

function stopRun() {
  runId++;
  runController?.abort();
  runController = null;
  if (busy) {
    engine?.terminate();
    engine = null;
    completedReview = null;
  }
  lastChange = null;
  lock(false);
}

// Each request has a deadline and is also cancelled when its review is left.
async function fetchForRun(url, options, timeout, signal) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal.aborted) controller.abort();
  else signal.addEventListener("abort", abort, { once: true });
  const timer = setTimeout(abort, timeout);
  try {
    // Model routes need the short-lived token from /api/session (added by the final merged build).
    const headers = {
      ...(options.headers || {}),
      ...(url.startsWith("/api/") ? await apiToken() : {}),
    };
    const response = await fetch(url, {
      ...options,
      headers,
      signal: controller.signal,
    });
    if (!response.ok) throw Error("Service unavailable");
    return await response.json();
  } finally {
    clearTimeout(timer);
    signal.removeEventListener("abort", abort);
  }
}
const status = (text) => {
  $("status").textContent = text;
};
for (const [i, title] of ["Medical bill", "Insurance statement"].entries()) {
  const row = make("div", undefined, $("files"));
  row.className = "row";
  const label = make("label", undefined, row);
  label.htmlFor = "file" + i;
  const words = make("span", undefined, label);
  make("strong", title, words);
  const desc = make(
    "small",
    i ? "Explanation of benefits (EOB)" : "Itemized bill from your provider",
    words,
  );
  const input = make("input", undefined, row);
  input.type = "file";
  input.id = label.htmlFor;
  input.accept = "application/pdf,.pdf";
  const pick = make("label", "Choose PDF", row);
  pick.className = "choose";
  pick.htmlFor = input.id;
  const rm = make("button", "Remove", row);
  rm.className = "rm";
  rm.hidden = true;
  rm.type = "button";
  rm.onclick = () => {
    input.value = "";
    input.onchange();
  };
  row.ondragover = (e) => {
    e.preventDefault();
    row.classList.add("drop");
  };
  row.ondragleave = () => row.classList.remove("drop");
  row.ondrop = (e) => {
    e.preventDefault();
    row.classList.remove("drop");
    const dropped = e.dataTransfer?.files;
    if (dropped?.length > 1) {
      status(
        "Choose one PDF for this document. Add the other PDF in its own space.",
      );
      return;
    }
    const f = dropped?.[0];
    if (f) {
      const dt = new DataTransfer();
      dt.items.add(f);
      input.files = dt.files;
      input.onchange();
    }
  };
  input.onchange = () => {
    let f = input.files[0];
    status("");
    if (f && !/\.pdf$/i.test(f.name) && f.type !== "application/pdf") {
      status(
        "Please choose a PDF. You can save one from your provider or insurer’s portal.",
      );
      input.value = "";
      f = null;
    }
    if (f && (!f.size || f.size > 10 * 1024 * 1024)) {
      status("Choose a nonempty PDF under 10 MB.");
      input.value = "";
      f = null;
    }
    files[i] = f;
    desc.textContent =
      f?.name ||
      (i
        ? "Explanation of benefits (EOB)"
        : "Itemized bill from your provider");
    pick.textContent = f ? "Replace" : "Choose PDF";
    rm.hidden = !f;
    row.classList.toggle("ready", !!f);
    $("review").disabled = !files.every(Boolean);
    const count = files.filter(Boolean).length;
    $("upload-count").textContent = count + " of 2 ready";
    $("upload-guidance").textContent =
      count === 2
        ? "Both documents are ready. We’ll check that they belong to the same claim."
        : !files[0]
          ? "Add your medical bill to begin."
          : "Next, add the explanation of benefits from your insurer.";
  };
}
for (const [id, target] of [
  ["nav-try", "try"],
  ["nav-how", "how"],
  ["nav-review", "intake"],
])
  $(id).onclick = (e) => {
    e.preventDefault();
    if (!$("start").hidden) $(target).scrollIntoView();
    else location.assign(location.pathname + "#" + target);
  };
$("see-evidence").onclick = () => location.assign("?view=sample");
$("hero-review").onclick = () => {
  $("intake").scrollIntoView();
  $("intake").focus();
};
$("privacy").onclick = $("upload-privacy").onclick = () =>
  document.querySelector("dialog").showModal();
$("close").onclick = () => document.querySelector("dialog").close();
function lock(value) {
  busy = value;
  document.body.classList.toggle("reviewing", value);
  for (const node of document.querySelectorAll("#start input,#start button"))
    node.disabled = value;
  $("review").disabled = value || !files.every(Boolean);
}
// The engine worker loads Python on first use. A hard limit covers start-up and the comparison;
// a stuck worker is shut down so the page never hangs.
function calculate(payload, signal) {
  return new Promise((resolve, reject) => {
    const worker = engine;
    const clean = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
    };
    const abort = () => {
      clean();
      worker.terminate();
      if (engine === worker) engine = null;
      reject(new DOMException("Review cancelled", "AbortError"));
    };
    const timer = setTimeout(() => {
      clean();
      worker.terminate();
      if (engine === worker) engine = null;
      reject(
        Error(
          "The comparison took longer than 90 seconds. Refresh and try again.",
        ),
      );
    }, 90000);
    worker.onmessage = (e) => {
      clean();
      e.data.report ? resolve(e.data.report) : reject(Error(e.data.error));
    };
    worker.onerror = () => {
      clean();
      worker.terminate();
      if (engine === worker) engine = null;
      reject(
        Error("The document reader could not start. Refresh and try again."),
      );
    };
    if (signal.aborted) return abort();
    signal.addEventListener("abort", abort, { once: true });
    worker.postMessage(payload);
  });
}
const tracker = $("tracker"),
  events = $("events");
const shownSampleWalkthroughs = new Set();

// A skippable explanation of completed checks, never simulated processing.
// The four-second budget includes computation; slow runs get no extra wait.
function sampleWalkthrough(report, started, signal) {
  const remaining = 4000 - (performance.now() - started);
  if (remaining < 900 || matchMedia("(prefers-reduced-motion: reduce)").matches)
    return Promise.resolve(false);
  return new Promise((resolve, reject) => {
    const note = tracker.querySelector(".progress-note");
    const stages = $("stages");
    const activity = tracker.querySelector("details");
    const previous = {
      note: note.textContent,
      mode: $("mode").textContent,
      open: activity.open,
    };
    const panel = make("ol");
    panel.className = "sample-walkthrough";
    panel.setAttribute("aria-label", "Completed example checks");
    const linkage = report.checks.find((check) => check.key === "linkage");
    const balance = report.checks.find((check) => check.key === "balance");
    const steps = [
      [
        "Check the documents",
        linkage?.detail || "The document comparison is complete.",
      ],
      [
        report.amount === null ? "Hold the amount" : "Compare the amounts",
        report.amount === null
          ? "An amount is withheld until the documents can be compared."
          : balance?.detail ||
            "The bill, patient share and recorded payments have been compared.",
      ],
      [
        "Prepare the next step",
        report.amount === null
          ? "See what needs checking before continuing."
          : report.amount === 0
            ? "Keep the review and its supporting documents."
            : "Review the evidence and a question for your billing office.",
      ],
    ];
    const rows = steps.map(([title, detail], index) => {
      const row = make("li", undefined, panel);
      make("span", String(index + 1).padStart(2, "0"), row).className =
        "walkthrough-number";
      const text = make("div", undefined, row);
      make("h3", title, text);
      make("p", detail, text);
      return row;
    });
    const activate = (index) =>
      rows.forEach((row, i) => {
        row.classList.toggle("active", i === index);
        row.classList.toggle("complete", i < index);
        if (i === index) row.setAttribute("aria-current", "step");
        else row.removeAttribute("aria-current");
      });
    let settled = false;
    const timers = [];
    const finish = (cancelled = false) => {
      if (settled) return;
      settled = true;
      timers.forEach(clearTimeout);
      signal.removeEventListener("abort", abort);
      panel.remove();
      skip.remove();
      stages.hidden = false;
      note.textContent = previous.note;
      $("mode").textContent = previous.mode;
      activity.open = previous.open;
      if (cancelled) reject(new DOMException("Review cancelled", "AbortError"));
      else resolve(true);
    };
    const abort = () => finish(true);
    const skip = button(
      "Show result now",
      tracker.querySelector(".trackbtns"),
      () => finish(),
    );
    skip.className = "walkthrough-skip";
    $("mode").textContent = "From two documents to a clear next step.";
    note.textContent =
      "Preloaded sample · a brief walkthrough of the checks just completed.";
    stages.hidden = true;
    activity.open = false;
    tracker.insertBefore(panel, activity);
    activate(0);
    if (signal.aborted) return abort();
    signal.addEventListener("abort", abort, { once: true });
    timers.push(setTimeout(() => activate(1), remaining / 3));
    timers.push(setTimeout(() => activate(2), (remaining * 2) / 3));
    timers.push(setTimeout(() => finish(), remaining));
  });
}
async function runReview(
  isSample,
  updating = false,
  set = "difference",
  quick = false,
) {
  if (busy) return;
  enterReviewRoute();
  const started = performance.now();
  runController?.abort();
  const controller = new AbortController();
  runController = controller;
  lock(true);
  sample = isSample;
  recorded = false;
  if (!updating) preparedSample = isSample && quick;
  demo = isSample ? set : null;
  const my = ++runId;
  lastRun = { isSample, set, quick: preparedSample };
  const setStage = (n) => {
    for (const li of document.querySelectorAll("#stages li")) {
      const k = Number(li.dataset.s);
      li.classList.toggle("done", k < n);
      if (k === n) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
    }
  };
  $("cancel").hidden = false;
  $("retry").hidden = true;
  setStage(1);
  tracker.hidden = false;
  tracker.querySelector("details").open = true;
  events.replaceChildren();
  $("mode").textContent = updating
    ? "Updating your review"
    : "Reviewing your documents";
  tracker.focus({ preventScroll: true });
  tracker.scrollIntoView({ block: "start" });
  status("");
  let local = false,
    report,
    inputs,
    selected,
    draft,
    agentReads;
  let phase = updating ? "read" : "start";
  let sourceFiles = files;
  function log(title) {
    const row = make("li", title, events);
    return row;
  }
  try {
    if (!updating) {
      completedReview = null;
      lastChange = null;
      log("Starting document review");
      answers = {};
      if (!engine) engine = new Worker("engine.js");
      if (isSample)
        sourceFiles = await Promise.all(
          ["bill", "eob"].map(async (kind) => {
            const response = await fetch(
              "sample/" + set + "_" + kind + ".pdf",
              { signal: controller.signal },
            );
            if (!response.ok) throw Error("Sample files unavailable.");
            return new File(
              [await response.blob()],
              "sample_" + kind + ".pdf",
              { type: "application/pdf" },
            );
          }),
        );
    } else log("Using previously read pages");
    for (let turn = 0; turn < 6; turn++) {
      if (my !== runId) return;
      const keys = report?.questions.map((q) => q.key) || [];
      const required = {
        start: "inspect_documents",
        read: "reconcile_documents",
        checked: keys.length ? "select_question" : "prepare_request",
        clarified: "prepare_request",
        draft_first: "select_question",
        prepared: "finish_review",
      }[phase];
      let action = { name: required, key: keys[0] };
      // Fixed prerequisites do not need a model round trip. Ask the agent only
      // where the workflow offers a real choice: how to handle clarifications.
      if (!local && phase === "checked" && keys.length) {
        try {
          const choice = await fetchForRun(
            "/api/step",
            {
              method: "POST",
              credentials: "omit",
              referrerPolicy: "no-referrer",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                phase,
                status: report?.status || "unknown",
                questions: keys,
              }),
            },
            13000,
            controller.signal,
          );
          if (my !== runId) return;
          const draftFirst =
            phase === "checked" &&
            keys.length &&
            choice.name === "prepare_request";
          if (
            (choice.name !== required && !draftFirst) ||
            (choice.name === "select_question" && !keys.includes(choice.key))
          )
            throw Error();
          action = choice;
        } catch {
          if (my !== runId) return;
          local = true;
          $("mode").textContent = "Reviewing your documents";
          log("Using the built-in checks for the remaining steps");
        }
      }
      if (action.name === "inspect_documents") {
        if (preparedSample) {
          try {
            const response = await fetch("sample/preloaded.json", {
              signal: controller.signal,
            });
            if (!response.ok) throw Error("Sample readings unavailable");
            const pack = (await response.json()).cases[set];
            if (!pack || pack.inputs.length !== 2 || pack.sources.length !== 2)
              throw Error("Sample readings unavailable");
            const hashes = await Promise.all(
              sourceFiles.map(async (file) => {
                const digest = await crypto.subtle.digest(
                  "SHA-256",
                  await file.arrayBuffer(),
                );
                return [...new Uint8Array(digest)]
                  .map((x) => x.toString(16).padStart(2, "0"))
                  .join("");
              }),
            );
            if (hashes.some((hash, i) => hash !== pack.hashes[i]))
              throw Error("The sample PDF changed");
            if (my !== runId) return;
            inputs = pack.inputs;
            views = pack.sources;
            log("Loaded pre-read sample pages · verified both original PDFs");
            phase = "read";
            continue;
          } catch {
            if (my !== runId) return;
            preparedSample = false;
            log(
              "Sample readings unavailable or changed · running the full PDF review",
            );
          }
        }
        const row = log("Reading document pages…");
        const { read } = await import("./read.js?v=streaming-1");
        setStage(1);
        const pendingReads = [];
        const output = await read(
          sourceFiles,
          (text) => {
            if (my === runId) row.textContent = text;
          },
          {
            signal: controller.signal,
            onDocument(input) {
              if (my !== runId) return;
              // Read the first document while OCR processes the second one.
              pendingReads.push(
                (async () => {
                  try {
                    input.form = await fetchForRun(
                      "/api/read",
                      {
                        method: "POST",
                        credentials: "omit",
                        referrerPolicy: "no-referrer",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                          lines: input.lines
                            .slice(0, 600)
                            .map((l) => l.text.slice(0, 300)),
                        }),
                      },
                      30000,
                      controller.signal,
                    );
                    return true;
                  } catch {
                    return false;
                  }
                })(),
              );
            },
          },
        );
        if (my !== runId) return;
        inputs = output.inputs;
        views = output.sources;
        agentReads = Promise.all(pendingReads);
        row.textContent =
          "Read " +
          views.reduce((n, p) => n + p.length, 0) +
          " pages from two PDFs";
        phase = "read";
      } else if (action.name === "reconcile_documents") {
        if (agentReads) {
          log("Reading the amounts and their source lines…");
          const read = await agentReads;
          agentReads = null;
          if (my !== runId) return;
          log(
            read.every(Boolean)
              ? "Agent read both documents"
              : "Built-in reader used for " +
                  read.filter((x) => !x).length +
                  " document(s)",
          );
        }
        const row = log("Matching claims and checking balances…");
        setStage(2);
        report = await calculate(
          inputs ? { inputs, answers } : { answers },
          controller.signal,
        );
        if (my !== runId) return;
        setStage(3);
        draft = report.letter;
        report.letter = "";
        row.textContent =
          "Checked documents · " + report.checks.length + " comparison checks";
        phase = "checked";
      } else if (action.name === "select_question") {
        setStage(4);
        selected = report.questions.find((q) => q.key === action.key);
        report.questions = [
          selected,
          ...report.questions.filter((q) => q !== selected),
        ];
        log("Clarification needed · " + selected.title);
        phase = phase === "draft_first" ? "prepared" : "clarified";
      } else if (action.name === "prepare_request") {
        setStage(4);
        report.letter = draft;
        log(
          !report.letter
            ? "No billing draft needed"
            : report.amount != null
              ? "Billing draft ready for review"
              : "Request for missing information ready",
        );
        phase = phase === "checked" && keys.length ? "draft_first" : "prepared";
      } else {
        if (my !== runId) return;
        setStage(5);
        log(
          "Review complete · " +
            ((performance.now() - started) / 1000).toFixed(1) +
            " seconds",
        );
        if (preparedSample && !updating && !shownSampleWalkthroughs.has(set)) {
          await sampleWalkthrough(report, started, controller.signal);
          if (my !== runId) return;
          shownSampleWalkthroughs.add(set);
        }
        $("cancel").hidden = true;
        show(report);
        return;
      }
    }
    throw Error("Review step limit reached.");
  } catch (e) {
    if (my !== runId) return;
    $("cancel").hidden = true;
    $("retry").hidden = false;
    log(
      "Review stopped · " +
        (/password/i.test(e.message || "")
          ? "This PDF is password-protected. Save an unlocked copy and try again."
          : /Invalid PDF|InvalidPDF|Missing PDF/i.test(e.message || "")
            ? "This file could not be read as a PDF. Try downloading it again."
            : e.message?.length < 160
              ? e.message
              : "Try clearer, unlocked PDFs."),
    );
    if (!updating) {
      engine?.terminate();
      engine = null;
    }
  } finally {
    if (my === runId) {
      lock(false);
      for (const b of $("result").querySelectorAll("button"))
        b.disabled = false;
    }
  }
}
$("review").onclick = () => runReview(false);
$("cancel").onclick = () => {
  stopRun();
  $("result").hidden = true;
  $("start").hidden = false;
  $("cancel").hidden = true;
  $("retry").hidden = false;
  make(
    "li",
    "Review cancelled. Your selected files are still in this tab. Choose Try again to restart.",
    events,
  );
  $("mode").textContent = "Review cancelled";
  status("");
};
$("retry").onclick = () => {
  if (lastRun) runReview(lastRun.isSample, false, lastRun.set, lastRun.quick);
};
$("example").onclick = () => runReview(true, false, "difference", true);
$("example").disabled = false;
$("hero-review").disabled = false;
$("see-evidence").disabled = false;
const TRIES = [
  {
    set: "difference",
    title: "Find a discrepancy",
    text: "A $312 bill, an insurer share of $84, and $20 already paid.",
    expect: "Expected: a $248.00 difference to ask billing about.",
    check: (r) => r.amount === 24800,
  },
  {
    set: "match",
    title: "Balances match",
    text: "A bill that already equals what the insurance statement says you owe.",
    expect: "Expected: “Balances match.” and nothing to dispute.",
    check: (r) =>
      r.amount === 0 &&
      r.reconciliation?.bill_balance === r.reconciliation?.remaining,
  },
  {
    set: "wrong",
    title: "Wrong documents",
    text: "The insurance statement belongs to a different patient.",
    expect: "Expected: a refusal that shows both names and no amount.",
    check: (r) =>
      r.amount === null &&
      /Taylor Morgan/.test(r.summary) &&
      /Jordan Lee/.test(r.summary),
  },
];
for (const t of TRIES) {
  const card = make("div", undefined, document.querySelector(".tries"));
  card.className = "try";
  make("h3", t.title, card);
  make("p", t.text, card);
  make("p", t.expect, card).className = "exp";
  make(
    "span",
    t.set === "difference" ? "$248.00" : t.set === "match" ? "$0.00" : "Pause",
    card,
  ).className = "try-outcome";
  const run = button("Run example", card, () =>
    runReview(true, false, t.set, true),
  );
  run.setAttribute("aria-label", "Run example: " + t.title);
}
function balanceChart(parent, amounts) {
  const bill = amounts.bill_balance;
  const share = amounts.remaining;
  const gap = amounts.difference;
  const limit = Math.max(Math.abs(bill), share, 1);
  const figure = make("figure", undefined, parent);
  figure.className = "balance-chart";
  make(
    "figcaption",
    gap === 0 ? "No difference found" : "Difference to ask about",
    figure,
  );
  make("div", money(gap), figure).className = "big-number";
  for (const [label, value, name] of [
    ["Bill balance", bill, "bill"],
    ["Remaining patient share", share, "share"],
  ]) {
    const caption = make("div", undefined, figure);
    caption.className = "bar-label";
    make("span", label, caption);
    make("strong", money(value), caption);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 1000 20");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("track", name);
    const rect = document.createElementNS(svg.namespaceURI, "rect");
    rect.setAttribute("width", String((1000 * Math.max(0, value)) / limit));
    rect.setAttribute("height", "20");
    svg.append(rect);
    figure.append(svg);
  }
}
fetch("example.json")
  .then((response) => response.json())
  .then((example) => balanceChart($("sample-chart"), example.reconciliation))
  .catch(() => {});
function nextStep(root, report) {
  const panel = make("section", undefined, root);
  panel.className = "next-step";
  make("div", "Next step", panel).className = "tag";
  if (
    report.amount === null &&
    /^The bill shows a .* credit$/.test(report.title)
  ) {
    make("h2", "Ask billing to confirm the credit", panel);
    make("p", report.next_action, panel);
    return;
  }
  if (report.amount === null) {
    make(
      "h2",
      report.questions.length
        ? "Confirm the missing details"
        : "Check your statements",
      panel,
    );
    const pending = report.checks.some(
      (c) =>
        c.status !== "passed" &&
        /not confirmed a final paid claim/i.test(c.detail),
    );
    const guidance = pending
      ? "Ask your insurer when it will issue the final explanation of benefits. Then review the bill again."
      : report.questions.length
        ? "Answer the questions below using your original documents."
        : report.next_action ||
          "Find a current, complete bill and matching insurance statement, then start a new review.";
    make("p", guidance, panel);
    // No amount is shown, but a request for the missing documents is (the engine writes it without any amount).
  } else if (report.amount === 0) {
    make("h2", "Keep this review", panel);
    make(
      "p",
      "There is no excess balance to query. Keep both statements for your records.",
      panel,
    );
    if (!report.letter) return;
    make(
      "p",
      "If you have a separate question about a service, you can use the draft below.",
      panel,
    );
  } else {
    make("h2", "Ask your provider’s billing office", panel);
    make(
      "p",
      "Review this draft, add your details, and send it through the patient portal on your bill. You can also use it as a phone script.",
      panel,
    );
  }
  if (!report.letter) return;
  const draft = make("details", undefined, panel);
  make(
    "summary",
    sample
      ? "View example message"
      : report.amount === null
        ? "Review request for the missing information"
        : "Review billing message",
    draft,
  );
  const message = make("pre", report.letter, draft);
  if (!sample) {
    const feedback = make("p", "", draft);
    feedback.setAttribute("role", "status");
    button("Copy message", draft, async () => {
      try {
        await navigator.clipboard.writeText(message.textContent);
        feedback.textContent =
          "Copied. Paste it into your patient portal and fill in the brackets.";
      } catch {
        feedback.textContent =
          "Select the message to copy it, or download it below.";
      }
    });
    button("Download letter", draft, () => {
      const url = URL.createObjectURL(
        new Blob([report.letter], { type: "text/plain" }),
      );
      const link = make("a");
      link.href = url;
      link.download =
        report.amount === null
          ? "missing-information-request.txt"
          : "billing-inquiry.txt";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
  make(
    "small",
    sample
      ? "Sample message for preview."
      : "You decide whether to send it. Clawback sends nothing.",
    panel,
  );
}
function usdMsg(v) {
  const cleaned = v.replace(/[\s$,]/g, "");
  if (/^\s*\$?\d{1,7},\d{2}\s*$/.test(v))
    return (
      "This looks like a comma decimal. Clawback reads US dollars: enter " +
      v.trim().replace(/^\$/, "").replace(",", ".") +
      "."
    );
  if (
    !/^\d+(\.\d{1,2})?$/.test(cleaned) ||
    /\$.*\$|^\s*[-+]/.test(v) ||
    /,\d{1,2}(\.|$)|,\d{4}/.test(v.replace(/[$\s]/g, ""))
  )
    return "Enter a dollar amount such as 20.00, $20 or 1,234.56.";
  if (Number(cleaned) > 10000000) return "That is above the $10,000,000 limit.";
  return "";
}
// Evidence selection and corrections share the same source panel.
function working(root, r, side) {
  const c = r.reconciliation;
  if (!c || c.bill_balance - c.remaining !== c.difference) return;
  const ev = {};
  const retain = (role, e) => {
    const doc = Number((String(e.doc_id).match(/(\d+)$/) || [])[1]);
    if (role && !ev[role]) {
      if (e.source === "user") ev[role] = { ...e, doc };
      else if (Array.isArray(e.bbox) && views[doc]?.[e.page || 0])
        ev[role] = { ...e, src: views[doc][e.page || 0], doc };
    }
  };
  for (const d of r.documents || [])
    for (const reading of d.readings || []) {
      const role =
        reading.field === "balance" && d.kind === "bill"
          ? "bill"
          : reading.field === "patient_paid" && d.kind === "bill"
            ? "paid"
            : ["responsibility", "patient_responsibility"].includes(
                  reading.field,
                ) && d.kind === "eob"
              ? "eob"
              : null;
      if (reading.evidence) retain(role, { ...reading.evidence, doc_id: d.id });
    }
  for (const f of r.findings || [])
    for (const e of f.evidence || []) {
      const role = /responsib|your share|you may owe/i.test(e.text)
        ? "eob"
        : /patient.*(payment|paid)|already paid/i.test(e.text)
          ? "paid"
          : /balance|amount due/i.test(e.text)
            ? "bill"
            : null;
      retain(role, e);
    }
  if (answers.payments_confirmed && Number.isInteger(answers.patient_paid))
    ev.paid = {
      source: "user",
      text:
        "You confirmed a total payment of " + money(answers.patient_paid) + ".",
    };
  const card = make("section", undefined, root);
  card.className = "working";
  make("h2", "How the numbers connect", card);
  const line = make("div", undefined, card);
  line.className = "formula";
  side.hidden = false;
  const editPaid = () => {
    if (recorded) {
      runReview(true, false, "difference", true);
      return;
    }
    side.replaceChildren();
    make("span", "Your correction", side).className = "eyebrow";
    make("h3", "How much have you already paid?", side);
    make(
      "p",
      "The review currently counts " +
        money(c.patient_paid) +
        ". Enter the total you have actually paid toward this bill. We’ll update the comparison and billing message.",
      side,
    ).className = "empty";
    const row = make("div", undefined, side);
    row.className = "editrow";
    const inp = make("input", undefined, row);
    inp.inputMode = "decimal";
    inp.value = (c.patient_paid / 100).toFixed(2);
    inp.setAttribute("aria-label", "Total payment in US dollars");
    const err = make("small", "", side);
    err.setAttribute("role", "alert");
    err.className = "fielderr";
    let pend = "";
    const apply = async () => {
      const m = usdMsg(inp.value);
      const cents = Math.round(Number(inp.value.replace(/[\s$,]/g, "")) * 100);
      if (m) {
        err.textContent = m;
        inp.setAttribute("aria-invalid", "true");
        return;
      }
      if (cents >= 1000000 && pend !== String(cents)) {
        pend = String(cents);
        err.textContent =
          "Did you mean " +
          money(cents) +
          "? Press Update review again to use it.";
        return;
      }
      lastChange = {
        paid: c.patient_paid,
        remaining: c.remaining,
        diff: c.difference,
      };
      for (const k of Object.keys(answers.corrections || {}))
        if (k.endsWith(":patient_paid")) delete answers.corrections[k];
      Object.assign(answers, { payments_confirmed: true, patient_paid: cents });
      await runReview(sample, true, demo);
    };
    button("Update review", row, apply);
    inp.oninput = () => {
      err.textContent = "";
      inp.removeAttribute("aria-invalid");
    };
    inp.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        apply();
      }
    };
    button("Back to source evidence", side, () => {
      (chips.paid || chips.bill || chips.eob)?.click();
    }).className = "plain";
    side.scrollIntoView({ block: "nearest" });
    inp.focus();
    inp.select();
  };
  const chips = {};
  const chip = (role, label, value) => {
    if (!ev[role]) {
      make("span", money(value), line).className = "plainchip";
      return;
    }
    const control = make("span", undefined, line);
    control.className = "amount-control";
    make("span", role === "eob" ? "Patient share" : label, control).className =
      "amount-label";
    const b = make("button", money(value), control);
    b.className = "chip";
    b.setAttribute(
      "aria-label",
      label +
        " " +
        money(value) +
        (ev[role].source === "user"
          ? ", view your confirmation"
          : ", show on the original document"),
    );
    b.title =
      ev[role].source === "user"
        ? "View your confirmation"
        : "Show " + label + " on the document";
    b.setAttribute("aria-pressed", "false");
    chips[role] = b;
    b.onclick = () => {
      const e = ev[role];
      for (const k in chips)
        chips[k].setAttribute("aria-pressed", String(k === role));
      side.replaceChildren();
      if (e.source === "user") {
        make("span", "Your confirmation", side).className = "eyebrow";
        make("h3", label + " · " + money(value), side);
        make(
          "p",
          "You supplied this amount. It is used in the comparison and is not presented as a reading from the PDF.",
          side,
        ).className = "empty";
        if (role === "paid")
          button("Correct this payment", side, editPaid).className = "plain";
        return;
      }
      make("span", "The source, in view", side).className = "eyebrow";
      make(
        "h3",
        (e.doc === 0 ? "Medical bill" : "Insurance statement") +
          " · page " +
          ((e.page || 0) + 1),
        side,
      );
      make("div", label + ": “" + e.text + "”", side).className = "cap";
      const full = make("div", undefined, side);
      full.className = "source-document";
      const pg = make("div", undefined, full);
      pg.className = "pg";
      const img = make("img", undefined, pg);
      img.src = e.src;
      img.alt =
        (e.doc === 0 ? "Medical bill" : "Insurance statement") +
        " with “" +
        e.text +
        "” highlighted";
      const hl = make("div", undefined, pg);
      hl.className = "hl";
      const [x0, y0, x1, y1] = e.bbox,
        p = 0.006;
      hl.style.left = Math.max(0, x0 - p) * 100 + "%";
      hl.style.top = Math.max(0, y0 - p) * 100 + "%";
      hl.style.width = (x1 - x0 + 2 * p) * 100 + "%";
      hl.style.height = (y1 - y0 + 2 * p) * 100 + "%";
      const zoom = make("details", undefined, side);
      zoom.className = "source-zoom";
      make("summary", "Magnify the selected line", zoom);
      sourceFocus(zoom, e.src, e.bbox, e.text);
      make(
        "p",
        "Select another figure to see where it appears on the original document.",
        side,
      ).className = "source-caption";
      if (role === "paid" && !recorded)
        button("Correct this payment", side, editPaid).className = "plain";
      side.scrollTop = 0;
    };
  };
  const txt = (t) => line.append(" " + t + " ");
  chip("bill", "Bill balance", c.bill_balance);
  txt("−");
  if (c.eob_responsibility < c.patient_paid) {
    make("span", money(c.remaining), line);
    make(
      "p",
      "Payments exceed the insurer’s patient share, so the remaining share is $0.00.",
      card,
    ).className = "formula-note";
  } else {
    txt("(");
    chip("eob", "Insurer’s patient share", c.eob_responsibility);
    txt("−");
    chip("paid", "Already paid", c.patient_paid);
    txt(")");
  }
  txt("= " + money(c.difference));
  make(
    "small",
    Object.keys(chips).length
      ? "Select an amount to see its source on the original page."
      : "These figures come from your documents or your confirmation. Check the source PDFs below.",
    card,
  );
  const edit = button(
    recorded
      ? "Run this example to try a correction"
      : "Correct the recorded payment",
    card,
    editPaid,
  );
  edit.className = "plain";
  if (chips.bill || chips.eob || chips.paid)
    (chips.bill || chips.eob || chips.paid).click();
  else {
    make("span", "Source evidence", side).className = "eyebrow";
    make("h3", "Keep the original pages close.", side);
    make(
      "p",
      recorded
        ? "The saved figures are shown here. Open the sample documents below to check them, or run the example for a new review."
        : "No highlighted source is available for these figures. Check the original pages and the numbers we read below.",
      side,
    ).className = "empty";
  }
}

// Magnify the exact source pixels; no text is regenerated or inferred for this view.
function sourceFocus(parent, src, bbox, text) {
  if (!Array.isArray(bbox) || bbox.length !== 4 || !bbox.every(Number.isFinite))
    return;
  const [x0, y0, x1, y1] = bbox;
  if (x1 <= x0 || y1 <= y0 || x0 < 0 || y0 < 0 || x1 > 1 || y1 > 1) return;
  const width = Math.min(1, Math.max(0.44, x1 - x0 + 0.07));
  const height = Math.min(1, Math.max(0.09, y1 - y0 + 0.06));
  const left = Math.max(0, Math.min(1 - width, (x0 + x1 - width) / 2));
  const top = Math.max(0, Math.min(1 - height, (y0 + y1 - height) / 2));
  const frame = make("div", undefined, parent);
  frame.className = "source-focus";
  const img = make("img", undefined, frame);
  img.alt = "Magnified original line: " + text;
  img.onload = () => {
    frame.style.aspectRatio = String(
      (img.naturalWidth * width) / (img.naturalHeight * height),
    );
    img.style.width = 100 / width + "%";
    img.style.left = (-left / width) * 100 + "%";
    img.style.top = (-top / height) * 100 + "%";
    frame.classList.add("loaded");
  };
  img.onerror = () => {
    frame.replaceChildren();
    frame.classList.add("unavailable");
    make(
      "p",
      "The page image could not load. Open the original PDF to check this line.",
      frame,
    );
  };
  img.src = src;
  const marker = make("span", undefined, frame);
  marker.className = "focus-marker";
  marker.setAttribute("aria-hidden", "true");
  const pad = 0.006;
  marker.style.left = ((Math.max(left, x0 - pad) - left) / width) * 100 + "%";
  marker.style.top = ((Math.max(top, y0 - pad) - top) / height) * 100 + "%";
  marker.style.width =
    ((Math.min(left + width, x1 + pad) - Math.max(left, x0 - pad)) / width) *
      100 +
    "%";
  marker.style.height =
    ((Math.min(top + height, y1 + pad) - Math.max(top, y0 - pad)) / height) *
      100 +
    "%";
}

function show(r) {
  if (
    !recorded &&
    new URLSearchParams(location.search).get("view") === "review"
  ) {
    completedReview = {
      route: reviewRoute,
      report: r,
      views,
      answers: structuredClone(answers),
      sample,
      demo,
      preparedSample,
      engine,
    };
  }
  $("start").hidden = true;
  tracker.hidden = true;
  document.body.classList.remove("present");
  const root = $("result");
  root.hidden = false;
  root.replaceChildren();
  root.className = "";
  const heading = make("div", undefined, root);
  heading.className = "result-heading";
  const titles = make("div", undefined, heading);
  make(
    "div",
    recorded
      ? "Saved sample · synthetic documents"
      : preparedSample
        ? "Preloaded sample · live calculation"
        : sample
          ? "Sample review · synthetic documents"
          : "Your document review",
    titles,
  ).className = "tag";
  make(
    "h1",
    // With no excess, the engine's title leads when the bill's entries differ from the statement or the bill asks for less than is owed.
    r.amount === null ||
      (r.amount === 0 &&
        r.findings.some(
          (f) => f.kind.startsWith("ledger_") || f.kind === "underbilled",
        ))
      ? r.title
      : r.amount === 0
        ? r.reconciliation.bill_balance === r.reconciliation.remaining
          ? "The balances match."
          : "No excess balance found."
        : "A clearer picture of your bill.",
    titles,
  );
  button("Start a new review", heading, () =>
    location.assign(location.pathname),
  ).className = "plain back";
  if (recorded) {
    const note = make(
      "div",
      "Completed sample with the original PDFs. This is a saved review.",
      root,
    );
    note.className = "saved-banner";
    button("Run a fresh review", note, () => runReview(true)).className =
      "plain";
  }
  if (preparedSample) {
    const note = make(
      "div",
      "Sample pages read in advance. This comparison is calculated now.",
      root,
    );
    note.className = "saved-banner";
    button("Run full PDF review", note, () =>
      runReview(true, false, demo, false),
    ).className = "plain";
  }
  make("p", r.summary, root).className = "review-summary";
  const t = TRIES.find((x) => x.set === demo);
  if (sample && !recorded && t && !answers.payments_confirmed) {
    const ok = !!t.check(r);
    const b = make(
      "p",
      (ok
        ? "✓ Matches the expected outcome. "
        : "✗ Different from the expected outcome. ") +
        t.expect.replace("Expected: ", "Expected was: "),
      root,
    );
    b.className = "expect " + (ok ? "ok" : "bad");
  }
  if (r.reconciliation) {
    const visual = make("div", undefined, root);
    visual.className = "review-chart";
    balanceChart(visual, r.reconciliation);
  }
  const side = document.createElement("aside");
  side.className = "evid";
  side.setAttribute("aria-label", "Source evidence");
  side.hidden = true;
  const source = make("div", undefined, side);
  source.className = "source-pane";
  source.hidden = true;
  if (lastChange && r.reconciliation) {
    const x = r.reconciliation;
    make(
      "p",
      "Recorded payment changed from " +
        money(lastChange.paid) +
        " to " +
        money(x.patient_paid) +
        "; remaining share is now " +
        money(x.remaining) +
        " and the difference is " +
        money(x.difference) +
        ".",
      root,
    ).className = "changed";
    lastChange = null;
  }
  working(root, r, source);
  side.hidden = source.hidden;
  nextStep(root, r);

  if (r.reconciliation) {
    const card = make("div", undefined, root);
    card.className = "paper";
    make("h2", "Balance breakdown", card);
    for (const [label, key] of [
      ["Your share on the EOB", "eob_responsibility"],
      ["Already paid", "patient_paid"],
      ["Remaining share", "remaining"],
      ["Bill balance", "bill_balance"],
      ["Difference", "difference"],
    ]) {
      const row = make("div", undefined, card);
      row.className = "sum";
      make("span", label, row);
      make("span", money(r.reconciliation[key]), row);
    }
  }
  const details = (title) => {
    const el = make("details", undefined, root);
    make("summary", title, el);
    return el;
  };
  readingsPanel(root, r);
  if (sample) {
    const sources = make("nav", undefined, root);
    sources.className = "sample-docs";
    sources.setAttribute("aria-label", "Sample documents");
    for (const [name, kind] of [
      ["Medical bill (PDF)", "bill"],
      ["Insurance statement (PDF)", "eob"],
    ]) {
      const link = make("a", name, sources);
      link.href = "sample/" + (demo || "difference") + "_" + kind + ".pdf";
      link.target = "_blank";
      link.rel = "noopener";
    }
  }
  if (!sample && views.length) {
    const d = details("Review original pages");
    for (const [i, pages] of views.entries()) {
      const doc = r.documents.find((item) => item.id === String(i));
      const kind =
        { eob: "Insurance statement", bill: "Medical bill", gfe: "Estimate" }[
          doc?.kind
        ] || "Document";
      make("h3", kind, d);
      make("small", files[i].name, d);
      pages.forEach((src, n) => {
        const img = make("img", undefined, d);
        img.src = src;
        img.className = "source";
        img.alt = "Page " + (n + 1);
        img.loading = "lazy";
      });
    }
  }
  if (r.reconciliation) {
    const notes = details("Payments, refunds and due dates");
    make(
      "p",
      "This review counts " +
        money(r.reconciliation.patient_paid) +
        " in recorded payments. If your receipts show another amount, ask billing for an updated ledger before using the draft.",
      notes,
    );
    make(
      "p",
      "A difference is a reason to ask billing for an explanation. Refund eligibility and payment deadlines need confirmation from the billing office. Check the due date on your bill.",
      notes,
    );
  }
  if (r.questions?.length) {
    const d = make("div", undefined, root);
    d.className = "paper";
    make("h2", "Check your documents", d);
    for (const q of r.questions) {
      make("p", q.title, d);
      make("small", q.detail, d);
      const apply = async (changes) => {
        for (const b of root.querySelectorAll("button")) b.disabled = true;
        try {
          Object.assign(answers, changes);
          await runReview(sample, true, demo);
        } catch {
          show(r);
          make("p", "Could not update this review. Start again.", root);
        }
      };
      if (q.key === "patient_paid") {
        const inp = make("input", undefined, d);
        inp.inputMode = "decimal";
        inp.placeholder = "0.00";
        inp.setAttribute("aria-label", "Payment in dollars");
        const err = make("small", "", d);
        err.setAttribute("role", "alert");
        err.className = "fielderr";
        inp.oninput = () => {
          err.textContent = "";
          inp.removeAttribute("aria-invalid");
        };
        let pendingBig = "";
        button("Confirm payment", d, () => {
          const raw = inp.value.trim(),
            cents = parseMoney(raw);
          let msg = "";
          if (/^\$?\d{1,7},\d{2}$/.test(raw)) {
            const v = raw.replace(/^\$/, "").replace(",", ".");
            msg =
              "“" +
              raw +
              "” uses a comma as the decimal point. Clawback reads US dollars: enter " +
              v +
              " for $" +
              v +
              ".";
          } else if (cents === null || cents < 0)
            msg = "Enter a dollar amount such as 20.00, $20 or 1,234.56.";
          else if (cents > 1000000000)
            msg =
              "That is above the $10,000,000 limit. Enter the amount you actually paid.";
          else if (cents >= 1000000 && pendingBig !== raw) {
            pendingBig = raw;
            msg =
              "Did you mean " +
              money(cents) +
              "? Press Confirm payment again to use it.";
          }
          if (msg) {
            err.textContent = msg;
            inp.setAttribute("aria-invalid", "true");
            inp.focus();
            return;
          }
          for (const k of Object.keys(answers.corrections || {}))
            if (k.endsWith(":patient_paid")) delete answers.corrections[k];
          apply({ payments_confirmed: true, patient_paid: cents });
        });
      } else
        for (const c of q.choices) {
          button(c.label, d, (ev) => {
            if (q.key === "amounts_reviewed" && c.value === "false") {
              for (const b of d.querySelectorAll("button")) b.disabled = true;
              make(
                "p",
                "Ask your provider or insurer for a sharper copy of the unclear pages (a PDF saved from their portal reads best), then start a new review.",
                d,
              );
              button("Start a new review", d, () =>
                location.assign(location.pathname),
              );
              return;
            }
            apply({
              [q.key]:
                c.value === "true"
                  ? true
                  : c.value === "false"
                    ? false
                    : c.value,
            });
          });
        }
    }
  }
  const checks = details("What we checked");
  for (const c of r.checks) {
    const title = make("h3", c.label, checks);
    make(
      "span",
      c.status === "passed"
        ? "Checked"
        : c.status === "needs_review"
          ? "Needs review"
          : "Not confirmed",
      title,
    ).className = "check-status " + c.status;
    make("p", c.detail, checks);
  }
  const controls = make("div", undefined, root);
  controls.className = "review-tools";
  const presentation = button("Presentation view", controls, () => {
    const on = document.body.classList.toggle("present");
    presentation.textContent = on ? "Exit presentation" : "Presentation view";
    presentation.setAttribute("aria-pressed", String(on));
    root.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  });
  presentation.className = "plain";
  presentation.id = "presentation-toggle";
  presentation.setAttribute("aria-pressed", "false");
  button("Print review", controls, () => window.print()).className = "plain";
  if (events.children.length)
    button("Review activity", controls, () => {
      tracker.hidden = !tracker.hidden;
      if (!tracker.hidden) tracker.scrollIntoView({ block: "start" });
    }).className = "plain";
  {
    const col = document.createElement("div");
    for (const node of [...root.children])
      if (node !== heading) col.append(node);
    const grid = make("div", undefined, root);
    grid.className = "wsgrid" + (side.hidden ? " solo" : "");
    grid.append(col);
    if (!side.hidden) grid.append(side);
    root.classList.add("ws");
  }
  root.focus({ preventScroll: true });
  window.scrollTo({ top: 0, behavior: "instant" });
}

// Shows every summary number the reader found, the exact line it came from, and where it sits on the page.
// The user can correct any number and re-run the comparison; corrections are listed in the review.
function readingsPanel(root, r) {
  const docs = (r.documents || []).filter((d) => d.readings?.length);
  if (!docs.length) return;
  const box = make("details", undefined, root);
  box.className = "readings";
  const needsLook =
    r.status !== "ready" ||
    r.checks?.some((c) =>
      /readings|difficult to read|two different/i.test(c.detail || ""),
    );
  if (needsLook) box.open = true;
  make("summary", "Check the numbers we read", box);
  make(
    "p",
    "Each number below was read from your PDF. Compare it with the highlighted line on the page. If one is wrong, fix it and re-check.",
    box,
  );
  const edits = [];
  for (const d of docs) {
    make("h3", d.kind === "eob" ? "Insurance statement" : "Medical bill", box);
    for (const x of d.readings) {
      const row = make("div", undefined, box);
      row.className = "reading";
      const id = "read-" + d.id + "-" + x.field;
      const label = make("label", x.label, row);
      label.htmlFor = id;
      const input = make("input", undefined, row);
      input.id = id;
      input.inputMode = "decimal";
      const shown = x.value == null ? "" : (x.value / 100).toFixed(2);
      input.value = shown;
      input.placeholder = x.value == null ? "not found" : "";
      const src = make("small", undefined, row);
      src.className = "source-line";
      const e = x.evidence;
      const onPage = e && (e.bbox[2] > 0 || e.bbox[3] > 0);
      if (e && e.source === "user" && !onPage)
        src.textContent =
          "You entered this number. We did not find it printed on the page; check it for a typo.";
      else if (e) {
        src.textContent =
          e.source === "user"
            ? e.text
            : "Read from page " + (e.page + 1) + ": “" + e.text + "”";
        const pages = views[Number(d.id)];
        if (pages && pages[e.page]) {
          const show = make("button", "Show on page", row);
          show.className = "plain";
          let fig;
          show.onclick = () => {
            if (fig) {
              fig.remove();
              fig = null;
              show.textContent = "Show on page";
              return;
            }
            fig = make("figure", undefined, row);
            fig.className = "page-hit";
            const img = make("img", undefined, fig);
            img.src = pages[e.page];
            img.alt = "Page " + (e.page + 1) + " with the line highlighted";
            const mark = make("div", undefined, fig);
            mark.className = "hit";
            const [x0, y0, x1, y1] = e.bbox;
            mark.style.left = x0 * 100 + "%";
            mark.style.top = y0 * 100 + "%";
            mark.style.width = (x1 - x0) * 100 + "%";
            mark.style.height = (y1 - y0) * 100 + "%";
            show.textContent = "Hide page";
          };
        }
      } else {
        // Guided fallback: we could not find this number, so ask the user to point us to it.
        src.textContent =
          "We could not find this on your PDF. Find it on the page and type it here, then re-check.";
        input.placeholder = "type it in";
        input.classList.add("needs-entry");
        const pages = views[Number(d.id)];
        if (pages && pages.length) {
          const show = make("button", "Show the page", row);
          show.className = "plain";
          let fig;
          show.onclick = () => {
            if (fig) {
              fig.remove();
              fig = null;
              show.textContent = "Show the page";
              return;
            }
            fig = make("figure", undefined, row);
            fig.className = "page-hit";
            pages.forEach((p, i) => {
              const img = make("img", undefined, fig);
              img.src = p;
              img.alt = "Page " + (i + 1) + " of this document";
            });
            show.textContent = "Hide page";
          };
        }
      }
      edits.push({ d, x, input });
    }
  }
  const msg = make("p", "", box);
  msg.setAttribute("role", "status");
  const go = button("Re-check with my corrections", box, async () => {
    // Check every field before changing anything; a single bad field leaves the review untouched.
    const changed = [];
    for (const { d, x, input } of edits) {
      const typed = input.value.trim();
      if (typed === "" && x.value == null) continue;
      const cents = parseMoney(typed);
      const problem =
        cents === null
          ? "Enter an amount such as 120.00, 1,234.56 or -20.00"
          : cents < 0 && !["balance", "total", "adjustments"].includes(x.field)
            ? "This amount cannot be negative"
            : "";
      if (problem) {
        input.setCustomValidity(problem);
        input.reportValidity();
        input.setCustomValidity("");
        msg.textContent = x.label + ": " + problem + ". Nothing was changed.";
        return;
      }
      if (cents !== x.value) changed.push({ d, x, cents });
    }
    if (!changed.length) {
      msg.textContent = "Nothing changed. Edit a number first.";
      return;
    }
    const corrections = { ...(answers.corrections || {}) };
    for (const { d, x, cents } of changed) {
      corrections[d.id + ":" + x.field] = cents;
      // The payment answer and the editor must agree: an edited payment replaces the earlier answer.
      if (d.kind === "bill" && x.field === "patient_paid") {
        answers.payments_confirmed = true;
        answers.patient_paid = cents;
      }
    }
    for (const b of root.querySelectorAll("button")) b.disabled = true;
    answers.corrections = corrections;
    answers.typed_confirmed = false; // a changed number must be confirmed afresh
    try {
      await runReview(sample, true, demo);
    } catch {
      msg.textContent = "Could not update this review. Start again.";
    }
  });
  go.className = "recheck";
}

// A recorded review is labelled and can show source pages, but cannot mutate an uninitialised engine.
async function openRecordedExample() {
  const my = ++runId;
  preparedSample = false;
  answers = {};
  lastChange = null;
  recorded = true;
  tracker.hidden = true;
  $("start").hidden = true;
  $("result").hidden = false;
  make("h1", "Opening your example…", $("result"));
  try {
    const response = await fetch("example.json");
    if (!response.ok) throw Error();
    const report = await response.json();
    if (my !== runId) return;
    // These images are rendered from the unmodified synthetic PDFs at release time.
    // The saved preview does not load OCR, a model or the PDF rendering runtime.
    views = [
      ["assets/sample-pages/difference-bill.webp"],
      ["assets/sample-pages/difference-eob.webp"],
    ];
    sample = true;
    recorded = true;
    demo = "difference";
    show(report);
  } catch {
    if (my !== runId) return;
    $("result").hidden = true;
    $("start").hidden = false;
    status(
      "The saved example could not load. Try running one of the examples above.",
    );
    $("intake").scrollIntoView();
  }
}
if (new URLSearchParams(location.search).get("view") === "sample")
  openRecordedExample();
function showTests() {
  $("start").hidden = true;
  tracker.hidden = true;
  const root = $("result");
  root.hidden = false;
  root.replaceChildren();
  root.className = "tests-view";
  button("Back to Clawback", root, () =>
    location.assign(location.pathname),
  ).className = "plain back";
  make("h1", "Test results", root);
  make(
    "p",
    "When we give an amount, is it right? When we can’t, do we explain why? Here is the recorded evidence, including the limits.",
    root,
  );
  make(
    "p",
    "These tests use synthetic documents. The cases and limitations below describe the recorded evaluation; they are not a guarantee for a new bill. Try the examples to run a fresh review.",
    root,
  ).className = "eval-note";
  fetch("tests.json")
    .then((x) => x.json())
    .then((rows) => {
      const s = make("div", undefined, root);
      s.className = "stats";
      for (const [n, l] of [
        ["16/16", "original challenge set · recorded result"],
        [
          rows.filter((r) => r.conforming_ok).length + "/" + rows.length,
          "held-out cases, standard labels",
        ],
        [
          rows.filter((r) => r.original_ok).length + "/" + rows.length,
          "held-out cases, labels as first written",
        ],
        ["0", "wrong amounts recorded in this evaluation"],
      ]) {
        const d = make("div", undefined, s);
        d.className = "stat";
        make("b", n, d);
        make("span", l, d);
      }
      const card = make("div", undefined, root);
      card.className = "paper";
      make("h2", "Held-out cases", card);
      make(
        "p",
        "Ten new bill and statement pairs written after the app was built. Expected amounts were fixed by a stated rule (bill balance − max(insurer share − paid, 0)) before the first run.",
        card,
      );
      const scroll = make("div", undefined, card);
      scroll.className = "table-scroll";
      scroll.setAttribute("tabindex", "0");
      scroll.setAttribute("role", "region");
      scroll.setAttribute("aria-label", "Held-out case results");
      const t = make("table", undefined, scroll);
      t.className = "tt";
      const hr = make("tr", undefined, make("thead", undefined, t));
      for (const h of [
        "Case",
        "Tests",
        "Expected",
        "As first written",
        "Standard labels",
      ])
        make("th", h, hr);
      const tb = make("tbody", undefined, t);
      for (const r of rows) {
        const tr = make("tr", undefined, tb);
        make("td", r.id, tr);
        make("td", r.what, tr);
        make("td", r.expected, tr);
        for (const [o, k] of [
          [r.original, r.original_ok],
          [r.conforming, r.conforming_ok],
        ]) {
          const td = make("td", (k ? "✓ " : "✗ ") + o, tr);
          td.className = k ? "pass" : "fail";
        }
      }
      fetch("fixtures_results.json")
        .then((x) => x.json())
        .then((fx) => {
          const c2 = make("div", undefined, root);
          c2.className = "paper";
          make("h2", "Development fixtures · recorded results", c2);
          make(
            "p",
            fx.filter((r) => r.ok).length +
              " of " +
              fx.length +
              " behaved as specified. These cases were used while fixing the app, so they are regression evidence, not an independent score. Each was run through the same reader and engine with local OCR, first attempt, no manual confirmations. Source PDFs: ",
            c2,
          ).append(
            Object.assign(document.createElement("a"), {
              href: "fixtures/manifest.json",
              textContent: "case list (manifest)",
            }),
          );
          const scroll2 = make("div", undefined, c2);
          scroll2.className = "table-scroll";
          scroll2.setAttribute("tabindex", "0");
          scroll2.setAttribute("role", "region");
          scroll2.setAttribute("aria-label", "Development fixture results");
          const t2 = make("table", undefined, scroll2);
          t2.className = "tt";
          const h2 = make("tr", undefined, make("thead", undefined, t2));
          for (const h of ["Case", "Expected", "Observed", "Seconds"])
            make("th", h, h2);
          const b2 = make("tbody", undefined, t2);
          for (const r of fx) {
            const tr = make("tr", undefined, b2);
            make("td", r.id, tr);
            make(
              "td",
              r.expected + " · " + r.expected_outcome.replace(/_/g, " "),
              tr,
            );
            const td = make("td", (r.ok ? "✓ " : "✗ ") + r.observed, tr);
            td.className = r.ok ? "pass" : "fail";
            make("td", String(r.seconds), tr);
          }
          root.insertBefore(c2, n);
        })
        .catch(() => {});
      const n = make("div", undefined, root);
      n.className = "paper";
      make("h2", "How to read this", n);
      for (const x of [
        "The four “first written” misses were safe: the app asked for details instead of giving a wrong amount. They came from field labels it did not yet recognise, which we then fixed.",
        "Because we fixed the app after seeing those failures, the standard-label score is optimistic.",
        "This evidence does not establish real-world accuracy. Blurry or rotated scans, currencies other than US dollars, and multiple claims need further validation. The app supports one bill and one insurance statement at a time.",
        "The AI service reads each document into a review form and helps choose unresolved clarifications. Fixed workflow steps run directly. Every number it reads is checked against the page, and every amount is calculated by deterministic code.",
      ])
        make("p", x, n);
      const a = make("p", "Run the live examples: ", n);
      const l = make("a", "Try it", a);
      l.href = "./#try";
    })
    .catch(() => make("p", "Test results could not load.", root));
  root.focus({ preventScroll: true });
  window.scrollTo({ top: 0, behavior: "instant" });
}
if (new URLSearchParams(location.search).get("view") === "tests") showTests();

function restoreRoute() {
  stopRun();
  const view = new URLSearchParams(location.search).get("view");
  if (view === "review") {
    if (
      completedReview &&
      history.state?.clawbackReview === completedReview.route
    ) {
      ({ views, answers, sample, demo, preparedSample, engine } =
        completedReview);
      recorded = false;
      show(completedReview.report);
    } else {
      showHome();
      if (lastRun) {
        tracker.hidden = false;
        $("mode").textContent = "Ready when you are";
        $("cancel").hidden = true;
        $("retry").hidden = false;
        events.replaceChildren();
        make(
          "li",
          "This review was stopped. Choose Try again to start a fresh run.",
          events,
        );
        tracker.scrollIntoView({ block: "start" });
      } else {
        status(
          "Reviews stay in the current tab. Add your documents or choose an example to begin again.",
        );
        $("intake").scrollIntoView();
      }
    }
  } else if (view === "sample") openRecordedExample();
  else if (view === "tests") showTests();
  else {
    showHome();
    const id = location.hash.slice(1);
    if (["intake", "try", "how"].includes(id)) $(id).scrollIntoView();
  }
}
window.addEventListener("popstate", restoreRoute);
window.addEventListener("pagehide", () => {
  if (busy) stopRun();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) restoreRoute();
});
if (new URLSearchParams(location.search).get("view") === "review")
  restoreRoute();
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.body.classList.contains("present")) {
    document.body.classList.remove("present");
    const toggle = $("presentation-toggle");
    if (toggle) {
      toggle.textContent = "Presentation view";
      toggle.setAttribute("aria-pressed", "false");
    }
    $("result").focus();
  }
});

function warmComparison() {
  if (
    !engine &&
    !busy &&
    !new URLSearchParams(location.search).has("view") &&
    !navigator.connection?.saveData
  ) {
    engine = new Worker("engine.js");
    const warming = engine;
    warming.onerror = () => {
      warming.terminate();
      if (engine === warming) engine = null;
    };
  }
}
if (document.readyState === "complete") warmComparison();
else window.addEventListener("load", warmComparison, { once: true });
