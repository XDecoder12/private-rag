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
for (let n = 1; n <= 20; n++) $("#limit").add(new Option(n + " hits", n));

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
const input = $("textarea");
function showChat(chat) {
  current.draft = input.value;
  current = chat;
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
      make("div", turn.error || turn.answer || "Searching your collection…", turn.error ? "answer error" : "answer"));
    if (turn.error) {
      const edit = make("button", "Edit question");
      edit.onclick = () => { input.value = turn.query; input.focus(); };
      messages.append(edit);
    }
    for (const [i, source] of (turn.sources || []).entries()) {
      const item = document.createElement("details");
      item.open = !!turn.preview && i === 0;
      const name = source.filename || source.document_id || "Source";
      const page = source.page != null ? " · p. " + source.page : "";
      item.append(make("summary", (i + 1) + ". " + name + page),
        make("div", source.excerpt || source.text || source.page_content || "No excerpt returned."));
      messages.append(item);
    }
  }
  $("#send").disabled = !!current.pending;
}

$("#fresh").onclick = () => showChat({ turns: [] });
$("#ideas").querySelectorAll("button").forEach((button, i) => {
  button.onclick = () => {
    input.value = ["Summarize the main findings of the annual report for ",
      "Compare ONGC’s revenue in 2022-23 and 2023-24.",
      "What was ONGC’s net profit in 2023-24? Cite the page."][i];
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
  if (!query || chat.pending) return;
  const mode = $("#mode").value;
  const ask = mode === "ask" || mode === "brief";
  const payload = { query, mode: mode === "dense" ? "dense" : "hybrid" };
  payload.corpus = $("#corpus").value;
  const pipeline = $("#pipeline")?.value;
  if (pipeline) payload.pipeline = pipeline;
  if ($("#limit").value) payload.top_k = Number($("#limit").value);
  if (!chat.turns.length) chats.unshift(chat);
  const turn = { query, preview: true };
  $("#notice").textContent = "";
  chat.turns.push(turn);
  chat.pending = true;
  input.value = "";
  render();
  $("form").scrollIntoView({ block: "nearest" });
  try {
    const post = body => ({
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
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
        turn.preview = false;
      } else {
        turn.answer += " The following search matches are unverified.";
      }
    }
  } catch (error) {
    turn.error = turn.sources?.length
      ? "AI generation failed. Search matches are still available below. " + error.message
      : error.message;
    health();
  } finally {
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
    info.append(make("p", [doc.status || "Indexed", doc.pages && doc.pages + " pages",
      doc.chunk_count + " chunks"].filter(Boolean).join(" · ")));
    const remove = make("button", "Delete");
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
  $("#list").textContent = "Loading documents…";
  $("#filter").disabled = true;
  health();
  try {
    const data = await api("/documents");
    if (id !== request) return;
    library = data.documents;
    if (viewer.role === "Admin") await dashboard();
    $("#count").textContent = library.length;
    $("#filter").disabled = false;
    displayFiles();
  } catch (error) {
    if (id === request) $("#list").textContent = "Could not load documents. " + error.message;
  }
}
$("#filter").oninput = displayFiles;
$("#refresh").onclick = refresh;
$("#library").onclick = () => {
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
