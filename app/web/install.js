(() => {
  // The Windows executable uses a temporary HTTP gateway on a changing port.
  const local = location.origin === "http://127.0.0.1:8000";
  if (!isSecureContext || (location.protocol !== "https:" && !local)) return;

  for (const [rel, href] of [
    ["manifest", "manifest.webmanifest"],
    ["apple-touch-icon", "icon-180.png"],
    ["icon", "icon-192.png"]
  ]) {
    const link = document.createElement("link");
    link.rel = rel;
    link.href = href;
    document.head.append(link);
  }
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./worker.js", {updateViaCache: "none"})
      .catch(() => console.warn("Private RAG installation support unavailable."));
  }
  if (navigator.standalone || matchMedia("(display-mode: standalone)").matches) return;

  const button = document.createElement("button");
  button.id = "installApp";
  button.type = "button";
  button.textContent = "Install Private RAG";
  const sidebar = document.querySelector("aside");
  if (sidebar) sidebar.append(button);
  else document.querySelector("main").append(button);

  const dialog = document.createElement("dialog");
  dialog.setAttribute("aria-labelledby", "installTitle");
  dialog.innerHTML = `
    <h2 id="installTitle">Install Private RAG</h2>
    <p><strong>iPhone or iPad</strong> · In Safari, tap Share and choose Add to Home Screen.</p>
    <p><strong>Android</strong> · In Chrome, open the menu and choose Add to Home screen or Install app.</p>
    <p><strong>Mac</strong> · In Safari, choose File → Add to Dock, or use the install option in Chrome.</p>
    <p>Keep the host online and stay on the approved Wi-Fi to use the app.</p>
    <button type="button">Done</button>`;
  document.body.append(dialog);
  dialog.querySelector("button").onclick = () => dialog.close();

  let prompt;
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    prompt = event;
  });
  button.onclick = () => {
    if (!prompt) return dialog.showModal();
    const pending = prompt;
    prompt = null;
    pending.prompt().catch(() => dialog.showModal());
  };
  window.addEventListener("appinstalled", () => button.remove());
})();
