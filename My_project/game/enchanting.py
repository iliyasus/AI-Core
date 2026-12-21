"""Зачарование снаряжения и услуги чародеев."""

from django.db import transaction

from .contests import lock_clock
from .gear import consume_equipped_gear, gear_label
from .models import BattleFighter, EnchantmentOffer, Gear, Inventory, PlayerProfile, Profession, Settlement, TradeOffer
from .services import (
    GameRuleError, _award_xp, _increment_personal_quest, _record_action,
    _require_action_capacity, _settle_treasury_debts,
)


def _enchant(enchanter, owner, item_id, effect):
    if type(item_id) is not int or effect not in EnchantmentOffer.Effect.values:
        raise GameRuleError("Выберите предмет и вид зачарования.")
    profile = PlayerProfile.objects.select_for_update().get(user=enchanter)
    if not profile.has_profession(Profession.ENCHANTER):
        raise GameRuleError("Зачаровывать предметы может только чародей.")
    item = Gear.objects.select_for_update().filter(pk=item_id, user=owner).first()
    if item is None:
        raise GameRuleError("Предмет не найден в вашей сумке.")
    if item.slot == Gear.Slot.STAFF:
        raise GameRuleError("Посох нельзя зачаровать.")
    if effect in item.enchantments:
        raise GameRuleError("Этот вид зачарования уже нанесён.")
    if effect == EnchantmentOffer.Effect.DURABILITY and item.durability is None:
        raise GameRuleError("У этого предмета нет расходуемой прочности.")
    if TradeOffer.objects.filter(offered_gear=item, status=TradeOffer.Status.OPEN).exists():
        raise GameRuleError("Предмет зарезервирован для обмена.")
    if item.equipped and BattleFighter.objects.filter(user=owner, battle__finished_at__isnull=True).exists():
        raise GameRuleError("Нельзя зачаровывать надетые предметы во время битвы.")
    staff = Gear.objects.select_for_update().filter(user=enchanter, slot=Gear.Slot.STAFF, equipped=True).first()
    if staff is None or not staff.durability:
        raise GameRuleError("Чародею нужен надетый посох с прочностью.")
    amethyst = Inventory.objects.select_for_update().get(user=enchanter, resource=Inventory.Resource.AMETHYST)
    if amethyst.quantity < 1:
        raise GameRuleError("Чародею нужен аметист.")
    _require_action_capacity(enchanter)
    owner_profile = PlayerProfile.objects.select_for_update().get(user=owner)
    previous_max = owner_profile.max_health
    item.enchantments = [*item.enchantments, effect]
    fields = ["enchantments"]
    if effect == EnchantmentOffer.Effect.DURABILITY:
        item.durability += 10
        item.max_durability += 10
        fields.extend(("durability", "max_durability"))
    item.save(update_fields=fields)
    new_max = owner_profile.max_health
    if owner_profile.health and new_max > previous_max:
        owner_profile.health += new_max - previous_max
        owner_profile.save(update_fields=("health",))
    amethyst.quantity -= 1
    amethyst.save(update_fields=("quantity",))
    consume_equipped_gear(enchanter, Gear.Slot.STAFF)
    _, _, xp = _award_xp(profile, 48, Profession.ENCHANTER)
    _increment_personal_quest(enchanter, "craftsman")
    _record_action(enchanter, "enchant")
    return f"Зачаровано: {gear_label(item)}. Чародей получил {xp} опыта."


@transaction.atomic
def enchant_own(user, item_id, effect):
    lock_clock()
    return _enchant(user, user, item_id, effect)


@transaction.atomic
def publish_offer(user, effect, price):
    lock_clock()
    profile = PlayerProfile.objects.select_for_update().get(user=user)
    if not profile.has_profession(Profession.ENCHANTER):
        raise GameRuleError("Услугу может предложить только чародей.")
    if effect not in EnchantmentOffer.Effect.values or type(price) is not int or not 1 <= price <= 1_000_000_000:
        raise GameRuleError("Выберите чары и цену от 1 до 1000000000 монет.")
    EnchantmentOffer.objects.create(enchanter=user, effect=effect, price=price)
    return "Услуга зачарования опубликована."


@transaction.atomic
def cancel_offer(user, offer_id):
    lock_clock()
    if type(offer_id) is not int:
        raise GameRuleError("Выберите объявление.")
    offer = EnchantmentOffer.objects.select_for_update().filter(pk=offer_id, enchanter=user, is_open=True).first()
    if offer is None:
        raise GameRuleError("Объявление не найдено или уже закрыто.")
    offer.is_open = False
    offer.save(update_fields=("is_open",))
    return "Объявление закрыто."


@transaction.atomic
def purchase_offer(user, offer_id, item_id):
    lock_clock()
    if type(offer_id) is not int:
        raise GameRuleError("Выберите объявление.")
    offer = EnchantmentOffer.objects.select_for_update().select_related("enchanter").filter(pk=offer_id, is_open=True).first()
    if offer is None:
        raise GameRuleError("Объявление больше недоступно.")
    if offer.enchanter_id == user.id:
        raise GameRuleError("Для собственного предмета используйте личное зачарование.")
    buyer = PlayerProfile.objects.select_for_update().get(user=user)
    seller = PlayerProfile.objects.select_for_update().get(user=offer.enchanter)
    if buyer.coins < offer.price:
        raise GameRuleError("Недостаточно монет для оплаты услуги.")
    tax = offer.price // 20
    buyer.coins -= offer.price
    seller.coins += offer.price - tax
    buyer.save(update_fields=("coins",))
    seller.save(update_fields=("coins",))
    message = _enchant(offer.enchanter, user, item_id, offer.effect)
    if tax:
        settlement = Settlement.objects.select_for_update().get(pk=seller.settlement_id)
        settlement.treasury += tax
        _settle_treasury_debts(settlement)
    return f"{message} Оплачено {offer.price} монет, налог чародея: {tax}."
