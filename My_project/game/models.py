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
    FARMER = "farmer", "Фермер"
    HUNTER = "hunter", "Охотник"
    MASON = "mason", "Каменщик"
    WEAVER = "weaver", "Ткач"
    COOK = "cook", "Повар"


class PlayerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="player_profile")
    profession = models.CharField(max_length=20, choices=Profession.choices, default=Profession.HERBALIST)
    second_profession = models.CharField(max_length=20, choices=Profession.choices, blank=True, default="")
    level = models.PositiveIntegerField(default=4)
    xp = models.PositiveIntegerField(default=76)
    coins = models.PositiveIntegerField(default=24)
    gathering_boost_actions = models.PositiveSmallIntegerField(default=0)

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
        POTIONS = "potions", "Зелья изобилия"
        FISH = "fish", "Рыба"
        SALMON = "salmon", "Лосось"
        TROUT = "trout", "Форель"
        SHELLS = "shells", "Ракушки"
        WOOD = "wood", "Древесина"
        OAK_WOOD = "oak_wood", "Дубовые брёвна"
        BIRCH_WOOD = "birch_wood", "Берёзовые брёвна"
        COAL = "coal", "Уголь"
        MANDRAKE = "mandrake", "Мандрагора"
        CRYSTALS = "crystals", "Кристаллы"
        GRAIN = "grain", "Зерно"
        VEGETABLES = "vegetables", "Овощи"
        MEAT = "meat", "Дичь"
        HIDES = "hides", "Шкуры"
        STONE = "stone", "Камень"
        CLAY = "clay", "Глина"
        WOOL = "wool", "Шерсть"
        FLAX = "flax", "Лён"
        BERRIES = "berries", "Ягоды"
        EGGS = "eggs", "Яйца"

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


class ProfessionAction(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profession_actions")
    action = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("user", "created_at"), name="action_user_time_idx"),
        ]


class PlayerQuest(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="player_quests")
    key = models.CharField(max_length=32)
    progress = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "key"), name="unique_player_quest"),
        ]


class SettlementProject(models.Model):
    slug = models.SlugField(max_length=40, unique=True)
    title = models.CharField(max_length=100)
    description = models.TextField()
    order = models.PositiveSmallIntegerField(unique=True)
    reward_coins = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("order",)

    def __str__(self):
        return self.title


class ProjectRequirement(models.Model):
    project = models.ForeignKey(SettlementProject, on_delete=models.CASCADE, related_name="requirements")
    resource = models.CharField(max_length=16, choices=Inventory.Resource.choices)
    quantity = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("project", "resource"), name="unique_project_resource_requirement"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="project_requirement_quantity_positive"),
        ]


class SettlementContribution(models.Model):
    project = models.ForeignKey(SettlementProject, on_delete=models.CASCADE, related_name="contributions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="settlement_contributions")
    resource = models.CharField(max_length=16, choices=Inventory.Resource.choices)
    quantity = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("project", "resource"), name="settle_contrib_proj_res_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="settlement_contribution_quantity_positive"),
        ]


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
