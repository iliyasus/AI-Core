"""Игровые правила и атомарные операции над профилем, ресурсами и сделками."""

from datetime import timedelta
from math import ceil

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from .constants import LEVEL_REWARDS, PERSONAL_QUESTS, PROFESSION_DETAILS
from .models import (
    Inventory,
    PlayerProfile,
    PlayerQuest,
    Profession,
    ProfessionAction,
    ProjectRequirement,
    SettlementContribution,
    SettlementProject,
    TradeOffer,
    TradeReceipt,
)

# Лимит общий для сбора и крафта; период считается скользящим, а не календарным.
ACTION_LIMIT = 5
ACTION_WINDOW = timedelta(hours=1)
# По описанию профессий строится таблица допустимых действий и выдаваемых ресурсов.
ACTION_PROFESSIONS = {
    action: (profession, resource)
    for profession, details in PROFESSION_DETAILS.items()
    for action, resource, _ in details["actions"]
}
class GameRuleError(Exception):
    """Ошибка игрового правила, которую можно безопасно показать игроку."""

    pass


class ActionLimitError(GameRuleError):
    """Игровое действие отклонено из-за исчерпанного часового лимита."""

    pass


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
            f"Лимит: 5 действий с опытом за час. Попробуйте снова через {minutes} мин."
        )


def _record_action(user, action):
    """Сохраняет действие и удаляет записи, которые уже вышли из часового окна."""
    now = timezone.now()
    ProfessionAction.objects.filter(
        user=user,
        created_at__lte=now - ACTION_WINDOW,
    ).delete()
    ProfessionAction.objects.create(user=user, action=action)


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
        PlayerProfile.objects.filter(user=user).update(coins=F("coins") + definition["reward"])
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


def get_settlement_project_state():
    """Собирает общий прогресс проектов и определяет текущий открытый этап."""
    projects = list(
        SettlementProject.objects.prefetch_related("requirements").order_by("order")
    )
    totals = {
        (row["project_id"], row["resource"]): row["total"]
        for row in SettlementContribution.objects.filter(
            project__in=projects
        ).values("project_id", "resource").annotate(total=Sum("quantity"))
    }
    resource_labels = dict(Inventory.Resource.choices)
    active_project = next(
        (project for project in projects if project.completed_at is None),
        None,
    )
    return [
        {
            "id": project.pk,
            "title": project.title,
            "description": project.description,
            "status": (
                "completed"
                if project.completed_at
                else "active"
                if active_project and project.pk == active_project.pk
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


def _award_xp(profile, amount):
    """Начисляет опыт, повышает уровень и выдаёт награды достигнутых рубежей."""
    profile.xp += amount
    leveled_up = False
    earned_rewards = []
    coins_changed = False
    while profile.xp >= profile.xp_required:
        profile.xp -= profile.xp_required
        profile.level += 1
        leveled_up = True
        reward = LEVEL_REWARDS.get(profile.level)
        if reward is None:
            continue
        reward_type, quantity, label = reward
        if reward_type == "coins":
            profile.coins += quantity
            coins_changed = True
        elif reward_type != "third_profession":
            inventory = Inventory.objects.select_for_update().get(
                user_id=profile.user_id,
                resource=reward_type,
            )
            inventory.quantity += quantity
            inventory.save(update_fields=("quantity",))
        earned_rewards.append(label)
    update_fields = ["level", "xp"]
    if coins_changed:
        update_fields.append("coins")
    profile.save(update_fields=update_fields)
    return leveled_up, earned_rewards


@transaction.atomic
def perform_profession_action(user, action):
    """Выполняет разрешённое действие профессии и обновляет ресурсы, опыт и поручение."""
    if not isinstance(action, str):
        raise GameRuleError("Неизвестное ремесленное действие.")
    if action == "craft_potion":
        return craft_potion(user)
    if action == "craft_wisdom_potion":
        return craft_wisdom_potion(user)
    if action == "use_potion":
        return use_gathering_potion(user)
    if action == "use_wisdom_potion":
        return use_wisdom_potion(user)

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
    inventory = Inventory.objects.select_for_update().get(user=user, resource=resource)
    quantity = 10 if profile.gathering_boost_actions else 5
    inventory.quantity += quantity
    inventory.save(update_fields=("quantity",))
    if profile.gathering_boost_actions:
        profile.gathering_boost_actions -= 1
        profile.save(update_fields=("gathering_boost_actions",))
    leveled_up, level_rewards = _award_xp(profile, 24)
    quest_reward = _increment_personal_quest(user, "craftsman")
    _record_action(user, action)
    return {
        "leveled_up": leveled_up,
        "level": profile.level,
        "level_rewards": level_rewards,
        "resource": resource,
        "quantity": quantity,
        "quest_reward": quest_reward,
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
        "message": "Зелье выпито: следующие 5 сборов дадут по 10 ресурсов вместо 5.",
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
    leveled_up, level_rewards = _award_xp(profile, 24)
    quest_reward = _increment_personal_quest(user, "craftsman")
    _record_action(user, "craft_wisdom_potion")
    return {
        "leveled_up": leveled_up,
        "level": profile.level,
        "level_rewards": level_rewards,
        "resource": Inventory.Resource.WISDOM_POTIONS,
        "quantity": 1,
        "quest_reward": quest_reward,
        "message": "Зелье мудрости создано. Получено 24 опыта.",
    }


@transaction.atomic
def use_wisdom_potion(user):
    """Тратит зелье мудрости, начисляет опыт и учитывает часовой лимит."""
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    _require_action_capacity(user)
    potion = Inventory.objects.select_for_update().get(
        user=user,
        resource=Inventory.Resource.WISDOM_POTIONS,
    )
    if potion.quantity < 1:
        raise GameRuleError("В сумке нет зелья мудрости.")

    potion.quantity -= 1
    potion.save(update_fields=("quantity",))
    leveled_up, level_rewards = _award_xp(profile, 24)
    _record_action(user, "use_wisdom_potion")
    return {
        "leveled_up": leveled_up,
        "level": profile.level,
        "level_rewards": level_rewards,
        "resource": Inventory.Resource.WISDOM_POTIONS,
        "quantity": 0,
        "quest_reward": 0,
        "message": "Зелье мудрости выпито. Получено 24 опыта.",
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
    leveled_up, level_rewards = _award_xp(profile, 24)
    quest_reward = _increment_personal_quest(user, "craftsman")
    _record_action(user, "craft_potion")
    return {
        "leveled_up": leveled_up,
        "level": profile.level,
        "level_rewards": level_rewards,
        "resource": Inventory.Resource.POTIONS,
        "quest_reward": quest_reward,
    }


@transaction.atomic
def contribute_to_settlement(user, project_id, resource, quantity):
    """Вносит ресурс в активный общий проект и выплачивает награды участникам."""
    if type(project_id) is not int:
        raise GameRuleError("Обновите страницу и выберите текущий проект.")
    resource_values = {choice[0] for choice in Inventory.Resource.choices}
    if not isinstance(resource, str) or resource not in resource_values:
        raise GameRuleError("Выберите ресурс из списка.")
    if type(quantity) is not int or not 1 <= quantity <= 99:
        raise GameRuleError("Количество должно быть целым числом от 1 до 99.")

    active_project = (
        SettlementProject.objects.select_for_update()
        .filter(completed_at__isnull=True)
        .order_by("order")
        .first()
    )
    if active_project is None:
        raise GameRuleError("Все проекты поселения уже завершены.")
    if active_project.pk != project_id:
        raise GameRuleError("Проект уже изменился. Обновите страницу.")
    project = active_project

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
        contributor_ids = SettlementContribution.objects.filter(
            project=project
        ).values("user_id")
        PlayerProfile.objects.filter(user_id__in=contributor_ids).update(
            coins=F("coins") + project.reward_coins
        )
        project_reward = project.reward_coins

    messages = [f"Внесено {quantity} ед. ресурса «{inventory.get_resource_display()}»."]
    if quest_reward:
        messages.append(f"Личное поручение завершено: +{quest_reward} монет.")
    if project_reward:
        messages.append(
            f"Проект «{project.title}» завершён! Участники получили по {project_reward} монет."
        )
    return {
        "message": " ".join(messages),
        "project_completed": project_completed,
        "quest_reward": quest_reward,
        "project_reward": project_reward,
    }


@transaction.atomic
def create_trade_offer(user, offered_resource, offered_quantity, wanted_resource, wanted_quantity):
    """Проверяет обмен, резервирует предложенный ресурс и создаёт объявление."""
    resource_values = {choice[0] for choice in Inventory.Resource.choices}
    if (
        not isinstance(offered_resource, str)
        or not isinstance(wanted_resource, str)
        or offered_resource not in resource_values
        or wanted_resource not in resource_values
    ):
        raise GameRuleError("Выберите ресурсы из списка.")
    if offered_resource == wanted_resource:
        raise GameRuleError("Для обмена нужно выбрать разные ресурсы.")
    if type(offered_quantity) is not int or type(wanted_quantity) is not int:
        raise GameRuleError("Количество ресурсов должно быть целым числом.")
    if not 1 <= offered_quantity <= 99 or not 1 <= wanted_quantity <= 99:
        raise GameRuleError("Количество каждого ресурса должно быть от 1 до 99.")

    inventory = Inventory.objects.select_for_update().get(user=user, resource=offered_resource)
    if inventory.quantity < offered_quantity:
        label = inventory.get_resource_display()
        raise GameRuleError(f"В сумке недостаточно ресурса «{label}».")

    inventory.quantity -= offered_quantity
    inventory.save(update_fields=("quantity",))
    return TradeOffer.objects.create(
        owner=user,
        offered_resource=offered_resource,
        offered_quantity=offered_quantity,
        wanted_resource=wanted_resource,
        wanted_quantity=wanted_quantity,
    )


@transaction.atomic
def accept_trade_offer(user, offer_id):
    """Атомарно завершает открытый обмен и создаёт личные квитанции обеим сторонам."""
    offer = TradeOffer.objects.select_for_update().get(pk=offer_id)
    if offer.status != TradeOffer.Status.OPEN:
        raise GameRuleError("Это предложение уже недоступно.")
    if offer.owner_id == user.id:
        raise GameRuleError("Нельзя принять собственное предложение.")

    accepter_wanted = Inventory.objects.select_for_update().get(
        user=user, resource=offer.wanted_resource
    )
    accepter_offered = Inventory.objects.select_for_update().get(
        user=user, resource=offer.offered_resource
    )
    owner_wanted = Inventory.objects.select_for_update().get(
        user=offer.owner, resource=offer.wanted_resource
    )
    if accepter_wanted.quantity < offer.wanted_quantity:
        raise GameRuleError(
            f"Для обмена нужно {offer.wanted_quantity} ед. ресурса "
            f"«{accepter_wanted.get_resource_display()}»."
        )

    accepter_wanted.quantity -= offer.wanted_quantity
    accepter_offered.quantity += offer.offered_quantity
    owner_wanted.quantity += offer.wanted_quantity
    accepter_wanted.save(update_fields=("quantity",))
    accepter_offered.save(update_fields=("quantity",))
    owner_wanted.save(update_fields=("quantity",))

    offer.status = TradeOffer.Status.COMPLETED
    offer.completed_by = user
    offer.completed_at = timezone.now()
    offer.save(update_fields=("status", "completed_by", "completed_at"))

    offered_label = offer.get_offered_resource_display()
    wanted_label = offer.get_wanted_resource_display()
    TradeReceipt.objects.bulk_create(
        [
            TradeReceipt(
                user=offer.owner,
                offer=offer,
                result=f"Передано {offer.offered_quantity} ед. {offered_label}; получено {offer.wanted_quantity} ед. {wanted_label}.",
            ),
            TradeReceipt(
                user=user,
                offer=offer,
                result=f"Получено {offer.offered_quantity} ед. {offered_label}; передано {offer.wanted_quantity} ед. {wanted_label}.",
            ),
        ]
    )
    return offer


@transaction.atomic
def cancel_trade_offer(user, offer_id):
    """Закрывает предложение владельца и возвращает зарезервированный ресурс."""
    offer = TradeOffer.objects.select_for_update().get(pk=offer_id)
    if offer.owner_id != user.id:
        raise GameRuleError("Отменить предложение может только его владелец.")
    if offer.status != TradeOffer.Status.OPEN:
        raise GameRuleError("Это предложение уже закрыто.")

    inventory = Inventory.objects.select_for_update().get(
        user=user, resource=offer.offered_resource
    )
    inventory.quantity += offer.offered_quantity
    inventory.save(update_fields=("quantity",))
    offer.status = TradeOffer.Status.CANCELLED
    offer.save(update_fields=("status",))
    return offer
