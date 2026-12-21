"""Лечение жителей, пища и подготовка воинов."""

import random

from django.db import transaction

from .constants import CLOTHING_SLOTS, FOOD_EFFECTS, SUPPORT_RECIPES
from .models import BattleFighter, BattleTreatment, Gear, Inventory, PlayerProfile, Profession
from .services import (
    GameRuleError, _award_xp, _increment_personal_quest, _record_action,
    _require_action_capacity,
)

ILLNESSES = {"cold": "Простуда", "fever": "Лихорадка"}
DIAGNOSIS_CASES = {
    "cold": ("Насморк, чихание и першение в горле.", "Простуда"),
    "fever": ("Высокая температура, озноб и жар.", "Лихорадка"),
    "fatigue": ("Усталость после работы, температуры и насморка нет.", "Переутомление"),
}


def maybe_contract_disease(profile):
    if profile.illness:
        return None
    clothing = Gear.objects.filter(user=profile.user, equipped=True, slot__in=CLOTHING_SLOTS.values())
    protected = any("effect" in item.enchantments for item in clothing)
    if random.randrange(100) < (3 if protected else 5):
        profile.illness = random.choice(tuple(ILLNESSES))
        profile.save(update_fields=("illness",))
        return ILLNESSES[profile.illness]
    return None


def _inventory(user, resource):
    return Inventory.objects.select_for_update().get(user=user, resource=resource)


def _spend(user, resource):
    item = _inventory(user, resource)
    if item.quantity < 1:
        raise GameRuleError(f"В сумке нет ресурса «{item.get_resource_display()}».")
    item.quantity -= 1
    item.save(update_fields=("quantity",))


@transaction.atomic
def support_action(user, data):
    from .contests import lock_clock
    lock_clock()
    action = data.get("action")
    if not isinstance(action, str):
        raise GameRuleError("Выберите действие.")
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    battle_fighter = BattleFighter.objects.filter(user=user, battle__finished_at__isnull=True).first()

    if action == "craft":
        recipe_name = data.get("recipe")
        if not isinstance(recipe_name, str) or recipe_name not in SUPPORT_RECIPES:
            raise GameRuleError("Выберите рецепт.")
        profession, result, ingredients = SUPPORT_RECIPES[recipe_name]
        if not profile.has_profession(profession):
            raise GameRuleError("Для этого рецепта нужна соответствующая профессия.")
        items = {
            item.resource: item for item in
            Inventory.objects.select_for_update().filter(user=user, resource__in=ingredients).order_by("resource")
        }
        for resource, quantity in ingredients.items():
            if resource not in items or items[resource].quantity < quantity:
                raise GameRuleError(f"Недостаточно ресурса «{dict(Inventory.Resource.choices)[resource]}».")
        _require_action_capacity(user)
        for resource, quantity in ingredients.items():
            items[resource].quantity -= quantity
            items[resource].save(update_fields=("quantity",))
        output = _inventory(user, result)
        output.quantity += 1
        output.save(update_fields=("quantity",))
        _, _, xp_gained = _award_xp(profile, 48, profession)
        _increment_personal_quest(user, "craftsman")
        _record_action(user, f"craft_{recipe_name}")
        return f"Создано: {output.get_resource_display()}. Получено {xp_gained} опыта."

    if action == "train":
        kind = data.get("kind")
        if not profile.has_profession(Profession.WARRIOR):
            raise GameRuleError("Для тренировки нужна профессия «Воин».")
        if battle_fighter:
            raise GameRuleError("Во время битвы тренироваться нельзя.")
        if kind not in ("strength", "health"):
            raise GameRuleError("Выберите силу или здоровье.")
        _require_action_capacity(user)
        if kind == "strength":
            profile.strength_training += 1
            profile.save(update_fields=("strength_training",))
        else:
            profile.health_training += 1
            if profile.health > 0:
                profile.health += 1
            profile.save(update_fields=("health_training", "health"))
        _, _, xp_gained = _award_xp(profile, 24, Profession.WARRIOR)
        _record_action(user, f"train_{kind}")
        return (
            f"Тренировка завершена: +0,1 к силе и {xp_gained} опыта." if kind == "strength"
            else f"Тренировка завершена: +1 к здоровью и {xp_gained} опыта."
        )

    if action in ("diagnosis_start", "diagnosis_answer"):
        if not profile.has_profession(Profession.DOCTOR):
            raise GameRuleError("Практика доступна только доктору.")
        if action == "diagnosis_start":
            if profile.diagnosis_case:
                raise GameRuleError("Сначала поставьте диагноз текущему пациенту.")
            _require_action_capacity(user)
            profile.diagnosis_case = random.choice(tuple(DIAGNOSIS_CASES))
            profile.save(update_fields=("diagnosis_case",))
            return "Пациент готов к осмотру."
        answer = data.get("diagnosis")
        if not isinstance(answer, str) or answer not in DIAGNOSIS_CASES:
            raise GameRuleError("Выберите диагноз.")
        if not profile.diagnosis_case:
            raise GameRuleError("Сначала начните осмотр пациента.")
        _require_action_capacity(user)
        correct = answer == profile.diagnosis_case
        diagnosis = DIAGNOSIS_CASES[profile.diagnosis_case][1]
        profile.diagnosis_case = ""
        profile.save(update_fields=("diagnosis_case",))
        if correct:
            _, _, xp_gained = _award_xp(profile, 24, Profession.DOCTOR)
        _record_action(user, "diagnosis")
        return (
            f"Верный диагноз! Получено {xp_gained} опыта." if correct
            else f"Неверный диагноз. Правильный ответ: {diagnosis}. Попытка потрачена."
        )

    if action in ("use_food", "use_medicine", "equip", "prepare_potion", "use_luck_potion", "eat"):
        if battle_fighter:
            raise GameRuleError("Во время битвы это действие недоступно.")
        if action == "eat":
            food = data.get("food")
            if not isinstance(food, str) or food not in FOOD_EFFECTS:
                raise GameRuleError("Выберите блюдо.")
            resource, kind, amount, description = FOOD_EFFECTS[food]
            if kind == "health" and profile.health >= profile.max_health:
                raise GameRuleError("Здоровье уже полностью восстановлено.")
            _spend(user, resource)
            if kind == "health":
                profile.health = min(profile.max_health, profile.health + amount)
                field = "health"
            elif kind == "gather":
                profile.gathering_meals.append(3)
                field = "gathering_meals"
            elif kind == "experience":
                profile.experience_drinks.append(3)
                field = "experience_drinks"
            elif kind == "battle_health":
                profile.next_battle_health_bonus += amount
                field = "next_battle_health_bonus"
            elif kind == "battle_attack":
                profile.next_battle_attack_bonus += amount
                field = "next_battle_attack_bonus"
            else:
                raise GameRuleError("Неизвестный эффект блюда.")
            profile.save(update_fields=(field,))
            return description
        if action == "use_luck_potion":
            if profile.luck_gathering_actions:
                raise GameRuleError("Зелье удачи уже действует.")
            _spend(user, Inventory.Resource.LUCK_POTION)
            profile.luck_gathering_actions = 5
            profile.save(update_fields=("luck_gathering_actions",))
            return "Зелье удачи выпито: следующие 5 сборов принесут дополнительно от 1 до 3 единиц."
        if action in ("equip", "prepare_potion"):
            if not profile.has_profession(Profession.WARRIOR):
                raise GameRuleError("Подготовиться к бою может только воин.")
            field = "equipment_ready" if action == "equip" else "battle_potion_ready"
            if getattr(profile, field):
                raise GameRuleError("Это усиление уже подготовлено к следующей битве.")
            _spend(user, Inventory.Resource.EQUIPMENT if action == "equip" else Inventory.Resource.BATTLE_POTION)
            setattr(profile, field, True)
            profile.save(update_fields=(field,))
            return "Усиление подготовлено к следующей битве."
        if profile.health >= profile.max_health and (action == "use_food" or not profile.illness):
            raise GameRuleError("Лечение сейчас не требуется.")
        _spend(user, Inventory.Resource.FOOD if action == "use_food" else Inventory.Resource.MEDICINE)
        profile.health = min(profile.max_health, profile.health + 20)
        fields = ["health"]
        if action == "use_medicine":
            profile.illness = ""
            fields.append("illness")
        profile.save(update_fields=fields)
        return "Здоровье восстановлено." if action == "use_food" else "Лекарство применено."

    if action == "treat":
        if not profile.has_profession(Profession.DOCTOR):
            raise GameRuleError("Лечить жителей может только доктор.")
        target_id = data.get("user_id")
        if type(target_id) is not int:
            raise GameRuleError("Выберите жителя.")
        target = PlayerProfile.objects.select_for_update().filter(
            user_id=target_id, settlement_id=profile.settlement_id,
        ).first()
        if target is None:
            raise GameRuleError("Житель поселения не найден.")
        target_fighter = BattleFighter.objects.select_related("battle").filter(
            user_id=target_id, battle__finished_at__isnull=True,
        ).first()
        if target_fighter:
            if target.health == 0:
                raise GameRuleError("Выбывшего воина можно лечить только после битвы.")
            if BattleTreatment.objects.filter(battle=target_fighter.battle, doctor=user).exists():
                raise GameRuleError("Доктор уже лечил в этой битве.")
        if target.health >= target.max_health and not target.illness:
            raise GameRuleError("Этому жителю лечение сейчас не требуется.")
        if not target_fighter:
            _require_action_capacity(user)
        _spend(user, Inventory.Resource.MEDICINE)
        if target_fighter:
            BattleTreatment.objects.create(battle=target_fighter.battle, doctor=user)
        target.health = min(target.max_health, target.health + 20)
        target.illness = ""
        target.save(update_fields=("health", "illness"))
        if not target_fighter:
            if target.user_id == profile.user_id:
                profile.health = target.health
                profile.illness = target.illness
            _, _, xp_gained = _award_xp(profile, 24, Profession.DOCTOR)
            _record_action(user, "treat")
            return f"Житель получил лечение. Получено {xp_gained} опыта."
        return "Житель получил лечение."

    raise GameRuleError("Неизвестное действие.")
