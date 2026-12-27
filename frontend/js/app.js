const configuredBase = window.CREDIT_SCORING_CONFIG?.API_BASE_URL || "";
const localFrontend = ["5500", "8081", "5173"].includes(window.location.port) || window.location.protocol === "file:";
const API = configuredBase || (localFrontend ? "http://localhost:8000" : "");

const form = document.querySelector("#scoring-form");
const predictButton = document.querySelector("#predict-button");
const emptyState = document.querySelector("#result-empty");
const loadingState = document.querySelector("#result-loading");
const resultContent = document.querySelector("#result-content");
const errorBox = document.querySelector("#result-error");
const defaults = Object.fromEntries(new FormData(form).entries());

const presets = {
  low: {age: 42, monthly_income: 180000, employment_years: 15, credit_amount: 400000, credit_term_months: 24, debt_to_income: 0.12, open_credit_accounts: 1, late_payments_12m: 0, credit_history_years: 18, savings_balance: 900000, dependents: 1, housing_owned: 1},
  high: {age: 24, monthly_income: 42000, employment_years: 1, credit_amount: 1800000, credit_term_months: 72, debt_to_income: 0.92, open_credit_accounts: 9, late_payments_12m: 6, credit_history_years: 2, savings_balance: 5000, dependents: 3, housing_owned: 0}
};

function fillForm(values) {
  Object.entries(values).forEach(([name, value]) => {
    if (form.elements[name]) form.elements[name].value = value;
  });
  showEmpty();
}

function showEmpty() {
  emptyState.hidden = false;
  loadingState.hidden = true;
  resultContent.hidden = true;
  errorBox.hidden = true;
}

async function fetchJson(path, options = {}) {
  const response = await fetch(`${API}${path}`, {headers: {"Content-Type": "application/json"}, ...options});
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(payload.detail)
      ? payload.detail.map(item => item.msg).join("; ")
      : payload.detail || `HTTP ${response.status}`;
    throw new Error(detail);
  }
  return payload;
}

function setServiceStatus(online, text) {
  const dot = document.querySelector("#nav-status-dot");
  dot.classList.toggle("online", online);
  dot.classList.toggle("offline", !online);
  document.querySelector("#nav-status").textContent = text;
}

async function loadStatus() {
  try {
    const [health, model, drift] = await Promise.all([
      fetchJson("/health/ready"),
      fetchJson("/api/v1/models"),
      fetchJson("/api/v1/drift/status")
    ]);
    setServiceStatus(true, "API доступен");
    document.querySelector("#api-health").textContent = health.status === "ok" ? "READY" : "NOT READY";
    document.querySelector("#active-model").textContent = model.version;
    document.querySelector("#active-auc").textContent = `ROC AUC: ${model.metrics.onnx.roc_auc.toFixed(4)} · ${model.format}`;
    document.querySelector("#canary-percent").textContent = `${model.canary_percent}%`;
    document.querySelector("#drift-share").textContent = drift.status === "computed" ? `${(drift.drifted_features_share * 100).toFixed(1)}%` : "N/A";
    document.querySelector("#drift-status").textContent = drift.status === "computed"
      ? `${drift.retraining_recommended ? "Требуется переобучение" : "Контур в норме"} · ROC AUC ${drift.current_roc_auc.toFixed(4)}`
      : "Отчет еще не вычислен";
  } catch (error) {
    setServiceStatus(false, "API недоступен");
    document.querySelector("#api-health").textContent = "OFFLINE";
    document.querySelector("#drift-status").textContent = "Запустите backend и обновите страницу";
  }
}

function renderResult(result) {
  const probability = result.default_probability * 100;
  const decisions = {approve: "Одобрить", manual_review: "Ручная проверка", reject: "Отклонить"};
  const risks = {low: "Низкий риск", medium: "Средний риск", high: "Высокий риск"};
  document.querySelector("#probability").textContent = probability.toFixed(1);
  document.querySelector("#risk-fill").style.width = `${Math.min(100, probability)}%`;
  document.querySelector("#risk-fill").style.background = result.risk_band === "high" ? "var(--danger)" : result.risk_band === "medium" ? "var(--warning)" : "var(--mint)";
  document.querySelector("#decision-badge").textContent = decisions[result.decision];
  document.querySelector("#risk-label").textContent = risks[result.risk_band];
  document.querySelector("#result-variant").textContent = result.variant.toUpperCase();
  document.querySelector("#default-score").textContent = `${result.default_score} / 1000`;
  document.querySelector("#model-version").textContent = result.model_version;
  document.querySelector("#inference-time").textContent = result.cached ? "Redis cache" : `${result.inference_ms.toFixed(3)} мс`;
  document.querySelector("#request-id").textContent = result.request_id;
  emptyState.hidden = true;
  loadingState.hidden = true;
  errorBox.hidden = true;
  resultContent.hidden = false;
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  errorBox.hidden = true;
  if (!form.reportValidity()) return;
  const payload = Object.fromEntries(Object.entries(Object.fromEntries(new FormData(form).entries())).map(([key, value]) => [key, Number(value)]));
  predictButton.disabled = true;
  predictButton.textContent = "Расчет…";
  emptyState.hidden = true;
  resultContent.hidden = true;
  loadingState.hidden = false;
  try {
    const result = await fetchJson("/api/v1/predict", {method: "POST", body: JSON.stringify(payload)});
    renderResult(result);
  } catch (error) {
    loadingState.hidden = true;
    emptyState.hidden = false;
    errorBox.textContent = `Не удалось выполнить скоринг: ${error.message}. Проверьте, что backend запущен на порту 8000.`;
    errorBox.hidden = false;
  } finally {
    predictButton.disabled = false;
    predictButton.innerHTML = "Рассчитать риск <span>→</span>";
  }
});

document.querySelector("#reset-button").addEventListener("click", () => {
  form.reset();
  fillForm(defaults);
});
document.querySelectorAll("[data-preset]").forEach(button => {
  button.addEventListener("click", () => fillForm(presets[button.dataset.preset]));
});
document.querySelector("#api-docs-link").href = `${API || ""}/docs`;

const sections = [...document.querySelectorAll("main section[id]")];
const navLinks = [...document.querySelectorAll(".nav-links a")];
const observer = new IntersectionObserver(entries => {
  const visible = entries.filter(entry => entry.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
  if (visible) navLinks.forEach(link => link.classList.toggle("active", link.hash === `#${visible.target.id}`));
}, {rootMargin: "-15% 0px -60% 0px", threshold: [0, 0.2, 0.5]});
sections.forEach(section => observer.observe(section));

loadStatus();
