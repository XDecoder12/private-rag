"use strict";
const $ = selector => document.querySelector(selector);
const make = (tag, text, cls = "") => {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  return el;
};
for (let i = 0; i < 14; i++) {
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M4 78 Q36 " + (69+i) + " 68 " + (39+i*3) +
    " T130 " + (48+i*2.6) + " Q155 " + (61+i*2) + " 178 " + (48+i*2.5) + " T226 78");
  $("#hills").append(path);
}
for (let n = 1; n <= 20; n++) $("#limit").add(new Option(n + (n === 1 ? " hit" : " hits"), n));

async function api(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw Error(typeof detail === "string" ? detail : detail?.message || detail?.[0]?.msg ||
      "Request failed (" + response.status + "). Check the local services.");
  }
  return data;
}

const chats = [];
let current = { turns: [] };
let library = [];
let pipelineCoverage = {};
const pipelineLabels = {
  shared: "Nomic Embed Text",
  langchain_bge_m3: "LangChain BGE-M3",
  langchain_v2: "LangChain Qwen3"
};

function drawPipelines(ids) {
  const menu = $("#pipeline");
  if (!menu || !$("#corpus")) return;
  const previous = menu.value;
  const names = Object.keys(pipelineLabels).filter(name =>
    ids.size && [...ids].every(id => pipelineCoverage[id]?.includes(name)));
  menu.replaceChildren(...names.map(name => new Option(pipelineLabels[name], name)));
  menu.hidden = menu.disabled = !names.length;
  if (names.includes(previous)) menu.value = previous;
}
let libraryState = "Loading sources…";

function selectable(doc) {
  // Older servers return only the library status.
  return doc.allowed && (doc.selectable ?? (doc.status == null || ["ready", "Indexed"].includes(doc.status)));
}

function availableSources() {
  return library.filter(doc => doc.corpus === $("#corpus")?.value && selectable(doc));
}

// An absent selection follows the collection. A custom list never expands on refresh.
function selectedSources() {
  return current.selections?.[$("#corpus")?.value] ?? availableSources().map(doc => doc.document_id);
}

function setSources(ids) {
  current.selections ??= {};
  current.selections[$("#corpus").value] = ids;
  drawSources();
}

function drawSources() {
  const docs = availableSources();
  const selected = new Set(selectedSources());
  drawPipelines(selected);
  const count = docs.filter(doc => selected.has(doc.document_id)).length;
  const stale = selected.size !== count;
  const all = $("#allSources");
  all.checked = count > 0 && count === docs.length && !stale;
  all.indeterminate = count > 0 && !all.checked;
  all.disabled = !!libraryState || !docs.length;
  const collection = $("#corpus")?.selectedOptions[0]?.textContent || "Collection";
  const summary = libraryState || (count + " of " + docs.length + " selected");
  $("#sourceSummary").textContent = `Sources · ${collection} · ${summary}`;
  const hint = libraryState || (!docs.length ? "No accessible sources here. Try another collection or refresh."
    : stale ? "A source is unavailable. Review your selection or select all."
    : !count ? "Select at least one source to send a question." : "");
  $("#send").disabled = !!current.pending || !!hint;
  const list = $("#sourceList");
  const filter = $("#sourceFilter").value.trim().toLowerCase();
  const focus = list.contains(document.activeElement) ? document.activeElement.value : null;
  list.replaceChildren();
  for (const doc of docs) {
    const name = doc.filename || doc.document_id;
    if (!name.toLowerCase().includes(filter)) continue;
    const label = make("label", "");
    const box = document.createElement("input");
    box.disabled = !!libraryState;
    box.type = "checkbox";
    box.value = doc.document_id;
    box.checked = selected.has(box.value);
    box.onchange = () => {
      if (box.checked) selected.add(box.value);
      else selected.delete(box.value);
      setSources(docs.map(d => d.document_id).filter(id => selected.has(id)));
    };
    label.append(box, make("span", name));
    list.append(label);
    if (focus === box.value) box.focus({preventScroll: true});
  }
  $("#sourceHint").textContent = hint || (!list.children.length ? "No matching filenames." : "");
}
$("#sourceFilter").oninput = drawSources;
$("#allSources").onchange = event => setSources(event.target.checked ? null : []);
$("#reloadSources").onclick = refresh;
const input = $("textarea");
function readSettings() {
  return Object.fromEntries(["corpus", "mode", "limit", "pipeline"]
    .map(id => [id, $("#" + id)?.value || ""]));
}

function restoreSettings(settings) {
  const corpus = $("#corpus");
  if (!corpus || !settings) return;
  if (corpus.value !== settings.corpus) {
    corpus.value = settings.corpus;
    corpus.dispatchEvent(new Event("change"));
  }
  $("#mode").value = settings.mode;
  $("#limit").value = settings.limit;
  const pipeline = $("#pipeline");
  if (pipeline && !pipeline.disabled) {
    const valid = [...pipeline.options].some(o => o.value === settings.pipeline && !o.disabled);
    if (valid) pipeline.value = settings.pipeline;
    if (!valid) $("#notice").textContent = "Saved pipeline unavailable. Using the default pipeline.";
  }
}

function passage(text) {
  const body = make("div", "", "passage");
  const rows = text.split(/\bRow +\d+:\s*/i);
  if (!/^STRUCTURED TABLE/i.test(text.trim()) || rows.length < 3 || !rows[1].includes("|")) {
    body.textContent = text;
    return body;
  }
  const scroll = make("div", "", "table-scroll");
  scroll.tabIndex = 0;
  const table = make("table", "");
  table.append(make("caption", "Extracted table excerpt"));
  for (const [index, row] of rows.slice(1).entries()) {
    const tr = make("tr", "");
    for (const cell of row.split("|")) tr.append(make(index ? "td" : "th", cell.trim()));
    table.append(tr);
  }
  scroll.append(table);
  const raw = make("details", "");
  raw.append(make("summary", "Original extraction and metadata"), make("div", text));
  body.append(scroll, raw);
  return body;
}

function showChat(chat) {
  leaveRequests();
  current.settings = readSettings();
  $("#notice").textContent = "";
  current.draft = input.value;
  current = chat;
  drawSources();
  restoreSettings(chat.settings);
  input.value = chat.draft || "";
  $("#docs").hidden = true;
  $("#chat").hidden = false;
  $("#heading").textContent = "Assistant";
  render();
  input.focus();
}

function render() {
  $("nav").replaceChildren();
  for (const chat of chats) {
    const button = make("button", chat.turns[0].query, current === chat && $("#docs").hidden ? "active" : "");
    button.onclick = () => showChat(chat);
    $("nav").append(button);
  }
  $("#intro").hidden = $("#ideas").hidden = current.turns.length > 0;
  const messages = $("#messages");
  messages.replaceChildren();
  for (const turn of current.turns) {
    messages.append(make("div", turn.query, "question"),
      make("div", turn.scope, "scope"),
      make("div", turn.error || turn.answer || "Searching your collection…", turn.error ? "answer error" : "answer"));
    if (turn.controller) {
      const stop = make("button", "Stop waiting", "stop");
      stop.title = "Stop waiting in this browser. Local processing may continue.";
      stop.onclick = () => turn.controller?.abort();
      messages.append(stop);
    }
    if (turn.error) {
      const edit = make("button", "Edit question");
      edit.onclick = () => { restoreSettings(turn.settings); setSources(turn.ids); input.value = turn.query; input.focus(); };
      messages.append(edit);
    }
    if (turn.generated && turn.sources?.length) {
      messages.append(make("p", "Check the passages below before relying on this answer. A citation may not support every claim.", "evidence-note"));
    }
    for (const [i, source] of (turn.sources || []).entries()) {
      const item = document.createElement("details");
      item.open = turn.open.has(i);
      item.ontoggle = () => {
        if (!item.isConnected) return;
        if (item.open) turn.open.add(i);
        else turn.open.delete(i);
      };
      const name = source.filename || source.document_id || "Source";
      const page = source.page != null ? (/\.pdf$/i.test(name) ? " · PDF p. " : " · p. ") + source.page : "";
      item.append(make("summary", (i + 1) + ". " + name + page),
        passage(source.excerpt || source.text || source.page_content || "No excerpt returned."));
      messages.append(item);
    }
  }
  drawSources();
}

$("#fresh").onclick = () => {
  $("#sources").open = true;
  $("#sourceFilter").value = "";
  showChat({ turns: [] });
};
$("#chooseSources")?.addEventListener("click", () => $("#fresh").click());
$("#ideas").querySelectorAll("button").forEach((button, i) => {
  button.onclick = () => {
    const corpus = $("#corpus");
    if (corpus.value !== "annual") {
      corpus.value = "annual";
      corpus.dispatchEvent(new Event("change"));
    }
    const prompts = [
      "Summarize the main findings of the annual report for [year]. Cite PDF pages.",
      "Compare ONGC revenue in [first year] and [second year]. Cite PDF pages.",
      "What was ONGC's standalone profit after tax in [year]? Include units and cite the PDF page."
    ];
    input.value = prompts[i];
    const selected = new Set(selectedSources());
    const years = [...new Set(availableSources().filter(doc => selected.has(doc.document_id))
      .map(doc => doc.filename?.match(/(?:^|[^0-9])(?:20)?([0-9]{2})[-_]([0-9]{2})(?![0-9])/))
      .filter(match => match && (Number(match[1]) + 1) % 100 === Number(match[2]))
      .map(match => "20" + match[1] + "-" + match[2]))].sort().reverse();
    if (years.length && (i !== 1 || years.length > 1)) {
      input.value = input.value.replace("[year]", years[0])
        .replace("[first year]", years[1]).replace("[second year]", years[0]);
      $("#notice").textContent = "Annual reports selected. Check the reporting years suggested from filenames.";
      input.focus();
      return;
    }
    input.setSelectionRange(input.value.indexOf("["), input.value.indexOf("]") + 1);
    $("#notice").textContent = "Annual reports selected. Replace the bracketed years with years covered by your reports.";
    input.focus();
  };
});
input.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("form").requestSubmit();
  }
};
$("form").onsubmit = async event => {
  event.preventDefault();
  const query = input.value.trim();
  const chat = current;
  if (!query || chat.pending || $("#send").disabled) return;
  if (/\[(?:(?:first|second) )?year\]/i.test(query)) {
    $("#notice").textContent = "Enter the reporting year before sending.";
    input.focus();
    return;
  }
  const mode = $("#mode").value;
  const ask = mode === "ask" || mode === "brief";
  const payload = { query, mode: mode === "dense" ? "dense" : "hybrid" };
  const ids = [...selectedSources()];
  payload.document_ids = ids;
  payload.corpus = $("#corpus").value;
  const pipeline = $("#pipeline")?.value;
  if (pipeline) payload.pipeline = pipeline;
  if ($("#limit").value) payload.top_k = Number($("#limit").value);
  if (!chat.turns.length) chats.unshift(chat);
  const selected = new Set(ids);
  const names = availableSources().filter(doc => selected.has(doc.document_id)).map(doc => doc.filename || doc.document_id);
  const sourceLabel = names.length > 3 ? names.length + " selected sources" : names.join(", ");
  const scope = ["corpus", "mode", "limit", "pipeline"]
    .map(id => $("#" + id)?.selectedOptions[0]?.textContent).filter(Boolean).join(" · ") + " · " + sourceLabel;
  const controller = new AbortController();
  const turn = { query, scope, ids, settings: readSettings(), controller, open: new Set([0]) };
  $("#notice").textContent = "";
  chat.turns.push(turn);
  chat.pending = true;
  input.value = "";
  render();
  $("form").scrollIntoView({ block: "nearest" });
  try {
    const post = body => ({
      signal: controller.signal, method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
    });
    const data = await api("/chat/retrieve", post(payload));
    turn.sources = data.results || [];
    turn.answer = turn.sources.length ? "Matching passages (" + turn.sources.length + ")" : "No matches found.";
    if (ask && turn.sources.length) {
      turn.answer = "Generating an answer locally. You can read the matches below while you wait.";
      if (chat === current) render();
      const { query: question, mode: ignored, ...settings } = payload;
      const result = await api("/chat/ask", post({ question, compact: mode === "brief", ...settings }));
      turn.answer = result.answer || "No answer returned.";
      if (result.sources?.length) {
        turn.sources = result.sources;
        turn.generated = true;
        turn.open.clear();
      } else {
        turn.answer += " The following search matches are unverified.";
      }
    }
  } catch (error) {
    if (controller.signal.aborted) {
      turn.error = turn.sources?.length ? "Stopped waiting. Search matches remain below." : "Search cancelled.";
      return;
    }
    turn.error = turn.sources?.length
      ? "AI generation failed. Search matches are still available below. " + error.message
      : error.message;
    health();
  } finally {
    turn.controller = null;
    chat.pending = false;
    if (chat === current) render();
  }
};

async function health() {
  try {
    const result = await api("/health");
    $("#health").textContent = result.qdrant === "connected" ? "●  Index connected" : "○  Index unavailable";
  } catch {
    $("#health").textContent = "○  Backend offline";
  }
}
$("#health").onclick = health;
window.addEventListener("focus", health);
health();

function displayFiles() {
  const list = $("#list");
  list.replaceChildren();
  const filter = $("#filter").value.toLowerCase();
  for (const doc of library) {
    const name = doc.filename || doc.document_id;
    if (!name.toLowerCase().includes(filter)) continue;
    const row = document.createElement("article");
    const info = make("div", name);
    if (viewer.role==="Admin") info.append(make("p", [doc.status || "Indexed", doc.pages != null ? doc.pages + " extracted pages" : "Page count unavailable",
      doc.chunk_count + " chunks"].filter(Boolean).join(" · ")));
    const remove = make("button", "Delete");
    remove.hidden = doc.managed === false;
    remove.disabled = doc.status === "processing";
    remove.onclick = async () => {
      if (!confirm("Delete “" + name + "” from the shared index and remove its managed upload? This cannot be undone.")) return;
      remove.disabled = true;
      try {
        await api("/documents/" + encodeURIComponent(doc.document_id), { method: "DELETE" });
        $("#notice").textContent = name + " deleted.";
        refresh();
      } catch (error) {
        $("#notice").textContent = error.message;
        remove.disabled = false;
      }
    };
    row.append(info, documentControls(doc, remove));
    list.append(row);
  }
  if (!list.children.length) list.textContent = library.length ? "No matching documents." : "Upload a document to get started.";
}

let request = 0;
async function refresh() {
  const id = ++request;
  libraryState = "Loading sources…";
  drawSources();
  $("#list").textContent = "Loading documents…";
  $("#filter").disabled = true;
  health();
  try {
    const [data, models] = await Promise.all([
      api("/documents"),
      viewer.role === "Admin" ? api("/chat/pipelines") : null
    ]);
    if (id !== request) return;
    pipelineCoverage = models?.coverage ?? {};
    library = data.documents;
    // On initial load only, avoid landing on an empty default collection.
    const corpus = $("#corpus");
    if (id === 1 && !current.turns.length && !current.selections && !availableSources().length) {
      const first = library.find(selectable);
      if (first) {
        corpus.value = first.corpus;
        corpus.dispatchEvent(new Event("change"));
      }
    }
    libraryState = "";
    drawSources();
    if (viewer.role === "Admin") loadRequests(true);
    $("#count").textContent = library.length;
    $("#filter").disabled = false;
    displayFiles();
  } catch (error) {
    if (id !== request) return;
    if (libraryState) libraryState = "Could not load sources. Refresh to retry.";
    drawSources();
    $("#list").textContent = "Could not load documents. " + error.message;
  }
}
$("#filter").oninput = displayFiles;
$("#refresh").onclick = refresh;
$("#library").onclick = () => {
  leaveRequests();
  $("#heading").textContent = "Library";
  $("#chat").hidden = true;
  $("#docs").hidden = false;
  render();
  refresh();
};
$("#upload").onclick = () => $("#files").click();
$("#files").onchange = async event => {
  const files = Array.from(event.target.files);
  event.target.value = "";
  if (!files.length) return;
  $("#upload").disabled = true;
  const results = [];
  for (const file of files) {
    $("#notice").textContent = "Indexing " + file.name + "…";
    try {
      if (!/\.(pdf|docx|txt)$/i.test(file.name) || !file.size || file.size > 50 * 1024 * 1024)
        throw Error("Choose a nonempty PDF, DOCX or TXT up to 50 MB.");
      const body = new FormData();
      body.append("file", file);
      const data = await api("/documents/upload?corpus=" + encodeURIComponent($("#uploadCorpus").value), { method: "POST", body });
      results.push(file.name + " indexed · " + data.chunks_stored + " chunks");
    } catch (error) {
      results.push(file.name + " · " + error.message +
        (error.message === "Ingestion failed." ? " Check Qdrant and Ollama before retrying." : ""));
    }
  }
  $("#notice").textContent = results.join("\n");
  $("#upload").disabled = false;
  refresh();
};
