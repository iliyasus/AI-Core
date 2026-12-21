from .models import Gear, Inventory, Profession

# Стартовый набор ресурсов, который копируется в инвентарь нового игрока.
INITIAL_INVENTORY = {
    Inventory.Resource.HERBS: 5,
    Inventory.Resource.ORE: 2,
    Inventory.Resource.MUSHROOMS: 2,
    Inventory.Resource.POTIONS: 1,
    Inventory.Resource.WISDOM_POTIONS: 0,
    Inventory.Resource.FISH: 5,
    Inventory.Resource.WOOD: 5,
    Inventory.Resource.SALMON: 0,
    Inventory.Resource.TROUT: 0,
    Inventory.Resource.SHELLS: 0,
    Inventory.Resource.OAK_WOOD: 0,
    Inventory.Resource.BIRCH_WOOD: 0,
    Inventory.Resource.COAL: 0,
    Inventory.Resource.MANDRAKE: 0,
    Inventory.Resource.CRYSTALS: 0,
    Inventory.Resource.GRAIN: 0,
    Inventory.Resource.VEGETABLES: 0,
    Inventory.Resource.MEAT: 0,
    Inventory.Resource.HIDES: 0,
    Inventory.Resource.STONE: 0,
    Inventory.Resource.CLAY: 0,
    Inventory.Resource.WOOL: 0,
    Inventory.Resource.FLAX: 0,
    Inventory.Resource.BERRIES: 0,
    Inventory.Resource.EGGS: 0,
    Inventory.Resource.MEDICINE: 0,
    Inventory.Resource.FOOD: 0,
    Inventory.Resource.EQUIPMENT: 0,
    Inventory.Resource.BATTLE_POTION: 0,
    Inventory.Resource.OREGANO: 0,
    Inventory.Resource.GOLD: 0,
    Inventory.Resource.DIAMOND: 0,
    Inventory.Resource.SAPPHIRE: 0,
    Inventory.Resource.EMERALD: 0,
    Inventory.Resource.RUBY: 0,
    Inventory.Resource.AMETHYST: 0,
    Inventory.Resource.MARBLE: 0,
    Inventory.Resource.FRUITS: 0,
    Inventory.Resource.SACRED_WOOD: 0,
    Inventory.Resource.STRONG_WOOD: 0,
    Inventory.Resource.SHIRT: 0,
    Inventory.Resource.TROUSERS: 0,
    Inventory.Resource.HAT: 0,
    Inventory.Resource.CLOAK: 0,
    Inventory.Resource.LUCK_POTION: 0,
    Inventory.Resource.SALMON_MEAL: 0,
    Inventory.Resource.STEW: 0,
    Inventory.Resource.MUSHROOM_MEAL: 0,
    Inventory.Resource.TROUT_MEAL: 0,
    Inventory.Resource.FRUIT_PIE: 0,
    Inventory.Resource.FRUIT_DRINK: 0,
}

REWARD_RESOURCES = {
    Profession.HERBALIST: Inventory.Resource.HERBS,
    Profession.MINER: Inventory.Resource.ORE,
    Profession.ALCHEMIST: Inventory.Resource.POTIONS,
    Profession.FISHER: Inventory.Resource.SALMON,
    Profession.LUMBERJACK: Inventory.Resource.OAK_WOOD,
    Profession.FARMER: Inventory.Resource.GRAIN,
    Profession.HUNTER: Inventory.Resource.HIDES,
    Profession.MASON: Inventory.Resource.STONE,
    Profession.WEAVER: Inventory.Resource.FLAX,
    Profession.COOK: Inventory.Resource.FOOD,
    Profession.DOCTOR: Inventory.Resource.MEDICINE,
    Profession.WARRIOR: Inventory.Resource.EQUIPMENT,
    Profession.BLACKSMITH: Inventory.Resource.ORE,
    Profession.ENCHANTER: Inventory.Resource.AMETHYST,
}
REWARD_LEVELS = range(10, 101, 5)
GATHERING_PROFESSIONS = {
    Profession.HERBALIST, Profession.MINER, Profession.FISHER, Profession.LUMBERJACK,
    Profession.FARMER, Profession.HUNTER, Profession.MASON, Profession.WEAVER,
}


def level_reward(profession, level):
    resource = REWARD_RESOURCES[profession]
    quantity = (5 if profession in GATHERING_PROFESSIONS else 1) * (1 + (level - 10) // 10)
    return resource, quantity, f"{quantity} × {dict(Inventory.Resource.choices)[resource]}"

# Пары профессий чередуются каждую неделю; бонус относится только к сбору.
SEASONS = (
    ("Сезон туманных трав", (Profession.HERBALIST, Profession.ALCHEMIST)),
    ("Сезон глубоких шахт", (Profession.MINER, Profession.MASON)),
    ("Сезон лесных троп", (Profession.LUMBERJACK, Profession.HUNTER)),
    ("Сезон щедрых полей", (Profession.FARMER, Profession.WEAVER)),
    ("Сезон рек и очагов", (Profession.FISHER, Profession.COOK)),
)

# Дополнительные проекты выбираются случайно после начальных проектов поселения.
SETTLEMENT_PROJECT_TEMPLATES = (
    ("Дозорная башня", "Построй башню для защиты поселения.", 25, ((Inventory.Resource.WOOD, 14), (Inventory.Resource.STONE, 12))),
    ("Рыбацкий причал", "Подготовь пристань и припасы для рыбаков.", 25, ((Inventory.Resource.WOOD, 12), (Inventory.Resource.FISH, 10), (Inventory.Resource.FLAX, 8))),
    ("Мельница", "Построй мельницу и привези зерно.", 30, ((Inventory.Resource.STONE, 14), (Inventory.Resource.WOOD, 12), (Inventory.Resource.GRAIN, 10))),
    ("Ткацкая мастерская", "Подготовь материалы для местных ткачей.", 25, ((Inventory.Resource.WOOL, 12), (Inventory.Resource.FLAX, 12), (Inventory.Resource.WOOD, 8))),
    ("Теплица травника", "Устрой защищённую теплицу для редких растений.", 30, ((Inventory.Resource.HERBS, 12), (Inventory.Resource.MANDRAKE, 8), (Inventory.Resource.CLAY, 10))),
    ("Кузница", "Собери материалы для новой кузницы.", 30, ((Inventory.Resource.ORE, 14), (Inventory.Resource.COAL, 10), (Inventory.Resource.STONE, 12))),
    ("Дом охотника", "Обеспечь охотников припасами и убежищем.", 25, ((Inventory.Resource.MEAT, 10), (Inventory.Resource.HIDES, 10), (Inventory.Resource.WOOD, 12))),
    ("Общая столовая", "Подготовь продукты и посуду для жителей.", 30, ((Inventory.Resource.VEGETABLES, 12), (Inventory.Resource.EGGS, 10), (Inventory.Resource.CLAY, 8))),
    ("Пристань", "Построй пристань из дуба, ракушек и камня.", 30, ((Inventory.Resource.OAK_WOOD, 12), (Inventory.Resource.SHELLS, 10), (Inventory.Resource.STONE, 12))),
    ("Лесное убежище", "Построй убежище из берёзы и шкур.", 25, ((Inventory.Resource.BIRCH_WOOD, 12), (Inventory.Resource.HIDES, 10))),
    ("Здание совета", "Построй здание совета из мрамора и камня.", 30, ((Inventory.Resource.MARBLE, 12), (Inventory.Resource.STONE, 12), (Inventory.Resource.WOOD, 8))),
)

# Данные карточек профессий и действия, доступные каждой из них.
PROFESSION_DETAILS = {
    Profession.HERBALIST: {
        "icon": "🌿",
        "description": "Собирай растения, грибы и ягоды для алхимиков и поваров.",
        "actions": (
            ("gather_herbs", Inventory.Resource.HERBS, "Собрать лунницы"),
            ("gather_mushrooms", Inventory.Resource.MUSHROOMS, "Собрать грибы"),
            ("gather_mandrake", Inventory.Resource.MANDRAKE, "Собрать мандрагору"),
            ("gather_oregano", Inventory.Resource.OREGANO, "Собрать душицу"),
            ("gather_berries", Inventory.Resource.BERRIES, "Собрать ягоды"),
        ),
    },
    Profession.MINER: {
        "icon": "⚒️",
        "description": "Добывай руду, уголь, золото, кристаллы и редкие камни.",
        "actions": (
            ("mine_ore", Inventory.Resource.ORE, "Добыть железную руду"),
            ("mine_coal", Inventory.Resource.COAL, "Добыть уголь"),
            ("mine_gold", Inventory.Resource.GOLD, "Добыть золото"),
            ("gather_crystals", Inventory.Resource.CRYSTALS, "Добыть кристаллы"),
            ("mine_gems", Inventory.Resource.DIAMOND, "Добыть редкий камень"),
        ),
    },
    Profession.ALCHEMIST: {
        "icon": "⚗️",
        "description": "Создавай зелья из ингредиентов, добытых другими мастерами.",
        "actions": (),
    },
    Profession.FISHER: {
        "icon": "🎣",
        "description": "Лови рыбу разных видов и собирай ракушки.",
        "actions": (
            ("fish", Inventory.Resource.FISH, "Поймать рыбу"),
            ("catch_salmon", Inventory.Resource.SALMON, "Поймать лосося"),
            ("catch_trout", Inventory.Resource.TROUT, "Поймать форель"),
            ("collect_shells", Inventory.Resource.SHELLS, "Собрать ракушки"),
        ),
    },
    Profession.LUMBERJACK: {
        "icon": "🪓",
        "description": "Заготавливай обычную и редкую древесину.",
        "actions": (
            ("cut_wood", Inventory.Resource.WOOD, "Заготовить древесину"),
            ("cut_oak", Inventory.Resource.OAK_WOOD, "Срубить дуб"),
            ("cut_birch", Inventory.Resource.BIRCH_WOOD, "Срубить берёзу"),
            ("cut_sacred_wood", Inventory.Resource.SACRED_WOOD, "Срубить священное дерево"),
            ("cut_strong_wood", Inventory.Resource.STRONG_WOOD, "Срубить крепкое древо"),
        ),
    },
    Profession.FARMER: {
        "icon": "🌾",
        "description": "Собирай продукты и лён для ремесленников.",
        "actions": (
            ("harvest_grain", Inventory.Resource.GRAIN, "Собрать зерно"),
            ("harvest_vegetables", Inventory.Resource.VEGETABLES, "Собрать овощи"),
            ("collect_eggs", Inventory.Resource.EGGS, "Собрать яйца"),
            ("harvest_fruits", Inventory.Resource.FRUITS, "Собрать фрукты"),
            ("gather_flax", Inventory.Resource.FLAX, "Собрать лён"),
        ),
    },
    Profession.HUNTER: {
        "icon": "🏹",
        "description": "Охоться на дичь и добывай шкуры.",
        "actions": (
            ("hunt_game", Inventory.Resource.MEAT, "Добыть дичь"),
            ("collect_hides", Inventory.Resource.HIDES, "Собрать шкуры"),
            ("shear_wool", Inventory.Resource.WOOL, "Собрать шерсть"),
        ),
    },
    Profession.MASON: {
        "icon": "🧱",
        "description": "Добывай строительные материалы и редкие камни.",
        "actions": (
            ("quarry_stone", Inventory.Resource.STONE, "Добыть камень"),
            ("dig_clay", Inventory.Resource.CLAY, "Добыть глину"),
            ("quarry_marble", Inventory.Resource.MARBLE, "Добыть мрамор"),
            ("quarry_gems", Inventory.Resource.AMETHYST, "Добыть редкий камень"),
        ),
    },
    Profession.WEAVER: {
        "icon": "🧶",
        "description": "Шей одежду из льна, шерсти и шкур.",
        "actions": (),
    },
    Profession.COOK: {
        "icon": "🥘",
        "description": "Готовь еду из продуктов, добытых другими мастерами.",
        "actions": (),
    },
    Profession.DOCTOR: {
        "icon": "🩺",
        "description": "Готовь лекарства и лечи жителей.",
        "actions": (),
    },
    Profession.WARRIOR: {
        "icon": "🛡️",
        "description": "Тренируйся и защищай поселение в соревнованиях.",
        "actions": (),
    },
    Profession.BLACKSMITH: {
        "icon": "🔨",
        "description": "Создавай инструменты, оружие, броню и украшения.",
        "actions": (),
    },
    Profession.ENCHANTER: {
        "icon": "✨",
        "description": "Зачаровывай снаряжение и помогай другим жителям.",
        "actions": (),
    },
}

GEAR_RECIPES = {}
for material, prefix, multiplier in (("iron", "Железн", 1), ("diamond", "Алмазн", 2)):
    for slot, label, base_power in (
        (Gear.Slot.SWORD, "ый меч", 2), (Gear.Slot.ARMOR, "ая броня", 1),
        (Gear.Slot.AXE, "ый топор", 1), (Gear.Slot.PICKAXE, "ая кирка", 1),
        (Gear.Slot.BOW, "ый лук", 1),
    ):
        ingredients = {Inventory.Resource.ORE: 5}
        if material == "diamond":
            ingredients[Inventory.Resource.DIAMOND] = 1
        GEAR_RECIPES[f"{material}_{slot}"] = {
            "label": prefix + label, "slot": slot, "power": base_power * multiplier,
            "durability": 10 if slot in (Gear.Slot.SWORD, Gear.Slot.ARMOR) else 20,
            "ingredients": ingredients, "reinforce": slot in (Gear.Slot.SWORD, Gear.Slot.AXE),
            "gem": False,
        }
GEAR_RECIPES.update({
    "staff": {"label": "Посох", "slot": Gear.Slot.STAFF, "power": 0, "durability": 20,
              "ingredients": {Inventory.Resource.SACRED_WOOD: 5}, "reinforce": True, "gem": False},
    "ring": {"label": "Кольцо", "slot": Gear.Slot.RING, "power": 0, "durability": None,
             "ingredients": {Inventory.Resource.GOLD: 1}, "reinforce": False, "gem": True},
    "necklace": {"label": "Ожерелье", "slot": Gear.Slot.NECKLACE, "power": 0, "durability": None,
                 "ingredients": {Inventory.Resource.GOLD: 2}, "reinforce": False, "gem": True},
})
JEWEL_GEMS = (Inventory.Resource.RUBY, Inventory.Resource.SAPPHIRE, Inventory.Resource.EMERALD, Inventory.Resource.AMETHYST)

CLOTHING_SLOTS = {
    Inventory.Resource.SHIRT: Gear.Slot.SHIRT,
    Inventory.Resource.TROUSERS: Gear.Slot.TROUSERS,
    Inventory.Resource.HAT: Gear.Slot.HAT,
    Inventory.Resource.CLOAK: Gear.Slot.CLOAK,
}
for resource, slot in CLOTHING_SLOTS.items():
    GEAR_RECIPES[f"wear_{resource}"] = {
        "label": dict(Inventory.Resource.choices)[resource], "slot": slot, "power": 0,
        "durability": None, "ingredients": {}, "reinforce": False, "gem": False, "craftable": False,
    }
GEAR_RECIPES["fishing_rod"] = {
    "label": "Удочка рыбака", "slot": Gear.Slot.FISHING_ROD, "power": 0,
    "durability": None, "ingredients": {}, "reinforce": False, "gem": False, "craftable": False,
}

SUPPORT_RECIPES = {
    "medicine": (Profession.DOCTOR, Inventory.Resource.MEDICINE, {
        Inventory.Resource.HERBS: 2, Inventory.Resource.MUSHROOMS: 1,
        Inventory.Resource.WOOL: 1, Inventory.Resource.CLAY: 1,
    }),
    "fish_meal": (Profession.COOK, Inventory.Resource.FOOD, {
        Inventory.Resource.FISH: 1, Inventory.Resource.GRAIN: 1, Inventory.Resource.VEGETABLES: 1,
    }),
    "meat_meal": (Profession.COOK, Inventory.Resource.STEW, {
        Inventory.Resource.MEAT: 1, Inventory.Resource.BERRIES: 1, Inventory.Resource.VEGETABLES: 1,
    }),
    "salmon_meal": (Profession.COOK, Inventory.Resource.SALMON_MEAL, {
        Inventory.Resource.SALMON: 1, Inventory.Resource.GRAIN: 1,
    }),
    "mushroom_meal": (Profession.COOK, Inventory.Resource.MUSHROOM_MEAL, {
        Inventory.Resource.MUSHROOMS: 2, Inventory.Resource.EGGS: 1, Inventory.Resource.OREGANO: 1,
    }),
    "trout_meal": (Profession.COOK, Inventory.Resource.TROUT_MEAL, {
        Inventory.Resource.TROUT: 1, Inventory.Resource.VEGETABLES: 1,
    }),
    "fruit_pie": (Profession.COOK, Inventory.Resource.FRUIT_PIE, {
        Inventory.Resource.FRUITS: 1, Inventory.Resource.GRAIN: 1,
    }),
    "fruit_drink": (Profession.COOK, Inventory.Resource.FRUIT_DRINK, {
        Inventory.Resource.FRUITS: 2, Inventory.Resource.BERRIES: 1,
    }),
    "battle_potion": (Profession.ALCHEMIST, Inventory.Resource.BATTLE_POTION, {
        Inventory.Resource.MANDRAKE: 1, Inventory.Resource.CRYSTALS: 1,
        Inventory.Resource.FLAX: 1,
    }),
    "luck_potion": (Profession.ALCHEMIST, Inventory.Resource.LUCK_POTION, {
        Inventory.Resource.MANDRAKE: 1, Inventory.Resource.MUSHROOMS: 1,
        Inventory.Resource.CRYSTALS: 1,
    }),
    "shirt": (Profession.WEAVER, Inventory.Resource.SHIRT, {
        Inventory.Resource.FLAX: 2, Inventory.Resource.WOOL: 1,
    }),
    "trousers": (Profession.WEAVER, Inventory.Resource.TROUSERS, {
        Inventory.Resource.FLAX: 2, Inventory.Resource.HIDES: 1,
    }),
    "hat": (Profession.WEAVER, Inventory.Resource.HAT, {
        Inventory.Resource.WOOL: 2, Inventory.Resource.HIDES: 1,
    }),
    "cloak": (Profession.WEAVER, Inventory.Resource.CLOAK, {
        Inventory.Resource.WOOL: 2, Inventory.Resource.FLAX: 1, Inventory.Resource.HIDES: 1,
    }),
}

FOOD_EFFECTS = {
    "salmon_meal": (Inventory.Resource.SALMON_MEAL, "health", 30, "Восстанавливает до 30 здоровья."),
    "stew": (Inventory.Resource.STEW, "battle_health", 10, "+10 здоровья в следующей битве."),
    "mushroom_meal": (Inventory.Resource.MUSHROOM_MEAL, "gather", 1, "+1 к следующим трём обычным сборам."),
    "trout_meal": (Inventory.Resource.TROUT_MEAL, "battle_attack", 1, "+1 к удару в следующей битве."),
    "fruit_pie": (Inventory.Resource.FRUIT_PIE, "health", 15, "Восстанавливает до 15 здоровья."),
    "fruit_drink": (Inventory.Resource.FRUIT_DRINK, "experience", 4, "+4 опыта за следующие три действия с опытом."),
}

NPC_PRICES = {resource: 1 for resource in Inventory.Resource.values}
NPC_PRICES.update({
    Inventory.Resource.FOOD: 4, Inventory.Resource.SALMON_MEAL: 4,
    Inventory.Resource.STEW: 4, Inventory.Resource.MUSHROOM_MEAL: 4,
    Inventory.Resource.TROUT_MEAL: 4, Inventory.Resource.FRUIT_PIE: 4,
    Inventory.Resource.FRUIT_DRINK: 4, Inventory.Resource.SHIRT: 4,
    Inventory.Resource.TROUSERS: 4, Inventory.Resource.HAT: 4, Inventory.Resource.CLOAK: 4,
    Inventory.Resource.MEDICINE: 6, Inventory.Resource.EQUIPMENT: 6,
    Inventory.Resource.POTIONS: 6, Inventory.Resource.WISDOM_POTIONS: 6,
    Inventory.Resource.BATTLE_POTION: 6, Inventory.Resource.LUCK_POTION: 6,
    Inventory.Resource.DIAMOND: 6, Inventory.Resource.SAPPHIRE: 6,
    Inventory.Resource.EMERALD: 6, Inventory.Resource.RUBY: 6,
    Inventory.Resource.AMETHYST: 6,
})


def npc_gear_sale_key(recipe):
    if recipe.startswith("wear_"):
        return recipe[len("wear_"):]
    return f"@{recipe}"


NPC_GEAR_PRICES = {
    npc_gear_sale_key(recipe): NPC_PRICES.get(npc_gear_sale_key(recipe), NPC_PRICES[Inventory.Resource.EQUIPMENT])
    for recipe in GEAR_RECIPES if recipe != "fishing_rod"
}

# Профессия, связанная с каждым ресурсом: используется при фильтрации обмена.
RESOURCE_PROFESSIONS = {
    Inventory.Resource.HERBS: Profession.HERBALIST,
    Inventory.Resource.MUSHROOMS: Profession.HERBALIST,
    Inventory.Resource.ORE: Profession.MINER,
    Inventory.Resource.COAL: Profession.MINER,
    Inventory.Resource.WISDOM_POTIONS: Profession.ALCHEMIST,
    Inventory.Resource.MANDRAKE: Profession.HERBALIST,
    Inventory.Resource.CRYSTALS: Profession.MINER,
    Inventory.Resource.POTIONS: Profession.ALCHEMIST,
    Inventory.Resource.FISH: Profession.FISHER,
    Inventory.Resource.SALMON: Profession.FISHER,
    Inventory.Resource.TROUT: Profession.FISHER,
    Inventory.Resource.SHELLS: Profession.FISHER,
    Inventory.Resource.WOOD: Profession.LUMBERJACK,
    Inventory.Resource.OAK_WOOD: Profession.LUMBERJACK,
    Inventory.Resource.BIRCH_WOOD: Profession.LUMBERJACK,
    Inventory.Resource.GRAIN: Profession.FARMER,
    Inventory.Resource.VEGETABLES: Profession.FARMER,
    Inventory.Resource.MEAT: Profession.HUNTER,
    Inventory.Resource.HIDES: Profession.HUNTER,
    Inventory.Resource.STONE: Profession.MASON,
    Inventory.Resource.CLAY: Profession.MASON,
    Inventory.Resource.WOOL: Profession.HUNTER,
    Inventory.Resource.FLAX: Profession.FARMER,
    Inventory.Resource.BERRIES: Profession.HERBALIST,
    Inventory.Resource.EGGS: Profession.FARMER,
    Inventory.Resource.MEDICINE: Profession.DOCTOR,
    Inventory.Resource.FOOD: Profession.COOK,
    Inventory.Resource.EQUIPMENT: Profession.WARRIOR,
    Inventory.Resource.BATTLE_POTION: Profession.ALCHEMIST,
    Inventory.Resource.OREGANO: Profession.HERBALIST,
    Inventory.Resource.GOLD: Profession.MINER,
    Inventory.Resource.DIAMOND: Profession.MINER,
    Inventory.Resource.SAPPHIRE: Profession.MINER,
    Inventory.Resource.EMERALD: Profession.MINER,
    Inventory.Resource.RUBY: Profession.MINER,
    Inventory.Resource.AMETHYST: Profession.MASON,
    Inventory.Resource.MARBLE: Profession.MASON,
    Inventory.Resource.FRUITS: Profession.FARMER,
    Inventory.Resource.SACRED_WOOD: Profession.LUMBERJACK,
    Inventory.Resource.STRONG_WOOD: Profession.LUMBERJACK,
    Inventory.Resource.SHIRT: Profession.WEAVER,
    Inventory.Resource.TROUSERS: Profession.WEAVER,
    Inventory.Resource.HAT: Profession.WEAVER,
    Inventory.Resource.CLOAK: Profession.WEAVER,
    Inventory.Resource.LUCK_POTION: Profession.ALCHEMIST,
    Inventory.Resource.SALMON_MEAL: Profession.COOK,
    Inventory.Resource.STEW: Profession.COOK,
    Inventory.Resource.MUSHROOM_MEAL: Profession.COOK,
    Inventory.Resource.TROUT_MEAL: Profession.COOK,
    Inventory.Resource.FRUIT_PIE: Profession.COOK,
    Inventory.Resource.FRUIT_DRINK: Profession.COOK,
}

# Значки ресурсов, отправляемые клиенту вместе с игровым состоянием.
RESOURCE_ICONS = {
    Inventory.Resource.HERBS: "🌙",
    Inventory.Resource.ORE: "⛰️",
    Inventory.Resource.MUSHROOMS: "🍄",
    Inventory.Resource.POTIONS: "🧪",
    Inventory.Resource.WISDOM_POTIONS: "✨",
    Inventory.Resource.FISH: "🐟",
    Inventory.Resource.SALMON: "🐠",
    Inventory.Resource.TROUT: "🎣",
    Inventory.Resource.SHELLS: "🐚",
    Inventory.Resource.WOOD: "🪵",
    Inventory.Resource.OAK_WOOD: "🌳",
    Inventory.Resource.BIRCH_WOOD: "🌲",
    Inventory.Resource.COAL: "⚫",
    Inventory.Resource.MANDRAKE: "🌱",
    Inventory.Resource.CRYSTALS: "💎",
    Inventory.Resource.GRAIN: "🌾",
    Inventory.Resource.VEGETABLES: "🥕",
    Inventory.Resource.MEAT: "🥩",
    Inventory.Resource.HIDES: "🦬",
    Inventory.Resource.STONE: "🪨",
    Inventory.Resource.CLAY: "🧱",
    Inventory.Resource.WOOL: "🐑",
    Inventory.Resource.FLAX: "🧵",
    Inventory.Resource.BERRIES: "🫐",
    Inventory.Resource.EGGS: "🥚",
    Inventory.Resource.MEDICINE: "💊",
    Inventory.Resource.FOOD: "🍲",
    Inventory.Resource.EQUIPMENT: "🛡️",
    Inventory.Resource.BATTLE_POTION: "⚔️",
    Inventory.Resource.OREGANO: "🌿",
    Inventory.Resource.GOLD: "🪙",
    Inventory.Resource.DIAMOND: "💎",
    Inventory.Resource.SAPPHIRE: "💎",
    Inventory.Resource.EMERALD: "💎",
    Inventory.Resource.RUBY: "💎",
    Inventory.Resource.AMETHYST: "💎",
    Inventory.Resource.MARBLE: "🪨",
    Inventory.Resource.FRUITS: "🍎",
    Inventory.Resource.SACRED_WOOD: "🌳",
    Inventory.Resource.STRONG_WOOD: "🪵",
    Inventory.Resource.SHIRT: "👕",
    Inventory.Resource.TROUSERS: "👖",
    Inventory.Resource.HAT: "🧢",
    Inventory.Resource.CLOAK: "🧥",
    Inventory.Resource.LUCK_POTION: "🍀",
    Inventory.Resource.SALMON_MEAL: "🐟",
    Inventory.Resource.STEW: "🍲",
    Inventory.Resource.MUSHROOM_MEAL: "🍄",
    Inventory.Resource.TROUT_MEAL: "🐟",
    Inventory.Resource.FRUIT_PIE: "🥧",
    Inventory.Resource.FRUIT_DRINK: "🥤",
}

# Шаблоны личных поручений: цель, текст и награда за выполнение.
PERSONAL_QUESTS = {
    "craftsman": {
        "title": "Первые шаги мастера",
        "description": "Выполни 5 действий своего ремесла.",
        "goal": 5,
        "reward": 20,
    },
    "helper": {
        "title": "Помощник Миролесья",
        "description": "Внеси 3 вклада в восстановление поселения.",
        "goal": 3,
        "reward": 25,
    },
}
