import json

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .forms import RegistrationForm
from .constants import (
    INITIAL_INVENTORY,
    PROFESSION_DETAILS,
    RESOURCE_ICONS,
    RESOURCE_PROFESSIONS,
)
from .models import Inventory, PlayerProfile, PlayerQuest, Profession, TradeOffer, TradeReceipt
from .services import (
    ActionLimitError,
    GameRuleError,
    accept_trade_offer,
    cancel_trade_offer,
    contribute_to_settlement,
    create_trade_offer,
    get_action_quota,
    get_personal_quest_state,
    get_settlement_project_state,
    perform_profession_action,
)


def register(request):
    if request.user.is_authenticated:
        return redirect("game")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            profile = PlayerProfile.objects.get(user=user)
            profile.profession = form.cleaned_data["profession"]
            profile.save(update_fields=("profession",))
        login(request, user)
        messages.success(request, "Аккаунт создан. Добро пожаловать в Миролесье!")
        return redirect("game")
    return render(request, "registration/register.html", {"form": form})


@login_required
def game(request):
    return render(request, "index.html")


def _offer_payload(offer, current_user):
    owner_profile = offer.owner.player_profile
    return {
        "id": offer.pk,
        "owner_id": offer.owner_id,
        "owner_name": offer.owner.get_full_name() or offer.owner.username,
        "profession": owner_profile.profession,
        "profession_label": owner_profile.get_profession_display(),
        "offered_resource": offer.offered_resource,
        "offered_label": offer.get_offered_resource_display(),
        "offered_quantity": offer.offered_quantity,
        "wanted_resource": offer.wanted_resource,
        "wanted_label": offer.get_wanted_resource_display(),
        "wanted_quantity": offer.wanted_quantity,
        "created_at": offer.created_at.isoformat(),
        "is_owner": offer.owner_id == current_user.id,
    }


def _state_payload(user):
    profile = PlayerProfile.objects.get(user=user)
    inventory = {entry.resource: entry.quantity for entry in Inventory.objects.filter(user=user)}
    for resource, quantity in INITIAL_INVENTORY.items():
        inventory.setdefault(resource, quantity)

    offers = TradeOffer.objects.filter(status=TradeOffer.Status.OPEN).select_related(
        "owner", "owner__player_profile"
    )
    receipts = TradeReceipt.objects.filter(user=user).select_related(
        "offer", "offer__owner", "offer__completed_by"
    )[:20]
    return {
        "profile": {
            "username": user.get_full_name() or user.username,
            "username_short": user.first_name or user.username,
            "profession": profile.profession,
            "profession_label": profile.get_profession_display(),
            "second_profession": profile.second_profession,
            "second_profession_label": profile.get_second_profession_display() if profile.second_profession else "",
            "level": profile.level,
            "xp": profile.xp,
            "xp_required": profile.xp_required,
            "coins": profile.coins,
            "gathering_boost_actions": profile.gathering_boost_actions,
            "can_choose_second": profile.level >= 5 and not profile.second_profession,
        },
        "inventory": inventory,
        "action_quota": get_action_quota(user),
        "personal_quests": get_personal_quest_state(user),
        "settlement_projects": get_settlement_project_state(),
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
                    receipt.offer.completed_by.get_full_name() or receipt.offer.completed_by.username
                    if receipt.offer.owner_id == user.id
                    else receipt.offer.owner.get_full_name() or receipt.offer.owner.username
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
    return JsonResponse(_state_payload(request.user))


def _read_json(request):
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _json_error(message, status=400):
    return JsonResponse({"error": message}, status=status)


@login_required
@require_POST
def choose_profession(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    profession = data.get("profession")
    valid_professions = {value for value, _ in Profession.choices}
    if profession not in valid_professions:
        return _json_error("Выберите профессию из списка.")

    profile = get_object_or_404(PlayerProfile, user=request.user)
    if profile.level < 5:
        return _json_error("Вторая профессия откроется на 5 уровне.")
    if profile.second_profession:
        return _json_error("Дополнительная профессия уже выбрана.")
    if profession == profile.profession:
        return _json_error("Эта профессия уже является основной.")

    profile.second_profession = profession
    profile.save(update_fields=("second_profession",))
    return JsonResponse({"message": f"Вы выбрали профессию «{profile.get_second_profession_display()}»."})


@login_required
@require_POST
def perform_action(request):
    data = _read_json(request)
    if data is None:
        return _json_error("Некорректные данные запроса.")
    action_name = data.get("action")
    try:
        result = perform_profession_action(request.user, action_name)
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
        message = f"Добыто {result['quantity']} ед. ресурса «{resource_label}». Получено 24 опыта."
    else:
        message = "Действие выполнено. Получено 24 опыта."
    if result["leveled_up"]:
        message = f"Уровень повышен до {result['level']}! {message}"
    if result["quest_reward"]:
        message += f" Личное поручение завершено: +{result['quest_reward']} монет."
    return JsonResponse({"message": message, "leveled_up": result["leveled_up"]})


@login_required
@require_POST
def contribute_project(request):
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
def offers(request):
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
        )
    except GameRuleError as error:
        return _json_error(str(error))
    except Inventory.DoesNotExist:
        return _json_error("Игровой инвентарь не найден.", status=404)
    return JsonResponse({"message": "Предложение опубликовано.", "offer_id": offer.pk}, status=201)


@login_required
@require_POST
def accept_offer(request, offer_id):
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
    TradeReceipt.objects.filter(user=request.user).delete()
    return JsonResponse({"message": "История сделок очищена для вашего аккаунта."})


@login_required
@require_POST
@transaction.atomic
def reset_demo(request):
    profile = PlayerProfile.objects.select_for_update().get(user=request.user)
    profile.profession = Profession.HERBALIST
    profile.second_profession = ""
    profile.level = 4
    profile.xp = 76
    profile.coins = 24
    profile.gathering_boost_actions = 0
    profile.save(
        update_fields=(
            "profession",
            "second_profession",
            "level",
            "xp",
            "coins",
            "gathering_boost_actions",
        )
    )

    Inventory.objects.filter(user=request.user).delete()
    Inventory.objects.bulk_create(
        Inventory(user=request.user, resource=resource, quantity=quantity)
        for resource, quantity in INITIAL_INVENTORY.items()
    )
    TradeOffer.objects.filter(owner=request.user, status=TradeOffer.Status.OPEN).update(
        status=TradeOffer.Status.CANCELLED
    )
    TradeReceipt.objects.filter(user=request.user).delete()
    PlayerQuest.objects.filter(user=request.user).update(progress=0, completed_at=None)
    return JsonResponse({"message": "Демо-состояние аккаунта сброшено."})
