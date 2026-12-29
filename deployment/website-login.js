"use strict";
const form = document.querySelector("#login");
form.onsubmit = async event => {
  event.preventDefault();
  const submit = form.querySelector("button");
  submit.disabled = true;
  try {
    const response = await fetch("/access/login", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(Object.fromEntries(new FormData(form)))
    });
    if (response.ok) location.replace(location.hash === "#requests" ? "/ui/#requests" : "/ui/");
    else form.querySelector("p").textContent = response.status === 429
      ? "Too many attempts. Wait five minutes and try again."
      : "Check your username, password and workspace role, or contact your administrator.";
  } catch {
    form.querySelector("p").textContent = "Cannot reach the login service.";
  } finally {
    submit.disabled = false;
  }
};
