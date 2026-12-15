// Названия экранов и данные, которые API передаёт для ресурсов и профессий.
const titles = { overview: "Обзор", professions: "Профессии", market: "Обмен" };
const resourceIcons = {};
const resourceProfessions = {};

// Элементы интерфейса и таймеры, которые переиспользуются между обновлениями.
const pages = [...document.querySelectorAll(".page")];
const navButtons = [...document.querySelectorAll(".nav-button")];
const toast = document.getElementById("toast");
const dialog = document.getElementById("order-dialog");
let toastTimer;
let quotaRefreshTimer;
let gameState;

// Показывает короткое уведомление об успешном действии или ошибке.
function showToast(message, success = false) {
  toast.textContent = message;
  toast.classList.toggle("success", success);
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

// Переключает экран приложения, отмечает раздел навигации и возвращает страницу наверх.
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

// Отправляет запрос к API, добавляет CSRF-токен для POST и сообщает об ошибках сервера.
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

// Обновляет текст во всех элементах, соответствующих CSS-селектору.
function setAllText(selector, value) {
  document.querySelectorAll(selector).forEach(node => { node.textContent = value; });
}

// Перестраивает список ресурсов и обновляет их количества в других частях страницы.
function renderInventory(inventory, resources) {
  const list = document.getElementById("inventory-list");
  list.replaceChildren(...resources.map(resource => {
    const row = document.createElement("div");
    row.className = "inventory-row";
    const item = document.createElement("span");
    item.className = "inventory-item";
    const icon = document.createElement("span");
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = resource.icon;
    item.append(icon, document.createTextNode(` ${resource.label}`));
    const count = document.createElement("span");
    count.className = "inventory-count";
    count.textContent = `${inventory[resource.value] || 0} шт.`;
    row.append(item, count);
    return row;
  }));
  Object.entries(inventory).forEach(([resource, quantity]) => {
    setAllText(`[data-resource="${resource}"]`, quantity);
  });
}

// Заполняет списки ресурсов для обмена и профессий для фильтра объявлений.
function renderTradeOptions(resources, professions) {
  ["offer-item", "offer-want"].forEach(id => {
    const select = document.getElementById(id);
    select.replaceChildren(...resources.map(resource => {
      const option = document.createElement("option");
      option.value = resource.value;
      option.textContent = resource.label;
      return option;
    }));
  });
  const filter = document.getElementById("filter-orders");
  const selected = filter.value || "all";
  filter.replaceChildren(new Option("Все ремёсла", "all"));
  professions.forEach(profession => {
    filter.add(new Option(profession.label, profession.value));
  });
  filter.value = professions.some(profession => profession.value === selected) ? selected : "all";
}

// Создаёт карточку профессии и кнопки её действий из данных API.
function createProfessionCard(professionInfo) {
  const card = document.createElement("article");
  card.className = "profession-card";
  card.dataset.profession = professionInfo.value;

  const top = document.createElement("div");
  top.className = "profession-card-top";
  const emblem = document.createElement("div");
  emblem.className = "profession-emblem";
  emblem.setAttribute("aria-hidden", "true");
  emblem.textContent = professionInfo.icon;
  const tag = document.createElement("span");
  tag.className = "tag";
  top.append(emblem, tag);

  const title = document.createElement("h2");
  title.textContent = professionInfo.label;
  const description = document.createElement("p");
  description.textContent = professionInfo.description;
  const note = document.createElement("div");
  note.className = "lock-copy";

  const chooseButton = document.createElement("button");
  chooseButton.type = "button";
  chooseButton.dataset.selectProfession = "";
  chooseButton.textContent = "Выбрать профессию";
  const actions = document.createElement("div");
  actions.className = "profession-actions";
  professionInfo.actions.forEach(action => {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.professionAction = action.id;
    button.className = "button secondary";
    button.textContent = action.label;
    actions.append(button);
  });
  card.append(top, title, description, note, chooseButton, actions);
  return card;
}

// Обновляет доступность профессии и её кнопок в соответствии с прогрессом игрока.
function updateProfessionCard(card, profile) {
  const profession = card.dataset.profession;
  const isPrimary = profession === profile.profession;
  const isSecondary = profession === profile.second_profession;
  const isThird = profession === profile.third_profession;
  const isActive = isPrimary || isSecondary || isThird;
  const canChoose = profile.can_choose_second || profile.can_choose_third;
  const isLocked = !isActive && !canChoose;

  card.classList.toggle("selected", isPrimary);
  card.classList.toggle("chosen", isSecondary || isThird);
  card.classList.toggle("locked", isLocked);

  const tag = card.querySelector(".tag");
  tag.classList.toggle("lock", isLocked);
  if (isPrimary) tag.textContent = "ОСНОВНОЕ РЕМЕСЛО";
  else if (isSecondary) tag.textContent = "ВТОРАЯ ПРОФЕССИЯ";
  else if (isThird) tag.textContent = "ТРЕТЬЯ ПРОФЕССИЯ";
  else if (isLocked && profile.third_profession) tag.textContent = "СЛОТЫ ЗАНЯТЫ";
  else if (isLocked && profile.second_profession) tag.textContent = "ОТКРОЕТСЯ НА 25 УР.";
  else if (isLocked) tag.textContent = "ОТКРОЕТСЯ НА 5 УР.";
  else if (profile.can_choose_third) tag.textContent = "ДОСТУПНА КАК ТРЕТЬЯ";
  else if (profile.can_choose_second) tag.textContent = "ДОСТУПНА КАК ВТОРАЯ";
  else if (profile.second_profession) tag.textContent = "СЛОТЫ ИСПОЛЬЗОВАНЫ";
  else tag.textContent = "ДОСТУПНА";

  const note = card.querySelector(".lock-copy");
  if (isPrimary) note.textContent = "Это твоё стартовое ремесло.";
  else if (isSecondary) note.textContent = "Профессия освоена. Её действие доступно.";
  else if (isThird) note.textContent = "Третья профессия освоена. Её действие доступно.";
  else if (isLocked && profile.third_profession) note.textContent = "Все три слота профессий заняты.";
  else if (isLocked && profile.second_profession) note.textContent = "Третья профессия откроется на 25 уровне.";
  else if (isLocked) {
    note.textContent =
      `Вторая профессия откроется на 5 уровне. До него осталось ${Math.max(0, profile.xp_required - profile.xp)} опыта.`;
  } else if (profile.can_choose_third) {
    note.textContent = "Выбери эту профессию как третье ремесло.";
  } else if (profile.can_choose_second) {
    note.textContent = "Выбери эту профессию как второе ремесло.";
  } else {
    note.textContent = "Все три слота профессий заняты.";
  }

  const chooseButton = card.querySelector("[data-select-profession]");
  chooseButton.disabled = isActive || !canChoose;
  chooseButton.className = isActive || !canChoose
    ? "button secondary profession-choice"
    : "button profession-choice";
  if (isPrimary) chooseButton.textContent = "Основная профессия";
  else if (isActive) chooseButton.textContent = "Уже выбрана";
  else if (profile.can_choose_third) chooseButton.textContent = "Выбрать третью профессию";
  else if (profile.can_choose_second) chooseButton.textContent = "Выбрать вторую профессию";
  else chooseButton.textContent = "Пока недоступно";

  card.querySelectorAll("[data-profession-action]").forEach(actionButton => {
    const canPerformAction = isActive && gameState.action_quota.remaining > 0;
    actionButton.disabled = !canPerformAction;
    actionButton.className = canPerformAction ? "button" : "button secondary";
  });
}

// Показывает состояние рецептов и использования зелий.
function renderAlchemyPanel(profile) {
  const canCraft = [
    profile.profession,
    profile.second_profession,
    profile.third_profession
  ].includes("alchemist");
  const hasIngredients = gameState.inventory.herbs >= 2 && gameState.inventory.ore >= 1;
  const craftButton = document.getElementById("craft-button");
  craftButton.disabled = !canCraft || !hasIngredients || gameState.action_quota.remaining === 0;
  document.getElementById("recipe-tag").textContent = canCraft ? "ДОСТУПНО" : "РЕЦЕПТ АЛХИМИКА";
  document.getElementById("recipe-tag").className = canCraft ? "tag" : "tag lock";
  document.getElementById("recipe-status").textContent = !canCraft
    ? "Рецепт доступен персонажу с профессией «Алхимик»."
    : hasIngredients
      ? "Все компоненты есть в сумке. Зелье удвоит добычу на следующие 5 сборов."
      : "Не хватает компонентов: нужны 2 лунницы и 1 железная руда.";
  const hasWisdomIngredients =
    gameState.inventory.mushrooms >= 2 && gameState.inventory.crystals >= 1;
  const craftWisdomButton = document.getElementById("craft-wisdom-potion-button");
  craftWisdomButton.disabled =
    !canCraft || !hasWisdomIngredients || gameState.action_quota.remaining === 0;
  document.getElementById("wisdom-recipe-status").textContent = !canCraft
    ? "Рецепт доступен персонажу с профессией «Алхимик»."
    : hasWisdomIngredients
      ? "Компоненты есть. Создание и использование зелья расходуют действия часового лимита."
      : "Не хватает компонентов: нужны 2 лесных гриба и 1 кристалл.";
  const wisdomPotionCount = gameState.inventory.wisdom_potions || 0;
  const useWisdomButton = document.getElementById("use-wisdom-potion-button");
  useWisdomButton.disabled =
    wisdomPotionCount < 1 || gameState.action_quota.remaining === 0;
  document.getElementById("wisdom-potion-status").textContent =
    `Зелий мудрости в сумке: ${wisdomPotionCount}. Каждое даёт 24 опыта.`;
  useWisdomButton.textContent = wisdomPotionCount > 0
    ? "Выпить зелье мудрости"
    : "Нет зелья мудрости в сумке";
  const usePotionButton = document.getElementById("use-potion-button");
  usePotionButton.disabled =
    gameState.inventory.potions < 1 || profile.gathering_boost_actions > 0;
  usePotionButton.textContent = profile.gathering_boost_actions > 0
    ? `Зелье действует: ${profile.gathering_boost_actions} сборов`
    : gameState.inventory.potions > 0
      ? "Выпить зелье"
      : "Нет зелья в сумке";
  document.getElementById("gathering-boost-status").textContent =
    profile.gathering_boost_actions > 0
      ? `Усиленных сборов осталось: ${profile.gathering_boost_actions}.`
      : `Зелий изобилия в сумке: ${gameState.inventory.potions || 0}.`;
}

// Показывает награды за пройденные и будущие уровни.
function renderLevelRewards(rewards, profile) {
  const list = document.getElementById("level-reward-list");
  const cards = rewards.map(reward => {
    const card = document.createElement("article");
    card.className = "quest-card";
    const heading = document.createElement("div");
    heading.className = "quest-heading";
    const title = document.createElement("h3");
    title.textContent = `Уровень ${reward.level}`;
    const status = document.createElement("span");
    const thirdProfessionPending =
      reward.kind === "third_profession" && !profile.third_profession;
    status.className = reward.unlocked ? "tag" : "tag lock";
    status.textContent = !reward.unlocked
      ? "ВПЕРЕДИ"
      : thirdProfessionPending
        ? "ВЫБЕРИ ПРОФЕССИЮ"
        : "ПОЛУЧЕНО";
    heading.append(title, status);
    const description = document.createElement("p");
    description.textContent = reward.description;
    card.append(heading, description);
    return card;
  });
  list.replaceChildren(...cards);
}

// Отрисовывает все профессии, затем обновляет их состояние и панель алхимии.
function renderProfessionCards(profile, professions) {
  const grid = document.getElementById("profession-grid");
  const cards = professions.map(createProfessionCard);
  grid.replaceChildren(...cards);
  cards.forEach(card => updateProfessionCard(card, profile));
  renderAlchemyPanel(profile);
}

// Показывает лимит опыта и автоматически обновляет его, когда действие освободится.
function renderActionQuota(quota) {
  clearTimeout(quotaRefreshTimer);
  let message = `Действия с опытом за последний час: ${quota.used}/${quota.limit}. Осталось ${quota.remaining}.`;
  if (quota.remaining === 0 && quota.next_available_at) {
    const availableAt = new Date(quota.next_available_at);
    const timeLabel = availableAt.toLocaleTimeString("ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "Asia/Almaty"
    });
    message = `Лимит ${quota.limit}/${quota.limit} достигнут. Следующее действие будет доступно в ${timeLabel}.`;
    const delay = Math.max(1000, availableAt.getTime() - Date.now() + 1000);
    quotaRefreshTimer = setTimeout(() => {
      refreshState().catch(error => showToast(error.message));
    }, delay);
  }
  document.querySelectorAll("[data-action-quota]").forEach(node => {
    node.textContent = message;
  });
}

// Создаёт карточки личных поручений с прогрессом и наградами.
function renderPersonalQuests(quests) {
  const list = document.getElementById("personal-quests");
  const cards = quests.map(quest => {
    const card = document.createElement("article");
    card.className = "quest-card";

    const heading = document.createElement("div");
    heading.className = "quest-heading";
    const title = document.createElement("h3");
    title.textContent = quest.title;
    const status = document.createElement("span");
    status.className = quest.completed ? "tag" : "tag lock";
    status.textContent = quest.completed ? "ВЫПОЛНЕНО" : "В РАБОТЕ";
    heading.append(title, status);

    const description = document.createElement("p");
    description.textContent = quest.description;
    const progressLine = document.createElement("div");
    progressLine.className = "quest-progress-line";
    const progressLabel = document.createElement("span");
    progressLabel.textContent = quest.completed
      ? "Цель достигнута"
      : `${quest.progress} из ${quest.goal}`;
    const reward = document.createElement("span");
    reward.textContent = quest.completed
      ? "Награда получена"
      : `Награда: ${quest.reward} монет`;
    progressLine.append(progressLabel, reward);

    const progress = document.createElement("progress");
    progress.className = "quest-progress";
    progress.max = quest.goal;
    progress.value = quest.progress;
    card.append(heading, description, progressLine, progress);
    return card;
  });
  list.replaceChildren(...cards);
}

// Создаёт представление одного общего проекта и формы внесения ресурсов.
function createProjectCard(project) {
  const card = document.createElement("article");
  card.className = `settlement-project ${project.status}`;

  const heading = document.createElement("div");
  heading.className = "project-heading";
  const title = document.createElement("h3");
  title.textContent = project.title;
  const status = document.createElement("span");
  status.className = project.status === "locked" ? "tag lock" : "tag";
  status.textContent = project.status === "completed"
    ? "ЗАВЕРШЁН"
    : project.status === "active"
      ? "ТЕКУЩИЙ ЭТАП"
      : "ОТКРОЕТСЯ ПОЗЖЕ";
  heading.append(title, status);

  const description = document.createElement("p");
  description.textContent = project.description;
  const reward = document.createElement("div");
  reward.className = "project-reward";
  reward.textContent = `Награда участникам: ${project.reward_coins} монет`;

  const requirements = document.createElement("div");
  requirements.className = "project-requirements";
  project.requirements.forEach(requirement => {
    const row = document.createElement("div");
    row.className = "project-requirement";
    const label = document.createElement("div");
    label.className = "project-requirement-label";
    label.textContent = `${resourceIcons[requirement.resource] || ""} ${requirement.label}`;
    const count = document.createElement("span");
    count.textContent = `${requirement.contributed} / ${requirement.required}`;
    const progress = document.createElement("progress");
    progress.className = "project-progress";
    progress.max = requirement.required;
    progress.value = requirement.contributed;
    row.append(label, count, progress);

    if (project.status === "active" && requirement.remaining > 0) {
      const available = gameState.inventory[requirement.resource] || 0;
      if (available > 0) {
        const form = document.createElement("form");
        form.className = "project-contribution-form";
        form.dataset.projectContribution = "true";
        form.dataset.projectId = project.id;
        form.dataset.resource = requirement.resource;

        const quantity = document.createElement("input");
        quantity.className = "project-quantity";
        quantity.type = "number";
        quantity.name = "quantity";
        quantity.min = 1;
        quantity.max = Math.min(requirement.remaining, available);
        quantity.value = 1;
        quantity.required = true;
        quantity.setAttribute("aria-label", `Количество ресурса «${requirement.label}»`);

        const button = document.createElement("button");
        button.className = "button small";
        button.type = "submit";
        button.textContent = "Внести";
        form.append(quantity, button);
        row.append(form);
      } else {
        const hint = document.createElement("div");
        hint.className = "project-resource-hint";
        hint.textContent = "Нет в сумке — можно получить через обмен.";
        row.append(hint);
      }
    }
    requirements.append(row);
  });

  card.append(heading, description, requirements, reward);
  return card;
}

// Обновляет список общих проектов или показывает подсказку, если список пуст.
function renderSettlementProjects(projects) {
  const list = document.getElementById("settlement-projects");
  if (!projects.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "Проекты поселения пока не созданы.";
    list.replaceChildren(empty);
    return;
  }
  list.replaceChildren(...projects.map(createProjectCard));
}

// Формирует одну запись истории обменов с датой и именем партнёра.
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

// Отображает историю сделок и сообщение, если она пока пуста.
function renderHistory(entries) {
  const list = document.getElementById("trade-history-list");
  list.replaceChildren(...entries.map(createHistoryEntry));
  document.getElementById("empty-history").hidden = entries.length !== 0;
}

// Создаёт объявление обмена с кнопкой принятия или отмены.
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

// Перестраивает доску обмена, краткий список на главной и применяет текущие фильтры.
function renderOffers(offers) {
  const marketList = document.getElementById("market-list");
  marketList.replaceChildren(...offers.map(createOfferCard));
  document.getElementById("empty-orders").hidden = offers.length !== 0;
  renderDashboardOffers(offers);
  applyFilters();
}

// Показывает несколько последних предложений на главном экране.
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

// Показывает первое активное предложение как заметный блок на главной.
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

// Фильтрует объявления по введённому тексту и выбранной профессии.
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

// Обновляет весь интерфейс из актуального состояния, полученного от сервера.
function renderState(data) {
  gameState = data;
  const profile = data.profile;
  data.resources.forEach(resource => {
    resourceIcons[resource.value] = resource.icon;
    resourceProfessions[resource.value] = resource.profession;
  });
  document.querySelector(".user-name").textContent = profile.username;
  document.querySelector(".user-rank").textContent = `${profile.profession_label} · уровень ${profile.level}`;
  document.querySelector(".avatar").textContent = profile.username.trim().charAt(0).toUpperCase();
  document.getElementById("overview-title").textContent = `Добро пожаловать, ${profile.username}`;
  setAllText("[data-level]", profile.level);
  setAllText("[data-coins]", profile.coins);
  setAllText("[data-xp]", profile.xp);
  setAllText("[data-xp-required]", profile.xp_required);
  renderInventory(data.inventory, data.resources);
  renderTradeOptions(data.resources, data.professions);

  document.querySelectorAll("[data-xp-progress]").forEach(progress => {
    progress.max = profile.xp_required;
    progress.value = profile.xp;
  });
  document.getElementById("level-progress-label").textContent =
    `Опыт профессии «${profile.profession_label}»`;
  document.getElementById("dashboard-unlock").textContent = profile.can_choose_second
    ? "Достигнут 5 уровень — теперь можно выбрать вторую профессию."
    : profile.can_choose_third
      ? "Достигнут 25 уровень — выбери третью профессию."
      : profile.third_profession_label
        ? `Все профессии выбраны: ${profile.profession_label}, ${profile.second_profession_label} и ${profile.third_profession_label}.`
        : profile.second_profession_label
          ? `Твои ремёсла: ${profile.profession_label} и ${profile.second_profession_label}. Третье откроется на 25 уровне.`
          : `До следующего уровня осталось ${profile.xp_required - profile.xp} опыта.`;
  document.getElementById("level-callout-title").textContent = profile.can_choose_second
    ? "Открыта вторая профессия"
    : profile.can_choose_third
      ? "Открыта третья профессия"
      : `Уровень ${profile.level}: ${profile.xp_required} XP до следующего`;
  document.getElementById("level-callout-copy").textContent = profile.can_choose_second
    ? "Выбери второе ремесло и открой новые действия."
    : profile.can_choose_third
      ? "Выбери третье ремесло и открой новые действия."
      : `Накоплено ${profile.xp} из ${profile.xp_required} XP. Второе ремесло открывается на 5, третье — на 25 уровне.`;
  document.getElementById("primary-profession-label").textContent = profile.profession_label;

  renderProfessionCards(profile, data.professions);
  renderLevelRewards(data.level_rewards, profile);
  renderActionQuota(data.action_quota);
  renderPersonalQuests(data.personal_quests);
  renderSettlementProjects(data.settlement_projects);
  renderOffers(data.offers);
  renderFeaturedOffer(data.offers);
  renderHistory(data.history);
}

// Загружает состояние игрока и передаёт его функциям отрисовки.
async function refreshState() {
  const data = await requestJson("/api/state/");
  renderState(data);
}

// Отправляет изменение на сервер, перечитывает состояние и показывает результат.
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

// Обработчики переходов между экранами.
document.querySelectorAll("[data-view]").forEach(button => {
  button.addEventListener("click", () => goTo(button.dataset.view));
});
document.querySelectorAll("[data-go]").forEach(button => {
  button.addEventListener("click", () => goTo(button.dataset.go));
});

// Один обработчик на контейнер обслуживает кнопки выбора профессий и ремесленные действия.
document.getElementById("profession-grid").addEventListener("click", event => {
  const chooseButton = event.target.closest("[data-select-profession]");
  if (chooseButton) {
    const profession = chooseButton.closest(".profession-card").dataset.profession;
    mutate("/api/profession/choose/", { profession });
    return;
  }
  const actionButton = event.target.closest("[data-profession-action]");
  if (actionButton) {
    mutate("/api/action/", { action: actionButton.dataset.professionAction });
  }
});

document.getElementById("craft-button").addEventListener("click", () => {
  mutate("/api/action/", { action: "craft_potion" });
});

document.getElementById("use-potion-button").addEventListener("click", () => {
  mutate("/api/action/", { action: "use_potion" });
});

document.getElementById("craft-wisdom-potion-button").addEventListener("click", () => {
  mutate("/api/action/", { action: "craft_wisdom_potion" });
});

document.getElementById("use-wisdom-potion-button").addEventListener("click", () => {
  mutate("/api/action/", { action: "use_wisdom_potion" });
});

// Открытие и закрытие диалога создания торгового предложения.
document.getElementById("open-order").addEventListener("click", () => dialog.showModal());
document.getElementById("close-dialog").addEventListener("click", () => dialog.close());
document.getElementById("cancel-dialog").addEventListener("click", () => dialog.close());

// Проверяет форму предложения, отправляет её и очищает после успешной публикации.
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

// Перехватывает отправку форм вклада и передаёт выбранный ресурс серверу.
document.getElementById("settlement-projects").addEventListener("submit", event => {
  const form = event.target.closest("[data-project-contribution]");
  if (!form) return;
  event.preventDefault();
  mutate("/api/projects/contribute/", {
    project_id: Number(form.dataset.projectId),
    resource: form.dataset.resource,
    quantity: Number(form.elements.quantity.value)
  });
});

// Обрабатывает принятие или отмену предложения прямо из карточки рынка.
document.getElementById("market-list").addEventListener("click", event => {
  const button = event.target.closest("[data-offer-action]");
  if (!button) return;
  const action = button.dataset.offerAction;
  const url = action === "accept"
    ? `/api/offers/${button.dataset.offerId}/accept/`
    : `/api/offers/${button.dataset.offerId}/cancel/`;
  mutate(url, {}, action === "accept" ? "Обмен завершён." : "Предложение отменено.");
});

// Очищает личную историю и обновляет список объявлений при изменении фильтров.
document.getElementById("clear-history").addEventListener("click", () => {
  mutate("/api/history/clear/", {}, "История очищена только в этом аккаунте.");
});

document.getElementById("search-orders").addEventListener("input", applyFilters);
document.getElementById("filter-orders").addEventListener("change", applyFilters);

refreshState().catch(error => showToast(error.message));
