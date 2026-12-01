const titles = { overview: "Обзор", professions: "Профессии", market: "Обмен" };
const resourceIcons = {
  herbs: "🌙",
  ore: "⛰️",
  mushrooms: "🍄",
  potions: "🧪",
  fish: "🐟",
  wood: "🪵"
};
const resourceProfessions = {
  herbs: "herbalist",
  ore: "miner",
  mushrooms: "alchemist",
  potions: "alchemist",
  fish: "fisher",
  wood: "lumberjack"
};
const pages = [...document.querySelectorAll(".page")];
const navButtons = [...document.querySelectorAll(".nav-button")];
const toast = document.getElementById("toast");
const dialog = document.getElementById("order-dialog");
let toastTimer;
let gameState;

function showToast(message, success = false) {
  toast.textContent = message;
  toast.classList.toggle("success", success);
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

function goTo(view) {
  if (!titles[view]) return;
  pages.forEach(page => page.classList.toggle("active", page.id === `view-${view}`));
  navButtons.forEach(button => {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  document.getElementById("crumb-title").textContent = titles[view];
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function requestJson(url, options = {}) {
  const headers = { Accept: "application/json", ...options.headers };
  if (options.method === "POST") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRFToken"] = document.querySelector("#csrf-token-form [name=csrfmiddlewaretoken]").value;
  }
  const response = await fetch(url, { ...options, headers });
  if (response.redirected) {
    window.location.assign(response.url);
    throw new Error("Сессия завершена. Войдите в аккаунт снова.");
  }
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Не удалось выполнить запрос.");
  return payload;
}

function setAllText(selector, value) {
  document.querySelectorAll(selector).forEach(node => { node.textContent = value; });
}

function renderInventory(inventory) {
  Object.entries(inventory).forEach(([resource, quantity]) => {
    setAllText(`[data-resource="${resource}"]`, quantity);
  });
}

function renderProfessionCards(profile) {
  document.querySelectorAll(".profession-card[data-profession]").forEach(card => {
    const profession = card.dataset.profession;
    const isPrimary = profession === profile.profession;
    const isSecondary = profession === profile.second_profession;
    const isActive = isPrimary || isSecondary;
    const isLocked = !isActive && !profile.can_choose_second;

    card.classList.toggle("selected", isPrimary);
    card.classList.toggle("chosen", isSecondary);
    card.classList.toggle("locked", isLocked);

    const tag = card.querySelector(".tag");
    tag.classList.toggle("lock", isLocked);
    tag.textContent = isPrimary
      ? "ОСНОВНОЕ РЕМЕСЛО"
      : isSecondary
        ? "ВТОРАЯ ПРОФЕССИЯ"
        : isLocked
          ? "ОТКРОЕТСЯ НА 5 УР."
          : profile.second_profession
            ? "СЛОТ ИСПОЛЬЗОВАН"
            : "ДОСТУПНА";

    const note = card.querySelector(".lock-copy");
    note.textContent = isPrimary
      ? "Это твоё стартовое ремесло."
      : isSecondary
        ? "Профессия освоена. Её действие доступно."
        : isLocked
          ? `До 5 уровня осталось ${Math.max(0, profile.xp_required - profile.xp)} опыта.`
          : profile.second_profession
            ? "Можно освоить только одну дополнительную профессию."
            : "Выбери эту профессию как дополнительное ремесло.";

    const chooseButton = card.querySelector("[data-select-profession]");
    chooseButton.disabled = isActive || !profile.can_choose_second;
    chooseButton.className = isActive || !profile.can_choose_second
      ? "button secondary profession-choice"
      : "button profession-choice";
    chooseButton.textContent = isPrimary
      ? "Основная профессия"
      : isSecondary
        ? "Уже выбрана"
        : profile.can_choose_second
          ? "Выбрать профессию"
          : "Пока недоступно";

    const actionButton = card.querySelector("[data-profession-action]");
    if (actionButton) {
      actionButton.disabled = !isActive;
      actionButton.className = isActive ? "button" : "button secondary";
    }
  });

  const canCraft = [profile.profession, profile.second_profession].includes("alchemist");
  const hasIngredients = gameState.inventory.herbs >= 2 && gameState.inventory.ore >= 1;
  const craftButton = document.getElementById("craft-button");
  craftButton.disabled = !canCraft || !hasIngredients;
  document.getElementById("recipe-tag").textContent = canCraft ? "ДОСТУПНО" : "РЕЦЕПТ АЛХИМИКА";
  document.getElementById("recipe-tag").className = canCraft ? "tag" : "tag lock";
  document.getElementById("recipe-status").textContent = !canCraft
    ? "Рецепт доступен персонажу с профессией «Алхимик»."
    : hasIngredients
      ? "Все компоненты есть в сумке. Можно создать зелье."
      : "Не хватает компонентов: нужны 2 лунницы и 1 железная руда.";
}

function createHistoryEntry(entry) {
  const item = document.createElement("article");
  item.className = "history-entry";
  const title = document.createElement("div");
  title.className = "history-entry-title";
  title.textContent = entry.title;
  const meta = document.createElement("div");
  meta.className = "history-entry-meta";
  const date = new Date(entry.timestamp);
  const formattedDate = Number.isNaN(date.getTime()) ? "Дата неизвестна" : date.toLocaleString("ru-RU");
  meta.textContent = `${entry.partner} · ${formattedDate}`;
  const result = document.createElement("div");
  result.className = "history-entry-result";
  result.textContent = entry.result;
  item.append(title, meta, result);
  return item;
}

function renderHistory(entries) {
  const list = document.getElementById("trade-history-list");
  list.replaceChildren(...entries.map(createHistoryEntry));
  document.getElementById("empty-history").hidden = entries.length !== 0;
}

function createOfferCard(offer) {
  const card = document.createElement("article");
  card.className = "order-card";
  card.dataset.profession = resourceProfessions[offer.offered_resource];
  card.dataset.search = [
    offer.owner_name,
    offer.profession,
    offer.profession_label,
    offer.offered_label,
    offer.wanted_label
  ].join(" ").toLowerCase();

  const main = document.createElement("div");
  main.className = "order-main";
  const icon = document.createElement("div");
  icon.className = "item-art";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = resourceIcons[offer.offered_resource];

  const details = document.createElement("div");
  const type = document.createElement("div");
  type.className = "order-type";
  type.textContent = `${offer.is_owner ? "Твоё предложение" : "Обмен"} · ${offer.profession_label}`;
  const title = document.createElement("div");
  title.className = "order-title";
  title.textContent = `${offer.offered_quantity} ${offer.offered_label}`;
  const meta = document.createElement("div");
  meta.className = "order-meta";
  meta.textContent = `${offer.owner_name} отдаёт ${offer.offered_quantity} ед. за ${offer.wanted_quantity} ед. ${offer.wanted_label}`;
  details.append(type, title, meta);
  main.append(icon, details);

  const action = document.createElement("div");
  action.className = "order-action";
  const price = document.createElement("span");
  price.className = "order-price";
  price.textContent = "⇄ обмен";
  const button = document.createElement("button");
  button.className = "button small";
  button.type = "button";
  button.dataset.offerId = offer.id;
  if (offer.is_owner) {
    button.dataset.offerAction = "cancel";
    button.textContent = "Отменить";
    button.classList.add("secondary");
  } else {
    button.dataset.offerAction = "accept";
    button.textContent = "Обменять";
  }
  action.append(price, button);
  card.append(main, action);
  return card;
}

function renderOffers(offers) {
  const marketList = document.getElementById("market-list");
  marketList.replaceChildren(...offers.map(createOfferCard));
  document.getElementById("empty-orders").hidden = offers.length !== 0;
  renderDashboardOffers(offers);
  applyFilters();
}

function renderDashboardOffers(offers) {
  const list = document.getElementById("dashboard-offers");
  list.replaceChildren();
  const preview = offers.slice(0, 3);
  if (!preview.length) {
    const empty = document.createElement("div");
    empty.className = "mini-order";
    empty.textContent = "Пока нет активных предложений. Создай первое на доске обмена.";
    list.append(empty);
    return;
  }
  preview.forEach(offer => {
    const row = document.createElement("div");
    row.className = "mini-order";
    const details = document.createElement("div");
    const name = document.createElement("div");
    name.className = "mini-order-name";
    name.textContent = `${offer.offered_quantity} ${offer.offered_label}`;
    const meta = document.createElement("div");
    meta.className = "mini-order-meta";
    meta.textContent = `${offer.owner_name} · хочет ${offer.wanted_quantity} ${offer.wanted_label}`;
    details.append(name, meta);
    row.append(details);
    list.append(row);
  });
}

function renderFeaturedOffer(offers) {
  const feature = document.getElementById("featured-offer");
  const title = feature.querySelector(".request-title");
  const caption = feature.querySelector(".request-caption");
  if (!offers.length) {
    title.textContent = "На доске пока нет предложений";
    caption.textContent = "Создай предложение или пригласи соседа в поселение.";
    return;
  }
  const offer = offers[0];
  title.textContent = `${offer.owner_name} предлагает ${offer.offered_label}`;
  caption.textContent = `Взамен: ${offer.wanted_quantity} ед. ${offer.wanted_label}`;
}

function applyFilters() {
  const query = document.getElementById("search-orders").value.trim().toLowerCase();
  const profession = document.getElementById("filter-orders").value;
  let visible = 0;
  document.querySelectorAll("#market-list .order-card").forEach(card => {
    const matchesText = !query || card.dataset.search.includes(query);
    const matchesProfession = profession === "all" || card.dataset.profession === profession;
    card.hidden = !(matchesText && matchesProfession);
    if (!card.hidden) visible += 1;
  });
  document.getElementById("empty-orders").hidden = visible !== 0;
}

function renderState(data) {
  gameState = data;
  const profile = data.profile;
  document.querySelector(".user-name").textContent = profile.username;
  document.querySelector(".user-rank").textContent = `${profile.profession_label} · уровень ${profile.level}`;
  document.querySelector(".avatar").textContent = profile.username.trim().charAt(0).toUpperCase();
  document.getElementById("overview-title").textContent = `Добро пожаловать, ${profile.username}`;
  setAllText("[data-level]", profile.level);
  setAllText("[data-coins]", profile.coins);
  setAllText("[data-xp]", profile.xp);
  setAllText("[data-xp-required]", profile.xp_required);
  renderInventory(data.inventory);

  document.querySelectorAll("[data-xp-progress]").forEach(progress => {
    progress.max = profile.xp_required;
    progress.value = profile.xp;
  });
  document.getElementById("level-progress-label").textContent =
    `Опыт профессии «${profile.profession_label}»`;
  document.getElementById("dashboard-unlock").textContent = profile.can_choose_second
    ? "Достигнут 5 уровень — теперь можно выбрать вторую профессию."
    : profile.second_profession_label
      ? `Дополнительное ремесло: ${profile.second_profession_label}.`
      : `До следующего уровня осталось ${profile.xp_required - profile.xp} опыта.`;
  document.getElementById("level-callout-title").textContent = profile.can_choose_second
    ? "Новый путь открыт"
    : profile.second_profession_label
      ? `Твои ремёсла: ${profile.profession_label} и ${profile.second_profession_label}`
      : `Уровень ${profile.level}: ${profile.xp_required} XP до следующего`;
  document.getElementById("level-callout-copy").textContent = profile.can_choose_second
    ? "Выбери одно дополнительное ремесло. Оно откроет новое действие и ресурс."
    : `Накоплено ${profile.xp} из ${profile.xp_required} XP. Для уровня 5 нужно 100 XP, затем требование растёт на 50 XP за уровень.`;
  document.getElementById("primary-profession-label").textContent = profile.profession_label;

  renderProfessionCards(profile);
  renderOffers(data.offers);
  renderFeaturedOffer(data.offers);
  renderHistory(data.history);
}

async function refreshState() {
  const data = await requestJson("/api/state/");
  renderState(data);
}

async function mutate(url, body, successMessage) {
  try {
    const result = await requestJson(url, {
      method: "POST",
      body: JSON.stringify(body || {})
    });
    await refreshState();
    showToast(result.message || successMessage || "Готово.", true);
  } catch (error) {
    showToast(error.message);
  }
}

document.querySelectorAll("[data-view]").forEach(button => {
  button.addEventListener("click", () => goTo(button.dataset.view));
});
document.querySelectorAll("[data-go]").forEach(button => {
  button.addEventListener("click", () => goTo(button.dataset.go));
});

document.querySelectorAll("[data-select-profession]").forEach(button => {
  button.addEventListener("click", () => {
    const profession = button.closest(".profession-card").dataset.profession;
    mutate("/api/profession/choose/", { profession });
  });
});

document.querySelectorAll("[data-profession-action]").forEach(button => {
  button.addEventListener("click", () => {
    mutate("/api/action/", { action: button.dataset.professionAction });
  });
});

document.getElementById("craft-button").addEventListener("click", () => {
  mutate("/api/action/", { action: "craft_potion" });
});

document.getElementById("reset-demo").addEventListener("click", () => {
  if (!window.confirm("Сбросить прогресс этого аккаунта и вернуть начальные ресурсы?")) return;
  mutate("/api/demo/reset/", {}, "Состояние аккаунта сброшено.");
});

document.getElementById("open-order").addEventListener("click", () => dialog.showModal());
document.getElementById("close-dialog").addEventListener("click", () => dialog.close());
document.getElementById("cancel-dialog").addEventListener("click", () => dialog.close());

document.getElementById("order-form").addEventListener("submit", async event => {
  event.preventDefault();
  const payload = {
    offered_resource: document.getElementById("offer-item").value,
    offered_quantity: Number(document.getElementById("offer-amount").value),
    wanted_resource: document.getElementById("offer-want").value,
    wanted_quantity: Number(document.getElementById("offer-want-amount").value)
  };
  try {
    const result = await requestJson("/api/offers/", {
      method: "POST",
      body: JSON.stringify(payload)
    });
    dialog.close();
    event.target.reset();
    document.getElementById("offer-amount").value = 1;
    document.getElementById("offer-want-amount").value = 1;
    await refreshState();
    showToast(result.message, true);
  } catch (error) {
    showToast(error.message);
  }
});

document.getElementById("market-list").addEventListener("click", event => {
  const button = event.target.closest("[data-offer-action]");
  if (!button) return;
  const action = button.dataset.offerAction;
  const url = action === "accept"
    ? `/api/offers/${button.dataset.offerId}/accept/`
    : `/api/offers/${button.dataset.offerId}/cancel/`;
  mutate(url, {}, action === "accept" ? "Обмен завершён." : "Предложение отменено.");
});

document.getElementById("clear-history").addEventListener("click", () => {
  mutate("/api/history/clear/", {}, "История очищена только в этом аккаунте.");
});

document.getElementById("search-orders").addEventListener("input", applyFilters);
document.getElementById("filter-orders").addEventListener("change", applyFilters);

refreshState().catch(error => showToast(error.message));
