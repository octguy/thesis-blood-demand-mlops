// The login form of the public address (infra/ecs/web/login.js answers it). The password goes in a header because the
// program at the edge cannot read a body.
"use strict";

const form = document.querySelector("form"), error = document.querySelector(".error"), button = form.querySelector("button");

// Only a path of this site: "//other.example" and "https:..." would lead away from it.
function next() {
  const wanted = new URLSearchParams(location.search).get("next") || "/";
  return /^\/[\w/-]*$/.test(wanted) && !wanted.includes("//") ? wanted : "/";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  error.textContent = "";
  button.disabled = true;
  const pair = new TextEncoder().encode(`${form.elements.name.value.trim().toLowerCase()}:${form.elements.password.value}`);
  try {
    const answer = await fetch("/bar/login", { method: "POST", headers: { Authorization: `Basic ${btoa(String.fromCharCode(...pair))}` } });
    if (answer.ok) return location.replace(next());
    error.textContent = answer.status === 401 ? "Sai tên hoặc mật khẩu." : "Chưa đăng nhập được. Thử lại sau.";
  } catch {
    error.textContent = "Không có kết nối. Thử lại sau.";
  }
  button.disabled = false;
});
