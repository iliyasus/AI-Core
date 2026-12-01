from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Profession(models.TextChoices):
    HERBALIST = "herbalist", "Травник"
    MINER = "miner", "Шахтёр"
    ALCHEMIST = "alchemist", "Алхимик"
    FISHER = "fisher", "Рыбак"
    LUMBERJACK = "lumberjack", "Лесоруб"


class PlayerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="player_profile")
    profession = models.CharField(max_length=20, choices=Profession.choices, default=Profession.HERBALIST)
    second_profession = models.CharField(max_length=20, choices=Profession.choices, blank=True, default="")
    level = models.PositiveIntegerField(default=4)
    xp = models.PositiveIntegerField(default=76)
    coins = models.PositiveIntegerField(default=24)

    @property
    def xp_required(self):
        return 100 + max(0, self.level - 4) * 50

    def __str__(self):
        return f"{self.user.username}: {self.get_profession_display()} {self.level}"


class Inventory(models.Model):
    class Resource(models.TextChoices):
        HERBS = "herbs", "Лунницы"
        ORE = "ore", "Железная руда"
        MUSHROOMS = "mushrooms", "Лесные грибы"
        POTIONS = "potions", "Малые зелья"
        FISH = "fish", "Рыба"
        WOOD = "wood", "Древесина"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inventory")
    resource = models.CharField(max_length=16, choices=Resource.choices)
    quantity = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "resource"), name="unique_inventory_resource_per_user"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="inventory_quantity_nonnegative"),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.get_resource_display()} x{self.quantity}"


class TradeOffer(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Открыто"
        COMPLETED = "completed", "Завершено"
        CANCELLED = "cancelled", "Отменено"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trade_offers")
    offered_resource = models.CharField(max_length=16, choices=Inventory.Resource.choices)
    offered_quantity = models.PositiveIntegerField()
    wanted_resource = models.CharField(max_length=16, choices=Inventory.Resource.choices)
    wanted_quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="accepted_trade_offers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(condition=Q(offered_quantity__gt=0), name="trade_offer_offered_positive"),
            models.CheckConstraint(condition=Q(wanted_quantity__gt=0), name="trade_offer_wanted_positive"),
        ]

    def clean(self):
        if self.offered_resource == self.wanted_resource:
            raise ValidationError("Для обмена нужно выбрать разные ресурсы.")

    def __str__(self):
        return f"{self.owner.username}: {self.offered_quantity} {self.get_offered_resource_display()}"


class TradeReceipt(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trade_receipts")
    offer = models.ForeignKey(TradeOffer, on_delete=models.CASCADE, related_name="receipts")
    result = models.CharField(max_length=240)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("user", "offer"), name="unique_receipt_per_user_offer"),
        ]
