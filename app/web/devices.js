"use strict";

function setupDevices() {
  const roles = ["Admin", "Employee", "Student/Researcher"];
  const dialog = make("dialog", "", "device-panel");
  dialog.id = "devices";
  dialog.setAttribute("aria-label", "Device access");
  document.body.append(dialog);
  const button = (text, run, cls = "") => {
    const b = make("button", text, cls);
    b.type = "button";
    b.onclick = run;
    return b;
  };
  const row = (...items) => {
    const r = make("div", "", "device-row");
    r.append(...items);
    return r;
  };
  const trigger = button("Device access", open);
  trigger.id = "manageDevices";
  $("#library").after(trigger);
  const content = make("div");
  const status = make("div", "", "device-status");
  status.setAttribute("role", "status");
  const close = button("Close", () => dialog.close());
  dialog.append(row(make("h2", "Device access"), close), status, content);
  let version, devices, busy = false, generation = 0, page = 0, query = "";
  const isEmail = id => id.includes("@");

  function lock(value) {
    busy = value;
    content.inert = value;
    close.disabled = value;
  }
  dialog.oncancel = event => { if (busy) event.preventDefault(); };
  dialog.onclose = () => {
    generation++;
    devices = null;
    content.replaceChildren();
    status.textContent = "";
    if (location.hash === "#devices") history.replaceState(null, "", location.pathname);
  };
  window.addEventListener("pagehide", () => dialog.close());
  async function open() {
    if (!dialog.open) dialog.showModal();
    query = "";
    page = 0;
    await load();
  }
  async function load(message = "") {
    const current = ++generation;
    content.replaceChildren();
    status.textContent = "Loading permissions…";
    lock(true);
    try {
      const data = await api("/access/devices");
      if (current !== generation) return;
      version = data.version;
      devices = data.devices;
      status.textContent = message;
      list();
    } catch (error) {
      status.textContent = error.message;
      content.replaceChildren(button("Retry", () => load()));
    } finally { lock(false); }
  }

  async function change(action, data, confirmation) {
    if (busy || (confirmation && !confirm(confirmation))) return;
    const current = generation;
    lock(true);
    status.textContent = "Saving… Approve any firewall prompt on the Windows host.";
    try {
      const result = await api("/access/devices", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({version, action, ...data})
      });
      if (current !== generation) return;
      const message = result.firewall === "pending"
        ? "Firewall sync pending. Saved permissions still apply. Retry Sync firewall on the host."
        : result.firewall === "synced" ? "Windows firewall synced." : "Changes saved.";
      const secrets = Object.entries(result.credentials);
      if (secrets.length) {
        status.textContent = message;
        content.replaceChildren(make("h3", "New credentials"),
          make("p", "Save these passwords now. They are shown only once."));
        for (const [name, password] of secrets) {
          const input = make("input");
          input.readOnly = true;
          input.autocomplete = "off";
          input.value = password;
          input.onclick = () => input.select();
          const label = make("label", name);
          label.append(input);
          content.append(label);
        }
        content.append(button("Done", () => load(message), "primary"));
      } else await load(message);
    } catch (error) {
      status.textContent = error.message + " Reload to check the latest permissions.";
    } finally { lock(false); }
  }

  function field(parent, title, hint, limit) {
    const label = make("label", title);
    const input = make("input");
    input.placeholder = hint;
    input.maxLength = limit;
    input.autocomplete = "off";
    label.append(input);
    parent.append(label);
    return input;
  }
  function toggles(flags, keys, dirty) {
    const group = row();
    for (const key of keys) {
      const label = make("label", "", "device-toggle");
      const check = make("input");
      check.type = "checkbox";
      check.checked = flags[key];
      check.onchange = () => {
        flags[key] = check.checked;
        dirty();
      };
      label.append(check, key === "Dashboard" ? "Allow access" : key);
      group.append(label);
    }
    return group;
  }
  function add(email) {
    status.textContent = "";
    content.replaceChildren(row(make("h3", email ? "Add approved email" : "Add device"), button("Back", list)));
    const label = field(content, email ? "Person" : "Device name", email ? "Full name" : "Office laptop", 32);
    const id = field(content, email ? "Identity provider email" : "Device IPv4 address",
      email ? "name@example.org" : "Public or local IPv4", email ? 254 : 15);
    if (!email) content.append(make("p", "For website login, open Accounts → Website access after creating the login and enter the public IP. Only hotspot devices sync to Windows Firewall."));
    const flags = {Dashboard:true, Admin:false, Employee:false, "Student/Researcher":true};
    content.append(toggles(flags, roles, () => {}),
      make("p", "Creates one login per selected role. Admins can manage access and delete documents."));
    if (email) content.append(make("p", "Email access requires the separately configured identity gateway. This does not publish the dashboard."));
    content.append(button("Create logins", () => change("add",
      {label:label.value.trim(), ip:id.value.trim().toLowerCase(), flags},
      flags.Admin ? "Grant full administrator access?" : ""), "primary"));
    label.focus();
  }

  function accounts(ip) {
    const device = devices[ip];
    status.textContent = "";
    content.replaceChildren(row(make("h3", device.label), button("Back", list)), make("p", ip));
    if (device.legacy) content.append(make("p", "The Admin checkbox also controls the host administrator login here."));
    for (const [name, role] of Object.entries(device.accounts)) {
      const line = row(make("strong", name), make("span", role),
        button("Reset password", () => change("reset", {ip,name}, "Reset password and sign out " + name + "?")),
        button("Delete", () => change("remove", {ip,name}, "Delete " + name + " and its access grants?"), "danger"));
      line.classList.add("device-card");
      if (location.origin === "http://127.0.0.1:8000") {
        line.append(button("Website access", async () => {
          try {
            const grants = await api("/access/website");
            const active = Object.hasOwn(grants, name);
            const input = prompt(
              name + " (" + role + ")\n" +
              "Enter ANY for any IP, OFF to revoke, or comma-separated IPs/CIDRs.",
              active ? grants[name].join(", ") || "ANY" : "OFF");
            if (input === null) return;
            const rule = input.trim();
            const enabled = rule !== "OFF";
            const networks = enabled && rule !== "ANY" ? rule.split(",").map(s => s.trim()) : [];
            if (!confirm("Apply website access for " + name + " (" + role + ") — " + rule +
                         "? Existing website sessions will end.")) return;
            await api("/access/website", {method:"POST", headers:{"Content-Type":"application/json"},
              body:JSON.stringify({name, enabled, networks})});
            status.textContent = "Website access updated.";
          } catch (e) { status.textContent = e.message; }
        }));
      }
      content.append(line);
    }
    content.append(make("h3", "Create account"));
    const name = field(content, "Username", "3–40 characters", 40);
    const select = make("select");
    select.setAttribute("aria-label", "Account role");
    roles.forEach(r => select.add(new Option(r,r)));
    select.value = roles[2];
    content.append(row(select, button("Generate login", () => change("create",
      {ip, name:name.value.trim(), role:select.value}, select.value === "Admin" ? "Create an administrator?" : ""), "primary")),
      make("p", "Enable the matching role on the access card to allow sign-in."));
  }

  function list() {
    const pending = {};
    const cards = make("div");
    const pages = row();
    const filter = make("input");
    filter.type = "search";
    filter.placeholder = "Find a name, IP or email";
    filter.setAttribute("aria-label", "Find a device");
    filter.value = query;
    const save = button("Save changes", () => {
      const changes = Object.fromEntries(Object.entries(pending).filter(([ip,flags]) =>
        roles.concat("Dashboard").some(k => devices[ip].flags[k] !== flags[k])));
      const lines = Object.entries(changes).flatMap(([ip,flags]) => Object.keys(flags)
        .filter(k => flags[k] !== devices[ip].flags[k]).map(k => ip + " · " + k + (flags[k] ? " on" : " off")));
      change("permissions", {changes}, "Apply these changes?\n" + lines.join("\n"));
    }, "primary");
    save.disabled = true;
    function clean(fn) {
      if (save.disabled || confirm("Discard unsaved checkbox changes?")) fn();
    }
    function draw() {
      cards.replaceChildren();
      const entries = Object.entries(devices).filter(([ip,d]) =>
        (ip + " " + d.label).toLowerCase().includes(query.toLowerCase()));
      const total = Math.max(1, Math.ceil(entries.length / 4));
      page = Math.max(0, Math.min(page,total-1));
      if (!entries.length) cards.append(make("p","No matching entries."));
      for (const [ip,d] of entries.slice(page*4,page*4+4)) {
        const flags = pending[ip] ??= {...d.flags};
        const card = make("div","","device-card");
        const title = make("div");
        title.append(make("strong", d.label), make("p",ip));
        const master = toggles(flags, ["Dashboard"], dirty);
        const checks = toggles(flags, roles, dirty);
        const count = Object.keys(d.accounts).length;
        function dirty() {
          checks.querySelectorAll("input").forEach(el => el.disabled = !flags.Dashboard);
          card.classList.toggle("paused", !flags.Dashboard);
          save.disabled = !Object.entries(pending).some(([id,f]) =>
            Object.keys(f).some(k => f[k] !== devices[id].flags[k]));
        }
        card.append(row(title,master), checks, row(
          button("Accounts (" + count + ")", () => clean(() => accounts(ip))),
          button(isEmail(ip) ? "Delete email" : "Delete device", () => clean(() => change("delete", {ip},
            "Delete " + ip + " and its " + count + " accounts, sessions and grants? Documents will be kept.")), "danger")));
        dirty();
        cards.append(card);
      }
      const prev = button("Back", () => { page--; draw(); });
      const next = button("Next", () => { page++; draw(); });
      prev.disabled = !page;
      next.disabled = page+1 === total;
      pages.replaceChildren(prev,make("span", (page+1)+" / "+total),next);
      pages.hidden = total === 1;
    }
    filter.oninput = () => { query = filter.value; page = 0; draw(); };
    content.replaceChildren(row(button("+ Add device", () => clean(() => add(false)), "primary"),
      button("+ Add email", () => clean(() => add(true))),
      button("Sync firewall", () => clean(() => change("sync", {}, "Apply the saved hotspot list to Windows Firewall?")))),
      filter, cards, pages, make("p", "Turn off Allow access and save to sign out all accounts on that device."),
      row(button("Reload", () => clean(() => load())), save));
    draw();
  }
  if (location.hash === "#devices") open();
}
