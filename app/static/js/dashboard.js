const rows = document.getElementById("inquiry-rows");
let inquiries = [];
const expanded = new Set();
const STATUSES = ["New", "Reviewed", "Resolved"];

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[c]);

const STATUS_CLASS = { New: "badge-status-new", Reviewed: "badge-status-reviewed", Resolved: "badge-status-resolved" };
const URGENCY_CLASS = { High: "badge-urgency-high", Medium: "badge-urgency-medium", Low: "badge-urgency-low" };
const CATEGORY_CLASS = {
  Sales: "badge-category-sales", Support: "badge-category-support",
  Appointment: "badge-category-appointment", Billing: "badge-category-billing",
  Spam: "badge-category-spam", "Needs Manual Review": "badge-category-manual",
};

function dateLabel(value) {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "—";
  return date.toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function showToast(message, type = "success") {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = `app-toast ${type}`;
  toast.setAttribute("role", "status");
  toast.textContent = message;
  container.append(toast);
  window.setTimeout(() => toast.remove(), 4000);
}

function updateCounts() {
  document.getElementById("total-count").textContent = inquiries.length;
  for (const status of STATUSES) {
    document.getElementById(`${status.toLowerCase()}-count`).textContent =
      inquiries.filter((item) => item.status === status).length;
  }
}

function currentFilters() {
  return {
    search: document.getElementById("search-filter").value.trim().toLowerCase(),
    category: document.getElementById("category-filter").value,
    urgency: document.getElementById("urgency-filter").value,
    status: document.getElementById("status-filter").value,
  };
}

function filteredInquiries() {
  const f = currentFilters();
  return inquiries.filter((item) => {
    const haystack = [item.name, item.email, item.phone, item.message, item.summary].join(" ").toLowerCase();
    return (!f.search || haystack.includes(f.search))
      && (!f.category || item.category === f.category)
      && (!f.urgency || item.urgency === f.urgency)
      && (!f.status || item.status === f.status);
  });
}

function highlightMetrics() {
  const status = document.getElementById("status-filter").value;
  document.querySelectorAll(".metric-card").forEach((card) => {
    card.classList.toggle("active", card.dataset.filter === status);
  });
}

function rowHtml(item) {
  const open = expanded.has(item.id);
  const contact = [item.email, item.phone].filter(Boolean).map(esc).join("<br>") || "—";
  const buttons = STATUSES.map((status) =>
    `<button type="button" class="seg-btn seg-${status.toLowerCase()} ${status === item.status ? "on" : ""}"
      data-action="status" data-status="${status}" data-id="${esc(item.id)}"
      aria-pressed="${status === item.status}">${status}</button>`).join("");
  return `<tr class="inquiry-row ${open ? "is-open" : ""}" data-id="${esc(item.id)}">
    <td data-label="Customer">
      <div class="customer-name">${esc(item.name)}</div>
      <div class="customer-contact">${contact}</div>
      <div class="customer-date">${esc(dateLabel(item.created_at))}</div>
    </td>
    <td data-label="Inquiry" class="expand-cell" data-action="expand">
      <div class="clamp">${esc(item.message)}</div>
      <div class="summary-line"><span>Summary</span> ${esc(item.summary)}</div>
    </td>
    <td data-label="AI triage">
      <span class="badge-soft ${CATEGORY_CLASS[item.category] || "badge-category-support"}">${esc(item.category)}</span>
      <div class="mt-2"><span class="badge-soft ${URGENCY_CLASS[item.urgency] || "badge-urgency-medium"}"><i class="dot"></i>${esc(item.urgency)}</span></div>
    </td>
    <td data-label="Suggested reply" class="expand-cell" data-action="expand">
      <div class="clamp reply-text">${esc(item.suggested_reply)}</div>
      <button type="button" class="copy-btn" data-action="copy" data-id="${esc(item.id)}">⧉ Copy reply</button>
    </td>
    <td data-label="Status">
      <span class="badge-soft ${STATUS_CLASS[item.status] || "badge-status-new"} mb-2 d-inline-block">${esc(item.status)}</span>
      <div class="seg-group" role="group" aria-label="Update status">${buttons}</div>
    </td>
  </tr>`;
}

function render() {
  const visible = filteredInquiries();
  document.getElementById("results-label").textContent = `${visible.length} of ${inquiries.length} inquiries`;
  highlightMetrics();
  if (!visible.length) {
    const f = currentFilters();
    const hasFilters = f.search || f.category || f.urgency || f.status;
    rows.innerHTML = `<tr><td colspan="5"><div class="empty-state"><span class="empty-state-icon" aria-hidden="true">${hasFilters ? "⌕" : "✓"}</span><strong>${hasFilters ? "No matching inquiries" : "Your inbox is clear"}</strong><span>${hasFilters ? "Try adjusting your search or filters." : "New customer messages will appear here."}</span></div></td></tr>`;
    return;
  }
  rows.innerHTML = visible.map(rowHtml).join("");
}

async function loadInquiries({ silent = false } = {}) {
  const button = document.getElementById("refresh-button");
  if (!silent) {
    button.disabled = true;
    button.querySelector(".spinner-border").classList.remove("d-none");
  }
  try {
    const response = await fetch("/api/inquiries");
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || "Unable to load inquiries.");
    inquiries = body.data;
    updateCounts();
    render();
    document.getElementById("last-updated").textContent =
      `Updated ${new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
  } catch (error) {
    if (silent && inquiries.length) return; // keep showing last good data
    rows.innerHTML = `<tr><td colspan="5"><div class="empty-state empty-state-error"><span class="empty-state-icon" aria-hidden="true">!</span><strong>We couldn’t load the inbox</strong><span>${esc(error.message || "Please try again in a moment.")}</span><button class="btn btn-sm btn-outline-primary mt-2" data-action="retry">Try again</button></div></td></tr>`;
    document.getElementById("results-label").textContent = "Inbox unavailable";
    showToast("Unable to load inquiries. Please try again.", "error");
  } finally {
    button.disabled = false;
    button.querySelector(".spinner-border").classList.add("d-none");
  }
}

async function setStatus(id, status) {
  const item = inquiries.find((entry) => entry.id === id);
  if (!item || item.status === status) return;
  try {
    const response = await fetch(`/api/inquiries/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || "Status could not be updated.");
    inquiries = inquiries.map((entry) => (entry.id === id ? body.data : entry));
    updateCounts();
    render();
    showToast(`Marked as ${body.data.status}.`);
  } catch (error) {
    showToast(error.message || "Status could not be updated.", "error");
  }
}

document.getElementById("search-filter").addEventListener("input", render);
document.querySelectorAll("#category-filter, #urgency-filter, #status-filter")
  .forEach((control) => control.addEventListener("change", render));
document.getElementById("refresh-button").addEventListener("click", () => loadInquiries());

function applyMetricFilter(card) {
  document.getElementById("status-filter").value = card.dataset.filter;
  render();
}
document.querySelectorAll(".metric-card").forEach((card) => {
  card.addEventListener("click", () => applyMetricFilter(card));
  card.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); applyMetricFilter(card); }
  });
});

rows.addEventListener("click", async (event) => {
  if (event.target.closest('[data-action="retry"]')) { loadInquiries(); return; }

  const statusBtn = event.target.closest('[data-action="status"]');
  if (statusBtn) { setStatus(statusBtn.dataset.id, statusBtn.dataset.status); return; }

  const copyBtn = event.target.closest('[data-action="copy"]');
  if (copyBtn) {
    const item = inquiries.find((entry) => entry.id === copyBtn.dataset.id);
    try {
      await navigator.clipboard.writeText(item.suggested_reply);
      showToast("Suggested reply copied.");
    } catch {
      showToast("Copy is not available in this browser.", "error");
    }
    return;
  }

  const cell = event.target.closest('[data-action="expand"]');
  if (cell) {
    const id = cell.closest("tr").dataset.id;
    if (expanded.has(id)) expanded.delete(id); else expanded.add(id);
    cell.closest("tr").classList.toggle("is-open");
  }
});

loadInquiries();
setInterval(() => { if (!document.hidden) loadInquiries({ silent: true }); }, 20000);
