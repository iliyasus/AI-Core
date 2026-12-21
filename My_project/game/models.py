from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Profession(models.TextChoices):
    """Профессии персонажа, которые можно выбрать при регистрации или развитии."""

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
    DOCTOR = "doctor", "Доктор"
    WARRIOR = "warrior", "Воин"
    BLACKSMITH = "blacksmith", "Кузнец"
    ENCHANTER = "enchanter", "Чародей"


class Settlement(models.Model):
    """Поселение, в котором жители вместе выполняют проекты."""

    name = models.CharField(max_length=50)
    name_key = models.CharField(max_length=150, unique=True, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="owned_settlements", null=True, blank=True,
    )
    is_starter = models.BooleanField(default=False)
    project_discounts = models.PositiveIntegerField(default=0)
    treasury = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("is_starter",), condition=Q(is_starter=True),
                name="unique_starter_settlement",
            ),
        ]

    def __str__(self):
        return self.name


class MayorOffice(models.Model):
    settlement = models.OneToOneField(Settlement, on_delete=models.CASCADE, related_name="mayor_office")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="mayor_offices")
    level = models.PositiveIntegerField(default=1)
    xp = models.PositiveIntegerField(default=0)


class TreasuryDebt(models.Model):
    settlement = models.ForeignKey(Settlement, on_delete=models.PROTECT, related_name="debts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="treasury_debts")
    amount = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="treasury_debt_positive")]


class PlayerProfile(models.Model):
    """Игровой прогресс и выбранные ремёсла, связанные с аккаунтом один к одному."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="player_profile")
    settlement = models.ForeignKey(Settlement, on_delete=models.PROTECT, related_name="residents")
    profession = models.CharField(max_length=20, choices=Profession.choices, default=Profession.HERBALIST)
    second_profession = models.CharField(max_length=20, choices=Profession.choices, blank=True, default="")
    third_profession = models.CharField(max_length=20, choices=Profession.choices, blank=True, default="")
    level = models.PositiveIntegerField(default=1)
    xp = models.PositiveIntegerField(default=0)
    second_level = models.PositiveIntegerField(default=1)
    second_xp = models.PositiveIntegerField(default=0)
    third_level = models.PositiveIntegerField(default=1)
    third_xp = models.PositiveIntegerField(default=0)
    coins = models.PositiveIntegerField(default=24)
    gathering_boost_actions = models.PositiveSmallIntegerField(default=0)
    luck_gathering_actions = models.PositiveSmallIntegerField(default=0)
    gathering_meals = models.JSONField(default=list)
    experience_drinks = models.JSONField(default=list)
    next_battle_health_bonus = models.PositiveIntegerField(default=0)
    active_battle_health_bonus = models.PositiveIntegerField(default=0)
    next_battle_attack_bonus = models.PositiveIntegerField(default=0)
    health = models.PositiveIntegerField(default=100)
    illness = models.CharField(max_length=16, blank=True, default="")
    strength_training = models.PositiveIntegerField(default=0)
    health_training = models.PositiveIntegerField(default=0)
    diagnosis_case = models.CharField(max_length=16, blank=True, default="")
    equipment_ready = models.BooleanField(default=False)
    battle_potion_ready = models.BooleanField(default=False)

    def has_profession(self, profession):
        return profession in (self.profession, self.second_profession, self.third_profession)

    def profession_fields(self, profession):
        if profession == self.profession:
            return "level", "xp"
        if profession and profession == self.second_profession:
            return "second_level", "second_xp"
        if profession and profession == self.third_profession:
            return "third_level", "third_xp"
        raise ValueError("Профессия не освоена.")

    def profession_level(self, profession):
        level_field, _ = self.profession_fields(profession)
        return getattr(self, level_field)

    def profession_xp(self, profession):
        _, xp_field = self.profession_fields(profession)
        return getattr(self, xp_field)

    @property
    def highest_profession_level(self):
        levels = [self.level]
        if self.second_profession:
            levels.append(self.second_level)
        if self.third_profession:
            levels.append(self.third_level)
        return max(levels)

    @property
    def max_health(self):
        base = (100 + 5 * (self.profession_level(Profession.WARRIOR) - 1) + self.health_training + self.active_battle_health_bonus
                if self.has_profession(Profession.WARRIOR) else 100)
        jewelry = Gear.objects.filter(user_id=self.user_id, equipped=True, slot__in=(Gear.Slot.RING, Gear.Slot.NECKLACE))
        return base + sum(5 for item in jewelry if "effect" in item.enchantments)

    @property
    def xp_required(self):
        """Возвращает порог опыта для следующего уровня."""
        return 100 + max(0, self.level - 4) * 50

    def __str__(self):
        return f"{self.user.username}: {self.get_profession_display()} {self.level}"


class Inventory(models.Model):
    """Количество каждого типа ресурса в сумке отдельного игрока."""

    class Resource(models.TextChoices):
        """Допустимые игровые ресурсы и их подписи для интерфейса."""

        HERBS = "herbs", "Лунницы"
        ORE = "ore", "Железная руда"
        MUSHROOMS = "mushrooms", "Лесные грибы"
        POTIONS = "potions", "Зелья изобилия"
        WISDOM_POTIONS = "wisdom_potions", "Зелья мудрости"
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
        MEDICINE = "medicine", "Лекарства"
        FOOD = "food", "Еда"
        EQUIPMENT = "equipment", "Снаряжение воина"
        BATTLE_POTION = "battle_potion", "Боевые зелья"
        OREGANO = "oregano", "Душица"
        GOLD = "gold", "Золото"
        DIAMOND = "diamond", "Алмаз"
        SAPPHIRE = "sapphire", "Сапфир"
        EMERALD = "emerald", "Изумруд"
        RUBY = "ruby", "Рубин"
        AMETHYST = "amethyst", "Аметист"
        MARBLE = "marble", "Мрамор"
        FRUITS = "fruits", "Фрукты"
        SACRED_WOOD = "sacred_wood", "Священное дерево"
        STRONG_WOOD = "strong_wood", "Крепкое древо"
        SHIRT = "shirt", "Рубашка"
        TROUSERS = "trousers", "Штаны"
        HAT = "hat", "Шапка"
        CLOAK = "cloak", "Плащ"
        LUCK_POTION = "luck_potion", "Зелья удачи"
        SALMON_MEAL = "salmon_meal", "Жареный лосось"
        STEW = "stew", "Рагу"
        MUSHROOM_MEAL = "mushroom_meal", "Грибное блюдо"
        TROUT_MEAL = "trout_meal", "Форель с овощами"
        FRUIT_PIE = "fruit_pie", "Фруктовый пирог"
        FRUIT_DRINK = "fruit_drink", "Фруктовый напиток"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inventory")
    resource = models.CharField(max_length=16, choices=Resource.choices)
    quantity = models.PositiveIntegerField(default=0)

    class Meta:
        # У игрока должна быть одна строка на ресурс, а количество не может быть отрицательным.
        constraints = [
            models.UniqueConstraint(fields=("user", "resource"), name="unique_inventory_resource_per_user"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="inventory_quantity_nonnegative"),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.get_resource_display()} x{self.quantity}"


class Gear(models.Model):
    class Slot(models.TextChoices):
        SWORD = "sword", "Меч"
        ARMOR = "armor", "Броня"
        AXE = "axe", "Топор"
        PICKAXE = "pickaxe", "Кирка"
        BOW = "bow", "Лук"
        STAFF = "staff", "Посох"
        RING = "ring", "Кольцо"
        NECKLACE = "necklace", "Ожерелье"
        FISHING_ROD = "fishing_rod", "Удочка"
        SHIRT = "shirt", "Рубашка"
        TROUSERS = "trousers", "Штаны"
        HAT = "hat", "Шапка"
        CLOAK = "cloak", "Плащ"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gear")
    recipe = models.CharField(max_length=20)
    slot = models.CharField(max_length=12, choices=Slot.choices)
    power = models.PositiveSmallIntegerField(default=0)
    durability = models.PositiveSmallIntegerField(null=True, blank=True)
    max_durability = models.PositiveSmallIntegerField(null=True, blank=True)
    gem = models.CharField(max_length=16, blank=True, default="")
    reinforced = models.BooleanField(default=False)
    enchantments = models.JSONField(default=list)
    equipped = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "slot"), condition=Q(equipped=True), name="unique_equipped_gear_slot"),
            models.UniqueConstraint(fields=("user",), condition=Q(recipe="fishing_rod"), name="unique_fishing_rod_per_user"),
            models.CheckConstraint(
                condition=(Q(durability__isnull=True, max_durability__isnull=True) |
                           Q(durability__isnull=False, max_durability__isnull=False,
                             durability__gt=0, max_durability__gte=models.F("durability"))),
                name="gear_durability_valid",
            ),
        ]


class EnchantmentOffer(models.Model):
    class Effect(models.TextChoices):
        EFFECT = "effect", "Основное зачарование"
        DURABILITY = "durability", "Прочность"

    enchanter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="enchantment_offers")
    effect = models.CharField(max_length=16, choices=Effect.choices)
    price = models.PositiveIntegerField()
    is_open = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(price__gt=0), name="enchant_offer_price_positive")]


class ProfessionAction(models.Model):
    """Запись успешного действия для расчёта часового лимита."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profession_actions")
    action = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("user", "created_at"), name="action_user_time_idx"),
        ]


def npc_sale_resource_choices():
    from .constants import GEAR_RECIPES

    return [
        *Inventory.Resource.choices,
        *((f"@{recipe}", data["label"]) for recipe, data in GEAR_RECIPES.items() if data.get("craftable", True)),
    ]


class NpcSale(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="npc_sales")
    resource = models.CharField(max_length=16, choices=npc_sale_resource_choices)
    quantity = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=("user", "resource", "created_at"), name="npc_sale_lookup_idx")]
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="npc_sale_quantity_positive")]


class PlayerQuest(models.Model):
    """Личный прогресс игрока по одному из заданий."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="player_quests")
    key = models.CharField(max_length=32)
    progress = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "key"), name="unique_player_quest"),
        ]


class SettlementProject(models.Model):
    """Этап развития конкретного поселения."""

    settlement = models.ForeignKey(Settlement, on_delete=models.CASCADE, related_name="projects")
    slug = models.SlugField(max_length=40)
    title = models.CharField(max_length=100)
    description = models.TextField()
    order = models.PositiveBigIntegerField()
    reward_coins = models.PositiveSmallIntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("order",)
        constraints = [
            models.UniqueConstraint(fields=("settlement", "slug"), name="unique_settlement_project_slug"),
            models.UniqueConstraint(fields=("settlement", "order"), name="unique_settlement_project_order"),
        ]

    def __str__(self):
        return self.title


class ProjectRequirement(models.Model):
    """Количество конкретного ресурса, необходимое для проекта."""

    project = models.ForeignKey(SettlementProject, on_delete=models.CASCADE, related_name="requirements")
    resource = models.CharField(max_length=16, choices=Inventory.Resource.choices)
    quantity = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("project", "resource"), name="unique_project_resource_requirement"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="project_requirement_quantity_positive"),
        ]


class SettlementContribution(models.Model):
    """Вклад игрока в общий проект поселения."""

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


class TournamentSchedule(models.Model):
    next_at = models.DateTimeField()


class Tournament(models.Model):
    starts_at = models.DateTimeField(unique=True)


class SettlementBattle(models.Model):
    tournament = models.ForeignKey(Tournament, on_delete=models.PROTECT, related_name="battles")
    first = models.ForeignKey(Settlement, on_delete=models.PROTECT, related_name="first_battles")
    second = models.ForeignKey(Settlement, on_delete=models.PROTECT, related_name="second_battles")
    winner = models.ForeignKey(Settlement, on_delete=models.PROTECT, null=True, blank=True, related_name="victories")
    finished_at = models.DateTimeField(null=True, blank=True)
    turn_position = models.PositiveIntegerField(default=0)
    turn_started_at = models.DateTimeField()
    skipped_turns = models.PositiveIntegerField(default=0)


class BattleFighter(models.Model):
    battle = models.ForeignKey(SettlementBattle, on_delete=models.PROTECT, related_name="fighters")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="battle_fighters")
    settlement = models.ForeignKey(Settlement, on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    attack_min = models.PositiveIntegerField()
    attack_max = models.PositiveIntegerField()
    strength_bonus_tenths = models.PositiveIntegerField(default=0)
    defense = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(fields=("battle", "user"), name="unique_battle_fighter"),
            models.UniqueConstraint(fields=("battle", "position"), name="unique_battle_position"),
        ]


class BattleEvent(models.Model):
    battle = models.ForeignKey(SettlementBattle, on_delete=models.PROTECT, related_name="events")
    message = models.CharField(max_length=250)
    created_at = models.DateTimeField()


class BattleTreatment(models.Model):
    battle = models.ForeignKey(SettlementBattle, on_delete=models.PROTECT, related_name="treatments")
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("battle", "doctor"), name="unique_battle_doctor")]


class TradeOffer(models.Model):
    """Предложение обмена; выставленный ресурс резервируется до принятия или отмены."""

    class Status(models.TextChoices):
        """Состояния жизненного цикла предложения обмена."""

        OPEN = "open", "Открыто"
        COMPLETED = "completed", "Завершено"
        CANCELLED = "cancelled", "Отменено"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trade_offers")
    offered_resource = models.CharField(max_length=16, choices=[*Inventory.Resource.choices, ("coins", "Монеты"), ("gear", "Снаряжение")])
    offered_gear = models.ForeignKey(Gear, on_delete=models.SET_NULL, null=True, blank=True, related_name="trade_offers")
    offered_quantity = models.PositiveIntegerField()
    wanted_resource = models.CharField(max_length=16, choices=[*Inventory.Resource.choices, ("coins", "Монеты")])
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
            models.UniqueConstraint(
                fields=("offered_gear",), condition=Q(status="open", offered_gear__isnull=False),
                name="unique_open_gear_offer",
            ),
        ]

    def clean(self):
        """Запрещает обмен ресурса на тот же самый ресурс."""
        if self.offered_resource == self.wanted_resource:
            raise ValidationError("Для обмена нужно выбрать разные ресурсы.")

    def __str__(self):
        return f"{self.owner.username}: {self.offered_quantity} {self.get_offered_resource_display()}"


class TradeReceipt(models.Model):
    """Личная запись о завершённой сделке для участника обмена."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trade_receipts")
    offer = models.ForeignKey(TradeOffer, on_delete=models.CASCADE, related_name="receipts")
    result = models.CharField(max_length=240)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("user", "offer"), name="unique_receipt_per_user_offer"),
        ]
