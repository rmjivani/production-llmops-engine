"use strict";

const byId = (id) => document.getElementById(id);
const sessionId = crypto.randomUUID();
const money = (amount) => "$" + amount.toFixed(6);
const timing = (ms) => ms >= 1000 ? (ms / 1000).toFixed(2) + " s" : ms.toFixed(2) + " ms";

function headers() {
  const token = byId("token").value.trim();
  return token ? { Authorization: "Bearer " + token } : {};
}

async function refresh() {
  const [health, metrics] = await Promise.allSettled([
    fetch("/health", { cache: "no-store" }),
    fetch("/metrics", { headers: headers(), cache: "no-store" }),
  ]);
  const state = byId("service-state");
  const ready = health.status === "fulfilled" && health.value.ok;
  state.textContent = ready ? "Services ready" : "Services degraded";
  state.classList.toggle("ready", ready);
  if (metrics.status !== "fulfilled") return;
  if (metrics.value.status === 401) byId("access").hidden = false;
  if (!metrics.value.ok) return;
  const info = await metrics.value.json();
  byId("total").textContent = info.total_queries.toLocaleString();
  byId("hit-rate").textContent = (info.cache_hit_rate * 100).toFixed(1) + "%";
  byId("saved-time").textContent = timing(info.estimated_latency_saved_ms);
  byId("saved-cost").textContent = money(info.estimated_cost_saved_usd);
}

function addMessage(role, text) {
  byId("chat-empty").hidden = true;
  const article = document.createElement("article");
  article.classList.add("message", role === "You" ? "user" : "assistant");
  const label = document.createElement("strong");
  label.textContent = role;
  const content = document.createElement("p");
  content.textContent = text;
  article.append(label, content);
  byId("conversation").append(article);
  article.scrollIntoView({ block: "nearest" });
}

function renderExecution(result) {
  const badge = byId("badge");
  badge.textContent = "CACHE " + result.cache_status;
  badge.dataset.status = result.cache_status;
  byId("similarity").textContent = result.similarity === null ? "—" : result.similarity.toFixed(5);
  byId("latency").textContent = timing(result.latency_ms);
  byId("tokens").textContent = result.prompt_tokens + " / " + result.completion_tokens;
  byId("cost").textContent = money(result.estimated_generation_cost_usd);
  byId("saved-tokens").textContent = result.tokens_saved;
  byId("request-saved-cost").textContent = money(result.estimated_cost_saved_usd);
  byId("trace-id").textContent = result.trace_id || "";
  byId("trace-id").hidden = !result.trace_id;
  const link = byId("trace-link");
  link.hidden = true;
  link.removeAttribute("href");
  if (result.trace_url) {
    const target = new URL(result.trace_url);
    if (target.protocol === "https:") {
      link.href = target.href;
      link.hidden = false;
    }
  }

  const list = byId("waterfall");
  list.replaceChildren();
  byId("waterfall-empty").hidden = result.spans.length > 0;
  const total = Math.max(0.001, ...result.spans.map(({ start_ms, duration_ms }) => start_ms + duration_ms));
  const depths = new Map();
  for (const span of result.spans) {
    const depth = (depths.get(span.parent_span_id) ?? -1) + 1;
    depths.set(span.span_id, depth);
    const row = document.createElement("li");
    const name = document.createElement("span");
    name.className = "span-name";
    name.style.paddingInlineStart = (depth * 12) + "px";
    name.textContent = span.name;
    const duration = document.createElement("span");
    duration.textContent = timing(span.duration_ms);
    const track = document.createElement("div");
    track.className = "track";
    const bar = document.createElement("div");
    bar.className = "bar";
    bar.dataset.status = span.status;
    bar.style.left = (span.start_ms / total * 100) + "%";
    bar.style.width = (span.duration_ms / total * 100) + "%";
    track.append(bar);
    row.append(name, duration, track);
    list.append(row);
  }
}

function showError(message) {
  const error = byId("app-error");
  error.textContent = message;
  error.hidden = !message;
}

byId("chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const field = byId("question");
  const message = field.value.trim();
  if (!message) return;
  const send = byId("send");
  if (send.disabled) return;
  send.disabled = true;
  send.textContent = "Working…";
  showError("");
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...headers() },
      body: JSON.stringify({ message, session_id: sessionId, force_refresh: byId("bypass").checked }),
      signal: AbortSignal.timeout(70000),
    });
    if (response.status === 401) byId("access").hidden = false;
    const result = await response.json();
    if (!response.ok) {
      showError(typeof result.detail === "string" ? result.detail : "Request failed. Try again.");
      return;
    }
    addMessage("You", message);
    addMessage("OpsPulse", result.response);
    renderExecution(result);
    field.value = "";
    await refresh();
  } catch {
    showError("The service could not be reached. Try again.");
  } finally {
    send.disabled = false;
    send.textContent = "Send ↗";
    field.focus();
  }
});

document.querySelectorAll("[data-message]").forEach((button) => {
  button.addEventListener("click", () => {
    byId("question").value = button.dataset.message;
    byId("question").focus();
  });
});
byId("token").addEventListener("change", () => { refresh().catch(() => {}); });
refresh().catch(() => {});
