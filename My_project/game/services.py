"""Игровые правила и атомарные операции над профилем, ресурсами и сделками."""

from datetime import date, datetime, time, timedelta
from fractions import Fraction
from math import ceil
from random import choice, randint

from django.db import transaction
from django.db.models import Count, F, Max, Q, Sum
from django.utils import timezone

from .constants import (
    GEAR_RECIPES, NPC_GEAR_PRICES, NPC_PRICES, PERSONAL_QUESTS, PROFESSION_DETAILS, REWARD_LEVELS, SEASONS,
    SETTLEMENT_PROJECT_TEMPLATES, level_reward, npc_gear_sale_key,
)
from .models import (
    Inventory,
    Gear,
    MayorOffice,
    NpcSale,
    PlayerProfile,
    PlayerQuest,
    Profession,
    ProfessionAction,
    ProjectRequirement,
    Settlement,
    SettlementContribution,
    SettlementProject,
    TradeOffer,
    TradeReceipt,
    TreasuryDebt,
)

# Лимит общий для сбора и крафта; период считается скользящим, а не календарным.
ACTION_LIMIT = 5
ACTION_WINDOW = timedelta(hours=1)
SEASON_BONUS = 2
# По описанию профессий строится таблица допустимых действий и выдаваемых ресурсов.
ACTION_PROFESSIONS = {
    action: (profession, resource)
    for profession, details in PROFESSION_DETAILS.items()
    for action, resource, _ in details["actions"]
}
RARE_GATHERING = {
    "mine_gems": (Inventory.Resource.DIAMOND, Inventory.Resource.SAPPHIRE,
                  Inventory.Resource.EMERALD, Inventory.Resource.RUBY),
    "quarry_gems": (Inventory.Resource.AMETHYST, Inventory.Resource.SAPPHIRE,
                    Inventory.Resource.EMERALD, Inventory.Resource.RUBY),
}
SINGLE_GATHERING = {Inventory.Resource.GOLD, Inventory.Resource.CRYSTALS}
class GameRuleError(Exception):
    """Ошибка игрового правила, которую можно безопасно показать игроку."""

    pass


class ActionLimitError(GameRuleError):
    """Игровое действие отклонено из-за исчерпанного часового лимита."""

    pass


def get_current_season():
    """Определяет сезон по неделе в часовом поясе проекта, начиная с понедельника."""
    now = timezone.localtime()
    monday = now.date() - timedelta(days=now.weekday())
    week = (monday - date(2026, 1, 5)).days // 7
    name, professions = SEASONS[week % len(SEASONS)]
    next_monday = monday + timedelta(days=7)
    ends_at = timezone.make_aware(datetime.combine(next_monday, time.min))
    return {
        "name": name,
        "professions": professions,
        "profession_labels": [dict(Profession.choices)[profession] for profession in professions],
        "bonus": SEASON_BONUS,
        "ends_at": ends_at.isoformat(),
    }


def _action_quota(user, now=None):
    """Возвращает число действий за последний час и время ближайшего освобождения."""
    now = now or timezone.now()
    recent_actions = list(
        ProfessionAction.objects.filter(user=user, created_at__gt=now - ACTION_WINDOW)
        .order_by("created_at")[:ACTION_LIMIT]
    )
    next_available_at = (
        recent_actions[0].created_at + ACTION_WINDOW
        if len(recent_actions) == ACTION_LIMIT
        else None
    )
    return {
        "limit": ACTION_LIMIT,
        "used": len(recent_actions),
        "remaining": ACTION_LIMIT - len(recent_actions),
        "next_available_at": next_available_at,
    }


def get_action_quota(user):
    """Подготавливает квоту действий к возврату через JSON API."""
    quota = _action_quota(user)
    if quota["next_available_at"] is not None:
        quota["next_available_at"] = quota["next_available_at"].isoformat()
    return quota


def _require_action_capacity(user):
    """Останавливает новое действие с опытом, если лимит уже исчерпан."""
    now = timezone.now()
    quota = _action_quota(user, now)
    if quota["remaining"] == 0:
        minutes = max(1, ceil((quota["next_available_at"] - now).total_seconds() / 60))
        raise ActionLimitError(
            f"Лимит: 5 действий за час. Попробуйте снова через {minutes} мин."
        )


def _record_action(user, action):
    """Сохраняет действие и удаляет записи, которые уже вышли из часового окна."""
    now = timezone.now()
    ProfessionAction.objects.filter(
        user=user,
        created_at__lte=now - ACTION_WINDOW,
    ).delete()
    ProfessionAction.objects.create(user=user, action=action)


def _settle_treasury_debts(settlement):
    for debt in TreasuryDebt.objects.select_for_update().filter(settlement=settlement).order_by("created_at", "pk"):
        if not settlement.treasury:
            break
        paid = min(settlement.treasury, debt.amount)
        settlement.treasury -= paid
        PlayerProfile.objects.filter(user_id=debt.user_id).update(coins=F("coins") + paid)
        if paid == debt.amount:
            debt.delete()
        else:
            debt.amount -= paid
            debt.save(update_fields=("amount",))
    settlement.save(update_fields=("treasury",))


def _reward_from_treasury(settlement, user_id, amount):
    if amount:
        TreasuryDebt.objects.create(settlement=settlement, user_id=user_id, amount=amount)
        _settle_treasury_debts(settlement)


def _increment_personal_quest(user, key):
    """Увеличивает прогресс поручения и начисляет награду при первом завершении."""
    definition = PERSONAL_QUESTS[key]
    quest, _ = PlayerQuest.objects.select_for_update().get_or_create(user=user, key=key)
    if quest.completed_at:
        return 0

    quest.progress = min(definition["goal"], quest.progress + 1)
    completed = quest.progress == definition["goal"]
    if completed:
        quest.completed_at = timezone.now()
        profile = PlayerProfile.objects.select_for_update().get(user=user)
        settlement = Settlement.objects.select_for_update().get(pk=profile.settlement_id)
        _reward_from_treasury(settlement, user.pk, definition["reward"])
    quest.save(update_fields=("progress", "completed_at"))
    return definition["reward"] if completed else 0


def get_personal_quest_state(user):
    """Возвращает список поручений игрока вместе с прогрессом и наградами."""
    saved_quests = {quest.key: quest for quest in PlayerQuest.objects.filter(user=user)}
    results = []
    for key, definition in PERSONAL_QUESTS.items():
        quest = saved_quests.get(key)
        if quest is None:
            quest, _ = PlayerQuest.objects.get_or_create(user=user, key=key)
        results.append(
            {
                "key": key,
                "title": definition["title"],
                "description": definition["description"],
                "progress": quest.progress,
                "goal": definition["goal"],
                "reward": definition["reward"],
                "completed": quest.completed_at is not None,
            }
        )
    return results


def settlement_progress(completed_count):
    """Вычисляет уровень и завершённые проекты, ещё не потраченные на повышение."""
    level = 1
    remaining = completed_count
    while remaining >= 1 + level // 5:
        remaining -= 1 + level // 5
        level += 1
    return {
        "level": level,
        "completed": remaining,
        "required": 1 + level // 5,
        "active_limit": 3 if level >= 100 else 2 if level >= 50 else 1,
    }


def get_settlement_leaderboards(now=None):
    """Сравнивает поселения по развитию на жителя и по вкладам текущего месяца."""
    now = timezone.localtime(now or timezone.now())
    start = timezone.make_aware(datetime.combine(now.date().replace(day=1), time.min))
    next_month = (now.date().replace(day=28) + timedelta(days=4)).replace(day=1)
    end = timezone.make_aware(datetime.combine(next_month, time.min))
    residents = dict(
        PlayerProfile.objects.values_list("settlement_id").annotate(total=Count("id"))
    )
    completed = dict(
        SettlementProject.objects.filter(completed_at__isnull=False)
        .values_list("settlement_id").annotate(total=Count("id"))
    )
    monthly = dict(
        SettlementContribution.objects.filter(created_at__gte=start, created_at__lt=end)
        .values_list("project__settlement_id").annotate(total=Sum("quantity"))
    )
    entries = []
    for settlement in Settlement.objects.all():
        population = residents.get(settlement.pk, 0)
        level = settlement_progress(completed.get(settlement.pk, 0))["level"]
        score = Fraction(level, population) if population else Fraction(0)
        entries.append({
            "id": settlement.pk,
            "name": settlement.name,
            "level": level,
            "population": population,
            "score": float(score),
            "monthly_xp": monthly.get(settlement.pk, 0),
            "_score": score,
        })
    all_time = sorted(
        entries, key=lambda row: (not row["population"], -row["_score"], -row["level"], row["name"].casefold(), row["id"])
    )
    by_month = sorted(
        entries, key=lambda row: (not row["population"], -row["monthly_xp"], row["name"].casefold(), row["id"])
    )
    def public(rows):
        return [{key: value for key, value in row.items() if key != "_score"} for row in rows]
    return {"all_time": public(all_time), "monthly": public(by_month), "month": start.date().isoformat()}


def _ensure_settlement_projects(settlement, progress):
    """Создаёт недостающие проекты при завершении этапа под блокировкой поселения."""
    pending = settlement.projects.filter(completed_at__isnull=True).count()
    if pending >= progress["active_limit"]:
        return
    starter = Settlement.objects.get(is_starter=True)
    originals = list(starter.projects.filter(order__lte=4).prefetch_related("requirements"))
    templates = list(SETTLEMENT_PROJECT_TEMPLATES) + [
        (project.title, project.description, project.reward_coins,
         tuple((item.resource, item.quantity) for item in project.requirements.all()))
        for project in originals
    ]
    next_order = (settlement.projects.aggregate(value=Max("order"))["value"] or 0) + 1
    for order in range(next_order, next_order + progress["active_limit"] - pending):
        title, description, reward, requirements = choice(templates)
        discount = settlement.project_discounts > 0
        project = SettlementProject.objects.create(
            settlement=settlement, slug=f"generated-{order}", title=title,
            description=description, order=order, reward_coins=reward,
        )
        ProjectRequirement.objects.bulk_create(
            ProjectRequirement(
                project=project, resource=resource,
                quantity=max(1, (((quantity * (progress["level"] + 9) + 9) // 10) * (80 if discount else 100) + 99) // 100),
            )
            for resource, quantity in requirements
        )
        if discount:
            settlement.project_discounts -= 1
            settlement.save(update_fields=("project_discounts",))


def get_settlement_project_state(settlement):
    """Собирает активные, ожидающие и последние завершённые проекты."""
    completed_count = settlement.projects.filter(completed_at__isnull=False).count()
    progress = settlement_progress(completed_count)
    recent_completed = list(
        settlement.projects.filter(completed_at__isnull=False).order_by("-order")
        .values_list("id", flat=True)[:5]
    )
    projects = list(
        SettlementProject.objects.filter(settlement=settlement)
        .filter(Q(completed_at__isnull=True) | Q(id__in=recent_completed))
        .prefetch_related("requirements").order_by("order")
    )
    totals = {
        (row["project_id"], row["resource"]): row["total"]
        for row in SettlementContribution.objects.filter(
            project__in=projects
        ).values("project_id", "resource").annotate(total=Sum("quantity"))
    }
    resource_labels = dict(Inventory.Resource.choices)
    active_ids = {
        project.pk for project in
        [project for project in projects if project.completed_at is None][:progress["active_limit"]]
    }
    return [
        {
            "id": project.pk,
            "title": project.title,
            "description": project.description,
            "status": (
                "completed"
                if project.completed_at
                else "active"
                if project.pk in active_ids
                else "locked"
            ),
            "reward_coins": project.reward_coins,
            "requirements": [
                {
                    "resource": requirement.resource,
                    "label": resource_labels[requirement.resource],
                    "required": requirement.quantity,
                    "contributed": totals.get((project.pk, requirement.resource), 0),
                    "remaining": max(
                        0,
                        requirement.quantity
                        - totals.get((project.pk, requirement.resource), 0),
                    ),
                }
                for requirement in project.requirements.all()
            ],
        }
        for project in projects
    ]


@transaction.atomic
def create_settlement(user, name):
    from .contests import lock_clock
    lock_clock()
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if user.battle_fighters.filter(battle__finished_at__isnull=True).exists():
        raise GameRuleError("Во время битвы нельзя покинуть поселение.")
    if profile.highest_profession_level < 75:
        raise GameRuleError("Создание поселения доступно с 75 уровня.")
    if not isinstance(name, str):
        raise GameRuleError("Введите название поселения.")
    name = " ".join(name.split())
    if not 1 <= len(name) <= 50:
        raise GameRuleError("Название поселения должно содержать от 1 до 50 символов.")
    name_key = name.casefold()
    if Settlement.objects.filter(name_key=name_key).exists():
        raise GameRuleError("Поселение с таким названием уже существует.")

    starter = Settlement.objects.get(is_starter=True)
    templates = list(starter.projects.filter(order__lte=4).prefetch_related("requirements").order_by("order"))
    if not templates:
        raise GameRuleError("Не найдены шаблоны проектов поселения.")
    settlement = Settlement.objects.create(name=name, name_key=name_key, owner=user)
    MayorOffice.objects.create(settlement=settlement, user=user)
    for template in templates:
        project = SettlementProject.objects.create(
            settlement=settlement, slug=template.slug, title=template.title,
            description=template.description, order=template.order,
            reward_coins=template.reward_coins,
        )
        ProjectRequirement.objects.bulk_create(
            ProjectRequirement(project=project, resource=item.resource, quantity=item.quantity)
            for item in template.requirements.all()
        )
    profile.settlement = settlement
    profile.save(update_fields=("settlement",))
    return settlement


@transaction.atomic
def join_settlement(user, settlement_id):
    if type(settlement_id) is not int:
        raise GameRuleError("Выберите поселение из списка.")
    from .contests import lock_clock
    lock_clock()
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if user.battle_fighters.filter(battle__finished_at__isnull=True).exists():
        raise GameRuleError("Во время битвы нельзя покинуть поселение.")
    try:
        settlement = Settlement.objects.get(pk=settlement_id)
    except Settlement.DoesNotExist:
        raise GameRuleError("Поселение не найдено.")
    if profile.settlement_id == settlement.pk:
        raise GameRuleError("Вы уже проживаете в этом поселении.")
    profile.settlement = settlement
    profile.save(update_fields=("settlement",))
    return settlement


@transaction.atomic
def donate_to_treasury(user, amount):
    from .contests import lock_clock
    lock_clock()
    if type(amount) is not int or not 1 <= amount <= 1_000_000_000:
        raise GameRuleError("Введите целое число монет от 1 до 1000000000.")
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    settlement = Settlement.objects.select_for_update().get(pk=profile.settlement_id)
    if profile.coins < amount:
        raise GameRuleError("В кошельке недостаточно монет.")
    profile.coins -= amount
    profile.save(update_fields=("coins",))
    settlement.treasury += amount
    _settle_treasury_debts(settlement)
    return f"В казну внесено {amount} монет. Ожидающие награды выплачиваются по очереди."


@transaction.atomic
def mint_coins(user):
    from .contests import lock_clock
    lock_clock()
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    office = MayorOffice.objects.select_for_update().filter(user=user, settlement_id=profile.settlement_id).first()
    if office is None:
        raise GameRuleError("Чеканить монеты может только мэр своего текущего поселения.")
    _require_action_capacity(user)
    gold = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.GOLD)
    if gold.quantity < 1:
        raise GameRuleError("Для чеканки нужно 1 золото.")
    gold.quantity -= 1
    gold.save(update_fields=("quantity",))
    xp_gained = 48 + 4 * len(profile.experience_drinks)
    if profile.experience_drinks:
        profile.experience_drinks = [remaining - 1 for remaining in profile.experience_drinks if remaining > 1]
    profile.coins += 5
    profile.save(update_fields=("coins", "experience_drinks"))
    office.xp += xp_gained
    while office.xp >= 100 + max(0, office.level - 4) * 50:
        office.xp -= 100 + max(0, office.level - 4) * 50
        office.level += 1
    office.save(update_fields=("level", "xp"))
    _increment_personal_quest(user, "craftsman")
    _record_action(user, "mint_coins")
    return f"Отчеканено 5 личных монет. Мэр получил {xp_gained} опыта."


def _npc_sale_amount(user, resource, base, quantity):
    sold = NpcSale.objects.filter(
        user=user, resource=resource, created_at__gt=timezone.now() - ACTION_WINDOW,
    ).aggregate(total=Sum("quantity"))["total"] or 0
    price = Fraction(0)
    for index in range(sold, sold + quantity):
        stage = index // 10
        rate = base - stage
        price += Fraction(rate) if rate >= 1 else Fraction(1, 2 - rate)
    if price.denominator != 1 or price < 1:
        raise GameRuleError("Продайте полную партию: итоговая цена должна составлять целое число монет.")
    return price.numerator


def _pay_npc_sale(user, resource, quantity, amount):
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    settlement = Settlement.objects.select_for_update().get(pk=profile.settlement_id)
    if settlement.treasury < amount:
        raise GameRuleError("В казне поселения недостаточно монет для покупки.")
    settlement.treasury -= amount
    settlement.save(update_fields=("treasury",))
    profile.coins += amount
    profile.save(update_fields=("coins",))
    NpcSale.objects.create(user=user, resource=resource, quantity=quantity)


@transaction.atomic
def sell_to_npc(user, resource, quantity):
    from .contests import lock_clock
    lock_clock()
    if not isinstance(resource, str) or resource not in NPC_PRICES:
        raise GameRuleError("Выберите товар для продажи.")
    if type(quantity) is not int or not 1 <= quantity <= 10_000:
        raise GameRuleError("Количество должно быть целым числом от 1 до 10000.")
    item = Inventory.objects.select_for_update().get(user=user, resource=resource)
    if item.quantity < quantity:
        raise GameRuleError("В сумке недостаточно выбранного товара.")
    amount = _npc_sale_amount(user, resource, NPC_PRICES[resource], quantity)
    _pay_npc_sale(user, resource, quantity, amount)
    item.quantity -= quantity
    item.save(update_fields=("quantity",))
    return f"Продано {quantity} ед. «{item.get_resource_display()}» за {amount} монет из казны."


@transaction.atomic
def sell_gear_to_npc(user, item_ids):
    from .contests import lock_clock

    lock_clock()
    if (not isinstance(item_ids, list) or not 1 <= len(item_ids) <= 10_000
            or any(type(item_id) is not int or item_id < 1 for item_id in item_ids)
            or len(set(item_ids)) != len(item_ids)):
        raise GameRuleError("Выберите разные предметы снаряжения для продажи.")
    items = list(Gear.objects.select_for_update().filter(user=user, pk__in=item_ids).order_by("pk"))
    if len(items) != len(item_ids):
        raise GameRuleError("Некоторые предметы отсутствуют в вашей сумке.")
    recipe = items[0].recipe
    if recipe == "fishing_rod" or any(item.recipe != recipe for item in items):
        raise GameRuleError("Выберите продаваемые предметы одного вида; личную удочку продать нельзя.")
    if any(item.equipped for item in items):
        raise GameRuleError("Перед продажей снимите выбранное снаряжение.")
    if TradeOffer.objects.filter(offered_gear_id__in=item_ids, status=TradeOffer.Status.OPEN).exists():
        raise GameRuleError("Зарезервированные для обмена предметы продать нельзя.")
    resource = npc_gear_sale_key(recipe)
    if resource not in NPC_GEAR_PRICES:
        raise GameRuleError("Этот вид снаряжения нельзя продать скупщику.")
    amount = _npc_sale_amount(user, resource, NPC_GEAR_PRICES[resource], len(items))
    _pay_npc_sale(user, resource, len(items), amount)
    label = GEAR_RECIPES[recipe]["label"]
    Gear.objects.filter(pk__in=item_ids, user=user).delete()
    return f"Продано {len(items)} шт. «{label}» за {amount} монет из казны."


def get_npc_prices(user):
    sold = {
        row["resource"]: row["total"]
        for row in NpcSale.objects.filter(user=user, created_at__gt=timezone.now() - ACTION_WINDOW)
        .values("resource").annotate(total=Sum("quantity"))
    }
    return {
        resource: {"base": base, "sold": sold.get(resource, 0)}
        for resource, base in {**NPC_PRICES, **NPC_GEAR_PRICES}.items()
    }


def _award_xp(profile, amount, profession, *, is_action=True):
    """Начисляет опыт, повышает уровень и выдаёт награды достигнутых рубежей."""
    level_field, xp_field = profile.profession_fields(profession)
    drink_changed = is_action and bool(profile.experience_drinks)
    if drink_changed:
        amount += 4 * len(profile.experience_drinks)
        profile.experience_drinks = [remaining - 1 for remaining in profile.experience_drinks if remaining > 1]
    level = getattr(profile, level_field)
    xp = getattr(profile, xp_field) + amount
    leveled_up = False
    earned_rewards = []
    health_changed = False
    while xp >= 100 + max(0, level - 4) * 50:
        xp -= 100 + max(0, level - 4) * 50
        level += 1
        if profile.health > 0 and profession == Profession.WARRIOR:
            profile.health += 5
            health_changed = True
        leveled_up = True
        if level not in REWARD_LEVELS:
            continue
        reward_type, quantity, label = level_reward(profession, level)
        inventory = Inventory.objects.select_for_update().get(user_id=profile.user_id, resource=reward_type)
        inventory.quantity += quantity
        inventory.save(update_fields=("quantity",))
        earned_rewards.append(label)
    setattr(profile, level_field, level)
    setattr(profile, xp_field, xp)
    update_fields = [level_field, xp_field]
    if drink_changed:
        update_fields.append("experience_drinks")
    if health_changed:
        update_fields.append("health")
    profile.save(update_fields=update_fields)
    return leveled_up, earned_rewards, amount


@transaction.atomic
def perform_profession_action(user, action, selected_profession=None):
    """Выполняет разрешённое действие профессии и обновляет ресурсы, опыт и поручение."""
    from .contests import lock_clock
    lock_clock()
    if not isinstance(action, str):
        raise GameRuleError("Неизвестное ремесленное действие.")
    if action == "craft_potion":
        return craft_potion(user)
    if action == "craft_wisdom_potion":
        return craft_wisdom_potion(user)
    if action == "use_potion":
        return use_gathering_potion(user)
    if action == "use_wisdom_potion":
        return use_wisdom_potion(user, selected_profession)

    if action not in ACTION_PROFESSIONS:
        raise GameRuleError("Неизвестное ремесленное действие.")

    profession, resource = ACTION_PROFESSIONS[action]
    # Блокировки не дают параллельным запросам потратить одну и ту же квоту или предмет.
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if profession not in (
        profile.profession,
        profile.second_profession,
        profile.third_profession,
    ):
        raise GameRuleError("Сначала выберите эту профессию.")

    _require_action_capacity(user)
    if action in RARE_GATHERING:
        resource = choice(RARE_GATHERING[action])
    inventory = Inventory.objects.select_for_update().get(user=user, resource=resource)
    base_quantity = 1 if action in RARE_GATHERING or resource in SINGLE_GATHERING else 5
    quantity = base_quantity * (2 if profile.gathering_boost_actions else 1)
    if profession in get_current_season()["professions"]:
        quantity += SEASON_BONUS
    quantity = max(1, quantity - {"cold": 1, "fever": 2}.get(profile.illness, 0))
    if profile.luck_gathering_actions:
        quantity += randint(1, 3)
    if action not in RARE_GATHERING and profile.gathering_meals:
        quantity += len(profile.gathering_meals)
        profile.gathering_meals = [remaining - 1 for remaining in profile.gathering_meals if remaining > 1]
        profile.save(update_fields=("gathering_meals",))
    tool_slot = {
        Profession.MINER: Gear.Slot.PICKAXE,
        Profession.LUMBERJACK: Gear.Slot.AXE,
        Profession.HUNTER: Gear.Slot.BOW,
        Profession.FISHER: Gear.Slot.FISHING_ROD,
    }.get(profession)
    if tool_slot:
        from .gear import consume_equipped_gear
        quantity += consume_equipped_gear(user, tool_slot)
    inventory.quantity += quantity
    inventory.save(update_fields=("quantity",))
    if profile.gathering_boost_actions:
        profile.gathering_boost_actions -= 1
        profile.save(update_fields=("gathering_boost_actions",))
    if profile.luck_gathering_actions:
        profile.luck_gathering_actions -= 1
        profile.save(update_fields=("luck_gathering_actions",))
    leveled_up, level_rewards, xp_gained = _award_xp(profile, 24, profession)
    quest_reward = _increment_personal_quest(user, "craftsman")
    _record_action(user, action)
    from .health import maybe_contract_disease
    illness = maybe_contract_disease(profile)
    return {
        "leveled_up": leveled_up,
        "level": profile.profession_level(profession),
        "level_rewards": level_rewards,
        "resource": resource,
        "quantity": quantity,
        "quest_reward": quest_reward,
        "illness": illness,
        "xp_gained": xp_gained,
    }


@transaction.atomic
def use_gathering_potion(user):
    """Тратит зелье и включает удвоенную добычу на следующие пять сборов."""
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if profile.gathering_boost_actions:
        raise GameRuleError("Зелье уже действует. Сначала используй оставшиеся усиленные сборы.")
    potion = Inventory.objects.select_for_update().get(
        user=user,
        resource=Inventory.Resource.POTIONS,
    )
    if potion.quantity < 1:
        raise GameRuleError("В сумке нет зелья изобилия.")

    potion.quantity -= 1
    potion.save(update_fields=("quantity",))
    profile.gathering_boost_actions = 5
    profile.save(update_fields=("gathering_boost_actions",))
    return {
        "leveled_up": False,
        "level": profile.level,
        "resource": Inventory.Resource.POTIONS,
        "quantity": 0,
        "quest_reward": 0,
        "message": "Зелье выпито: следующие 5 сборов дадут двойную добычу, плюс сезонный бонус.",
    }


@transaction.atomic
def craft_wisdom_potion(user):
    """Создаёт зелье мудрости за грибы и кристалл, начисляя опыт."""
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if Profession.ALCHEMIST not in (
        profile.profession,
        profile.second_profession,
        profile.third_profession,
    ):
        raise GameRuleError("Для создания зелий нужна профессия «Алхимик».")

    mushrooms = Inventory.objects.select_for_update().get(
        user=user,
        resource=Inventory.Resource.MUSHROOMS,
    )
    crystals = Inventory.objects.select_for_update().get(
        user=user,
        resource=Inventory.Resource.CRYSTALS,
    )
    potions = Inventory.objects.select_for_update().get(
        user=user,
        resource=Inventory.Resource.WISDOM_POTIONS,
    )
    if mushrooms.quantity < 2 or crystals.quantity < 1:
        raise GameRuleError("Для зелья мудрости нужны 2 лесных гриба и 1 кристалл.")

    _require_action_capacity(user)
    mushrooms.quantity -= 2
    crystals.quantity -= 1
    potions.quantity += 1
    mushrooms.save(update_fields=("quantity",))
    crystals.save(update_fields=("quantity",))
    potions.save(update_fields=("quantity",))
    leveled_up, level_rewards, xp_gained = _award_xp(profile, 48, Profession.ALCHEMIST)
    quest_reward = _increment_personal_quest(user, "craftsman")
    _record_action(user, "craft_wisdom_potion")
    return {
        "leveled_up": leveled_up,
        "level": profile.profession_level(Profession.ALCHEMIST),
        "level_rewards": level_rewards,
        "resource": Inventory.Resource.WISDOM_POTIONS,
        "quantity": 1,
        "quest_reward": quest_reward,
        "message": f"Зелье мудрости создано. Получено {xp_gained} опыта.",
    }


@transaction.atomic
def use_wisdom_potion(user, profession):
    """Тратит зелье мудрости, начисляет опыт и учитывает часовой лимит."""
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if not isinstance(profession, str) or not profession or not profile.has_profession(profession):
        raise GameRuleError("Выберите освоенную профессию для зелья мудрости.")
    _require_action_capacity(user)
    potion = Inventory.objects.select_for_update().get(
        user=user,
        resource=Inventory.Resource.WISDOM_POTIONS,
    )
    if potion.quantity < 1:
        raise GameRuleError("В сумке нет зелья мудрости.")

    potion.quantity -= 1
    potion.save(update_fields=("quantity",))
    leveled_up, level_rewards, xp_gained = _award_xp(profile, 24, profession)
    _record_action(user, "use_wisdom_potion")
    return {
        "leveled_up": leveled_up,
        "level": profile.profession_level(profession),
        "level_rewards": level_rewards,
        "resource": Inventory.Resource.WISDOM_POTIONS,
        "quantity": 0,
        "quest_reward": 0,
        "message": f"Зелье мудрости выпито. Получено {xp_gained} опыта.",
    }


@transaction.atomic
def craft_potion(user):
    """Обменивает ингредиенты на зелье, начисляет опыт и учитывает лимит действий."""
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if Profession.ALCHEMIST not in (
        profile.profession,
        profile.second_profession,
        profile.third_profession,
    ):
        raise GameRuleError("Для создания зелий нужна профессия «Алхимик».")

    herbs = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.HERBS)
    ore = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.ORE)
    potions = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.POTIONS)
    if herbs.quantity < 2 or ore.quantity < 1:
        raise GameRuleError("Для зелья нужны 2 лунницы и 1 железная руда.")

    _require_action_capacity(user)
    herbs.quantity -= 2
    ore.quantity -= 1
    potions.quantity += 1
    herbs.save(update_fields=("quantity",))
    ore.save(update_fields=("quantity",))
    potions.save(update_fields=("quantity",))
    leveled_up, level_rewards, xp_gained = _award_xp(profile, 48, Profession.ALCHEMIST)
    quest_reward = _increment_personal_quest(user, "craftsman")
    _record_action(user, "craft_potion")
    return {
        "leveled_up": leveled_up,
        "level": profile.profession_level(Profession.ALCHEMIST),
        "level_rewards": level_rewards,
        "resource": Inventory.Resource.POTIONS,
        "quest_reward": quest_reward,
        "message": f"Зелье изобилия создано. Получено {xp_gained} опыта.",
    }


@transaction.atomic
def contribute_to_settlement(user, project_id, resource, quantity):
    """Вносит ресурс в активный общий проект и выплачивает награды участникам."""
    from .contests import lock_clock
    lock_clock()
    if type(project_id) is not int:
        raise GameRuleError("Обновите страницу и выберите текущий проект.")
    resource_values = {choice[0] for choice in Inventory.Resource.choices}
    if not isinstance(resource, str) or resource not in resource_values:
        raise GameRuleError("Выберите ресурс из списка.")
    if type(quantity) is not int or not 1 <= quantity <= 99:
        raise GameRuleError("Количество должно быть целым числом от 1 до 99.")

    profile = PlayerProfile.objects.select_for_update().get(user=user)
    settlement = Settlement.objects.select_for_update().get(pk=profile.settlement_id)
    progress = settlement_progress(settlement.projects.filter(completed_at__isnull=False).count())
    active_ids = list(
        settlement.projects.filter(completed_at__isnull=True)
        .order_by("order").values_list("id", flat=True)[:progress["active_limit"]]
    )
    if not active_ids:
        raise GameRuleError("Все проекты поселения уже завершены.")
    if project_id not in active_ids:
        raise GameRuleError("Проект уже изменился. Обновите страницу.")
    project = SettlementProject.objects.select_for_update().get(pk=project_id)

    requirement = (
        ProjectRequirement.objects.select_for_update()
        .filter(project=project, resource=resource)
        .first()
    )
    if requirement is None:
        raise GameRuleError("Для этого этапа проекта такой ресурс не требуется.")

    contributed = (
        SettlementContribution.objects.filter(project=project, resource=resource)
        .aggregate(total=Sum("quantity"))["total"]
        or 0
    )
    remaining = requirement.quantity - contributed
    if quantity > remaining:
        raise GameRuleError(f"Для проекта осталось внести не более {remaining} ед.")

    inventory = Inventory.objects.select_for_update().get(user=user, resource=resource)
    if inventory.quantity < quantity:
        raise GameRuleError(f"В сумке недостаточно ресурса «{inventory.get_resource_display()}».")

    inventory.quantity -= quantity
    inventory.save(update_fields=("quantity",))
    SettlementContribution.objects.create(
        project=project,
        user=user,
        resource=resource,
        quantity=quantity,
    )
    quest_reward = _increment_personal_quest(user, "helper")
    settlement.refresh_from_db(fields=("treasury",))

    requirements = list(ProjectRequirement.objects.filter(project=project))
    project_completed = all(
        (
            SettlementContribution.objects.filter(
                project=project,
                resource=item.resource,
            ).aggregate(total=Sum("quantity"))["total"]
            or 0
        )
        >= item.quantity
        for item in requirements
    )
    project_reward = 0
    if project_completed:
        project.completed_at = timezone.now()
        project.save(update_fields=("completed_at",))
        contributor_ids = SettlementContribution.objects.filter(project=project).values_list("user_id", flat=True).distinct()
        if project.reward_coins:
            TreasuryDebt.objects.bulk_create(
                TreasuryDebt(settlement=settlement, user_id=user_id, amount=project.reward_coins)
                for user_id in contributor_ids
            )
            _settle_treasury_debts(settlement)
        project_reward = project.reward_coins
        updated_progress = settlement_progress(
            settlement.projects.filter(completed_at__isnull=False).count()
        )
        _ensure_settlement_projects(settlement, updated_progress)

    messages = [f"Внесено {quantity} ед. ресурса «{inventory.get_resource_display()}»."]
    if quest_reward:
        messages.append(f"Личное поручение завершено: награда {quest_reward} монет выплачена или ожидает средств в казне.")
    if project_reward:
        messages.append(
            f"Проект «{project.title}» завершён! Награда участникам: по {project_reward} монет; при нехватке средств выплата откладывается."
        )
    if project_completed and updated_progress["level"] > progress["level"]:
        messages.append(f"Поселение достигло {updated_progress['level']} уровня!")
    return {
        "message": " ".join(messages),
        "project_completed": project_completed,
        "quest_reward": quest_reward,
        "project_reward": project_reward,
    }


@transaction.atomic
def create_trade_offer(user, offered_resource, offered_quantity, wanted_resource, wanted_quantity, offered_gear_id=None):
    """Проверяет обмен, резервирует предложенный ресурс и создаёт объявление."""
    from .contests import lock_clock
    lock_clock()
    resource_values = {choice[0] for choice in Inventory.Resource.choices} | {"coins"}
    if (
        not isinstance(offered_resource, str)
        or not isinstance(wanted_resource, str)
        or offered_resource not in resource_values | {"gear"}
        or wanted_resource not in resource_values
    ):
        raise GameRuleError("Выберите ресурсы из списка.")
    if offered_resource == wanted_resource:
        raise GameRuleError("Для обмена нужно выбрать разные ресурсы.")
    if type(offered_quantity) is not int or type(wanted_quantity) is not int:
        raise GameRuleError("Количество ресурсов должно быть целым числом.")
    if not 1 <= offered_quantity <= 1_000_000_000 or not 1 <= wanted_quantity <= 1_000_000_000:
        raise GameRuleError("Количество должно быть от 1 до 1000000000.")
    gear = None
    if offered_resource == "gear":
        if type(offered_gear_id) is not int or offered_quantity != 1:
            raise GameRuleError("Выберите один предмет снаряжения.")
        gear = Gear.objects.select_for_update().filter(pk=offered_gear_id, user=user).first()
        if gear is None:
            raise GameRuleError("Предмет не найден в вашей сумке.")
        if gear.recipe == "fishing_rod":
            raise GameRuleError("Личную удочку нельзя продать или обменять.")
        if gear.equipped or TradeOffer.objects.filter(offered_gear=gear, status=TradeOffer.Status.OPEN).exists():
            raise GameRuleError("Снимите предмет и убедитесь, что он не выставлен на обмен.")
    elif offered_gear_id is not None:
        raise GameRuleError("Предмет снаряжения не соответствует предложению.")
    elif offered_resource == "coins":
        profile = PlayerProfile.objects.select_for_update().get(user=user)
        if profile.coins < offered_quantity:
            raise GameRuleError("В кошельке недостаточно монет.")
        profile.coins -= offered_quantity
        profile.save(update_fields=("coins",))
    else:
        inventory = Inventory.objects.select_for_update().get(user=user, resource=offered_resource)
        if inventory.quantity < offered_quantity:
            raise GameRuleError(f"В сумке недостаточно ресурса «{inventory.get_resource_display()}».")
        inventory.quantity -= offered_quantity
        inventory.save(update_fields=("quantity",))
    return TradeOffer.objects.create(
        owner=user,
        offered_resource=offered_resource,
        offered_gear=gear,
        offered_quantity=offered_quantity,
        wanted_resource=wanted_resource,
        wanted_quantity=wanted_quantity,
    )


def _deliver_offered_item(offer, user):
    if offer.offered_resource == "gear":
        item = Gear.objects.select_for_update().filter(pk=offer.offered_gear_id, user=offer.owner, equipped=False).first()
        if item is None:
            raise GameRuleError("Зарезервированный предмет снаряжения недоступен.")
        item.user = user
        item.save(update_fields=("user",))
    else:
        item = Inventory.objects.select_for_update().get(user=user, resource=offer.offered_resource)
        item.quantity += offer.offered_quantity
        item.save(update_fields=("quantity",))


@transaction.atomic
def accept_trade_offer(user, offer_id):
    """Атомарно завершает открытый обмен и создаёт личные квитанции обеим сторонам."""
    from .contests import lock_clock
    lock_clock()
    offer = TradeOffer.objects.select_for_update().get(pk=offer_id)
    if offer.status != TradeOffer.Status.OPEN:
        raise GameRuleError("Это предложение уже недоступно.")
    if offer.owner_id == user.id:
        raise GameRuleError("Нельзя принять собственное предложение.")

    if offer.wanted_resource == "coins":
        buyer = PlayerProfile.objects.select_for_update().get(user=user)
        seller = PlayerProfile.objects.select_for_update().get(user=offer.owner)
        if buyer.coins < offer.wanted_quantity:
            raise GameRuleError("В кошельке недостаточно монет для покупки.")
        buyer.coins -= offer.wanted_quantity
        tax = offer.wanted_quantity // 20
        seller.coins += offer.wanted_quantity - tax
        buyer.save(update_fields=("coins",))
        seller.save(update_fields=("coins",))
        _deliver_offered_item(offer, user)
    elif offer.offered_resource == "coins":
        seller = PlayerProfile.objects.select_for_update().get(user=user)
        item = Inventory.objects.select_for_update().get(user=user, resource=offer.wanted_resource)
        if item.quantity < offer.wanted_quantity:
            raise GameRuleError(f"Для обмена недостаточно ресурса «{item.get_resource_display()}».")
        owner_item = Inventory.objects.select_for_update().get(user=offer.owner, resource=offer.wanted_resource)
        item.quantity -= offer.wanted_quantity
        owner_item.quantity += offer.wanted_quantity
        item.save(update_fields=("quantity",))
        owner_item.save(update_fields=("quantity",))
        tax = offer.offered_quantity // 20
        seller.coins += offer.offered_quantity - tax
        seller.save(update_fields=("coins",))
    else:
        item = Inventory.objects.select_for_update().get(user=user, resource=offer.wanted_resource)
        if item.quantity < offer.wanted_quantity:
            raise GameRuleError(f"Для обмена недостаточно ресурса «{item.get_resource_display()}».")
        owner_item = Inventory.objects.select_for_update().get(user=offer.owner, resource=offer.wanted_resource)
        item.quantity -= offer.wanted_quantity
        owner_item.quantity += offer.wanted_quantity
        item.save(update_fields=("quantity",))
        owner_item.save(update_fields=("quantity",))
        _deliver_offered_item(offer, user)
        tax = 0
    if tax:
        settlement = Settlement.objects.select_for_update().get(pk=seller.settlement_id)
        settlement.treasury += tax
        _settle_treasury_debts(settlement)

    offer.status = TradeOffer.Status.COMPLETED
    offer.completed_by = user
    offer.completed_at = timezone.now()
    offer.save(update_fields=("status", "completed_by", "completed_at"))

    if offer.offered_resource == "gear":
        from .gear import gear_label
        offered_label = gear_label(offer.offered_gear)
    else:
        offered_label = offer.get_offered_resource_display()
    wanted_label = offer.get_wanted_resource_display()
    TradeReceipt.objects.bulk_create(
        [
            TradeReceipt(
                user=offer.owner,
                offer=offer,
                result=f"Передано {offer.offered_quantity} ед. {offered_label}; получено {offer.wanted_quantity} ед. {wanted_label}. Налог: {tax} монет с продавца.",
            ),
            TradeReceipt(
                user=user,
                offer=offer,
                result=f"Получено {offer.offered_quantity} ед. {offered_label}; передано {offer.wanted_quantity} ед. {wanted_label}. Налог: {tax} монет с продавца.",
            ),
        ]
    )
    return offer


@transaction.atomic
def cancel_trade_offer(user, offer_id):
    """Закрывает предложение владельца и возвращает зарезервированный ресурс."""
    from .contests import lock_clock
    lock_clock()
    offer = TradeOffer.objects.select_for_update().get(pk=offer_id)
    if offer.owner_id != user.id:
        raise GameRuleError("Отменить предложение может только его владелец.")
    if offer.status != TradeOffer.Status.OPEN:
        raise GameRuleError("Это предложение уже закрыто.")

    if offer.offered_resource == "gear":
        if not Gear.objects.filter(pk=offer.offered_gear_id, user=user, equipped=False).exists():
            raise GameRuleError("Зарезервированный предмет снаряжения недоступен.")
    elif offer.offered_resource == "coins":
        PlayerProfile.objects.filter(user=user).update(coins=F("coins") + offer.offered_quantity)
    else:
        inventory = Inventory.objects.select_for_update().get(user=user, resource=offer.offered_resource)
        inventory.quantity += offer.offered_quantity
        inventory.save(update_fields=("quantity",))
    offer.status = TradeOffer.Status.CANCELLED
    offer.save(update_fields=("status",))
    return offer
