const state = {
  herbs: 5,
  ore: 2,
  mushrooms: 2,
  potions: 1,
  coins: 24,
  xp: 76,
  level: 4,
  secondProfession: null,
  completedOrders: [],
  tradeHistory: []
};

const titles = { overview: "Обзор", professions: "Профессии", market: "Обмен" };
const pages = [...document.querySelectorAll(".page")];
const navButtons = [...document.querySelectorAll(".nav-button")];
const toast = document.getElementById("toast");
let toastTimer;

document.getElementById("reset-demo").addEventListener("click", () => {
  if (!window.confirm("Сбросить весь прогресс и вернуть исходное состояние прототипа?")) return;
  try { localStorage.removeItem("craftPathsPrototype"); } catch (_) {}
  window.location.reload();
});

function showToast(message, success = false) {
  toast.textContent = message;
  toast.classList.toggle("success", success);
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

function renderTradeHistory() {
  const list = document.getElementById("trade-history-list");
  const empty = document.getElementById("empty-history");
  if (!list || !empty) return;

  list.replaceChildren();
  state.tradeHistory.forEach(entry => {
    const item = document.createElement("article");
    item.className = "history-entry";

    const title = document.createElement("div");
    title.className = "history-entry-title";
    title.textContent = entry.title;

    const meta = document.createElement("div");
    meta.className = "history-entry-meta";
    const date = new Date(entry.timestamp);
    meta.textContent = `${entry.partner} · ${Number.isNaN(date.getTime()) ? "Дата неизвестна" : date.toLocaleString("ru-RU")}`;

    const result = document.createElement("div");
    result.className = "history-entry-result";
    result.textContent = entry.result;

    item.append(title, meta, result);
    list.append(item);
  });

  empty.hidden = state.tradeHistory.length !== 0;
}

function goTo(view) {
  pages.forEach(page => page.classList.toggle("active", page.id === `view-${view}`));
  navButtons.forEach(button => {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  document.getElementById("crumb-title").textContent = titles[view];
  window.scrollTo({ top: 0, behavior: "smooth" });
}

document.querySelectorAll("[data-view]").forEach(button => {
  button.addEventListener("click", () => goTo(button.dataset.view));
});
document.querySelectorAll("[data-go]").forEach(button => {
  button.addEventListener("click", () => goTo(button.dataset.go));
});

function refreshState() {
  document.querySelectorAll("[data-herbs]").forEach(node => node.textContent = state.herbs);
  document.querySelectorAll("[data-ore]").forEach(node => node.textContent = state.ore);
  document.querySelectorAll("[data-mushrooms]").forEach(node => node.textContent = state.mushrooms);
  document.querySelectorAll("[data-potions]").forEach(node => node.textContent = state.potions);
  document.querySelectorAll("[data-coins]").forEach(node => node.textContent = state.coins);
  document.querySelectorAll("[data-level]").forEach(node => node.textContent = state.level);
  document.querySelectorAll("[data-xp]").forEach(node => node.textContent = state.xp);
  document.querySelectorAll("[data-xp-bar]").forEach(node => node.style.width = `${state.xp}%`);
  document.querySelectorAll("[data-xp-left]").forEach(node => node.textContent = Math.max(0, 100 - state.xp));

  const progress = document.querySelector("[data-xp-progress]");
  if (progress) progress.value = state.xp;
  document.getElementById("dashboard-unlock").textContent = state.level < 5
    ? "На 5 уровне откроется выбор второй профессии. Даже мастер своего дела не обязан справляться один."
    : state.secondProfession
      ? `Ты освоил(а) вторую профессию — ${state.secondProfession}. Теперь поселение может рассчитывать на тебя в двух ремёслах.`
      : "Ты достиг(ла) 5 уровня — выбери вторую профессию на странице «Профессии».";
  const gatherButton = document.getElementById("gather-button");
  gatherButton.disabled = false;
  gatherButton.innerHTML = "Собрать лунницы <span aria-hidden=\"true\">＋</span>";
  const craftButton = document.getElementById("craft-button");
  const hasAlchemy = state.secondProfession === "Алхимик";
  const hasIngredients = state.herbs >= 2 && state.ore >= 1;
  craftButton.disabled = !hasAlchemy || !hasIngredients;
  document.getElementById("recipe-tag").textContent = hasAlchemy ? "ДОСТУПНО" : "РЕЦЕПТ АЛХИМИКА";
  document.getElementById("recipe-tag").className = hasAlchemy ? "tag" : "tag lock";
  document.getElementById("recipe-status").textContent = !hasAlchemy
    ? "Откроется, если выбрать профессию «Алхимик»."
    : hasIngredients
      ? "Все компоненты есть в сумке. Можно создавать предмет."
      : "Для рецепта не хватает ресурсов. Получи их через сбор или обмен.";

  document.querySelectorAll(".profession-card:not(.selected)").forEach(card => {
    const profession = card.querySelector("h2").textContent;
    const isUnlocked = state.level >= 5;
    const isChosen = state.secondProfession === profession;
    card.classList.toggle("locked", !isUnlocked);
    card.classList.toggle("chosen", isChosen);
    const tag = card.querySelector(".tag");
    tag.className = isUnlocked ? "tag" : "tag lock";
    tag.textContent = isChosen ? "ТВОЙ ВТОРОЙ ПУТЬ" : isUnlocked ? "ДОСТУПНА" : "ОТКРОЕТСЯ НА 5 УР.";
    card.querySelector(".lock-copy").textContent = isChosen
      ? "Ты можешь изучать оба ремесла и помогать поселению разными способами."
      : isUnlocked
        ? state.secondProfession ? "В прототипе можно освоить одну дополнительную профессию." : "Профессия открыта. Выбери её, если хочешь освоить новое ремесло."
        : `Ещё ${Math.max(0, 100 - state.xp)} опыта до выбора второй профессии.`;
    const button = card.querySelector("button");
    button.disabled = !isUnlocked || isChosen || Boolean(state.secondProfession);
    button.className = isUnlocked && !state.secondProfession ? "button" : "button secondary";
    button.textContent = isChosen ? "Уже выбрана" : isUnlocked ? state.secondProfession ? "Слот использован" : "Выбрать профессию" : "Пока недоступно";
    button.onclick = () => {
      if (!isUnlocked || state.secondProfession) return;
      state.secondProfession = profession;
      refreshState();
      showToast(`${profession} добавлена к твоим ремёслам.`, true);
    };
  });

  if (state.level >= 5) {
    document.querySelectorAll(".level-callout strong").forEach(node => node.textContent = state.secondProfession ? "Новый путь открыт" : "Выбери дополнительную профессию");
    document.querySelectorAll(".level-callout p").forEach(node => node.textContent = state.secondProfession
      ? `Ты освоил(а) профессию «${state.secondProfession}». Новые ремёсла открывают новые способы помогать соседям.`
      : "Ты достиг(ла) 5 уровня. Теперь можно выбрать вторую профессию.");
  }

  renderTradeHistory();
  try { localStorage.setItem("craftPathsPrototype", JSON.stringify(state)); } catch (_) {}
}

try {
  const saved = JSON.parse(localStorage.getItem("craftPathsPrototype"));
  if (saved && Number.isFinite(saved.herbs) && Number.isFinite(saved.xp)) Object.assign(state, saved);
  if (!Array.isArray(state.completedOrders)) state.completedOrders = [];
  if (!Array.isArray(state.tradeHistory)) state.tradeHistory = [];
} catch (_) {}
refreshState();

function completeLeYaRequestOnDashboard() {
  const dashboardRequest = document.getElementById("leya-herb-request");
  if (!dashboardRequest) return;
  dashboardRequest.innerHTML = '<div class="request-person"><div class="person-avatar" aria-hidden="true">🧙🏻‍♀️</div><div><div class="request-title">Заказ Леи выполнен</div><div class="request-caption">Спасибо за помощь поселению!</div></div></div><span class="tag">ГОТОВО</span>';
  document.getElementById("dashboard-leya-order")?.remove();
}

state.completedOrders.forEach(orderId => {
  const card = document.querySelector(`[data-order-id="${orderId}"]`);
  card?.remove();
  if (orderId === "leya-herbs") completeLeYaRequestOnDashboard();
});

document.getElementById("gather-button").addEventListener("click", () => {
  state.herbs += 1;
  if (state.level < 5) {
    state.xp += 24;
    if (state.xp >= 100) {
      state.level = 5;
      state.xp = 0;
      showToast("Новый уровень! Выбери дополнительную профессию.", true);
    } else {
      showToast("Ты собрал(а) лунницу. +24 опыта травника.", true);
    }
  } else {
    showToast("Ты собрал(а) лунницу.", true);
  }
  refreshState();
});

document.getElementById("craft-button").addEventListener("click", () => {
  if (state.secondProfession !== "Алхимик") return;
  if (state.herbs < 2 || state.ore < 1) return showToast("Не хватает компонентов для зелья.");
  state.herbs -= 2;
  state.ore -= 1;
  state.potions += 1;
  refreshState();
  showToast("Малое зелье создано. Его можно предложить соседям.", true);
});

function fulfillOrder(button) {
  const kind = button.dataset.kind;
  const amount = Number(button.dataset.amount);
  const reward = Number(button.dataset.reward);
  if (kind === "herbs" && state.herbs < amount) return showToast("Не хватает лунниц для этого заказа.");
  if (kind === "ore" && state.ore < amount) return showToast("Не хватает руды для этого заказа.");
  if (kind === "mushrooms" && state.mushrooms < amount) return showToast("Не хватает лесных грибов для обмена.");

  if (kind === "herbs") state.herbs -= amount;
  if (kind === "ore") state.ore -= amount;
  if (kind === "mushrooms") {
    state.mushrooms -= amount;
    state.potions += 1;
  }
  state.coins += reward;
  const card = button.closest(".order-card");
  const orderId = card.dataset.orderId;
  const entryTitle = card.querySelector(".order-title")?.textContent.trim() || "Завершённая сделка";
  const entryPartner = card.querySelector(".order-meta")?.textContent.trim() || "Сосед по поселению";
  state.tradeHistory.unshift({
    title: entryTitle,
    partner: entryPartner,
    result: reward ? `Получено монет: ${reward}` : "Обмен завершён",
    timestamp: new Date().toISOString()
  });
  state.tradeHistory = state.tradeHistory.slice(0, 20);
  if (orderId && !state.completedOrders.includes(orderId)) {
    state.completedOrders.push(orderId);
  }
  if (card.dataset.orderId === "leya-herbs") {
    completeLeYaRequestOnDashboard();
  }
  card.remove();
  refreshState();
  showToast(reward ? `Заказ выполнен. Получено ${reward} монет.` : "Обмен завершён. Спасибо за сделку!", true);
  applyFilters();
}

document.querySelectorAll(".fulfill-order").forEach(button => {
  button.addEventListener("click", () => fulfillOrder(button));
});

const dialog = document.getElementById("order-dialog");
document.getElementById("open-order").addEventListener("click", () => dialog.showModal());
document.getElementById("close-dialog").addEventListener("click", () => dialog.close());
document.getElementById("cancel-dialog").addEventListener("click", () => dialog.close());

document.getElementById("order-form").addEventListener("submit", event => {
  event.preventDefault();
  const item = document.getElementById("offer-item").value;
  const amount = Number(document.getElementById("offer-amount").value);
  const want = document.getElementById("offer-want").value.trim();
  if (!want || amount < 1) return;

  const icons = { "Лунницы": "🌙", "Железную руду": "⛰️", "Малое зелье": "🧪", "Лесные грибы": "🍄" };
  const card = document.createElement("article");
  card.className = "order-card";
  card.dataset.profession = "Травник";
  card.dataset.search = `${item} ${want} Balabay Iliyas травник`.toLowerCase();
  card.innerHTML = `
    <div class="order-main"><div class="item-art" aria-hidden="true">${icons[item]}</div><div><div class="order-type">Предлагаю · Травник</div><div class="order-title">${item} · ${amount} шт.</div><div class="order-meta">Balabay Iliyas · хочу взамен: ${escapeText(want)}</div></div></div>
    <div class="order-action"><span class="order-price">⇄ обмен</span><button class="button small" type="button" disabled>Моё предложение</button></div>`;
  document.getElementById("market-list").prepend(card);
  dialog.close();
  event.target.reset();
  document.getElementById("offer-amount").value = 1;
  applyFilters();
  showToast("Предложение опубликовано на доске.", true);
});

function escapeText(value) {
  return value.replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

function applyFilters() {
  const query = document.getElementById("search-orders").value.trim().toLowerCase();
  const profession = document.getElementById("filter-orders").value;
  let visible = 0;
  document.querySelectorAll("#market-list .order-card").forEach(card => {
    const matchQuery = !query || card.dataset.search.includes(query);
    const matchProfession = profession === "all" || card.dataset.profession === profession;
    card.hidden = !(matchQuery && matchProfession);
    if (!card.hidden) visible += 1;
  });
  document.getElementById("empty-orders").hidden = visible !== 0;
}

document.getElementById("search-orders").addEventListener("input", applyFilters);
document.getElementById("filter-orders").addEventListener("change", applyFilters);

document.getElementById("clear-history").addEventListener("click", () => {
  state.tradeHistory = [];
  refreshState();
  showToast("История сделок очищена.");
});
