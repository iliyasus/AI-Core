// Названия экранов и данные, которые API передаёт для ресурсов и профессий.
const titles = { overview: "Обзор", professions: "Профессии", market: "Обмен", ranking: "Рейтинг", health: "Здоровье", battle: "Соревнования" };
const resourceIcons = {};
const resourceProfessions = {};

// Элементы интерфейса и таймеры, которые переиспользуются между обновлениями.
const pages = [...document.querySelectorAll(".page")];
const navButtons = [...document.querySelectorAll(".nav-button")];
const toast = document.getElementById("toast");
const dialog = document.getElementById("order-dialog");
let toastTimer;
let quotaRefreshTimer;
let seasonRefreshTimer;
let gameState;
let showAllLevelRewards = false;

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
  if (view === "ranking" || view === "battle") refreshState().catch(error => showToast(error.message));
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
  const tradeResources = [...resources, { value: "coins", label: "Монеты" }];
  ["offer-item", "offer-want"].forEach(id => {
    const select = document.getElementById(id);
    const gearOptions = id === "offer-item"
      ? gameState.gear.filter(item => item.tradeable && !item.equipped && !item.reserved).map(item => ({
          value: `gear:${item.id}`,
          label: `${item.label}${item.durability === null ? "" : ` (${item.durability}/${item.max_durability})`}`
        }))
      : [];
    select.replaceChildren(...[...tradeResources, ...gearOptions].map(resource => {
      const option = document.createElement("option");
      option.value = resource.value;
      option.textContent = resource.label;
      return option;
    }));
  });
  document.getElementById("offer-amount").disabled = false;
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
  if (professionInfo.value === "alchemist") {
    [["craft_potion", "Создать зелье изобилия"], ["craft_wisdom_potion", "Создать зелье мудрости"]].forEach(([action, label]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.professionAction = action;
      button.className = "button secondary";
      button.textContent = label;
      actions.append(button);
    });
  }
  gameState.support_recipes.filter(recipe => recipe.profession === professionInfo.value).forEach(recipe => {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.professionRecipe = recipe.id;
    button.className = "button secondary";
    button.textContent = `Создать: ${recipe.result}`;
    button.title = recipe.ingredients.map(item => `${item.label}: ${item.quantity}`).join(", ");
    actions.append(button);
  });
  if (professionInfo.value === "doctor" || professionInfo.value === "warrior") {
    const stats = document.createElement("div");
    stats.className = "lock-copy profession-stats";
    actions.append(stats);
    if (professionInfo.value === "warrior") {
      [["strength", "Тренировать силу"], ["health", "Тренировать здоровье"]].forEach(([kind, label]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "button secondary";
        button.dataset.professionTrain = kind;
        button.textContent = label;
        actions.append(button);
      });
    }
    const links = professionInfo.value === "doctor"
      ? [["health", "Лечение и лекарства"]]
      : [["health", "Снаряжение"], ["battle", "Перейти к соревнованиям"]];
    links.forEach(([view, label]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button secondary";
      button.dataset.professionView = view;
      button.textContent = label;
      actions.append(button);
    });
  }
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
  if (isActive) {
    const progress = profile.profession_progress[profession];
    note.textContent += ` Уровень ${progress.level}, опыт ${progress.xp}/${progress.xp_required}.`;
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

  const stats = card.querySelector(".profession-stats");
  if (stats && profession === "doctor") {
    stats.textContent = `Лекарств в сумке: ${gameState.inventory.medicine}. Диагностика виртуальных пациентов приносит опыт без лекарств.`;
  } else if (stats && profession === "warrior") {
    const warriorLevel = isActive ? profile.profession_progress.warrior.level : 1;
    const baseMin = warriorLevel >= 25 ? 3 : 1;
    const baseMax = warriorLevel >= 25 ? 13 : 10;
    const bonus = warriorLevel - 1 + profile.strength_training / 10;
    stats.textContent = isActive
      ? `Здоровье: ${profile.health}/${profile.max_health}. Удар без снаряжения и зелий: ${(baseMin + bonus).toFixed(1)}–${(baseMax + bonus).toFixed(1)}.`
      : "Здоровье: 100 на 1 уровне, далее +5 за уровень. Уровень также даёт +1 к силе удара.";
  }

  card.querySelectorAll("[data-profession-action], [data-profession-recipe]").forEach(actionButton => {
    const canPerformAction = isActive && gameState.action_quota.remaining > 0;
    actionButton.disabled = !canPerformAction;
    actionButton.className = canPerformAction ? "button" : "button secondary";
  });
  const battle = gameState.battle.battle;
  const fighting = battle && !battle.finished &&
    battle.fighters.some(fighter => fighter.user_id === profile.user_id);
  card.querySelectorAll("[data-profession-train]").forEach(button => {
    button.disabled = !isActive || fighting || gameState.action_quota.remaining === 0;
    button.className = button.disabled ? "button secondary" : "button";
  });
  card.querySelectorAll("[data-profession-view]").forEach(button => {
    button.className = isActive ? "button" : "button secondary";
  });
}

// Показывает состояние рецептов и использования зелий.
function renderAlchemyPanel(profile) {
  const wisdomSelect = document.getElementById("wisdom-profession");
  const selectedWisdom = wisdomSelect.value || profile.profession;
  wisdomSelect.replaceChildren(...gameState.professions
    .filter(profession => profile.profession_progress[profession.value])
    .map(profession => new Option(profession.label, profession.value)));
  wisdomSelect.value = profile.profession_progress[selectedWisdom] ? selectedWisdom : profile.profession;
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
function renderLevelRewards(rewards, profile, profession) {
  const level = profile.profession_progress[profession].level;
  const list = document.getElementById("level-reward-list");
  const previous = rewards.filter(reward => reward.level <= level).at(-1);
  const next = rewards.find(reward => reward.level > level);
  const visibleRewards = showAllLevelRewards ? rewards : [previous, next].filter(Boolean);
  const toggle = document.getElementById("level-reward-toggle");
  toggle.hidden = rewards.length <= visibleRewards.length && !showAllLevelRewards;
  toggle.setAttribute("aria-expanded", String(showAllLevelRewards));
  toggle.textContent = showAllLevelRewards ? "Скрыть остальные награды" : "Показать все награды";
  const cards = visibleRewards.map(reward => {
    const card = document.createElement("article");
    card.className = "quest-card";
    const heading = document.createElement("div");
    heading.className = "quest-heading";
    const title = document.createElement("h3");
    title.textContent = `Уровень ${reward.level}`;
    const status = document.createElement("span");
    status.className = reward.unlocked ? "tag" : "tag lock";
    status.textContent = !reward.unlocked
      ? "ВПЕРЕДИ"
      : "ДОСТИГНУТО";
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
  const recipeSelect = document.getElementById("forge-recipe");
  const previousRecipe = recipeSelect.value;
  recipeSelect.replaceChildren(...gameState.gear_recipes.map(recipe => new Option(recipe.label, recipe.id)));
  if (gameState.gear_recipes.some(recipe => recipe.id === previousRecipe)) recipeSelect.value = previousRecipe;
  const gemSelect = document.getElementById("forge-gem");
  const previousGem = gemSelect.value;
  gemSelect.replaceChildren(...gameState.gear_gems.map(gem => new Option(gem.label, gem.value)));
  if (gameState.gear_gems.some(gem => gem.value === previousGem)) gemSelect.value = previousGem;
  updateForgeDetails();
}

function renderEnchanting(data) {
  const isEnchanter = [data.profile.profession, data.profile.second_profession, data.profile.third_profession].includes("enchanter");
  const items = data.gear.filter(item => item.slot !== "staff" && !item.reserved);
  const select = document.getElementById("enchant-item");
  const previous = select.value;
  select.replaceChildren(...items.map(item => new Option(item.label, item.id)));
  if (items.some(item => String(item.id) === previous)) select.value = previous;
  document.querySelector("#enchant-own-form button").disabled = !isEnchanter || !items.length;
  document.querySelector("#enchant-offer-form button").disabled = !isEnchanter;
  const offers = document.getElementById("enchant-offers");
  offers.replaceChildren(...data.enchantment_offers.map(offer => {
    const row = document.createElement("article");
    row.className = "quest-card";
    const title = document.createElement("h3");
    title.textContent = `${offer.owner}: ${offer.effect_label} · ${offer.price} монет`;
    row.append(title);
    if (!offer.is_owner) {
      const itemSelect = document.createElement("select");
      itemSelect.setAttribute("aria-label", "Предмет для зачарования");
      const eligible = items.filter(item => !item.enchantments.includes(offer.effect) &&
        (offer.effect !== "durability" || item.durability !== null));
      itemSelect.replaceChildren(...eligible.map(item => new Option(item.label, item.id)));
      row.append(itemSelect);
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button small";
    button.textContent = offer.is_owner ? "Закрыть" : "Заказать";
    button.dataset.enchantOffer = String(offer.id);
    button.dataset.enchantAction = offer.is_owner ? "cancel" : "purchase";
    button.disabled = !offer.is_owner && row.querySelector("select").options.length === 0;
    row.append(button);
    return row;
  }));
  if (!data.enchantment_offers.length) offers.textContent = "Пока нет предложений.";
}

function updateForgeDetails() {
  const recipe = gameState.gear_recipes.find(item => item.id === document.getElementById("forge-recipe").value);
  const gem = document.getElementById("forge-gem");
  const reinforced = document.getElementById("forge-reinforced");
  gem.disabled = !recipe.gem;
  reinforced.disabled = !recipe.reinforce;
  if (!recipe.reinforce) reinforced.checked = false;
  const profession = gameState.profile;
  document.querySelector("#forge-form button").disabled =
    ![profession.profession, profession.second_profession, profession.third_profession].includes("blacksmith") ||
    gameState.action_quota.remaining === 0;
  const ingredients = recipe.ingredients.map(item => `${item.quantity} ${item.label}`).join(" + ");
  document.getElementById("forge-details").textContent =
    `Требуется: ${ingredients}${recipe.gem ? " + 1 выбранный камень" : ""}. ` +
    `Прочность: ${recipe.durability === null ? "не изнашивается" : recipe.durability + (reinforced.checked ? 10 : 0)}.` +
    (recipe.power ? ` Бонус: +${recipe.power}.` : "");
}

// Показывает лимит опыта и автоматически обновляет его, когда действие освободится.
function renderActionQuota(quota) {
  clearTimeout(quotaRefreshTimer);
  let message = `Действия за последний час: ${quota.used}/${quota.limit}. Осталось ${quota.remaining}.`;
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
        quantity.max = Math.min(requirement.remaining, available, 99);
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

function renderSettlementLeaderboards(leaderboards, currentId) {
  for (const [id, rows, monthly] of [
    ["ranking-all-time", leaderboards.all_time, false],
    ["ranking-monthly", leaderboards.monthly, true]
  ]) {
    const body = document.getElementById(id);
    body.replaceChildren(...rows.map((entry, index) => {
      const row = document.createElement("tr");
      row.classList.toggle("current-settlement", entry.id === currentId);
      const score = monthly ? entry.monthly_xp : entry.score.toLocaleString("ru-RU", { maximumFractionDigits: 3 });
      [index + 1, entry.name, entry.level, entry.population, score].forEach(value => {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      });
      return row;
    }));
  }
}

function renderSupport(data) {
  const profile = data.profile;
  const professions = [profile.profession, profile.second_profession, profile.third_profession];
  const isWarrior = professions.includes("warrior");
  const isDoctor = professions.includes("doctor");
  const match = data.battle.battle;
  const fighting = match && !match.finished && match.fighters.some(fighter => fighter.user_id === profile.user_id);
  document.getElementById("health-status").textContent =
    `Здоровье: ${profile.health} / ${profile.max_health}. ${profile.illness_label ? `Болезнь: ${profile.illness_label}.` : "Болезней нет."} Простуда снижает сбор на 1, лихорадка — на 2.`;
  document.querySelector('[data-support="use_food"]').disabled = fighting || !data.inventory.food || profile.health >= profile.max_health;
  document.querySelector('[data-support="use_medicine"]').disabled =
    fighting || !data.inventory.medicine || (profile.health >= profile.max_health && !profile.illness);
  document.querySelector('[data-support="use_luck_potion"]').disabled =
    fighting || !data.inventory.luck_potion || profile.luck_gathering_actions > 0;
  document.getElementById("luck-status").textContent =
    `Зелий удачи: ${data.inventory.luck_potion}. Усиленных сборов осталось: ${profile.luck_gathering_actions}.`;
  document.getElementById("meal-effects").textContent =
    `К следующей битве: +${profile.next_battle_health_bonus} здоровья, +${profile.next_battle_attack_bonus} к удару. Активных грибных блюд: ${profile.gathering_meals.length}, напитков опыта: ${profile.experience_drinks.length}.`;
  document.getElementById("meal-list").replaceChildren(...data.foods.map(food => {
    const row = document.createElement("article");
    row.className = "quest-card";
    const title = document.createElement("h3");
    title.textContent = `${food.label}: ${data.inventory[food.resource]} шт.`;
    const detail = document.createElement("p");
    detail.textContent = food.description;
    const button = document.createElement("button");
    button.className = "button small";
    button.type = "button";
    button.dataset.eatFood = food.id;
    button.textContent = food.kind === "experience" ? "Выпить" : "Съесть";
    button.disabled = fighting || !data.inventory[food.resource] ||
      (food.kind === "health" && profile.health >= profile.max_health);
    row.append(title, detail, button);
    return row;
  }));
  const gearList = document.getElementById("gear-list");
  gearList.replaceChildren(...data.gear.map(item => {
    const row = document.createElement("article");
    row.className = "quest-card";
    const title = document.createElement("h3");
    title.textContent = item.label;
    const details = document.createElement("p");
    details.textContent = `${item.durability === null ? "Не изнашивается" : `Прочность: ${item.durability}/${item.max_durability}`}. ${item.reserved ? "Зарезервировано на обмен." : item.equipped ? "Надето." : "В сумке."}`;
    const button = document.createElement("button");
    button.className = "button small";
    button.type = "button";
    button.dataset.gearToggle = String(item.id);
    button.textContent = item.equipped ? "Снять" : "Надеть";
    button.disabled = fighting || item.reserved;
    row.append(title, details, button);
    return row;
  }));
  if (!data.gear.length) gearList.textContent = "Индивидуального снаряжения пока нет.";
  const select = document.getElementById("treat-target");
  const previous = select.value;
  select.replaceChildren(...data.residents.map(resident =>
    new Option(`${resident.name}: ${resident.health}/${resident.max_health}${resident.illness ? ` · ${resident.illness}` : ""}`, resident.id)
  ));
  if (data.residents.some(resident => String(resident.id) === previous)) select.value = previous;
  document.querySelector("#treat-form button").disabled = !isDoctor || !data.inventory.medicine;
  const symptoms = profile.diagnosis_symptoms;
  document.getElementById("diagnosis-symptoms").textContent = symptoms
    ? `Симптомы: ${symptoms}`
    : isDoctor ? "Начни осмотр нового пациента." : "Практика доступна профессии «Доктор».";
  document.querySelector('[data-support="diagnosis_start"]').disabled = !isDoctor || Boolean(symptoms) || data.action_quota.remaining === 0;
  document.getElementById("diagnosis-choice").disabled = !isDoctor || !symptoms || data.action_quota.remaining === 0;
  document.querySelector("#diagnosis-form button").disabled = !isDoctor || !symptoms || data.action_quota.remaining === 0;
  document.getElementById("warrior-training").textContent = isWarrior
    ? `Тренировки: +${(profile.strength_training / 10).toFixed(1).replace(".", ",")} к силе и +${profile.health_training} к здоровью. Каждая тренировка расходует действие, даёт 24 опыта и +0,1 к силе либо +1 к здоровью. За уровень: +1 к силе и +5 к здоровью. Снаряжение: ${profile.equipment_ready ? "готово" : "нет"}, боевое зелье: ${profile.battle_potion_ready ? "готово" : "нет"}.`
    : "Выбери профессию «Воин», чтобы тренироваться и участвовать в битвах.";
  document.querySelectorAll("[data-train]").forEach(button => { button.disabled = !isWarrior || fighting || data.action_quota.remaining === 0; });
  document.querySelector('[data-support="equip"]').disabled = !isWarrior || fighting || profile.equipment_ready || !data.inventory.equipment;
  document.querySelector('[data-support="prepare_potion"]').disabled = !isWarrior || fighting || profile.battle_potion_ready || !data.inventory.battle_potion;
  const list = document.getElementById("support-recipes");
  list.replaceChildren(...data.support_recipes.map(recipe => {
    const row = document.createElement("article");
    row.className = "quest-card";
    const title = document.createElement("h3");
    title.textContent = recipe.result;
    const detail = document.createElement("p");
    const profession = data.professions.find(item => item.value === recipe.profession);
    detail.textContent = `${profession.label}: ${recipe.ingredients.map(item => `${item.quantity} ${item.label}`).join(" + ")}`;
    const button = document.createElement("button");
    button.className = "button small";
    button.type = "button";
    button.dataset.recipe = recipe.id;
    button.textContent = "Создать";
    button.disabled = !professions.includes(recipe.profession) || data.action_quota.remaining === 0;
    row.append(title, detail, button);
    return row;
  }));
}

function renderBattle(data) {
  const match = data.battle.battle;
  const next = new Date(data.battle.next_at);
  document.getElementById("battle-next").textContent = `Следующий тур: ${next.toLocaleString("ru-RU")}.`;
  const content = document.getElementById("battle-content");
  if (!match) {
    const empty = document.createElement("p");
    empty.className = "page-subtitle";
    empty.textContent = "Битв твоего поселения пока нет.";
    content.replaceChildren(empty);
    return;
  }
  const title = document.createElement("h2");
  title.textContent = `${match.first} — ${match.second}`;
  const status = document.createElement("p");
  status.className = "page-subtitle";
  const current = match.fighters.find(fighter => fighter.user_id === match.current_user_id);
  status.textContent = match.finished
    ? (match.winner ? `Победило поселение «${match.winner}».` : "Ничья.")
    : `Ход: ${current ? current.name : "ожидание"}. До ${new Date(match.deadline).toLocaleString("ru-RU")}.`;
  const list = document.createElement("div");
  list.className = "quest-list";
  match.fighters.forEach(fighter => {
    const row = document.createElement("article");
    row.className = "quest-card";
    const label = document.createElement("span");
    label.textContent = `${fighter.name} · ${fighter.health}/${fighter.max_health} здоровья · удар ${fighter.attack_min}–${fighter.attack_max}`;
    row.append(label);
    if (!match.finished && match.current_user_id === data.profile.user_id &&
        fighter.settlement_id !== data.profile.settlement.id && fighter.health > 0) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button small";
      button.dataset.battleTarget = fighter.user_id;
      button.textContent = "Ударить";
      row.append(button);
    }
    list.append(row);
  });
  const historyTitle = document.createElement("h3");
  historyTitle.textContent = "История битвы";
  const history = document.createElement("ul");
  history.className = "battle-history";
  match.events.forEach(message => {
    const item = document.createElement("li");
    item.textContent = message;
    history.append(item);
  });
  content.replaceChildren(title, status, list, historyTitle, history);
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
  card.dataset.profession = resourceProfessions[offer.offered_resource] ||
    resourceProfessions[offer.wanted_resource] || offer.profession;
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
  const previousSettlementId = gameState && gameState.profile.settlement.id;
  gameState = data;
  const profile = data.profile;
  data.resources.forEach(resource => {
    resourceIcons[resource.value] = resource.icon;
    resourceProfessions[resource.value] = resource.profession;
  });
  resourceIcons.coins = "🪙";
  resourceIcons.gear = "🛠️";
  resourceProfessions.gear = "blacksmith";
  document.querySelector(".user-name").textContent = `${profile.username} · ${profile.settlement.name}`;
  document.querySelector(".user-rank").textContent = `${profile.profession_label} · уровень ${profile.level}`;
  document.querySelector(".avatar").textContent = profile.username.trim().charAt(0).toUpperCase();
  document.getElementById("overview-title").textContent = `Добро пожаловать, ${profile.username}`;
  document.getElementById("sidebar-settlement").textContent = profile.settlement.name;
  document.getElementById("settlement-current").textContent = `Ты проживаешь в поселении «${profile.settlement.name}».`;
  document.getElementById("settlement-progress").textContent =
    `Уровень поселения: ${profile.settlement.level}. До следующего: ${profile.settlement.completed} из ${profile.settlement.required} проектов. Одновременно доступно: ${profile.settlement.active_limit}.`;
  const settlement = profile.settlement;
  document.getElementById("treasury-status").textContent =
    `В казне: ${settlement.treasury} монет. Невыплаченные награды поселения: ${settlement.pending_rewards}. Твои ожидаемые награды во всех поселениях: ${settlement.personal_pending_rewards}.`;
  document.getElementById("mayor-status").textContent = settlement.mayor_name
    ? `Мэр: ${settlement.mayor_name}, уровень ${settlement.mayor_level}, опыт ${settlement.mayor_xp}/${settlement.mayor_xp_required}.`
    : "Мэр ещё не назначен.";
  document.getElementById("mint-coins").disabled =
    !settlement.is_mayor || !data.inventory.gold || data.action_quota.remaining === 0;
  const npcSelect = document.getElementById("npc-sale-resource");
  const npcSelected = npcSelect.value;
  npcSelect.replaceChildren(...data.resources.map(resource => new Option(resource.label, resource.value)));
  if (data.npc_prices[npcSelected]) npcSelect.value = npcSelected;
  renderNpcPrice(data);
  renderNpcGear(data);
  document.getElementById("settlement-projects-heading").textContent = `Проекты: ${profile.settlement.name}`;
  document.getElementById("season-name").textContent = `☼ ${data.season.name}`;
  const seasonEnd = new Date(data.season.ends_at);
  document.getElementById("season-details").textContent =
    `Сезон до ${seasonEnd.toLocaleString("ru-RU")}: ${data.season.profession_labels.join(", ")} получают +${data.season.bonus} к добыче. Изготовление зелий не усиливается.`;
  clearTimeout(seasonRefreshTimer);
  seasonRefreshTimer = setTimeout(
    () => refreshState().catch(error => showToast(error.message)),
    Math.max(1000, seasonEnd.getTime() - Date.now() + 1000)
  );
  const select = document.getElementById("settlement-select");
  const selectedSettlement = select.value;
  select.replaceChildren(...data.settlements.map(settlement => new Option(settlement.name, settlement.id)));
  select.value = previousSettlementId === profile.settlement.id &&
    data.settlements.some(settlement => String(settlement.id) === selectedSettlement)
    ? selectedSettlement : String(profile.settlement.id);
  const createForm = document.getElementById("settlement-create-form");
  createForm.querySelector("input").disabled = !profile.can_create_settlement;
  createForm.querySelector("button").disabled = !profile.can_create_settlement;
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
  const rewardSelect = document.getElementById("reward-profession");
  const selectedReward = rewardSelect.value || profile.profession;
  rewardSelect.replaceChildren(...data.professions
    .filter(profession => profile.profession_progress[profession.value])
    .map(profession => new Option(profession.label, profession.value)));
  rewardSelect.value = profile.profession_progress[selectedReward] ? selectedReward : profile.profession;
  renderLevelRewards(data.profession_rewards[rewardSelect.value], profile, rewardSelect.value);
  renderActionQuota(data.action_quota);
  renderPersonalQuests(data.personal_quests);
  renderSettlementProjects(data.settlement_projects);
  renderSettlementLeaderboards(data.settlement_leaderboards, profile.settlement.id);
  renderSupport(data);
  renderEnchanting(data);
  const clothing = document.getElementById("prepare-clothing");
  const selectedClothing = clothing.value;
  const availableClothing = data.clothing_resources.filter(item => data.inventory[item.value] > 0);
  clothing.replaceChildren(...availableClothing.map(item => new Option(`${item.label} · ${data.inventory[item.value]} шт.`, item.value)));
  if (availableClothing.some(item => item.value === selectedClothing)) clothing.value = selectedClothing;
  document.querySelector("#prepare-clothing-form button").disabled = !availableClothing.length;
  renderBattle(data);
  renderOffers(data.offers);
  renderFeaturedOffer(data.offers);
  renderHistory(data.history);
}

function npcPriceDescription(price) {
  const rate = price.base - Math.floor(price.sold / 10);
  const label = rate >= 1 ? `${rate} монет за единицу` : `1 монета за ${2 - rate} единиц`;
  return `Продано за час: ${price.sold}. Следующая цена: ${label}. Каждые 10 единиц цена снижается; итог сделки должен составлять целое число монет. Скупщик платит из казны.`;
}

function renderNpcPrice(data) {
  const resource = document.getElementById("npc-sale-resource").value;
  document.getElementById("npc-sale-price").textContent = npcPriceDescription(data.npc_prices[resource]);
}

function renderNpcGear(data) {
  const types = new Map(data.gear.filter(item => item.tradeable).map(item => [item.recipe, item.recipe_label]));
  const typeSelect = document.getElementById("npc-gear-type");
  const previousType = typeSelect.value;
  typeSelect.replaceChildren(...Array.from(types, ([recipe, label]) => new Option(label, recipe)));
  if (types.has(previousType)) typeSelect.value = previousType;
  const itemSelect = document.getElementById("npc-gear-items");
  const selectedIds = new Set(Array.from(itemSelect.selectedOptions, option => option.value));
  const items = data.gear.filter(item => item.tradeable && item.recipe === typeSelect.value);
  itemSelect.replaceChildren(...items.map(item => {
    const condition = item.durability === null ? "не изнашивается" : `прочность ${item.durability}/${item.max_durability}`;
    const status = item.equipped ? " · надето" : item.reserved ? " · зарезервировано" : "";
    const option = new Option(`${item.label} · ${condition}${status}`, item.id);
    option.disabled = item.equipped || item.reserved;
    option.selected = !option.disabled && selectedIds.has(String(item.id));
    return option;
  }));
  document.querySelector("#npc-gear-sale-form button").disabled = !items.some(item => !item.equipped && !item.reserved);
  document.getElementById("npc-gear-price").textContent = items.length
    ? `${npcPriceDescription(data.npc_prices[items[0].npc_sale_key])} Прочность и чары на цену не влияют.`
    : "Подходящего снаряжения пока нет. Личную удочку продать нельзя.";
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
document.getElementById("level-reward-toggle").addEventListener("click", () => {
  showAllLevelRewards = !showAllLevelRewards;
  const profession = document.getElementById("reward-profession").value;
  renderLevelRewards(gameState.profession_rewards[profession], gameState.profile, profession);
});
document.getElementById("reward-profession").addEventListener("change", event => {
  showAllLevelRewards = false;
  const profession = event.target.value;
  renderLevelRewards(gameState.profession_rewards[profession], gameState.profile, profession);
});

// Один обработчик на контейнер обслуживает кнопки выбора профессий и ремесленные действия.
document.getElementById("profession-grid").addEventListener("click", event => {
  const recipeButton = event.target.closest("[data-profession-recipe]");
  if (recipeButton) {
    mutate("/api/support/", { action: "craft", recipe: recipeButton.dataset.professionRecipe });
    return;
  }
  const trainButton = event.target.closest("[data-profession-train]");
  if (trainButton) {
    mutate("/api/support/", { action: "train", kind: trainButton.dataset.professionTrain });
    return;
  }
  const viewButton = event.target.closest("[data-profession-view]");
  if (viewButton) {
    goTo(viewButton.dataset.professionView);
    return;
  }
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
  mutate("/api/action/", {
    action: "use_wisdom_potion",
    profession: document.getElementById("wisdom-profession").value
  });
});

// Открытие и закрытие диалога создания торгового предложения.
document.getElementById("open-order").addEventListener("click", () => dialog.showModal());
document.getElementById("close-dialog").addEventListener("click", () => dialog.close());
document.getElementById("cancel-dialog").addEventListener("click", () => dialog.close());

// Проверяет форму предложения, отправляет её и очищает после успешной публикации.
document.getElementById("order-form").addEventListener("submit", async event => {
  event.preventDefault();
  const offered = document.getElementById("offer-item").value;
  const gearId = offered.startsWith("gear:") ? Number(offered.slice(5)) : null;
  const payload = {
    offered_resource: gearId === null ? offered : "gear",
    offered_gear_id: gearId,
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
    document.getElementById("offer-amount").disabled = false;
    document.getElementById("offer-amount").value = 1;
    document.getElementById("offer-want-amount").value = 1;
    await refreshState();
    showToast(result.message, true);
  } catch (error) {
    showToast(error.message);
  }
});

document.getElementById("offer-item").addEventListener("change", event => {
  const amount = document.getElementById("offer-amount");
  amount.disabled = event.target.value.startsWith("gear:");
  if (amount.disabled) amount.value = 1;
});
document.getElementById("forge-recipe").addEventListener("change", updateForgeDetails);
document.getElementById("forge-reinforced").addEventListener("change", updateForgeDetails);
document.getElementById("forge-form").addEventListener("submit", event => {
  event.preventDefault();
  const recipe = gameState.gear_recipes.find(item => item.id === document.getElementById("forge-recipe").value);
  mutate("/api/gear/", {
    action: "forge", recipe: recipe.id,
    reinforced: document.getElementById("forge-reinforced").checked,
    gem: recipe.gem ? document.getElementById("forge-gem").value : ""
  });
});
document.getElementById("prepare-clothing-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/gear/", { action: "prepare_clothing", resource: document.getElementById("prepare-clothing").value });
});
document.getElementById("enchant-own-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/enchant/", {
    action: "own", item_id: Number(document.getElementById("enchant-item").value),
    effect: document.getElementById("enchant-effect").value
  });
});
document.getElementById("enchant-offer-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/enchant/", {
    action: "publish", effect: document.getElementById("enchant-offer-effect").value,
    price: Number(document.getElementById("enchant-price").value)
  });
});
document.getElementById("enchant-offers").addEventListener("click", event => {
  const button = event.target.closest("[data-enchant-offer]");
  if (!button) return;
  const select = button.parentElement.querySelector("select");
  mutate("/api/enchant/", {
    action: button.dataset.enchantAction, offer_id: Number(button.dataset.enchantOffer),
    item_id: select ? Number(select.value) : null
  });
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

document.getElementById("settlement-join-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/settlements/join/", {
    settlement_id: Number(document.getElementById("settlement-select").value)
  });
});

document.getElementById("settlement-create-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const result = await requestJson("/api/settlements/create/", {
      method: "POST",
      body: JSON.stringify({ name: document.getElementById("settlement-name").value })
    });
    event.target.reset();
    await refreshState();
    showToast(result.message, true);
  } catch (error) {
    showToast(error.message);
  }
});

document.getElementById("mint-coins").addEventListener("click", () => {
  mutate("/api/economy/", { action: "mint" });
});
document.getElementById("treasury-donate-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/economy/", { action: "donate", amount: Number(document.getElementById("treasury-donation").value) });
});
document.getElementById("npc-sale-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/economy/", {
    action: "sell",
    resource: document.getElementById("npc-sale-resource").value,
    quantity: Number(document.getElementById("npc-sale-quantity").value)
  });
});
document.getElementById("npc-sale-resource").addEventListener("change", () => renderNpcPrice(gameState));
document.getElementById("npc-gear-type").addEventListener("change", () => renderNpcGear(gameState));
document.getElementById("npc-gear-sale-form").addEventListener("submit", event => {
  event.preventDefault();
  const itemIds = Array.from(document.getElementById("npc-gear-items").selectedOptions, option => Number(option.value));
  mutate("/api/economy/", { action: "sell_gear", item_ids: itemIds });
});

document.getElementById("view-health").addEventListener("click", event => {
  const recipe = event.target.closest("[data-recipe]");
  const food = event.target.closest("[data-eat-food]");
  const gear = event.target.closest("[data-gear-toggle]");
  const training = event.target.closest("[data-train]");
  const action = event.target.closest("[data-support]");
  if (recipe) mutate("/api/support/", { action: "craft", recipe: recipe.dataset.recipe });
  else if (food) mutate("/api/support/", { action: "eat", food: food.dataset.eatFood });
  else if (gear) mutate("/api/gear/", { action: "toggle", item_id: Number(gear.dataset.gearToggle) });
  else if (training) mutate("/api/support/", { action: "train", kind: training.dataset.train });
  else if (action) mutate("/api/support/", { action: action.dataset.support });
});

document.getElementById("treat-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate("/api/support/", { action: "treat", user_id: Number(document.getElementById("treat-target").value) });
});

document.getElementById("diagnosis-form").addEventListener("submit", event => {
  event.preventDefault();
  const select = document.getElementById("diagnosis-choice");
  mutate("/api/support/", { action: "diagnosis_answer", diagnosis: select.value });
  select.value = "";
});

document.getElementById("battle-content").addEventListener("click", event => {
  const button = event.target.closest("[data-battle-target]");
  if (button && gameState.battle.battle) {
    mutate("/api/battle/strike/", { battle_id: gameState.battle.battle.id, target_id: Number(button.dataset.battleTarget) });
  }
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
setInterval(() => {
  if (!document.hidden && document.getElementById("view-battle").classList.contains("active")) {
    refreshState().catch(error => showToast(error.message));
  }
}, 30000);
