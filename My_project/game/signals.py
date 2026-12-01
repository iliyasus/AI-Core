from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .constants import INITIAL_INVENTORY
from .models import Inventory, PlayerProfile


@receiver(post_save, sender=get_user_model())
def create_player_state(sender, instance, created, **kwargs):
    if not created:
        return
    PlayerProfile.objects.create(user=instance)
    Inventory.objects.bulk_create(
        Inventory(user=instance, resource=resource, quantity=quantity)
        for resource, quantity in INITIAL_INVENTORY.items()
    )
