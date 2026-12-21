"""Создание, экипировка и износ индивидуального снаряжения."""

from django.db import transaction

from .constants import CLOTHING_SLOTS, GEAR_RECIPES, JEWEL_GEMS
from .models import BattleFighter, Gear, Inventory, PlayerProfile, Profession, TradeOffer
from .services import GameRuleError, _award_xp, _increment_personal_quest, _record_action, _require_action_capacity


def gear_label(item):
    label = GEAR_RECIPES[item.recipe]["label"]
    if item.gem:
        label += f" ({dict(Inventory.Resource.choices)[item.gem]})"
    if item.reinforced:
        label += " · укреплено"
    if item.enchantments:
        names = {"effect": "эффект", "durability": "прочность"}
        label += " · чары: " + ", ".join(names[effect] for effect in item.enchantments)
    return label


@transaction.atomic
def forge_gear(user, data):
    from .contests import lock_clock
    lock_clock()
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if not profile.has_profession(Profession.BLACKSMITH):
        raise GameRuleError("Изготавливать снаряжение может только кузнец.")
    recipe_id = data.get("recipe")
    if not isinstance(recipe_id, str) or recipe_id not in GEAR_RECIPES or not GEAR_RECIPES[recipe_id].get("craftable", True):
        raise GameRuleError("Выберите рецепт кузнеца.")
    recipe = GEAR_RECIPES[recipe_id]
    reinforced = data.get("reinforced", False)
    if type(reinforced) is not bool or (reinforced and not recipe["reinforce"]):
        raise GameRuleError("Для этого предмета укрепление недоступно.")
    gem = data.get("gem", "")
    if not isinstance(gem, str) or (recipe["gem"] and gem not in JEWEL_GEMS) or (not recipe["gem"] and gem):
        raise GameRuleError("Выберите подходящий камень для украшения.")
    ingredients = dict(recipe["ingredients"])
    if reinforced:
        ingredients[Inventory.Resource.STRONG_WOOD] = 2
    if gem:
        ingredients[gem] = 1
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
    durability = recipe["durability"]
    if reinforced:
        durability += 10
    item = Gear.objects.create(
        user=user, recipe=recipe_id, slot=recipe["slot"], power=recipe["power"],
        durability=durability, max_durability=durability, gem=gem, reinforced=reinforced,
    )
    _, _, xp_gained = _award_xp(profile, 48, Profession.BLACKSMITH)
    _increment_personal_quest(user, "craftsman")
    _record_action(user, f"forge_{recipe_id}")
    return f"Создано: {gear_label(item)}. Кузнец получил {xp_gained} опыта."


@transaction.atomic
def toggle_gear(user, item_id):
    from .contests import lock_clock
    lock_clock()
    if type(item_id) is not int:
        raise GameRuleError("Выберите предмет.")
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if BattleFighter.objects.filter(user=user, battle__finished_at__isnull=True).exists():
        raise GameRuleError("Во время битвы нельзя менять снаряжение.")
    item = Gear.objects.select_for_update().filter(pk=item_id, user=user).first()
    if item is None:
        raise GameRuleError("Предмет не найден в вашей сумке.")
    if TradeOffer.objects.filter(offered_gear=item, status=TradeOffer.Status.OPEN).exists():
        raise GameRuleError("Предмет зарезервирован в предложении обмена.")
    previous_max = profile.max_health
    if item.equipped:
        item.equipped = False
    else:
        Gear.objects.filter(user=user, slot=item.slot, equipped=True).update(equipped=False)
        item.equipped = True
    item.save(update_fields=("equipped",))
    new_max = profile.max_health
    if profile.health:
        profile.health = min(new_max, profile.health + max(0, new_max - previous_max))
        profile.save(update_fields=("health",))
    return f"Предмет «{gear_label(item)}» {'надет' if item.equipped else 'снят'}."


@transaction.atomic
def prepare_clothing(user, resource):
    from .contests import lock_clock
    lock_clock()
    if not isinstance(resource, str) or resource not in CLOTHING_SLOTS:
        raise GameRuleError("Выберите одежду.")
    inventory = Inventory.objects.select_for_update().get(user=user, resource=resource)
    if inventory.quantity < 1:
        raise GameRuleError("Такой одежды нет в сумке.")
    inventory.quantity -= 1
    inventory.save(update_fields=("quantity",))
    item = Gear.objects.create(user=user, recipe=f"wear_{resource}", slot=CLOTHING_SLOTS[resource])
    return f"Одежда «{gear_label(item)}» подготовлена к использованию."


def ensure_fishing_rod(user):
    Gear.objects.get_or_create(user=user, recipe="fishing_rod", defaults={
        "slot": Gear.Slot.FISHING_ROD, "equipped": True,
    })


def consume_equipped_gear(user, slot):
    item = Gear.objects.select_for_update().filter(user=user, slot=slot, equipped=True).first()
    if item is None:
        return 0
    if item.slot == Gear.Slot.FISHING_ROD and item.durability is None:
        return int("effect" in item.enchantments)
    if item.durability is None or item.durability < 1:
        raise GameRuleError("Невозможно использовать предмет с неверной прочностью.")
    power = item.power + int("effect" in item.enchantments)
    if item.durability == 1:
        item.delete()
    else:
        item.durability -= 1
        item.save(update_fields=("durability",))
    return power
