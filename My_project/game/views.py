"""HTTP-обработчики регистрации, игрового интерфейса и JSON API."""

import json

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .constants import (
    INITIAL_INVENTORY,
    CLOTHING_SLOTS,
    FOOD_EFFECTS,
    GEAR_RECIPES,
    JEWEL_GEMS,
    PROFESSION_DETAILS,
    REWARD_LEVELS,
    RESOURCE_ICONS,
    RESOURCE_PROFESSIONS,
    SUPPORT_RECIPES,
    level_reward,
    npc_gear_sale_key,
)
from .contests import battle_state, lock_clock, strike
from .forms import RegistrationForm
from .enchanting import cancel_offer as cancel_enchantment_offer, enchant_own, publish_offer as publish_enchantment_offer, purchase_offer as purchase_enchantment_offer
from .gear import ensure_fishing_rod, forge_gear, gear_label, prepare_clothing, toggle_gear
from .health import DIAGNOSIS_CASES, ILLNESSES, support_action
from .models import EnchantmentOffer, Gear, Inventory, MayorOffice, PlayerProfile, Profession, Settlement, TradeOffer, TradeReceipt, TreasuryDebt
from .services import (
    ActionLimitError,
    GameRuleError,
    accept_trade_offer,
    cancel_trade_offer,
    contribute_to_settlement,
    create_settlement,
    create_trade_offer,
    donate_to_treasury,
    get_action_quota,
    get_current_season,
    get_personal_quest_state,
    get_npc_prices,
    get_settlement_leaderboards,
    get_settlement_project_state,
    join_settlement,
    mint_coins,
    perform_profession_action,
    sell_to_npc,
    sell_gear_to_npc,
    settlement_progress,
)


def register(request):
    """Создаёт аккаунт вместе с выбранной стартовой профессией и открывает игру."""
    if request.user.is_authenticated:
        return redirect("game")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            profile = PlayerProfile.objects.get(user=user)
            profile.profession = form.cleaned_data["profession"]
            profile.save(update_fields=("profession",))
            if profile.profession == Profession.FISHER:
                ensure_fishing_rod(user)
        login(request, user)
        messages.success(request, "Аккаунт создан. Добро пожаловать в Деревню новичков!")
        return redirect("game")
    return render(request, "registration/register.html", {"form": form})


@login_required
def game(request):
    """Показывает игровую страницу только вошедшему пользователю."""
    return render(request, "index.html")


def _player_name(user):
    return f"{user.first_name or user.username} · {user.player_profile.settlement.name}"


def _offer_payload(offer, current_user):
    """Преобразует предложение обмена в данные для интерфейса текущего игрока."""
    owner_profile = offer.owner.player_profile
    offered_label = offer.get_offered_resource_display()
    if offer.offered_resource == "gear":
        if offer.offered_gear is None:
            raise ValueError("В открытом предложении отсутствует снаряжение.")
        offered_label = gear_label(offer.offered_gear)
        if offer.offered_gear.durability is not None:
            offered_label += f" ({offer.offered_gear.durability}/{offer.offered_gear.max_durability})"
    return {
        "id": offer.pk,
        "owner_id": offer.owner_id,
        "owner_name": _player_name(offer.owner),
        "profession": owner_profile.profession,
        "profession_label": owner_profile.get_profession_display(),
        "offered_resource": offer.offered_resource,
        "offered_label": offered_label,
        "offered_quantity": offer.offered_quantity,
        "wanted_resource": offer.wanted_resource,
        "wanted_label": offer.get_wanted_resource_display(),
        "wanted_quantity": offer.wanted_quantity,
        "created_at": offer.created_at.isoformat(),
        "is_owner": offer.owner_id == current_user.id,
    }


def _state_payload(user):
    """Собирает профиль, инвентарь, проекты, поручения и обмены для клиента."""
    profile = PlayerProfile.objects.select_related("settlement").get(user=user)
    mayor = MayorOffice.objects.select_related("user").filter(settlement_id=profile.settlement_id).first()
    debt = TreasuryDebt.objects.filter(settlement_id=profile.settlement_id)
    inventory = {entry.resource: entry.quantity for entry in Inventory.objects.filter(user=user)}
    for resource, quantity in INITIAL_INVENTORY.items():
        inventory.setdefault(resource, quantity)
    professions = [value for value in (profile.profession, profile.second_profession, profile.third_profession) if value]
    progression = {
        value: {
            "level": profile.profession_level(value),
            "xp": profile.profession_xp(value),
            "xp_required": 100 + max(0, profile.profession_level(value) - 4) * 50,
        }
        for value in professions
    }
    rewards = {
        value: [
            {"level": level, "kind": "resource", "description": level_reward(value, level)[2],
             "unlocked": progression[value]["level"] >= level}
            for level in REWARD_LEVELS
        ]
        for value in professions
    }

    offers = TradeOffer.objects.filter(status=TradeOffer.Status.OPEN).select_related(
        "owner", "owner__player_profile__settlement", "offered_gear"
    )
    reserved_gear = set(TradeOffer.objects.filter(
        owner=user, status=TradeOffer.Status.OPEN, offered_gear__isnull=False,
    ).values_list("offered_gear_id", flat=True))
    receipts = TradeReceipt.objects.filter(user=user).select_related(
        "offer", "offer__owner__player_profile__settlement",
        "offer__completed_by__player_profile__settlement",
    )[:20]
    return {
        "profile": {
            "user_id": user.pk,
            "username": user.first_name or user.username,
            "username_short": user.first_name or user.username,
            "profession": profile.profession,
            "profession_label": profile.get_profession_display(),
            "second_profession": profile.second_profession,
            "second_profession_label": profile.get_second_profession_display() if profile.second_profession else "",
            "third_profession": profile.third_profession,
            "third_profession_label": profile.get_third_profession_display() if profile.third_profession else "",
            "level": profile.level,
            "xp": profile.xp,
            "xp_required": profile.xp_required,
            "profession_progress": progression,
            "highest_level": profile.highest_profession_level,
            "coins": profile.coins,
            "gathering_boost_actions": profile.gathering_boost_actions,
            "luck_gathering_actions": profile.luck_gathering_actions,
            "gathering_meals": profile.gathering_meals,
            "experience_drinks": profile.experience_drinks,
            "next_battle_health_bonus": profile.next_battle_health_bonus,
            "next_battle_attack_bonus": profile.next_battle_attack_bonus,
            "health": profile.health,
            "max_health": profile.max_health,
            "illness": profile.illness,
            "illness_label": ILLNESSES.get(profile.illness, ""),
            "strength_training": profile.strength_training,
            "health_training": profile.health_training,
            "diagnosis_symptoms": DIAGNOSIS_CASES[profile.diagnosis_case][0] if profile.diagnosis_case else "",
            "equipment_ready": profile.equipment_ready,
            "battle_potion_ready": profile.battle_potion_ready,
            "settlement": {
                "id": profile.settlement_id,
                "name": profile.settlement.name,
                "treasury": profile.settlement.treasury,
                "mayor_name": (mayor.user.first_name or mayor.user.username) if mayor else "",
                "is_mayor": bool(mayor and mayor.user_id == user.pk),
                "mayor_level": mayor.level if mayor else None,
                "mayor_xp": mayor.xp if mayor else None,
                "mayor_xp_required": 100 + max(0, mayor.level - 4) * 50 if mayor else None,
                "pending_rewards": debt.aggregate(total=Sum("amount"))["total"] or 0,
                "personal_pending_rewards": TreasuryDebt.objects.filter(user=user).aggregate(total=Sum("amount"))["total"] or 0,
                **settlement_progress(profile.settlement.projects.filter(completed_at__isnull=False).count()),
            },
            "can_create_settlement": profile.highest_profession_level >= 75,
            "can_choose_second": profile.highest_profession_level >= 5 and not profile.second_profession,
            "can_choose_third": (
                profile.highest_profession_level >= 25
                and bool(profile.second_profession)
                and not profile.third_profession
            ),
        },
        "inventory": inventory,
        "level_rewards": rewards[profile.profession],
        "profession_rewards": rewards,
        "action_quota": get_action_quota(user),
        "personal_quests": get_personal_quest_state(user),
        "settlement_projects": get_settlement_project_state(profile.settlement),
        "settlements": list(Settlement.objects.order_by("name").values("id", "name")),
        "settlement_leaderboards": get_settlement_leaderboards(),
        "season": get_current_season(),
        "battle": battle_state(user),
        "residents": [
            {"id": resident.user_id, "name": resident.user.first_name or resident.user.username,
             "health": resident.health, "max_health": resident.max_health,
             "illness": ILLNESSES.get(resident.illness, "")}
            for resident in PlayerProfile.objects.filter(settlement=profile.settlement).select_related("user").order_by("user_id")
        ],
        "support_recipes": [
            {"id": key, "profession": profession, "result": dict(Inventory.Resource.choices)[result],
             "ingredients": [{"label": dict(Inventory.Resource.choices)[resource], "quantity": quantity}
                             for resource, quantity in ingredients.items()]}
            for key, (profession, result, ingredients) in SUPPORT_RECIPES.items()
        ],
        "foods": [
            {"id": key, "resource": resource, "label": dict(Inventory.Resource.choices)[resource],
             "kind": kind, "description": description}
            for key, (resource, kind, _, description) in FOOD_EFFECTS.items()
        ],
        "gear": [
            {"id": item.pk, "label": gear_label(item), "slot": item.slot,
             "power": item.power, "durability": item.durability, "max_durability": item.max_durability,
             "equipped": item.equipped, "reserved": item.pk in reserved_gear,
             "tradeable": item.recipe != "fishing_rod", "enchantments": item.enchantments,
             "recipe": item.recipe, "recipe_label": GEAR_RECIPES[item.recipe]["label"],
             "npc_sale_key": npc_gear_sale_key(item.recipe) if item.recipe != "fishing_rod" else None}
            for item in Gear.objects.filter(user=user).order_by("id")
        ],
        "gear_recipes": [
            {"id": key, "label": recipe["label"], "durability": recipe["durability"],
             "slot": recipe["slot"], "power": recipe["power"],
             "reinforce": recipe["reinforce"], "gem": recipe["gem"],
             "ingredients": [{"label": dict(Inventory.Resource.choices)[resource], "quantity": quantity}
                             for resource, quantity in recipe["ingredients"].items()]}
            for key, recipe in GEAR_RECIPES.items() if recipe.get("craftable", True)
        ],
        "clothing_resources": [{"value": resource, "label": dict(Inventory.Resource.choices)[resource]} for resource in CLOTHING_SLOTS],
        "enchantment_offers": [
            {"id": offer.pk, "owner": _player_name(offer.enchanter), "effect": offer.effect,
             "effect_label": offer.get_effect_display(), "price": offer.price, "is_owner": offer.enchanter_id == user.id}
            for offer in EnchantmentOffer.objects.filter(is_open=True).select_related("enchanter__player_profile__settlement").order_by("-created_at")
        ],
        "gear_gems": [{"value": gem, "label": dict(Inventory.Resource.choices)[gem]} for gem in JEWEL_GEMS],
        "npc_prices": get_npc_prices(user),
        "resources": [
            {
                "value": value,
                "label": label,
                "icon": RESOURCE_ICONS[value],
                "profession": RESOURCE_PROFESSIONS.get(value),
            }
            for value, label in Inventory.Resource.choices
        ],
        "professions": [
            {
                "value": value,
                "label": label,
                "icon": PROFESSION_DETAILS[value]["icon"],
                "description": PROFESSION_DETAILS[value]["description"],
                "actions": [
                    {"id": action, "resource": resource, "label": action_label}
                    for action, resource, action_label in PROFESSION_DETAILS[value]["actions"]
                ],
            }
            for value, label in Profession.choices
        ],
        "offers": [_offer_payload(offer, user) for offer in offers],
        "history": [
            {
                "title": f"{receipt.offer.get_offered_resource_display()} ↔ {receipt.offer.get_wanted_resource_display()}",
                "partner": (
                    (_player_name(receipt.offer.completed_by) if receipt.offer.completed_by else "Игрок удалён")
                    if receipt.offer.owner_id == user.id
                    else _player_name(receipt.offer.owner)
                ),
                "result": receipt.result,
                "timestamp": receipt.created_at.isoformat(),
            }
            for receipt in receipts
        ],
    }


@login_required
@require_GET
def api_state(request):
    """Возвращает актуальное игровое состояние текущего аккаунта."""
    return JsonResponse(_state_payload(request.user))


def _read_json(request):
    """Читает JSON-объект тела запроса; невалидный ввод обозначает значением None."""
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _json_error(message, status=400):
    """Формирует единый JSON-ответ для ошибок API."""
    return JsonResponse({"error": message}, status=status)


@login_required
@require_POST
@transaction.atomic
def choose_profession(request):
    """Проверяет условия и сохраняет единственную дополнительную профессию."""
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    profession = data.get("profession")
    valid_professions = {value for value, _ in Profession.choices}
    if not isinstance(profession, str) or profession not in valid_professions:
        return _json_error("Выберите профессию из списка.")

    lock_clock()
    profile = get_object_or_404(
        PlayerProfile.objects.select_for_update(),
        user=request.user,
    )
    if profession in (
        profile.profession,
        profile.second_profession,
        profile.third_profession,
    ):
        return _json_error("Эта профессия уже выбрана.")
    previous_max_health = profile.max_health
    if not profile.second_profession:
        if profile.highest_profession_level < 5:
            return _json_error("Вторая профессия откроется на 5 уровне.")
        profile.second_profession = profession
        field = "second_profession"
        slot = "вторую"
    elif not profile.third_profession:
        if profile.highest_profession_level < 25:
            return _json_error("Третья профессия откроется на 25 уровне.")
        profile.third_profession = profession
        field = "third_profession"
        slot = "третью"
    else:
        return _json_error("Все три слота профессий уже заняты.")
    fields = [field]
    if profile.health > 0 and profile.max_health > previous_max_health:
        profile.health += profile.max_health - previous_max_health
        fields.append("health")
    profile.save(update_fields=fields)
    if profession == Profession.FISHER:
        ensure_fishing_rod(request.user)
    return JsonResponse(
        {"message": f"Вы выбрали {slot} профессию «{dict(Profession.choices)[profession]}»."}
    )


@login_required
@require_POST
def perform_action(request):
    """Передаёт игровое действие сервису и формирует понятное сообщение для игрока."""
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    action_name = data.get("action")
    try:
        result = perform_profession_action(request.user, action_name, data.get("profession"))
    except ActionLimitError as error:
        return _json_error(str(error), status=429)
    except GameRuleError as error:
        return _json_error(str(error))
    except (PlayerProfile.DoesNotExist, Inventory.DoesNotExist):
        return _json_error("Игровой профиль или предмет инвентаря не найден.", status=404)

    if "message" in result:
        message = result["message"]
    elif result["resource"] != Inventory.Resource.POTIONS:
        resource_label = dict(Inventory.Resource.choices)[result["resource"]]
        message = f"Добыто {result['quantity']} ед. ресурса «{resource_label}». Получено {result['xp_gained']} опыта."
    else:
        message = "Действие выполнено. Получено 24 опыта."
    if result["leveled_up"]:
        message = f"Уровень повышен до {result['level']}! {message}"
    if result.get("level_rewards"):
        message += f" Награда за уровень: {', '.join(result['level_rewards'])}."
    if result["quest_reward"]:
        message += f" Поручение завершено: награда {result['quest_reward']} монет выплачена или ожидает средств в казне."
    if result.get("illness"):
        message += f" Болезнь: {result['illness']}. Нужно лекарство."
    return JsonResponse({"message": message, "leveled_up": result["leveled_up"]})


@login_required
@require_POST
def contribute_project(request):
    """Обрабатывает вклад игрока в текущий проект поселения."""
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        result = contribute_to_settlement(
            request.user,
            data.get("project_id"),
            data.get("resource"),
            data.get("quantity"),
        )
    except GameRuleError as error:
        return _json_error(str(error))
    except Inventory.DoesNotExist:
        return _json_error("Игровой инвентарь не найден.", status=404)
    return JsonResponse(result)


@login_required
@require_POST
def api_support(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        message = support_action(request.user, data)
    except ActionLimitError as error:
        return _json_error(str(error), status=429)
    except GameRuleError as error:
        return _json_error(str(error))
    except Inventory.DoesNotExist:
        return _json_error("Игровой инвентарь не найден.", status=404)
    return JsonResponse({"message": message})


@login_required
@require_POST
def api_economy(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        action = data.get("action")
        if action == "donate":
            message = donate_to_treasury(request.user, data.get("amount"))
        elif action == "mint":
            message = mint_coins(request.user)
        elif action == "sell":
            message = sell_to_npc(request.user, data.get("resource"), data.get("quantity"))
        elif action == "sell_gear":
            message = sell_gear_to_npc(request.user, data.get("item_ids"))
        else:
            raise GameRuleError("Выберите действие с казной.")
    except ActionLimitError as error:
        return _json_error(str(error), status=429)
    except GameRuleError as error:
        return _json_error(str(error))
    except Inventory.DoesNotExist:
        return _json_error("Игровой инвентарь не найден.", status=404)
    return JsonResponse({"message": message})


@login_required
@require_POST
def api_gear(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        if data.get("action") == "forge":
            message = forge_gear(request.user, data)
        elif data.get("action") == "toggle":
            message = toggle_gear(request.user, data.get("item_id"))
        elif data.get("action") == "prepare_clothing":
            message = prepare_clothing(request.user, data.get("resource"))
        else:
            raise GameRuleError("Выберите действие со снаряжением.")
    except ActionLimitError as error:
        return _json_error(str(error), status=429)
    except GameRuleError as error:
        return _json_error(str(error))
    return JsonResponse({"message": message})


@login_required
@require_POST
def api_enchant(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        action = data.get("action")
        if action == "own":
            message = enchant_own(request.user, data.get("item_id"), data.get("effect"))
        elif action == "publish":
            message = publish_enchantment_offer(request.user, data.get("effect"), data.get("price"))
        elif action == "purchase":
            message = purchase_enchantment_offer(request.user, data.get("offer_id"), data.get("item_id"))
        elif action == "cancel":
            message = cancel_enchantment_offer(request.user, data.get("offer_id"))
        else:
            raise GameRuleError("Выберите действие чародея.")
    except ActionLimitError as error:
        return _json_error(str(error), status=429)
    except GameRuleError as error:
        return _json_error(str(error))
    return JsonResponse({"message": message})


@login_required
@require_POST
def api_strike(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        message = strike(request.user, data.get("battle_id"), data.get("target_id"))
    except GameRuleError as error:
        return _json_error(str(error))
    return JsonResponse({"message": message})


@login_required
@require_POST
def create_village(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    name = data.get("name")
    try:
        settlement = create_settlement(request.user, name)
    except GameRuleError as error:
        return _json_error(str(error))
    except IntegrityError:
        if isinstance(name, str) and Settlement.objects.filter(name_key=" ".join(name.split()).casefold()).exists():
            return _json_error("Поселение с таким названием уже существует.")
        raise
    return JsonResponse({"message": f"Поселение «{settlement.name}» создано."}, status=201)


@login_required
@require_POST
def join_village(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        settlement = join_settlement(request.user, data.get("settlement_id"))
    except GameRuleError as error:
        return _json_error(str(error))
    return JsonResponse({"message": f"Вы переехали в поселение «{settlement.name}»."})


@login_required
def offers(request):
    """Возвращает объявления обмена или создаёт новое предложение."""
    if request.method == "GET":
        return JsonResponse({"offers": _state_payload(request.user)["offers"]})
    if request.method != "POST":
        return _json_error("Метод запроса не поддерживается.", status=405)

    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    try:
        offer = create_trade_offer(
            request.user,
            data.get("offered_resource"),
            data.get("offered_quantity"),
            data.get("wanted_resource"),
            data.get("wanted_quantity"),
            data.get("offered_gear_id"),
        )
    except GameRuleError as error:
        return _json_error(str(error))
    except Inventory.DoesNotExist:
        return _json_error("Игровой инвентарь не найден.", status=404)
    return JsonResponse({"message": "Предложение опубликовано.", "offer_id": offer.pk}, status=201)


@login_required
@require_POST
def accept_offer(request, offer_id):
    """Принимает предложение обмена после серверной проверки ресурсов."""
    try:
        accept_trade_offer(request.user, offer_id)
    except TradeOffer.DoesNotExist:
        return _json_error("Предложение не найдено.", status=404)
    except (GameRuleError, Inventory.DoesNotExist) as error:
        return _json_error(str(error))
    return JsonResponse({"message": "Обмен завершён. Инвентарь обновлён у обоих участников."})


@login_required
@require_POST
def cancel_offer(request, offer_id):
    """Отменяет предложение владельца и возвращает зарезервированный ресурс."""
    try:
        cancel_trade_offer(request.user, offer_id)
    except TradeOffer.DoesNotExist:
        return _json_error("Предложение не найдено.", status=404)
    except (GameRuleError, Inventory.DoesNotExist) as error:
        return _json_error(str(error))
    return JsonResponse({"message": "Предложение отменено, ресурс возвращён в сумку."})


@login_required
@require_POST
def clear_history(request):
    """Удаляет историю обменов только у текущего пользователя."""
    TradeReceipt.objects.filter(user=request.user).delete()
    return JsonResponse({"message": "История сделок очищена для вашего аккаунта."})
