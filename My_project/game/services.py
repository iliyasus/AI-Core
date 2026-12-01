from django.db import transaction
from django.utils import timezone

from .constants import INITIAL_INVENTORY
from .models import Inventory, PlayerProfile, Profession, TradeOffer, TradeReceipt

ACTION_PROFESSIONS = {
    "gather_herbs": (Profession.HERBALIST, Inventory.Resource.HERBS),
    "mine_ore": (Profession.MINER, Inventory.Resource.ORE),
    "fish": (Profession.FISHER, Inventory.Resource.FISH),
    "cut_wood": (Profession.LUMBERJACK, Inventory.Resource.WOOD),
}
class GameRuleError(Exception):
    pass


def _award_xp(profile, amount):
    profile.xp += amount
    leveled_up = False
    while profile.xp >= profile.xp_required:
        profile.xp -= profile.xp_required
        profile.level += 1
        leveled_up = True
    profile.save(update_fields=("level", "xp"))
    return leveled_up


@transaction.atomic
def perform_profession_action(user, action):
    if action == "craft_potion":
        return craft_potion(user)

    if action not in ACTION_PROFESSIONS:
        raise GameRuleError("Неизвестное ремесленное действие.")

    profession, resource = ACTION_PROFESSIONS[action]
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if profession not in (profile.profession, profile.second_profession):
        raise GameRuleError("Сначала выберите эту профессию.")

    inventory = Inventory.objects.select_for_update().get(user=user, resource=resource)
    inventory.quantity += 1
    inventory.save(update_fields=("quantity",))
    leveled_up = _award_xp(profile, 24)
    return {"leveled_up": leveled_up, "level": profile.level, "resource": resource}


@transaction.atomic
def craft_potion(user):
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if Profession.ALCHEMIST not in (profile.profession, profile.second_profession):
        raise GameRuleError("Для создания зелий нужна профессия «Алхимик».")

    herbs = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.HERBS)
    ore = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.ORE)
    potions = Inventory.objects.select_for_update().get(user=user, resource=Inventory.Resource.POTIONS)
    if herbs.quantity < 2 or ore.quantity < 1:
        raise GameRuleError("Для зелья нужны 2 лунницы и 1 железная руда.")

    herbs.quantity -= 2
    ore.quantity -= 1
    potions.quantity += 1
    herbs.save(update_fields=("quantity",))
    ore.save(update_fields=("quantity",))
    potions.save(update_fields=("quantity",))
    leveled_up = _award_xp(profile, 24)
    return {"leveled_up": leveled_up, "level": profile.level, "resource": Inventory.Resource.POTIONS}


@transaction.atomic
def create_trade_offer(user, offered_resource, offered_quantity, wanted_resource, wanted_quantity):
    resource_values = {choice[0] for choice in Inventory.Resource.choices}
    if offered_resource not in resource_values or wanted_resource not in resource_values:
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
