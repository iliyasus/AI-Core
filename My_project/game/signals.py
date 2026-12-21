from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .constants import INITIAL_INVENTORY, PERSONAL_QUESTS
from .models import Inventory, PlayerProfile, PlayerQuest, Settlement


@receiver(post_save, sender=get_user_model())
def create_player_state(sender, instance, created, **kwargs):
    """Создаёт профиль, стартовую сумку и личные поручения при регистрации."""
    if not created:
        return
    PlayerProfile.objects.create(user=instance, settlement=Settlement.objects.get(is_starter=True))
    Inventory.objects.bulk_create(
        Inventory(user=instance, resource=resource, quantity=quantity)
        for resource, quantity in INITIAL_INVENTORY.items()
    )
    PlayerQuest.objects.bulk_create(
        PlayerQuest(user=instance, key=key)
        for key in PERSONAL_QUESTS
    )
