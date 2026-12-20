const form = document.getElementById("inquiry-form");
const nameField = document.getElementById("name");
const emailField = document.getElementById("email");
const phoneField = document.getElementById("phone");
const messageField = document.getElementById("message");
const resultBox = document.getElementById("submit-result");

const SAMPLES = {
  sales: ["Rohan Mehta", "rohan@example.com", "", "Hi, we are a 40-person company and want pricing for your premium plan with annual billing. Can someone send a quote and book a demo?"],
  support: ["Ananya Iyer", "ananya@example.com", "", "URGENT: our whole team cannot log in since this morning, the dashboard shows a 500 error. Customers are affected, please help immediately!"],
  billing: ["Karan Patel", "", "+91 98765 43210", "I was charged twice for my subscription this month. Please refund the duplicate payment of 1,499 rupees."],
  appointment: ["Meera Joshi", "meera@example.com", "", "I would like to schedule a consultation call next Tuesday afternoon. Do you have any slots available?"],
  spam: ["Win Prize", "promo@example.com", "", "CONGRATULATIONS!!! You have been selected to win a free iPhone. Click this link now and send your bank details to claim."],
};

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[c]);

const CATEGORY_CLASS = {
  Sales: "badge-category-sales", Support: "badge-category-support",
  Appointment: "badge-category-appointment", Billing: "badge-category-billing",
  Spam: "badge-category-spam", "Needs Manual Review": "badge-category-manual",
};
const URGENCY_CLASS = { High: "badge-urgency-high", Medium: "badge-urgency-medium", Low: "badge-urgency-low" };

messageField.addEventListener("input", () => {
  document.getElementById("message-count").textContent = `${messageField.value.length} / 5000`;
});

document.getElementById("sample-chips").addEventListener("click", (event) => {
  const chip = event.target.closest("[data-sample]");
  if (!chip) return;
  const [name, email, phone, message] = SAMPLES[chip.dataset.sample];
  nameField.value = name;
  emailField.value = email;
  phoneField.value = phone;
  messageField.value = message;
  messageField.dispatchEvent(new Event("input"));
  form.classList.remove("was-validated");
  validateFormFields();
});

function validateFormFields() {
  const name = nameField.value.trim();
  const validNameCharacters = /^[\p{L}\p{M}]+(?:[ '\-.][\p{L}\p{M}]+)*\.?$/u.test(name);
  nameField.setCustomValidity(
    name.length < 2 || name.length > 120 || !validNameCharacters
      ? "Enter a name using letters, spaces, apostrophes, or hyphens."
      : "",
  );

  const email = emailField.value.trim();
  const phone = phoneField.value.trim();
  const digits = [...phone].filter((character) => /\d/.test(character)).length;
  const validPhone = /^[+\d().\s-]+$/.test(phone)
    && digits >= 7
    && digits <= 15
    && (phone.match(/\+/g) || []).length <= 1
    && (!phone.includes("+") || phone.startsWith("+"));
  const missingContact = !email && !phone;
  emailField.setCustomValidity(missingContact ? "Enter an email address or phone number." : "");
  phoneField.setCustomValidity(
    missingContact
      ? "Enter an email address or phone number."
      : phone && !validPhone
        ? "Enter a valid phone number with 7–15 digits."
        : "",
  );
}

[nameField, emailField, phoneField].forEach((field) => {
  field.addEventListener("input", validateFormFields);
  field.addEventListener("blur", validateFormFields);
});

function renderTriage(item) {
  const manual = item.category === "Needs Manual Review";
  return `<div class="triage-result ${manual ? "is-fallback" : ""}">
    <div class="triage-head">
      <span class="triage-check">✓</span>
      <div><strong>Message received — thank you!</strong>
      <small>${manual ? "AI was unavailable, so our team will review it manually." : "Here is how our AI triaged your inquiry."}</small></div>
    </div>
    <div class="triage-badges">
      <span class="badge-soft ${CATEGORY_CLASS[item.category] || "badge-category-support"}">${esc(item.category)}</span>
      <span class="badge-soft ${URGENCY_CLASS[item.urgency] || "badge-urgency-medium"}">${esc(item.urgency)} urgency</span>
    </div>
    <div class="triage-label">Summary</div><p>${esc(item.summary)}</p>
    <div class="triage-label">Suggested reply</div><p class="mb-3">${esc(item.suggested_reply)}</p>
    <a class="btn btn-sm btn-outline-primary" href="/dashboard">View in dashboard →</a>
  </div>`;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  validateFormFields();
  form.classList.add("was-validated");

  const inquiry = Object.fromEntries(new FormData(form).entries());
  if (!form.checkValidity()) return;

  const button = document.getElementById("submit-button");
  button.disabled = true;
  button.querySelector(".spinner-border").classList.remove("d-none");
  button.querySelector(".submit-arrow").classList.add("d-none");
  button.querySelector(".button-label").textContent = "AI is triaging…";
  resultBox.replaceChildren();
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 45000);
    const response = await fetch("/api/inquiries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(inquiry),
      signal: controller.signal,
    });
    clearTimeout(timer);
    let body = {};
    try { body = await response.json(); } catch { /* non-JSON error page */ }
    if (!response.ok || !body.data) throw new Error(body.error || "Your inquiry could not be submitted. Please try again.");
    resultBox.innerHTML = renderTriage(body.data);
    form.reset();
    document.getElementById("message-count").textContent = "0 / 5000";
    form.classList.remove("was-validated");
    resultBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (error) {
    const notice = document.createElement("div");
    notice.className = "alert alert-danger";
    notice.textContent = error.name === "AbortError"
      ? "The server took too long to respond. Please try again."
      : error.message || "Unable to connect. Please try again.";
    resultBox.append(notice);
  } finally {
    button.disabled = false;
    button.querySelector(".spinner-border").classList.add("d-none");
    button.querySelector(".submit-arrow").classList.remove("d-none");
    button.querySelector(".button-label").textContent = "Send your message";
  }
});
