from .models import Inventory, Profession

# Стартовый набор ресурсов, который копируется в инвентарь нового игрока.
INITIAL_INVENTORY = {
    Inventory.Resource.HERBS: 5,
    Inventory.Resource.ORE: 2,
    Inventory.Resource.MUSHROOMS: 2,
    Inventory.Resource.POTIONS: 1,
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
}

# Данные карточек профессий и действия, доступные каждой из них.
PROFESSION_DETAILS = {
    Profession.HERBALIST: {
        "icon": "🌿",
        "description": "Собирай лекарственные растения и лесные грибы.",
        "actions": (
            ("gather_herbs", Inventory.Resource.HERBS, "Собрать лунницы"),
            ("gather_mushrooms", Inventory.Resource.MUSHROOMS, "Собрать грибы"),
        ),
    },
    Profession.MINER: {
        "icon": "⚒️",
        "description": "Добывай железную руду и уголь в шахтах.",
        "actions": (
            ("mine_ore", Inventory.Resource.ORE, "Добыть железную руду"),
            ("mine_coal", Inventory.Resource.COAL, "Добыть уголь"),
        ),
    },
    Profession.ALCHEMIST: {
        "icon": "⚗️",
        "description": "Ищи редкие ингредиенты и готовь зелья изобилия.",
        "actions": (
            ("gather_mandrake", Inventory.Resource.MANDRAKE, "Собрать мандрагору"),
            ("gather_crystals", Inventory.Resource.CRYSTALS, "Добыть кристаллы"),
        ),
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
        "description": "Заготавливай древесину, дуб и берёзу.",
        "actions": (
            ("cut_wood", Inventory.Resource.WOOD, "Заготовить древесину"),
            ("cut_oak", Inventory.Resource.OAK_WOOD, "Срубить дуб"),
            ("cut_birch", Inventory.Resource.BIRCH_WOOD, "Срубить берёзу"),
        ),
    },
    Profession.FARMER: {
        "icon": "🌾",
        "description": "Выращивай зерно и овощи для поселения.",
        "actions": (
            ("harvest_grain", Inventory.Resource.GRAIN, "Собрать зерно"),
            ("harvest_vegetables", Inventory.Resource.VEGETABLES, "Собрать овощи"),
        ),
    },
    Profession.HUNTER: {
        "icon": "🏹",
        "description": "Охоться на дичь и добывай шкуры.",
        "actions": (
            ("hunt_game", Inventory.Resource.MEAT, "Добыть дичь"),
            ("collect_hides", Inventory.Resource.HIDES, "Собрать шкуры"),
        ),
    },
    Profession.MASON: {
        "icon": "🧱",
        "description": "Добывай камень и глину для строительства.",
        "actions": (
            ("quarry_stone", Inventory.Resource.STONE, "Добыть камень"),
            ("dig_clay", Inventory.Resource.CLAY, "Добыть глину"),
        ),
    },
    Profession.WEAVER: {
        "icon": "🧶",
        "description": "Заготавливай шерсть и лён для одежды.",
        "actions": (
            ("shear_wool", Inventory.Resource.WOOL, "Состричь шерсть"),
            ("gather_flax", Inventory.Resource.FLAX, "Собрать лён"),
        ),
    },
    Profession.COOK: {
        "icon": "🥘",
        "description": "Собирай ягоды и яйца для кухни поселения.",
        "actions": (
            ("gather_berries", Inventory.Resource.BERRIES, "Собрать ягоды"),
            ("collect_eggs", Inventory.Resource.EGGS, "Собрать яйца"),
        ),
    },
}

# Профессия, связанная с каждым ресурсом: используется при фильтрации обмена.
RESOURCE_PROFESSIONS = {
    Inventory.Resource.HERBS: Profession.HERBALIST,
    Inventory.Resource.MUSHROOMS: Profession.HERBALIST,
    Inventory.Resource.ORE: Profession.MINER,
    Inventory.Resource.COAL: Profession.MINER,
    Inventory.Resource.MANDRAKE: Profession.ALCHEMIST,
    Inventory.Resource.CRYSTALS: Profession.ALCHEMIST,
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
    Inventory.Resource.WOOL: Profession.WEAVER,
    Inventory.Resource.FLAX: Profession.WEAVER,
    Inventory.Resource.BERRIES: Profession.COOK,
    Inventory.Resource.EGGS: Profession.COOK,
}

# Значки ресурсов, отправляемые клиенту вместе с игровым состоянием.
RESOURCE_ICONS = {
    Inventory.Resource.HERBS: "🌙",
    Inventory.Resource.ORE: "⛰️",
    Inventory.Resource.MUSHROOMS: "🍄",
    Inventory.Resource.POTIONS: "🧪",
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
