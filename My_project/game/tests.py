import json
from datetime import datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .constants import REWARD_LEVELS, level_reward
from .models import (
    Inventory,
    Gear,
    MayorOffice,
    NpcSale,
    PlayerProfile,
    PlayerQuest,
    Profession,
    ProfessionAction,
    ProjectRequirement,
    Settlement,
    SettlementContribution,
    SettlementProject,
    SettlementBattle,
    BattleFighter,
    Tournament,
    TournamentSchedule,
    TradeOffer,
    TradeReceipt,
    TreasuryDebt,
)
from .services import (
    _award_xp, _ensure_settlement_projects, get_current_season, get_settlement_leaderboards,
    settlement_progress,
)
from .contests import _can_rematch, process_competitions


class GameApiTests(TestCase):
    """Проверяет API, игровые правила и сохранение состояния аккаунтов."""

    def setUp(self):
        """Создаёт двух игроков и авторизует владельца для каждого сценария."""
        self.enterContext(patch("game.services.get_current_season", return_value={"professions": ()}))
        self.enterContext(patch("game.health.maybe_contract_disease", return_value=None))
        self.owner = User.objects.create_user(username="owner", password="StrongPass!123")
        self.neighbor = User.objects.create_user(username="neighbor", password="StrongPass!123")
        self.owner_profile = self.owner.player_profile
        self.client.force_login(self.owner)

    def post_json(self, url, payload=None):
        """Отправляет тестовый JSON-запрос к игровому API."""
        return self.client.post(
            url,
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    def quantity(self, user, resource):
        """Читает количество выбранного ресурса у игрока."""
        return Inventory.objects.get(user=user, resource=resource).quantity

    def test_game_page_and_state_api_are_ready_for_the_client(self):
        """Проверяет стартовое состояние и форму ответа, ожидаемую интерфейсом."""
        page = self.client.get(reverse("game"))
        state = self.client.get(reverse("api_state"))

        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="csrf-token-form"')
        self.assertContains(page, "/static/js/app.js")
        self.assertContains(page, "<title>Пути ремесла</title>")
        self.assertContains(page, 'id="craft-wisdom-potion-button"')
        self.assertContains(page, 'id="level-reward-list"')
        self.assertNotContains(page, 'id="reset-demo"')
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json()["inventory"]["herbs"], 5)
        self.assertEqual(state.json()["profile"]["profession"], Profession.HERBALIST)
        self.assertEqual(state.json()["profile"]["level"], 1)
        self.assertEqual(state.json()["profile"]["xp"], 0)
        self.assertEqual(state.json()["profile"]["xp_required"], 100)
        self.assertEqual(state.json()["action_quota"]["remaining"], 5)
        self.assertEqual(len(state.json()["settlement_projects"]), 4)
        self.assertEqual(len(state.json()["professions"]), len(Profession.choices))
        self.assertEqual(len(state.json()["resources"]), len(Inventory.Resource.choices))
        self.assertEqual(len(state.json()["level_rewards"]), len(REWARD_LEVELS))
        self.assertFalse(state.json()["profile"]["can_choose_third"])
        self.assertTrue(
            all(len(profession["actions"]) >= 2 for profession in state.json()["professions"]
                if profession["value"] not in (
                    Profession.DOCTOR, Profession.WARRIOR, Profession.ALCHEMIST,
                    Profession.COOK, Profession.WEAVER, Profession.BLACKSMITH, Profession.ENCHANTER,
                ))
        )
        fisher = next(
            profession
            for profession in state.json()["professions"]
            if profession["value"] == Profession.FISHER
        )
        self.assertEqual(len(fisher["actions"]), 4)
        self.assertEqual(state.json()["settlement_projects"][0]["status"], "active")
        self.assertEqual(len(state.json()["personal_quests"]), 2)

    def test_registration_creates_a_profile_and_initial_inventory(self):
        """Новый аккаунт получает выбранную профессию, ресурсы и поручения."""
        self.client.logout()
        response = self.client.post(
            reverse("register"),
            {
                "username": "new-player",
                "first_name": "Balabay",
                "last_name": "Iliyas",
                "profession": Profession.FISHER,
                "password1": "StrongPass!123",
                "password2": "StrongPass!123",
            },
        )

        self.assertRedirects(response, reverse("game"))
        player = User.objects.get(username="new-player")
        self.assertEqual(player.first_name, "Balabay")
        self.assertEqual(player.last_name, "")
        self.assertTrue(player.player_profile.settlement.is_starter)
        self.assertEqual(player.player_profile.profession, Profession.FISHER)
        self.assertEqual(player.player_profile.level, 1)
        self.assertEqual(player.player_profile.xp, 0)
        self.assertEqual(self.quantity(player, Inventory.Resource.FISH), 5)
        self.assertEqual(PlayerQuest.objects.filter(user=player).count(), 2)

    def test_profession_action_persists_inventory_and_xp(self):
        """Сбор увеличивает запас и начисляет опыт без прежнего демо-старта."""
        response = self.post_json(reverse("perform_action"), {"action": "gather_herbs"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("Добыто 5 ед.", response.json()["message"])
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 10)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.level, 1)
        self.assertEqual(self.owner_profile.xp, 24)

    def test_new_professions_gather_their_configured_resources(self):
        """Проверяет сбор новых ресурсов и возможность обменять их между игроками."""
        self.owner_profile.profession = Profession.LUMBERJACK
        self.owner_profile.save(update_fields=("profession",))

        for action, resource in (
            ("cut_oak", Inventory.Resource.OAK_WOOD),
            ("cut_birch", Inventory.Resource.BIRCH_WOOD),
        ):
            response = self.post_json(reverse("perform_action"), {"action": action})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.quantity(self.owner, resource), 5)

        self.owner_profile.refresh_from_db()
        self.owner_profile.second_profession = Profession.FISHER
        self.owner_profile.save(update_fields=("second_profession",))
        response = self.post_json(reverse("perform_action"), {"action": "catch_salmon"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.SALMON), 5)
        offer_response = self.post_json(
            reverse("offers"),
            {
                "offered_resource": Inventory.Resource.OAK_WOOD,
                "offered_quantity": 2,
                "wanted_resource": Inventory.Resource.SALMON,
                "wanted_quantity": 1,
            },
        )
        self.assertEqual(offer_response.status_code, 201)

    def test_reassigned_and_new_resources_belong_to_gatherers(self):
        cases = (
            (Profession.HERBALIST, "gather_mandrake", Inventory.Resource.MANDRAKE, 5),
            (Profession.HERBALIST, "gather_oregano", Inventory.Resource.OREGANO, 5),
            (Profession.HERBALIST, "gather_berries", Inventory.Resource.BERRIES, 5),
            (Profession.MINER, "gather_crystals", Inventory.Resource.CRYSTALS, 1),
            (Profession.MINER, "mine_gold", Inventory.Resource.GOLD, 1),
            (Profession.FARMER, "collect_eggs", Inventory.Resource.EGGS, 5),
            (Profession.FARMER, "harvest_fruits", Inventory.Resource.FRUITS, 5),
            (Profession.FARMER, "gather_flax", Inventory.Resource.FLAX, 5),
            (Profession.HUNTER, "shear_wool", Inventory.Resource.WOOL, 5),
            (Profession.MASON, "quarry_marble", Inventory.Resource.MARBLE, 5),
            (Profession.LUMBERJACK, "cut_sacred_wood", Inventory.Resource.SACRED_WOOD, 5),
            (Profession.LUMBERJACK, "cut_strong_wood", Inventory.Resource.STRONG_WOOD, 5),
        )
        for profession, action, resource, amount in cases:
            with self.subTest(action=action):
                PlayerProfile.objects.filter(user=self.owner).update(profession=profession)
                ProfessionAction.objects.filter(user=self.owner).delete()
                before = self.quantity(self.owner, resource)
                response = self.post_json(reverse("perform_action"), {"action": action})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.quantity(self.owner, resource), before + amount)

        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.ALCHEMIST)
        ProfessionAction.objects.filter(user=self.owner).delete()
        self.assertEqual(self.post_json(reverse("perform_action"), {"action": "gather_mandrake"}).status_code, 400)

    def test_rare_gems_available_from_level_one_and_potion_doubles_them(self):
        for profession, action, outcomes in (
            (Profession.MINER, "mine_gems", (Inventory.Resource.DIAMOND, Inventory.Resource.SAPPHIRE,
                                             Inventory.Resource.EMERALD, Inventory.Resource.RUBY)),
            (Profession.MASON, "quarry_gems", (Inventory.Resource.AMETHYST, Inventory.Resource.SAPPHIRE,
                                               Inventory.Resource.EMERALD, Inventory.Resource.RUBY)),
        ):
            for gem in outcomes:
                with self.subTest(profession=profession, gem=gem):
                    PlayerProfile.objects.filter(user=self.owner).update(
                        profession=profession, level=1, xp=0, gathering_boost_actions=1,
                    )
                    ProfessionAction.objects.filter(user=self.owner).delete()
                    before = self.quantity(self.owner, gem)
                    with patch("game.services.choice", return_value=gem) as choose:
                        response = self.post_json(reverse("perform_action"), {"action": action})
                    self.assertEqual(response.status_code, 200)
                    choose.assert_called_once_with(outcomes)
                    self.assertEqual(self.quantity(self.owner, gem), before + 2)

    def test_weaver_crafts_tradeable_clothes_for_double_experience(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.WEAVER)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.FLAX).update(quantity=2)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.WOOL).update(quantity=1)
        response = self.post_json(reverse("api_support"), {"action": "craft", "recipe": "shirt"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.SHIRT), 1)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.FLAX), 0)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 48)
        offer = self.post_json(reverse("offers"), {
            "offered_resource": Inventory.Resource.SHIRT, "offered_quantity": 1,
            "wanted_resource": Inventory.Resource.ORE, "wanted_quantity": 1,
        })
        self.assertEqual(offer.status_code, 201)

    def test_rare_gathering_applies_season_and_illness_after_potion(self):
        PlayerProfile.objects.filter(user=self.owner).update(
            profession=Profession.MINER, level=1, illness="cold", gathering_boost_actions=1,
        )
        with patch("game.services.choice", return_value=Inventory.Resource.DIAMOND), \
             patch("game.services.get_current_season", return_value={"professions": (Profession.MINER,)}):
            response = self.post_json(reverse("perform_action"), {"action": "mine_gems"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.DIAMOND), 3)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.gathering_boost_actions, 0)
        self.assertEqual(self.owner_profile.xp, 24)

    def test_weaver_missing_ingredients_does_not_spend_resources_or_action(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.WEAVER)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.FLAX).update(quantity=2)
        response = self.post_json(reverse("api_support"), {"action": "craft", "recipe": "shirt"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.FLAX), 2)
        self.assertFalse(ProfessionAction.objects.filter(user=self.owner).exists())
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 0)

    def test_luck_potion_recipe_and_crafting_experience(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.ALCHEMIST)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.MANDRAKE).update(quantity=1)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.CRYSTALS).update(quantity=1)
        response = self.post_json(reverse("api_support"), {"action": "craft", "recipe": "luck_potion"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.LUCK_POTION), 1)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.MANDRAKE), 0)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.CRYSTALS), 0)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 48)

    def test_luck_and_abundance_stack_on_five_rare_gathers(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.MINER)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.LUCK_POTION).update(quantity=2)
        self.assertEqual(self.post_json(reverse("api_support"), {"action": "use_luck_potion"}).status_code, 200)
        self.assertEqual(self.post_json(reverse("api_support"), {"action": "use_luck_potion"}).status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.LUCK_POTION), 1)
        self.assertEqual(self.post_json(reverse("perform_action"), {"action": "use_potion"}).status_code, 200)
        with patch("game.services.choice", return_value=Inventory.Resource.RUBY), \
             patch("game.services.randint", return_value=3) as bonus:
            for _ in range(5):
                self.assertEqual(self.post_json(reverse("perform_action"), {"action": "mine_gems"}).status_code, 200)
            self.assertEqual(bonus.call_count, 5)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.RUBY), 25)
        self.owner_profile.refresh_from_db()
        self.assertEqual((self.owner_profile.gathering_boost_actions, self.owner_profile.luck_gathering_actions), (0, 0))
        ProfessionAction.objects.filter(user=self.owner).delete()
        with patch("game.services.choice", return_value=Inventory.Resource.RUBY):
            self.assertEqual(self.post_json(reverse("perform_action"), {"action": "mine_gems"}).status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.RUBY), 26)

    def test_gathering_potion_doubles_exactly_five_actions(self):
        """Зелье удваивает пять сборов, после чего действует обычная добыча."""
        self.owner_profile.second_profession = Profession.ALCHEMIST
        self.owner_profile.save(update_fields=("second_profession",))

        potion_response = self.post_json(
            reverse("perform_action"),
            {"action": "use_potion"},
        )
        self.assertEqual(potion_response.status_code, 200)
        self.assertIn("следующие 5 сборов", potion_response.json()["message"])
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.POTIONS), 0)

        for _ in range(5):
            response = self.post_json(
                reverse("perform_action"),
                {"action": "gather_herbs"},
            )
            self.assertEqual(response.status_code, 200)

        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 55)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.gathering_boost_actions, 0)

        ProfessionAction.objects.filter(user=self.owner).delete()
        response = self.post_json(
            reverse("perform_action"),
            {"action": "gather_herbs"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 60)

    def test_gathering_potion_cannot_be_used_twice_while_active(self):
        """Пока усиление активно, повторное применение не расходует предмет."""
        first_use = self.post_json(reverse("perform_action"), {"action": "use_potion"})
        second_use = self.post_json(reverse("perform_action"), {"action": "use_potion"})

        self.assertEqual(first_use.status_code, 200)
        self.assertEqual(second_use.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.POTIONS), 0)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.gathering_boost_actions, 5)

    def test_second_profession_unlocks_at_level_five(self):
        """Дополнительная профессия недоступна до пятого уровня."""
        locked_response = self.post_json(
            reverse("choose_profession"),
            {"profession": Profession.FISHER},
        )
        self.assertEqual(locked_response.status_code, 400)

        self.owner_profile.level = 5
        self.owner_profile.save(update_fields=("level",))
        unlocked_response = self.post_json(
            reverse("choose_profession"),
            {"profession": Profession.FISHER},
        )

        self.assertEqual(unlocked_response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.second_profession, Profession.FISHER)

    def test_experience_and_unlocks_use_the_selected_profession(self):
        PlayerProfile.objects.filter(user=self.owner).update(
            level=5, xp=12, second_profession=Profession.MINER, second_level=24, second_xp=1099,
        )
        response = self.post_json(reverse("perform_action"), {"action": "mine_ore"})
        self.assertEqual(response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual((self.owner_profile.level, self.owner_profile.xp), (5, 12))
        self.assertEqual((self.owner_profile.second_level, self.owner_profile.second_xp), (25, 23))
        state = self.client.get(reverse("api_state")).json()
        self.assertTrue(state["profile"]["can_choose_third"])
        self.assertEqual(state["profile"]["profession_progress"][Profession.MINER]["level"], 25)
        self.assertEqual(self.post_json(reverse("choose_profession"), {"profession": Profession.COOK}).status_code, 200)

    def test_secondary_profession_can_unlock_settlement_creation(self):
        PlayerProfile.objects.filter(user=self.owner).update(
            level=5, second_profession=Profession.MINER, second_level=75,
        )
        state = self.client.get(reverse("api_state")).json()
        self.assertTrue(state["profile"]["can_create_settlement"])
        response = self.post_json(reverse("create_settlement"), {"name": "Новое поселение"})
        self.assertEqual(response.status_code, 201)

    def test_wisdom_potion_requires_and_rewards_selected_profession(self):
        PlayerProfile.objects.filter(user=self.owner).update(
            level=5, second_profession=Profession.MINER,
        )
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.WISDOM_POTIONS).update(quantity=1)
        for selected in ("", Profession.COOK):
            rejected = self.post_json(reverse("perform_action"), {
                "action": "use_wisdom_potion", "profession": selected,
            })
            self.assertEqual(rejected.status_code, 400)
            self.assertEqual(self.quantity(self.owner, Inventory.Resource.WISDOM_POTIONS), 1)
        accepted = self.post_json(reverse("perform_action"), {
            "action": "use_wisdom_potion", "profession": Profession.MINER,
        })
        self.assertEqual(accepted.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual((self.owner_profile.xp, self.owner_profile.second_xp), (0, 24))

    def test_secondary_warrior_uses_own_level_and_gains_own_experience(self):
        PlayerProfile.objects.filter(user=self.owner).update(
            level=20, xp=20, second_profession=Profession.WARRIOR, second_xp=99, health=90,
        )
        response = self.post_json(reverse("api_support"), {"action": "train", "kind": "strength"})
        self.assertEqual(response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual((self.owner_profile.level, self.owner_profile.xp), (20, 20))
        self.assertEqual((self.owner_profile.second_level, self.owner_profile.second_xp), (2, 23))
        self.assertEqual((self.owner_profile.health, self.owner_profile.max_health), (95, 105))

    def test_third_profession_unlocks_at_level_twenty_five(self):
        """На 25 уровне открывается третий слот, недоступный на 24 уровне."""
        self.owner_profile.level = 24
        self.owner_profile.second_profession = Profession.FISHER
        self.owner_profile.save(update_fields=("level", "second_profession"))

        locked_response = self.post_json(
            reverse("choose_profession"),
            {"profession": Profession.MINER},
        )
        self.assertEqual(locked_response.status_code, 400)
        self.assertIn("25 уровне", locked_response.json()["error"])

        self.owner_profile.level = 25
        self.owner_profile.save(update_fields=("level",))
        unlocked_response = self.post_json(
            reverse("choose_profession"),
            {"profession": Profession.MINER},
        )

        self.assertEqual(unlocked_response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.third_profession, Profession.MINER)
        state = self.client.get(reverse("api_state")).json()
        self.assertFalse(state["profile"]["can_choose_third"])
        action_response = self.post_json(
            reverse("perform_action"),
            {"action": "mine_ore"},
        )
        self.assertEqual(action_response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.ORE), 7)
        full_slots_response = self.post_json(
            reverse("choose_profession"),
            {"profession": Profession.COOK},
        )
        self.assertEqual(full_slots_response.status_code, 400)

    def test_selecting_warrior_preserves_existing_damage(self):
        self.owner_profile.level = 25
        self.owner_profile.health = 70
        self.owner_profile.save(update_fields=("level", "health"))
        response = self.post_json(reverse("choose_profession"), {"profession": Profession.WARRIOR})
        self.assertEqual(response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual((self.owner_profile.health, self.owner_profile.max_health), (70, 100))

    def test_level_rewards_are_granted_on_each_milestone(self):
        """Награды выдаются один раз при переходе через уровни 10–100."""
        quest = PlayerQuest.objects.get(user=self.owner, key="craftsman")
        quest.completed_at = timezone.now()
        quest.save(update_fields=("completed_at",))
        self.owner_profile.second_profession = Profession.FISHER
        self.owner_profile.save(update_fields=("second_profession",))

        for target_level in REWARD_LEVELS:
            with self.subTest(level=target_level):
                reward_type, quantity, description = level_reward(Profession.HERBALIST, target_level)
                self.owner_profile.refresh_from_db()
                self.owner_profile.level = target_level - 1
                self.owner_profile.xp = self.owner_profile.xp_required - 24
                self.owner_profile.save(update_fields=("level", "xp"))
                ProfessionAction.objects.filter(user=self.owner).delete()
                resource_before = self.quantity(self.owner, reward_type)

                response = self.post_json(
                    reverse("perform_action"),
                    {"action": "gather_herbs"},
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn(description, response.json()["message"])
                self.owner_profile.refresh_from_db()
                self.assertEqual(self.owner_profile.level, target_level)
                self.assertEqual(self.quantity(self.owner, reward_type), resource_before + quantity + 5)
                if target_level == 10:
                    herbs_after_reward = self.quantity(self.owner, reward_type)
                    repeat_response = self.post_json(
                        reverse("perform_action"),
                        {"action": "gather_herbs"},
                    )
                    self.assertEqual(repeat_response.status_code, 200)
                    self.owner_profile.refresh_from_db()
                    self.assertEqual(self.quantity(self.owner, reward_type), herbs_after_reward + 5)

    def test_wisdom_potion_crafting_and_use_cost_resources_and_grant_xp(self):
        """Зелье мудрости требует алхимика и ингредиенты, а его применение тратит лимит."""
        Inventory.objects.filter(
            user=self.owner,
            resource=Inventory.Resource.CRYSTALS,
        ).update(quantity=1)
        craft_locked_response = self.post_json(
            reverse("perform_action"),
            {"action": "craft_wisdom_potion"},
        )
        self.assertEqual(craft_locked_response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.MUSHROOMS), 2)

        self.owner_profile.profession = Profession.ALCHEMIST
        self.owner_profile.save(update_fields=("profession",))

        craft_response = self.post_json(
            reverse("perform_action"),
            {"action": "craft_wisdom_potion"},
        )

        self.assertEqual(craft_response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.MUSHROOMS), 0)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.CRYSTALS), 0)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WISDOM_POTIONS), 1)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 48)

        use_response = self.post_json(
            reverse("perform_action"),
            {"action": "use_wisdom_potion", "profession": Profession.ALCHEMIST},
        )

        self.assertEqual(use_response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WISDOM_POTIONS), 0)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 72)
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 2)
        quota = self.client.get(reverse("api_state")).json()["action_quota"]
        self.assertEqual((quota["used"], quota["remaining"]), (2, 3))

        unavailable_response = self.post_json(
            reverse("perform_action"),
            {"action": "use_wisdom_potion", "profession": Profession.ALCHEMIST},
        )
        self.assertEqual(unavailable_response.status_code, 400)
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 2)
        missing_ingredients_response = self.post_json(
            reverse("perform_action"),
            {"action": "craft_wisdom_potion"},
        )
        self.assertEqual(missing_ingredients_response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.MUSHROOMS), 0)
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 2)

    def test_non_string_profession_is_rejected_as_invalid_input(self):
        """Некорректный тип профессии возвращает ошибку API, а не HTTP 500."""
        response = self.post_json(
            reverse("choose_profession"),
            {"profession": []},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "Выберите профессию из списка.")

    def test_non_string_action_is_rejected_as_invalid_input(self):
        """Некорректный тип действия отклоняется без изменения инвентаря."""
        response = self.post_json(
            reverse("perform_action"),
            {"action": []},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 5)

    def test_non_string_project_resource_is_rejected_without_spending_items(self):
        """Список вместо ресурса проекта не приводит к серверной ошибке."""
        response = self.post_json(
            reverse("contribute_project"),
            {
                "project_id": SettlementProject.objects.get(order=1).pk,
                "resource": [],
                "quantity": 1,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WOOD), 5)
        self.assertEqual(SettlementContribution.objects.filter(user=self.owner).count(), 0)

    def test_non_string_trade_resource_is_rejected_without_reserving_items(self):
        """Объект вместо ресурса обмена возвращает ожидаемую ошибку валидации."""
        response = self.post_json(
            reverse("offers"),
            {
                "offered_resource": {},
                "offered_quantity": 1,
                "wanted_resource": Inventory.Resource.FISH,
                "wanted_quantity": 1,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 5)
        self.assertEqual(TradeOffer.objects.count(), 0)

    def test_trade_acceptance_moves_both_resources_and_creates_private_receipts(self):
        """Успешный обмен меняет оба инвентаря и создаёт личные квитанции."""
        offer_response = self.post_json(
            reverse("offers"),
            {
                "offered_resource": Inventory.Resource.HERBS,
                "offered_quantity": 2,
                "wanted_resource": Inventory.Resource.FISH,
                "wanted_quantity": 3,
            },
        )
        self.assertEqual(offer_response.status_code, 201)
        offer = TradeOffer.objects.get(pk=offer_response.json()["offer_id"])
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 3)

        self.client.force_login(self.neighbor)
        accept_response = self.post_json(reverse("accept_offer", args=[offer.pk]))

        self.assertEqual(accept_response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.FISH), 8)
        self.assertEqual(self.quantity(self.neighbor, Inventory.Resource.FISH), 2)
        self.assertEqual(self.quantity(self.neighbor, Inventory.Resource.HERBS), 7)
        self.assertEqual(TradeReceipt.objects.filter(offer=offer).count(), 2)

        self.client.post(reverse("clear_history"))
        self.assertEqual(TradeReceipt.objects.filter(user=self.neighbor).count(), 0)
        self.assertEqual(TradeReceipt.objects.filter(user=self.owner).count(), 1)

    def test_cancelling_offer_returns_escrowed_resource(self):
        """Отмена предложения возвращает владельцу зарезервированный ресурс."""
        response = self.post_json(
            reverse("offers"),
            {
                "offered_resource": Inventory.Resource.WOOD,
                "offered_quantity": 2,
                "wanted_resource": Inventory.Resource.ORE,
                "wanted_quantity": 1,
            },
        )
        offer = TradeOffer.objects.get(pk=response.json()["offer_id"])
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WOOD), 3)

        cancel_response = self.post_json(reverse("cancel_offer", args=[offer.pk]))

        self.assertEqual(cancel_response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WOOD), 5)
        offer.refresh_from_db()
        self.assertEqual(offer.status, TradeOffer.Status.CANCELLED)

    def test_insufficient_resources_do_not_complete_trade(self):
        """Обмен остаётся открытым, если у принимающего не хватает ресурсов."""
        response = self.post_json(
            reverse("offers"),
            {
                "offered_resource": Inventory.Resource.HERBS,
                "offered_quantity": 2,
                "wanted_resource": Inventory.Resource.FISH,
                "wanted_quantity": 99,
            },
        )
        offer = TradeOffer.objects.get(pk=response.json()["offer_id"])
        self.client.force_login(self.neighbor)

        accept_response = self.post_json(reverse("accept_offer", args=[offer.pk]))

        self.assertEqual(accept_response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 3)
        self.assertEqual(self.quantity(self.neighbor, Inventory.Resource.FISH), 5)
        offer.refresh_from_db()
        self.assertEqual(offer.status, TradeOffer.Status.OPEN)

    def test_mayor_mints_personal_coins_with_gold_and_shared_quota(self):
        settlement = self.owner_profile.settlement
        MayorOffice.objects.create(user=self.owner, settlement=settlement)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.GOLD).update(quantity=6)
        self.client.force_login(self.neighbor)
        self.assertEqual(self.post_json(reverse("api_economy"), {"action": "mint"}).status_code, 400)
        self.client.force_login(self.owner)
        for _ in range(5):
            self.assertEqual(self.post_json(reverse("api_economy"), {"action": "mint"}).status_code, 200)
        self.assertEqual(self.post_json(reverse("api_economy"), {"action": "mint"}).status_code, 429)
        self.owner_profile.refresh_from_db()
        office = MayorOffice.objects.get(user=self.owner, settlement=settlement)
        self.assertEqual(self.owner_profile.coins, 49)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.GOLD), 1)
        self.assertEqual((office.level, office.xp), (3, 40))
        settlement.refresh_from_db()
        self.assertEqual(settlement.treasury, 0)
        self.assertEqual(TreasuryDebt.objects.get(user=self.owner).amount, 20)

    def test_treasury_donations_pay_oldest_debts_even_partially(self):
        settlement = self.owner_profile.settlement
        TreasuryDebt.objects.create(settlement=settlement, user=self.owner, amount=10)
        TreasuryDebt.objects.create(settlement=settlement, user=self.neighbor, amount=20)
        response = self.post_json(reverse("api_economy"), {"action": "donate", "amount": 15})
        self.assertEqual(response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.neighbor.player_profile.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, self.neighbor.player_profile.coins, settlement.treasury), (19, 29, 0))
        self.assertEqual(list(TreasuryDebt.objects.values_list("user_id", "amount")), [(self.neighbor.pk, 15)])
        self.assertEqual(self.post_json(reverse("api_economy"), {"action": "donate", "amount": 20}).status_code, 400)
        self.assertEqual(TreasuryDebt.objects.get(user=self.neighbor).amount, 15)

    def test_coin_sale_reserves_goods_and_sends_tax_to_seller_village(self):
        offer_response = self.post_json(reverse("offers"), {
            "offered_resource": Inventory.Resource.HERBS, "offered_quantity": 2,
            "wanted_resource": "coins", "wanted_quantity": 20,
        })
        self.assertEqual(offer_response.status_code, 201)
        self.client.force_login(self.neighbor)
        response = self.post_json(reverse("accept_offer", args=[offer_response.json()["offer_id"]]))
        self.assertEqual(response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.neighbor.player_profile.refresh_from_db()
        settlement = self.owner_profile.settlement
        settlement.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, self.neighbor.player_profile.coins, settlement.treasury), (43, 4, 1))
        self.assertEqual((self.quantity(self.owner, Inventory.Resource.HERBS),
                          self.quantity(self.neighbor, Inventory.Resource.HERBS)), (3, 7))

    def test_coin_purchase_escrow_returns_on_cancel_and_taxes_seller(self):
        payload = {"offered_resource": "coins", "offered_quantity": 20,
                   "wanted_resource": Inventory.Resource.HERBS, "wanted_quantity": 2}
        first = self.post_json(reverse("offers"), payload).json()["offer_id"]
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 4)
        self.assertEqual(self.post_json(reverse("cancel_offer", args=[first])).status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 24)
        second = self.post_json(reverse("offers"), payload).json()["offer_id"]
        self.client.force_login(self.neighbor)
        self.assertEqual(self.post_json(reverse("accept_offer", args=[second])).status_code, 200)
        self.owner_profile.refresh_from_db()
        self.neighbor.player_profile.refresh_from_db()
        settlement = self.owner_profile.settlement
        settlement.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, self.neighbor.player_profile.coins, settlement.treasury), (4, 43, 1))
        self.assertEqual((self.quantity(self.owner, Inventory.Resource.HERBS),
                          self.quantity(self.neighbor, Inventory.Resource.HERBS)), (7, 3))

    def test_npc_price_thresholds_whole_parties_and_rolling_hour(self):
        settlement = self.owner_profile.settlement
        Settlement.objects.filter(pk=settlement.pk).update(treasury=100)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.HERBS).update(quantity=30)
        url = reverse("api_economy")
        def sell(quantity):
            return self.post_json(url, {"action": "sell", "resource": Inventory.Resource.HERBS, "quantity": quantity})
        self.assertEqual(sell(10).status_code, 200)
        self.assertEqual(sell(1).status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 20)
        self.assertEqual(sell(2).status_code, 200)
        self.assertEqual(sell(8).status_code, 200)
        self.assertEqual(sell(3).status_code, 200)
        self.owner_profile.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, settlement.treasury), (40, 84))
        NpcSale.objects.filter(user=self.owner).update(created_at=timezone.now() - timedelta(hours=1, seconds=1))
        self.assertEqual(sell(1).status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 41)

    def test_npc_refuses_sale_without_treasury_funds(self):
        response = self.post_json(reverse("api_economy"), {
            "action": "sell", "resource": Inventory.Resource.HERBS, "quantity": 1,
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 5)
        self.assertFalse(NpcSale.objects.filter(user=self.owner).exists())

    def test_npc_sells_selected_equipment_with_independent_condition(self):
        settlement = self.owner_profile.settlement
        Settlement.objects.filter(pk=settlement.pk).update(treasury=100)
        first = Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                    power=2, durability=3, max_durability=10)
        second = Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                     power=2, durability=15, max_durability=20, enchantments=["durability"])
        keep = Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                   power=2, durability=7, max_durability=10)
        response = self.post_json(reverse("api_economy"), {"action": "sell_gear", "item_ids": [first.pk, second.pk]})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Gear.objects.filter(pk__in=[first.pk, second.pk]).exists())
        keep.refresh_from_db()
        self.assertEqual(keep.durability, 7)
        self.owner_profile.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, settlement.treasury), (36, 88))
        sale = NpcSale.objects.get(user=self.owner)
        self.assertEqual((sale.resource, sale.quantity), ("@iron_sword", 2))
        sale.full_clean()
        self.assertEqual(self.client.get(reverse("api_state")).json()["npc_prices"]["@iron_sword"]["sold"], 2)

    def test_npc_gear_sale_requires_full_fractional_batch_and_rolls_back(self):
        settlement = self.owner_profile.settlement
        Settlement.objects.filter(pk=settlement.pk).update(treasury=10)
        NpcSale.objects.create(user=self.owner, resource="@iron_sword", quantity=60)
        items = [Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                     power=2, durability=10, max_durability=10) for _ in range(2)]
        url = reverse("api_economy")
        self.assertEqual(self.post_json(url, {"action": "sell_gear", "item_ids": [items[0].pk]}).status_code, 400)
        self.assertEqual(Gear.objects.filter(pk__in=[item.pk for item in items]).count(), 2)
        self.assertEqual(self.post_json(url, {"action": "sell_gear", "item_ids": [item.pk for item in items]}).status_code, 200)
        self.owner_profile.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, settlement.treasury), (25, 9))

    def test_npc_gear_sale_rejects_reserved_equipped_foreign_and_mixed_items(self):
        Settlement.objects.filter(pk=self.owner_profile.settlement_id).update(treasury=100)
        equipped = Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                       power=2, durability=10, max_durability=10, equipped=True)
        reserved = Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                       power=2, durability=8, max_durability=10)
        other = Gear.objects.create(user=self.neighbor, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                    power=2, durability=10, max_durability=10)
        axe = Gear.objects.create(user=self.owner, recipe="iron_axe", slot=Gear.Slot.AXE,
                                  power=1, durability=20, max_durability=20)
        TradeOffer.objects.create(owner=self.owner, offered_resource="gear", offered_gear=reserved,
                                  offered_quantity=1, wanted_resource="coins", wanted_quantity=5)
        self.client.force_login(self.owner)
        url = reverse("api_economy")
        for ids in ([equipped.pk], [reserved.pk], [other.pk], [equipped.pk, axe.pk], [axe.pk, axe.pk]):
            self.assertEqual(self.post_json(url, {"action": "sell_gear", "item_ids": ids}).status_code, 400)
        self.assertEqual(Gear.objects.filter(pk__in=[equipped.pk, reserved.pk, other.pk, axe.pk]).count(), 4)
        self.assertFalse(NpcSale.objects.filter(user=self.owner).exists())
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 24)

    def test_npc_gear_sale_rejects_when_treasury_is_empty(self):
        sword = Gear.objects.create(user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                    power=2, durability=2, max_durability=10, enchantments=["effect"])
        response = self.post_json(reverse("api_economy"), {"action": "sell_gear", "item_ids": [sword.pk]})
        self.assertEqual(response.status_code, 400)
        sword.refresh_from_db()
        self.assertEqual((sword.durability, sword.enchantments), (2, ["effect"]))
        self.assertFalse(NpcSale.objects.filter(user=self.owner).exists())

    def test_npc_clothing_sales_share_the_same_price_history(self):
        Settlement.objects.filter(pk=self.owner_profile.settlement_id).update(treasury=100)
        NpcSale.objects.create(user=self.owner, resource=Inventory.Resource.SHIRT, quantity=40)
        shirts = [Gear.objects.create(user=self.owner, recipe="wear_shirt", slot=Gear.Slot.SHIRT) for _ in range(2)]
        response = self.post_json(reverse("api_economy"), {"action": "sell_gear", "item_ids": [item.pk for item in shirts]})
        self.assertEqual(response.status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 25)
        self.assertEqual(self.client.get(reverse("api_state")).json()["npc_prices"]["shirt"]["sold"], 42)

    def test_blacksmith_forges_reinforced_equipment_with_independent_durability(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.BLACKSMITH)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.ORE).update(quantity=5)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.DIAMOND).update(quantity=1)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.STRONG_WOOD).update(quantity=2)
        response = self.post_json(reverse("api_gear"), {
            "action": "forge", "recipe": "diamond_sword", "reinforced": True, "gem": "",
        })
        self.assertEqual(response.status_code, 200)
        item = Gear.objects.get(user=self.owner)
        self.assertEqual((item.slot, item.power, item.durability, item.max_durability), (Gear.Slot.SWORD, 4, 20, 20))
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.ORE), 0)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.DIAMOND), 0)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.STRONG_WOOD), 0)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 48)
        self.assertEqual(self.post_json(reverse("api_gear"), {
            "action": "forge", "recipe": "diamond_sword", "reinforced": True, "gem": "",
        }).status_code, 400)
        self.assertEqual(Gear.objects.filter(user=self.owner).count(), 1)

    def test_blacksmith_makes_jewelry_only_with_valid_gems(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.BLACKSMITH)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.GOLD).update(quantity=2)
        Inventory.objects.filter(user=self.owner, resource=Inventory.Resource.AMETHYST).update(quantity=1)
        url = reverse("api_gear")
        self.assertEqual(self.post_json(url, {
            "action": "forge", "recipe": "necklace", "gem": Inventory.Resource.DIAMOND,
        }).status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.GOLD), 2)
        self.assertEqual(self.post_json(url, {
            "action": "forge", "recipe": "necklace", "gem": Inventory.Resource.AMETHYST,
        }).status_code, 200)
        item = Gear.objects.get(user=self.owner)
        self.assertEqual((item.gem, item.durability), (Inventory.Resource.AMETHYST, None))

    def test_equipped_pickaxe_boosts_rare_gather_and_breaks_after_last_use(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.MINER)
        item = Gear.objects.create(
            user=self.owner, recipe="diamond_pickaxe", slot=Gear.Slot.PICKAXE,
            power=2, durability=1, max_durability=20, equipped=True,
        )
        with patch("game.services.choice", return_value=Inventory.Resource.RUBY):
            response = self.post_json(reverse("perform_action"), {"action": "mine_gems"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.RUBY), 3)
        self.assertFalse(Gear.objects.filter(pk=item.pk).exists())

    def test_gear_sale_reserves_transfers_and_preserves_wear(self):
        item = Gear.objects.create(
            user=self.owner, recipe="iron_sword", slot=Gear.Slot.SWORD,
            power=2, durability=7, max_durability=10,
        )
        payload = {
            "offered_resource": "gear", "offered_gear_id": item.pk, "offered_quantity": 1,
            "wanted_resource": "coins", "wanted_quantity": 20,
        }
        response = self.post_json(reverse("offers"), payload)
        self.assertEqual(response.status_code, 201)
        offer_id = response.json()["offer_id"]
        self.assertEqual(self.post_json(reverse("offers"), payload).status_code, 400)
        self.assertEqual(self.post_json(reverse("api_gear"), {"action": "toggle", "item_id": item.pk}).status_code, 400)
        self.client.force_login(self.neighbor)
        self.assertEqual(self.post_json(reverse("api_gear"), {"action": "toggle", "item_id": item.pk}).status_code, 400)
        self.assertEqual(self.post_json(reverse("accept_offer", args=[offer_id])).status_code, 200)
        item.refresh_from_db()
        self.assertEqual((item.user_id, item.durability, item.max_durability), (self.neighbor.pk, 7, 10))
        self.assertEqual(self.post_json(reverse("api_gear"), {"action": "toggle", "item_id": item.pk}).status_code, 200)
        item.refresh_from_db()
        self.assertTrue(item.equipped)
        self.assertEqual(self.post_json(reverse("offers"), payload).status_code, 400)

    def test_cancelled_gear_offer_releases_item_and_cannot_offer_equipped_gear(self):
        item = Gear.objects.create(user=self.owner, recipe="iron_axe", slot=Gear.Slot.AXE,
                                   power=1, durability=20, max_durability=20)
        payload = {"offered_resource": "gear", "offered_gear_id": item.pk, "offered_quantity": 1,
                   "wanted_resource": Inventory.Resource.WOOD, "wanted_quantity": 2}
        offer_id = self.post_json(reverse("offers"), payload).json()["offer_id"]
        self.assertEqual(self.post_json(reverse("cancel_offer", args=[offer_id])).status_code, 200)
        self.assertEqual(self.post_json(reverse("api_gear"), {"action": "toggle", "item_id": item.pk}).status_code, 200)
        self.assertEqual(self.post_json(reverse("offers"), payload).status_code, 400)

    def test_tax_is_paid_to_current_sellers_settlement_and_covers_debt(self):
        enemy = Settlement.objects.create(name="Соседнее", name_key="соседнее")
        PlayerProfile.objects.filter(user=self.neighbor).update(settlement=enemy)
        TreasuryDebt.objects.create(settlement=enemy, user=self.owner, amount=3)
        offer = self.post_json(reverse("offers"), {
            "offered_resource": "coins", "offered_quantity": 20,
            "wanted_resource": Inventory.Resource.HERBS, "wanted_quantity": 1,
        }).json()["offer_id"]
        self.client.force_login(self.neighbor)
        self.assertEqual(self.post_json(reverse("accept_offer", args=[offer])).status_code, 200)
        self.owner_profile.refresh_from_db()
        self.neighbor.player_profile.refresh_from_db()
        enemy.refresh_from_db()
        self.assertEqual((self.owner_profile.coins, self.neighbor.player_profile.coins, enemy.treasury), (5, 43, 0))
        self.assertEqual(TreasuryDebt.objects.get(settlement=enemy, user=self.owner).amount, 2)

    def test_empty_treasury_defers_completed_quest_without_blocking_action(self):
        for _ in range(5):
            self.assertEqual(self.post_json(reverse("perform_action"), {"action": "gather_herbs"}).status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 24)
        self.assertTrue(PlayerQuest.objects.filter(user=self.owner, key="craftsman", completed_at__isnull=False).exists())
        self.assertEqual(TreasuryDebt.objects.get(user=self.owner).amount, 20)
        self.client.force_login(self.neighbor)
        self.assertEqual(self.post_json(reverse("api_economy"), {"action": "donate", "amount": 20}).status_code, 200)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.coins, 44)
        self.assertFalse(TreasuryDebt.objects.filter(user=self.owner).exists())

    def test_action_limit_is_five_per_rolling_hour_and_shared_with_crafting(self):
        """Сбор и крафт используют общий лимит, который сервер проверяет."""
        Settlement.objects.filter(pk=self.owner_profile.settlement_id).update(treasury=20)
        self.owner_profile.level = 5
        self.owner_profile.second_profession = Profession.ALCHEMIST
        self.owner_profile.save(update_fields=("level", "second_profession"))

        for action in ["gather_herbs"] * 4 + ["craft_potion"]:
            response = self.post_json(reverse("perform_action"), {"action": action})
            self.assertEqual(response.status_code, 200)

        profile_before_limit = PlayerProfile.objects.get(user=self.owner)
        herbs_before_limit = self.quantity(self.owner, Inventory.Resource.HERBS)
        blocked_response = self.post_json(
            reverse("perform_action"),
            {"action": "gather_herbs"},
        )

        self.assertEqual(blocked_response.status_code, 429)
        self.assertIn("5 действий за час", blocked_response.json()["error"])
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), herbs_before_limit)
        profile_after_limit = PlayerProfile.objects.get(user=self.owner)
        self.assertEqual(profile_after_limit.xp, profile_before_limit.xp)
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 5)
        craftsman_quest = PlayerQuest.objects.get(user=self.owner, key="craftsman")
        self.assertIsNotNone(craftsman_quest.completed_at)
        self.assertEqual(PlayerProfile.objects.get(user=self.owner).coins, 44)
        quota = self.client.get(reverse("api_state")).json()["action_quota"]
        self.assertEqual(quota["used"], 5)
        self.assertEqual(quota["remaining"], 0)

    def test_action_limit_releases_actions_after_one_hour(self):
        """Старое действие перестаёт занимать квоту после истечения часа."""
        for _ in range(5):
            response = self.post_json(
                reverse("perform_action"),
                {"action": "gather_herbs"},
            )
            self.assertEqual(response.status_code, 200)

        ProfessionAction.objects.filter(user=self.owner).update(
            created_at=timezone.now() - timedelta(hours=1, seconds=1)
        )

        response = self.post_json(
            reverse("perform_action"),
            {"action": "gather_herbs"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 1)

    def test_settlement_project_is_shared_and_rewards_its_contributors(self):
        """Завершение общего проекта открывает следующий этап и платит участникам."""
        Settlement.objects.filter(pk=self.owner_profile.settlement_id).update(treasury=30)
        project = SettlementProject.objects.get(slug="old-bridge")
        ProjectRequirement.objects.filter(
            project=project,
            resource=Inventory.Resource.WOOD,
        ).update(quantity=1)
        ProjectRequirement.objects.filter(
            project=project,
            resource=Inventory.Resource.ORE,
        ).update(quantity=1)

        owner_contribution = self.post_json(
            reverse("contribute_project"),
            {
                "project_id": project.pk,
                "resource": Inventory.Resource.WOOD,
                "quantity": 1,
            },
        )
        self.assertEqual(owner_contribution.status_code, 200)
        self.client.force_login(self.neighbor)
        neighbor_contribution = self.post_json(
            reverse("contribute_project"),
            {
                "project_id": project.pk,
                "resource": Inventory.Resource.ORE,
                "quantity": 1,
            },
        )

        self.assertEqual(neighbor_contribution.status_code, 200)
        self.assertTrue(neighbor_contribution.json()["project_completed"])
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WOOD), 4)
        self.assertEqual(self.quantity(self.neighbor, Inventory.Resource.ORE), 1)
        self.assertEqual(PlayerProfile.objects.get(user=self.owner).coins, 39)
        self.assertEqual(PlayerProfile.objects.get(user=self.neighbor).coins, 39)
        self.assertEqual(
            SettlementContribution.objects.filter(project=project).count(),
            2,
        )
        project.refresh_from_db()
        self.assertIsNotNone(project.completed_at)
        projects = self.client.get(reverse("api_state")).json()["settlement_projects"]
        self.assertEqual(
            [item["status"] for item in projects],
            ["completed", "active", "locked", "locked"],
        )

    def test_settlement_rejects_unneeded_resources_without_spending_them(self):
        """Ненужный проекту ресурс отклоняется без списания из инвентаря."""
        response = self.post_json(
            reverse("contribute_project"),
            {
                "project_id": SettlementProject.objects.get(order=1).pk,
                "resource": Inventory.Resource.MUSHROOMS,
                "quantity": 1,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.MUSHROOMS), 2)
        self.assertEqual(SettlementContribution.objects.filter(user=self.owner).count(), 0)

    def test_personal_village_quest_rewards_three_contributions(self):
        """Три вклада завершают личное поручение и начисляют награду."""
        Settlement.objects.filter(pk=self.owner_profile.settlement_id).update(treasury=25)
        project = SettlementProject.objects.get(order=1)
        ProjectRequirement.objects.filter(
            project=project,
            resource=Inventory.Resource.WOOD,
        ).update(quantity=3)

        for _ in range(3):
            response = self.post_json(
                reverse("contribute_project"),
                {
                    "project_id": project.pk,
                    "resource": Inventory.Resource.WOOD,
                    "quantity": 1,
                },
            )
            self.assertEqual(response.status_code, 200)

        quest = PlayerQuest.objects.get(user=self.owner, key="helper")
        self.assertIsNotNone(quest.completed_at)
        self.assertEqual(quest.progress, 3)
        self.assertEqual(PlayerProfile.objects.get(user=self.owner).coins, 49)

    def test_settlement_creation_level_names_and_separate_projects(self):
        create = reverse("create_settlement")
        self.assertEqual(self.post_json(create, {"name": "Nb"}).status_code, 400)
        self.assertEqual(Settlement.objects.count(), 1)

        self.owner_profile.level = 75
        self.owner_profile.save(update_fields=("level",))
        starter = self.owner_profile.settlement
        starter_project = starter.projects.get(order=1)
        SettlementContribution.objects.create(
            project=starter_project, user=self.owner, resource=Inventory.Resource.WOOD, quantity=2,
        )
        response = self.post_json(create, {"name": "  Nb  "})
        self.assertEqual(response.status_code, 201)
        self.owner_profile.refresh_from_db()
        village = self.owner_profile.settlement
        self.assertEqual(village.name, "Nb")
        self.assertEqual(village.owner, self.owner)
        self.assertEqual(village.projects.count(), starter.projects.count())
        self.assertFalse(SettlementContribution.objects.filter(project__settlement=village).exists())
        self.assertEqual(SettlementContribution.objects.filter(project=starter_project).count(), 1)
        self.assertEqual(self.post_json(create, {"name": "nB"}).status_code, 400)
        self.assertEqual(self.post_json(create, {"name": "  "}).status_code, 400)

        state = self.client.get(reverse("api_state")).json()
        self.assertEqual(state["profile"]["settlement"]["name"], "Nb")
        self.assertNotEqual(state["settlement_projects"][0]["id"], starter_project.pk)
        rejected = self.post_json(reverse("contribute_project"), {
            "project_id": starter_project.pk, "resource": Inventory.Resource.WOOD, "quantity": 1,
        })
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WOOD), 5)

        self.client.force_login(self.neighbor)
        self.assertEqual(self.post_json(reverse("join_settlement"), {"settlement_id": village.pk}).status_code, 200)
        self.neighbor.player_profile.refresh_from_db()
        self.assertEqual(self.neighbor.player_profile.settlement, village)
        project = village.projects.get(order=1)
        self.assertEqual(self.post_json(reverse("contribute_project"), {
            "project_id": project.pk, "resource": Inventory.Resource.WOOD, "quantity": 1,
        }).status_code, 200)
        self.assertEqual(SettlementContribution.objects.get(project=project).quantity, 1)
        self.assertEqual(self.post_json(reverse("join_settlement"), {"settlement_id": 999999}).status_code, 400)
        self.assertEqual(self.post_json(reverse("join_settlement"), {"settlement_id": True}).status_code, 400)
        self.assertEqual(self.post_json(reverse("join_settlement"), {"settlement_id": starter.pk}).status_code, 200)
        self.assertEqual(SettlementContribution.objects.get(project=project).quantity, 1)

    def test_player_names_show_current_settlement_instead_of_old_surname(self):
        self.owner.first_name = "Nora"
        self.owner.last_name = "OldSurname"
        self.owner.save(update_fields=("first_name", "last_name"))
        self.assertEqual(self.post_json(reverse("offers"), {
            "offered_resource": Inventory.Resource.HERBS, "offered_quantity": 1,
            "wanted_resource": Inventory.Resource.ORE, "wanted_quantity": 1,
        }).status_code, 201)
        state = self.client.get(reverse("api_state")).json()
        self.assertEqual(state["profile"]["username"], "Nora")
        self.assertEqual(state["offers"][0]["owner_name"], "Nora · Деревня новичков")
        self.assertNotIn("OldSurname", json.dumps(state, ensure_ascii=False))

    def test_settlement_level_thresholds(self):
        self.assertEqual(settlement_progress(0)["level"], 1)
        self.assertEqual(settlement_progress(4), {
            "level": 5, "completed": 0, "required": 2, "active_limit": 1,
        })
        self.assertEqual(settlement_progress(5)["completed"], 1)
        self.assertEqual(settlement_progress(6)["level"], 6)
        count_10 = sum(1 + level // 5 for level in range(1, 10))
        self.assertEqual(settlement_progress(count_10)["required"], 3)
        count_15 = sum(1 + level // 5 for level in range(1, 15))
        self.assertEqual(settlement_progress(count_15)["required"], 4)
        count_50 = sum(1 + level // 5 for level in range(1, 50))
        count_100 = sum(1 + level // 5 for level in range(1, 100))
        self.assertEqual(settlement_progress(count_50)["active_limit"], 2)
        self.assertEqual(settlement_progress(count_100)["active_limit"], 3)

    def test_leaderboards_use_residents_and_calendar_month_without_double_counting(self):
        small = Settlement.objects.create(name="Small", name_key="small")
        large = Settlement.objects.create(name="Large", name_key="large")
        empty = Settlement.objects.create(name="Empty", name_key="empty")
        count = sum(1 + level // 5 for level in range(1, 10))
        for settlement in (small, large):
            SettlementProject.objects.bulk_create([
                SettlementProject(
                    settlement=settlement, slug=f"done-{number}", title="Done",
                    description="Done", order=number, completed_at=timezone.now(),
                )
                for number in range(1, count + 1)
            ])
        users = User.objects.bulk_create([User(username=f"rank-{number}") for number in range(35)])
        PlayerProfile.objects.bulk_create([
            PlayerProfile(user=user, settlement=small if index < 10 else large)
            for index, user in enumerate(users)
        ])
        projects = [
            SettlementProject.objects.create(settlement=settlement, slug="pending", title="P", description="P", order=count + 1)
            for settlement in (small, large, empty)
        ]
        contributions = [
            SettlementContribution.objects.create(project=projects[0], user=self.owner, resource=Inventory.Resource.WOOD, quantity=10),
            SettlementContribution.objects.create(project=projects[1], user=self.owner, resource=Inventory.Resource.WOOD, quantity=20),
            SettlementContribution.objects.create(project=projects[0], user=self.owner, resource=Inventory.Resource.ORE, quantity=99),
            SettlementContribution.objects.create(project=projects[2], user=self.owner, resource=Inventory.Resource.WOOD, quantity=99),
        ]
        local_now = timezone.make_aware(datetime(2026, 1, 15, 12))
        SettlementContribution.objects.filter(pk__in=[item.pk for item in contributions]).update(created_at=local_now)
        SettlementContribution.objects.filter(pk=contributions[2].pk).update(created_at=timezone.make_aware(datetime(2025, 12, 31, 23, 59)))
        boards = get_settlement_leaderboards(now=local_now)
        all_time = {row["name"]: row for row in boards["all_time"]}
        self.assertEqual((all_time["Small"]["level"], all_time["Small"]["population"], all_time["Small"]["score"]), (10, 10, 1.0))
        self.assertEqual((all_time["Large"]["level"], all_time["Large"]["population"], all_time["Large"]["score"]), (10, 25, 0.4))
        self.assertLess(boards["all_time"].index(all_time["Small"]), boards["all_time"].index(all_time["Large"]))
        monthly = {row["name"]: row for row in boards["monthly"]}
        self.assertEqual(monthly["Small"]["monthly_xp"], 10)
        self.assertEqual(monthly["Large"]["monthly_xp"], 20)
        self.assertLess(boards["monthly"].index(monthly["Large"]), boards["monthly"].index(monthly["Small"]))
        self.assertEqual(boards["monthly"][-1]["name"], "Empty")
        self.assertEqual(boards["all_time"][-1]["name"], "Empty")

    def test_project_slots_level_up_and_generate_scaled_projects(self):
        settlement = self.owner_profile.settlement
        settlement.projects.update(completed_at=timezone.now())
        total_to_100 = sum(1 + level // 5 for level in range(1, 100))
        existing = settlement.projects.count()
        SettlementProject.objects.bulk_create([
            SettlementProject(
                settlement=settlement, slug=f"historical-{number}", title="Past",
                description="Past", order=number, completed_at=timezone.now(),
            )
            for number in range(existing + 1, total_to_100)
        ])
        pending = []
        for number in range(total_to_100, total_to_100 + 2):
            project = SettlementProject.objects.create(
                settlement=settlement, slug=f"pending-{number}", title="Pending",
                description="Pending", order=number, reward_coins=1,
            )
            ProjectRequirement.objects.create(project=project, resource=Inventory.Resource.WOOD, quantity=1)
            pending.append(project)
        state = self.client.get(reverse("api_state")).json()
        self.assertEqual(state["profile"]["settlement"]["level"], 99)
        self.assertEqual(sum(row["status"] == "active" for row in state["settlement_projects"]), 2)
        with patch("game.services.choice", return_value=("Tower", "Tower", 5, ((Inventory.Resource.WOOD, 10),))):
            result = self.post_json(reverse("contribute_project"), {
                "project_id": pending[0].pk, "resource": Inventory.Resource.WOOD, "quantity": 1,
            })
        self.assertEqual(result.status_code, 200)
        self.assertIn("100 уровня", result.json()["message"])
        state = self.client.get(reverse("api_state")).json()
        self.assertEqual(state["profile"]["settlement"]["level"], 100)
        self.assertEqual(sum(row["status"] == "active" for row in state["settlement_projects"]), 3)
        generated = settlement.projects.filter(slug__startswith="generated-")
        self.assertEqual(generated.count(), 2)
        self.assertTrue(all(item.quantity == 109 for item in ProjectRequirement.objects.filter(project__in=generated)))

    def test_only_first_two_projects_can_be_used_at_level_fifty(self):
        settlement = self.owner_profile.settlement
        settlement.projects.update(completed_at=timezone.now())
        total_to_50 = sum(1 + level // 5 for level in range(1, 50))
        existing = settlement.projects.count()
        SettlementProject.objects.bulk_create([
            SettlementProject(
                settlement=settlement, slug=f"past-{number}", title="Past",
                description="Past", order=number, completed_at=timezone.now(),
            )
            for number in range(existing + 1, total_to_50 + 1)
        ])
        pending = []
        for number in range(total_to_50 + 1, total_to_50 + 4):
            project = SettlementProject.objects.create(
                settlement=settlement, slug=f"next-{number}", title="Next",
                description="Next", order=number,
            )
            ProjectRequirement.objects.create(project=project, resource=Inventory.Resource.WOOD, quantity=1)
            pending.append(project)
        state = self.client.get(reverse("api_state")).json()
        self.assertEqual(state["profile"]["settlement"]["level"], 50)
        self.assertEqual([row["status"] for row in state["settlement_projects"][-3:]], ["active", "active", "locked"])
        rejected = self.post_json(reverse("contribute_project"), {
            "project_id": pending[2].pk, "resource": Inventory.Resource.WOOD, "quantity": 1,
        })
        self.assertEqual(rejected.status_code, 400)
        accepted = self.post_json(reverse("contribute_project"), {
            "project_id": pending[1].pk, "resource": Inventory.Resource.WOOD, "quantity": 1,
        })
        self.assertEqual(accepted.status_code, 200)

    def test_weekly_seasons_change_at_local_monday(self):
        with patch("game.services.timezone.now", return_value=datetime(2026, 1, 11, 18, 59, tzinfo=datetime_timezone.utc)):
            before = get_current_season()
        with patch("game.services.timezone.now", return_value=datetime(2026, 1, 11, 19, 0, tzinfo=datetime_timezone.utc)):
            after = get_current_season()
        self.assertEqual(before["professions"], (Profession.HERBALIST, Profession.ALCHEMIST))
        self.assertEqual(after["professions"], (Profession.MINER, Profession.MASON))
        self.assertNotEqual(before["name"], after["name"])
        self.assertEqual(before["ends_at"], "2026-01-12T00:00:00+05:00")

    def test_season_bonus_only_for_matching_gathering_and_stacks_with_potion(self):
        with patch("game.services.get_current_season", return_value={"professions": (Profession.HERBALIST,)}):
            first = self.post_json(reverse("perform_action"), {"action": "gather_herbs"})
            self.assertIn("Добыто 7 ед.", first.json()["message"])
            self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 12)
            self.assertEqual(self.post_json(reverse("perform_action"), {"action": "use_potion"}).status_code, 200)
            boosted = self.post_json(reverse("perform_action"), {"action": "gather_mushrooms"})
            self.assertIn("Добыто 12 ед.", boosted.json()["message"])
            self.assertEqual(self.quantity(self.owner, Inventory.Resource.MUSHROOMS), 14)

        self.owner_profile.refresh_from_db()
        self.owner_profile.second_profession = Profession.ALCHEMIST
        self.owner_profile.save(update_fields=("second_profession",))
        with patch("game.services.get_current_season", return_value={"professions": (Profession.ALCHEMIST,)}):
            normal = self.post_json(reverse("perform_action"), {"action": "gather_herbs"})
            self.assertIn("Добыто 10 ед.", normal.json()["message"])
            crafted = self.post_json(reverse("perform_action"), {"action": "craft_potion"})
            self.assertEqual(crafted.status_code, 200)
            self.assertEqual(self.quantity(self.owner, Inventory.Resource.POTIONS), 1)


class HealthAndTournamentTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="fighter", password="StrongPass!123")
        self.other = User.objects.create_user(username="opponent", password="StrongPass!123")
        self.doctor = User.objects.create_user(username="doctor", password="StrongPass!123")
        self.starter = self.owner.player_profile.settlement
        self.enemy = Settlement.objects.create(name="Enemy", name_key="enemy")
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.WARRIOR)
        PlayerProfile.objects.filter(user=self.other).update(profession=Profession.WARRIOR, settlement=self.enemy)
        PlayerProfile.objects.filter(user=self.doctor).update(profession=Profession.DOCTOR)
        self.client.force_login(self.owner)
        self.start = timezone.make_aware(datetime(2027, 1, 1))

    def post_json(self, url, data):
        return self.client.post(reverse(url), data=json.dumps(data), content_type="application/json")

    def set_quantity(self, user, resource, quantity):
        Inventory.objects.filter(user=user, resource=resource).update(quantity=quantity)

    def test_level_up_increases_living_warrior_health_without_reviving(self):
        profile = self.owner.player_profile
        profile.refresh_from_db()
        for health, expected in ((70, 75), (0, 0)):
            with self.subTest(health=health):
                profile.level, profile.xp, profile.health = 1, 99, health
                profile.save(update_fields=("level", "xp", "health"))
                _award_xp(profile, 1, Profession.WARRIOR)
                profile.refresh_from_db()
                self.assertEqual((profile.health, profile.max_health), (expected, 105))

    def test_doctor_medicine_food_and_training(self):
        self.client.force_login(self.doctor)
        self.set_quantity(self.doctor, Inventory.Resource.WOOL, 1)
        self.set_quantity(self.doctor, Inventory.Resource.CLAY, 1)
        self.assertEqual(self.post_json("api_support", {"action": "craft", "recipe": "medicine"}).status_code, 200)
        PlayerProfile.objects.filter(user=self.owner).update(health=70, illness="cold")
        self.assertEqual(self.post_json("api_support", {"action": "treat", "user_id": self.owner.pk}).status_code, 200)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual((self.owner.player_profile.health, self.owner.player_profile.illness), (90, ""))
        self.assertEqual(Inventory.objects.get(user=self.doctor, resource=Inventory.Resource.MEDICINE).quantity, 0)

        PlayerProfile.objects.filter(user=self.doctor).update(second_profession=Profession.COOK, health=70)
        self.set_quantity(self.doctor, Inventory.Resource.GRAIN, 1)
        self.set_quantity(self.doctor, Inventory.Resource.VEGETABLES, 1)
        self.assertEqual(self.post_json("api_support", {"action": "craft", "recipe": "fish_meal"}).status_code, 200)
        self.assertEqual(self.post_json("api_support", {"action": "use_food"}).status_code, 200)
        self.doctor.player_profile.refresh_from_db()
        self.assertEqual(self.doctor.player_profile.health, 90)
        self.assertEqual(self.post_json("api_support", {"action": "craft", "recipe": "fish_meal"}).status_code, 400)

        PlayerProfile.objects.filter(user=self.owner).update(level=25)
        self.client.force_login(self.owner)
        self.assertEqual(self.post_json("api_support", {"action": "train", "kind": "strength"}).status_code, 200)
        self.assertEqual(self.post_json("api_support", {"action": "train", "kind": "health"}).status_code, 200)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(
            (self.owner.player_profile.max_health, self.owner.player_profile.strength_training, self.owner.player_profile.health_training),
            (221, 1, 1),
        )

    def test_cook_creates_separate_foods_with_agreed_ingredients(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.COOK)
        recipes = (
            ("salmon_meal", Inventory.Resource.SALMON_MEAL, {Inventory.Resource.SALMON: 1, Inventory.Resource.GRAIN: 1}),
            ("meat_meal", Inventory.Resource.STEW, {Inventory.Resource.MEAT: 1, Inventory.Resource.BERRIES: 1, Inventory.Resource.VEGETABLES: 1}),
            ("mushroom_meal", Inventory.Resource.MUSHROOM_MEAL, {Inventory.Resource.MUSHROOMS: 2, Inventory.Resource.EGGS: 1, Inventory.Resource.OREGANO: 1}),
            ("trout_meal", Inventory.Resource.TROUT_MEAL, {Inventory.Resource.TROUT: 1, Inventory.Resource.VEGETABLES: 1}),
            ("fruit_pie", Inventory.Resource.FRUIT_PIE, {Inventory.Resource.FRUITS: 1, Inventory.Resource.GRAIN: 1}),
            ("fruit_drink", Inventory.Resource.FRUIT_DRINK, {Inventory.Resource.FRUITS: 2, Inventory.Resource.BERRIES: 1}),
        )
        for recipe, output, ingredients in recipes:
            with self.subTest(recipe=recipe):
                PlayerProfile.objects.filter(user=self.owner).update(level=1, xp=0)
                ProfessionAction.objects.filter(user=self.owner).delete()
                for resource, quantity in ingredients.items():
                    self.set_quantity(self.owner, resource, quantity)
                response = self.post_json("api_support", {"action": "craft", "recipe": recipe})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(Inventory.objects.get(user=self.owner, resource=output).quantity, 1)
                for resource in ingredients:
                    self.assertEqual(Inventory.objects.get(user=self.owner, resource=resource).quantity, 0)
                self.owner.player_profile.refresh_from_db()
                self.assertEqual(self.owner.player_profile.xp, 48)

    def test_healing_food_restores_health_without_wasting_at_full_health(self):
        PlayerProfile.objects.filter(user=self.owner).update(health=60)
        self.set_quantity(self.owner, Inventory.Resource.SALMON_MEAL, 1)
        self.set_quantity(self.owner, Inventory.Resource.FRUIT_PIE, 2)
        self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "salmon_meal"}).status_code, 200)
        self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "fruit_pie"}).status_code, 200)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(self.owner.player_profile.health, 100)
        self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "fruit_pie"}).status_code, 400)
        self.assertEqual(Inventory.objects.get(user=self.owner, resource=Inventory.Resource.FRUIT_PIE).quantity, 1)

    def test_mushroom_meals_stack_and_only_count_ordinary_gathering(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.MINER)
        self.set_quantity(self.owner, Inventory.Resource.MUSHROOM_MEAL, 2)
        with patch("game.services.get_current_season", return_value={"professions": ()}), \
             patch("game.health.maybe_contract_disease", return_value=None), \
             patch("game.services.choice", return_value=Inventory.Resource.RUBY):
            self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "mushroom_meal"}).status_code, 200)
            self.assertIn("Добыто 6", self.post_json("perform_action", {"action": "mine_ore"}).json()["message"])
            self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "mushroom_meal"}).status_code, 200)
            self.assertIn("Добыто 1", self.post_json("perform_action", {"action": "mine_gems"}).json()["message"])
            for expected in (7, 7, 6):
                self.assertIn(f"Добыто {expected}", self.post_json("perform_action", {"action": "mine_ore"}).json()["message"])
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(self.owner.player_profile.gathering_meals, [])

    def test_fruit_drinks_stack_for_three_xp_actions_each(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.HERBALIST)
        self.set_quantity(self.owner, Inventory.Resource.FRUIT_DRINK, 2)
        with patch("game.services.get_current_season", return_value={"professions": ()}), \
             patch("game.health.maybe_contract_disease", return_value=None):
            self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "fruit_drink"}).status_code, 200)
            self.assertIn("28 опыта", self.post_json("perform_action", {"action": "gather_herbs"}).json()["message"])
            self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "fruit_drink"}).status_code, 200)
            for expected in (32, 32, 28):
                response = self.post_json("perform_action", {"action": "gather_herbs"})
                self.assertIn(f"{expected} опыта", response.json()["message"])
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(self.owner.player_profile.experience_drinks, [])
        self.assertEqual((self.owner.player_profile.level, self.owner.player_profile.xp), (2, 20))

    def test_battle_meals_stack_apply_once_and_do_not_spend_drink(self):
        for resource in (Inventory.Resource.STEW, Inventory.Resource.TROUT_MEAL):
            self.set_quantity(self.owner, resource, 2)
        self.set_quantity(self.owner, Inventory.Resource.FRUIT_DRINK, 1)
        PlayerProfile.objects.filter(user=self.owner).update(health=80)
        for food in ("stew", "stew", "trout_meal", "trout_meal", "fruit_drink"):
            self.assertEqual(self.post_json("api_support", {"action": "eat", "food": food}).status_code, 200)
        with patch("django.utils.timezone.now", return_value=self.start), \
             patch("game.contests.random.randint", return_value=10), \
             patch("game.health.maybe_contract_disease", return_value=None):
            process_competitions()
            battle = SettlementBattle.objects.get()
            fighter = battle.fighters.get(user=self.owner)
            self.owner.player_profile.refresh_from_db()
            self.assertEqual((fighter.attack_min, fighter.attack_max), (3, 12))
            self.assertEqual((self.owner.player_profile.health, self.owner.player_profile.max_health), (100, 120))
            self.assertEqual(self.post_json("api_support", {"action": "eat", "food": "fruit_drink"}).status_code, 400)
            PlayerProfile.objects.filter(user=self.other).update(health=1)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk}).status_code, 200)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual((self.owner.player_profile.health, self.owner.player_profile.max_health), (100, 100))
        self.assertEqual((self.owner.player_profile.next_battle_health_bonus, self.owner.player_profile.next_battle_attack_bonus), (0, 0))
        self.assertEqual(self.owner.player_profile.experience_drinks, [3])

    def test_sword_and_armor_apply_together_and_wear_once_per_battle(self):
        sword = Gear.objects.create(
            user=self.owner, recipe="diamond_sword", slot=Gear.Slot.SWORD,
            power=4, durability=1, max_durability=10, equipped=True,
        )
        armor = Gear.objects.create(
            user=self.owner, recipe="iron_armor", slot=Gear.Slot.ARMOR,
            power=1, durability=2, max_durability=10, equipped=True,
        )
        with patch("django.utils.timezone.now", return_value=self.start):
            process_competitions()
            battle = SettlementBattle.objects.get()
        fighter = battle.fighters.get(user=self.owner)
        self.assertEqual((fighter.attack_min, fighter.attack_max, fighter.defense), (5, 14, 1))
        self.assertFalse(Gear.objects.filter(pk=sword.pk).exists())
        armor.refresh_from_db()
        self.assertEqual(armor.durability, 1)
        with patch("django.utils.timezone.now", return_value=self.start):
            self.assertEqual(self.post_json("api_gear", {"action": "toggle", "item_id": armor.pk}).status_code, 400)

    def test_training_uses_the_shared_action_limit(self):
        for _ in range(5):
            self.assertEqual(self.post_json("api_support", {"action": "train", "kind": "strength"}).status_code, 200)
        self.assertEqual(self.post_json("api_support", {"action": "train", "kind": "health"}).status_code, 429)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual((self.owner.player_profile.strength_training, self.owner.player_profile.health_training), (5, 0))
        self.assertEqual((self.owner.player_profile.level, self.owner.player_profile.xp), (2, 20))
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 5)

    def test_doctor_diagnosis_is_independent_and_consumes_wrong_attempts(self):
        self.client.force_login(self.doctor)
        with patch("game.health.random.choice", return_value="cold"):
            self.assertEqual(self.post_json("api_support", {"action": "diagnosis_start"}).status_code, 200)
        state = self.client.get(reverse("api_state")).json()
        self.assertIn("чихание", state["profile"]["diagnosis_symptoms"])
        self.assertEqual(self.post_json("api_support", {"action": "diagnosis_start"}).status_code, 400)
        wrong = self.post_json("api_support", {"action": "diagnosis_answer", "diagnosis": "fever"})
        self.assertIn("Неверный диагноз", wrong.json()["message"])
        self.doctor.player_profile.refresh_from_db()
        self.assertEqual((self.doctor.player_profile.xp, self.doctor.player_profile.diagnosis_case), (0, ""))
        self.assertEqual(self.post_json("api_support", {"action": "diagnosis_answer", "diagnosis": "cold"}).status_code, 400)
        with patch("game.health.random.choice", return_value="cold"):
            self.assertEqual(self.post_json("api_support", {"action": "diagnosis_start"}).status_code, 200)
        correct = self.post_json("api_support", {"action": "diagnosis_answer", "diagnosis": "cold"})
        self.assertIn("24 опыта", correct.json()["message"])
        self.doctor.player_profile.refresh_from_db()
        self.assertEqual(self.doctor.player_profile.xp, 24)
        self.assertEqual(ProfessionAction.objects.filter(user=self.doctor).count(), 2)
        self.client.force_login(self.owner)
        self.assertEqual(self.post_json("api_support", {"action": "diagnosis_start"}).status_code, 400)

    def test_disease_penalty_and_self_cure(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.HERBALIST, illness="fever")
        with patch("game.services.get_current_season", return_value={"professions": ()}), \
             patch("game.health.maybe_contract_disease", return_value=None):
            response = self.post_json("perform_action", {"action": "gather_herbs"})
        self.assertIn("Добыто 3 ед.", response.json()["message"])
        self.set_quantity(self.owner, Inventory.Resource.MEDICINE, 1)
        self.assertEqual(self.post_json("api_support", {"action": "use_medicine"}).status_code, 200)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(self.owner.player_profile.illness, "")

    def test_treatment_awards_experience_and_obeys_shared_limit(self):
        self.client.force_login(self.doctor)
        self.set_quantity(self.doctor, Inventory.Resource.MEDICINE, 2)
        PlayerProfile.objects.filter(user=self.owner).update(health=70)
        response = self.post_json("api_support", {"action": "treat", "user_id": self.owner.pk})
        self.assertEqual(response.status_code, 200)
        self.doctor.player_profile.refresh_from_db()
        self.owner.player_profile.refresh_from_db()
        self.assertEqual((self.doctor.player_profile.xp, self.owner.player_profile.health), (24, 90))
        for _ in range(4):
            ProfessionAction.objects.create(user=self.doctor, action="test")
        blocked = self.post_json("api_support", {"action": "treat", "user_id": self.owner.pk})
        self.assertEqual(blocked.status_code, 429)
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(self.owner.player_profile.health, 90)
        self.assertEqual(Inventory.objects.get(user=self.doctor, resource=Inventory.Resource.MEDICINE).quantity, 1)

    def test_treating_self_preserves_healing_when_leveling_up(self):
        self.client.force_login(self.doctor)
        PlayerProfile.objects.filter(user=self.doctor).update(
            second_profession=Profession.WARRIOR, health=70, xp=99,
        )
        self.set_quantity(self.doctor, Inventory.Resource.MEDICINE, 1)
        response = self.post_json("api_support", {"action": "treat", "user_id": self.doctor.pk})
        self.assertEqual(response.status_code, 200)
        self.doctor.player_profile.refresh_from_db()
        self.assertEqual((self.doctor.player_profile.level, self.doctor.player_profile.health), (2, 90))

    def test_team_battle_turns_doctor_reward_and_discount(self):
        Settlement.objects.filter(pk=self.starter.pk).update(treasury=50)
        self.set_quantity(self.doctor, Inventory.Resource.MEDICINE, 2)
        with patch("django.utils.timezone.now", return_value=self.start), \
             patch("game.contests.random.randint", return_value=10), \
             patch("game.health.maybe_contract_disease", return_value=None):
            process_competitions()
            battle = SettlementBattle.objects.get()
            self.assertEqual(battle.fighters.count(), 2)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.owner.pk}).status_code, 400)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk}).status_code, 200)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk}).status_code, 400)
            self.client.force_login(self.other)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.owner.pk}).status_code, 200)
            self.client.force_login(self.doctor)
            self.assertEqual(self.post_json("api_support", {"action": "treat", "user_id": self.owner.pk}).status_code, 200)
            self.doctor.player_profile.refresh_from_db()
            self.assertEqual(self.doctor.player_profile.xp, 0)
            self.assertFalse(ProfessionAction.objects.filter(user=self.doctor).exists())
            self.assertEqual(self.post_json("api_support", {"action": "treat", "user_id": self.owner.pk}).status_code, 400)
            self.set_quantity(self.doctor, Inventory.Resource.MEDICINE, 2)
            PlayerProfile.objects.filter(user=self.other).update(health=1)
            self.client.force_login(self.owner)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk}).status_code, 200)
            battle.refresh_from_db()
            self.starter.refresh_from_db()
            self.owner.player_profile.refresh_from_db()
            self.assertEqual(battle.winner, self.starter)
            self.assertEqual((self.owner.player_profile.xp, self.owner.player_profile.coins), (50, 74))
            self.assertEqual(self.starter.project_discounts, 1)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk}).status_code, 400)
            self.owner.player_profile.refresh_from_db()
            self.assertEqual(self.owner.player_profile.coins, 74)

    def test_timeout_draw_and_two_other_competitions_before_rematch(self):
        with patch("game.health.maybe_contract_disease", return_value=None):
            process_competitions(self.start)
            battle = SettlementBattle.objects.get()
            process_competitions(self.start + timedelta(hours=2))
        battle.refresh_from_db()
        self.assertIsNotNone(battle.finished_at)
        self.assertIsNone(battle.winner)
        self.assertFalse(_can_rematch(self.starter, self.enemy, self.start + timedelta(days=15)))
        third = Settlement.objects.create(name="Third", name_key="third")
        for day in (15, 30):
            tournament = Tournament.objects.create(starts_at=self.start + timedelta(days=day))
            for settlement in (self.starter, self.enemy):
                SettlementBattle.objects.create(
                    tournament=tournament, first=settlement, second=third,
                    finished_at=self.start + timedelta(days=day, hours=2),
                    turn_started_at=self.start + timedelta(days=day),
                )
        self.assertTrue(_can_rematch(self.starter, self.enemy, self.start + timedelta(days=45)))

    def test_disease_can_start_after_a_gathering_action(self):
        PlayerProfile.objects.filter(user=self.owner).update(profession=Profession.HERBALIST)
        with patch("game.services.get_current_season", return_value={"professions": ()}), \
             patch("game.health.random.randrange", return_value=0), \
             patch("game.health.random.choice", return_value="cold"):
            result = self.post_json("perform_action", {"action": "gather_herbs"})
        self.assertIn("Простуда", result.json()["message"])
        self.owner.player_profile.refresh_from_db()
        self.assertEqual(self.owner.player_profile.illness, "cold")

    def test_training_equipment_and_battle_potion_are_snapshotted(self):
        PlayerProfile.objects.filter(user=self.owner).update(
            level=25, strength_training=1, equipment_ready=True, battle_potion_ready=True,
        )
        with patch("game.health.maybe_contract_disease", return_value=None):
            process_competitions(self.start)
        fighter = BattleFighter.objects.get(user=self.owner)
        self.assertEqual((fighter.attack_min, fighter.attack_max, fighter.strength_bonus_tenths, fighter.defense), (29, 39, 1, 1))
        self.owner.player_profile.refresh_from_db()
        self.assertFalse(self.owner.player_profile.equipment_ready)
        self.assertFalse(self.owner.player_profile.battle_potion_ready)

    def test_fractional_training_is_rounded_in_battle_and_snapshotted(self):
        PlayerProfile.objects.filter(user=self.owner).update(strength_training=5)
        with patch("django.utils.timezone.now", return_value=self.start), \
             patch("game.contests.random.randint", return_value=10):
            process_competitions()
            battle = SettlementBattle.objects.get()
            PlayerProfile.objects.filter(user=self.owner).update(strength_training=50)
            response = self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk})
        self.assertEqual(response.status_code, 200)
        self.other.player_profile.refresh_from_db()
        self.assertEqual(self.other.player_profile.health, 89)

    def test_all_warriors_fight_and_one_knockout_does_not_end_the_team_battle(self):
        teammate = User.objects.create_user(username="opponent-two", password="StrongPass!123")
        PlayerProfile.objects.filter(user=teammate).update(profession=Profession.WARRIOR, settlement=self.enemy)
        PlayerProfile.objects.filter(user=self.other).update(health=1)
        with patch("django.utils.timezone.now", return_value=self.start), \
             patch("game.contests.random.randint", return_value=10):
            process_competitions()
            battle = SettlementBattle.objects.get()
            self.assertEqual(battle.fighters.count(), 3)
            self.assertEqual(self.post_json("api_strike", {"battle_id": battle.pk, "target_id": self.other.pk}).status_code, 200)
            battle.refresh_from_db()
            self.assertIsNone(battle.finished_at)
            self.assertEqual(battle.fighters.get(position=battle.turn_position).user, teammate)

    def test_project_discount_is_consumed_once_per_new_project(self):
        self.starter.projects.update(completed_at=timezone.now())
        self.starter.project_discounts = 2
        self.starter.save(update_fields=("project_discounts",))
        template = ("Tower", "Tower", 5, ((Inventory.Resource.WOOD, 10),))
        with patch("game.services.choice", return_value=template):
            _ensure_settlement_projects(self.starter, settlement_progress(4))
            first = self.starter.projects.get(completed_at__isnull=True)
            self.assertEqual(first.requirements.get().quantity, 12)
            self.starter.refresh_from_db()
            self.assertEqual(self.starter.project_discounts, 1)
            first.completed_at = timezone.now()
            first.save(update_fields=("completed_at",))
            _ensure_settlement_projects(self.starter, settlement_progress(5))
        self.assertEqual(self.starter.projects.get(completed_at__isnull=True).requirements.get().quantity, 12)
        self.starter.refresh_from_db()
        self.assertEqual(self.starter.project_discounts, 0)

    def test_nearest_settlement_levels_are_paired(self):
        third = Settlement.objects.create(name="Village3", name_key="village3")
        fourth = Settlement.objects.create(name="Village4", name_key="village4")
        for index, (village, completed) in enumerate(((self.enemy, 1), (third, 4), (fourth, 6))):
            user = User.objects.create_user(username=f"extra-{index}", password="StrongPass!123")
            PlayerProfile.objects.filter(user=user).update(profession=Profession.WARRIOR, settlement=village)
            SettlementProject.objects.bulk_create([
                SettlementProject(
                    settlement=village, slug=f"project-{number}", title="P", description="P",
                    order=number, completed_at=timezone.now(),
                )
                for number in range(1, completed + 1)
            ])
        with patch("game.health.maybe_contract_disease", return_value=None):
            process_competitions(self.start)
        pairs = {frozenset(pair) for pair in SettlementBattle.objects.values_list("first_id", "second_id")}
        self.assertEqual(pairs, {frozenset((self.starter.pk, self.enemy.pk)), frozenset((third.pk, fourth.pk))})


class EnchantmentTests(TestCase):
    def setUp(self):
        self.enchanter = User.objects.create_user(username="wizard", password="StrongPass!123")
        self.customer = User.objects.create_user(username="customer", password="StrongPass!123")
        profile = self.enchanter.player_profile
        profile.profession = Profession.ENCHANTER
        profile.save(update_fields=("profession",))
        Inventory.objects.filter(user=self.enchanter, resource=Inventory.Resource.AMETHYST).update(quantity=3)
        self.staff = Gear.objects.create(user=self.enchanter, recipe="staff", slot=Gear.Slot.STAFF,
                                         durability=5, max_durability=20, equipped=True)
        self.sword = Gear.objects.create(user=self.customer, recipe="iron_sword", slot=Gear.Slot.SWORD,
                                         power=2, durability=4, max_durability=10)

    def post(self, payload):
        return self.client.post(reverse("api_enchant"), data=json.dumps(payload), content_type="application/json")

    def test_paid_service_is_atomic_and_keeps_customer_item(self):
        from .models import EnchantmentOffer

        self.client.force_login(self.enchanter)
        self.assertEqual(self.post({"action": "publish", "effect": "durability", "price": 20}).status_code, 200)
        offer = EnchantmentOffer.objects.get()
        self.client.force_login(self.customer)
        customer_coins = self.customer.player_profile.coins
        provider_coins = self.enchanter.player_profile.coins
        settlement = self.enchanter.player_profile.settlement
        treasury = settlement.treasury
        Inventory.objects.filter(user=self.enchanter, resource=Inventory.Resource.AMETHYST).update(quantity=0)
        payload = {"action": "purchase", "offer_id": offer.pk, "item_id": self.sword.pk}
        self.assertEqual(self.post(payload).status_code, 400)
        self.customer.player_profile.refresh_from_db()
        self.enchanter.player_profile.refresh_from_db()
        self.assertEqual(self.customer.player_profile.coins, customer_coins)
        self.assertEqual(self.enchanter.player_profile.coins, provider_coins)
        Inventory.objects.filter(user=self.enchanter, resource=Inventory.Resource.AMETHYST).update(quantity=3)
        self.assertEqual(self.post(payload).status_code, 200)
        self.sword.refresh_from_db()
        self.staff.refresh_from_db()
        self.customer.player_profile.refresh_from_db()
        self.enchanter.player_profile.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual((self.sword.user_id, self.sword.durability, self.sword.max_durability),
                         (self.customer.pk, 14, 20))
        self.assertEqual(self.sword.enchantments, ["durability"])
        self.assertEqual(self.staff.durability, 4)
        self.assertEqual(self.customer.player_profile.coins, customer_coins - 20)
        self.assertEqual(self.enchanter.player_profile.coins, provider_coins + 19)
        self.assertEqual(settlement.treasury, treasury + 1)
        self.assertEqual(self.enchanter.player_profile.xp, 48)
        self.assertEqual(self.post(payload).status_code, 400)
        self.customer.player_profile.refresh_from_db()
        self.assertEqual(self.customer.player_profile.coins, customer_coins - 20)

    def test_own_enchantment_increases_tool_power_and_expires_staff(self):
        from .gear import consume_equipped_gear

        self.staff.durability = 1
        self.staff.save(update_fields=("durability",))
        axe = Gear.objects.create(user=self.enchanter, recipe="iron_axe", slot=Gear.Slot.AXE,
                                  power=1, durability=20, max_durability=20, equipped=True)
        self.client.force_login(self.enchanter)
        response = self.post({"action": "own", "effect": "effect", "item_id": axe.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Gear.objects.filter(pk=self.staff.pk).exists())
        self.assertEqual(consume_equipped_gear(self.enchanter, Gear.Slot.AXE), 2)

    def test_clothing_and_jewelry_effects(self):
        from .gear import prepare_clothing, toggle_gear
        from .health import maybe_contract_disease

        Inventory.objects.filter(user=self.customer, resource=Inventory.Resource.SHIRT).update(quantity=1)
        prepare_clothing(self.customer, Inventory.Resource.SHIRT)
        shirt = Gear.objects.get(user=self.customer, slot=Gear.Slot.SHIRT)
        shirt.enchantments = ["effect"]
        shirt.save(update_fields=("enchantments",))
        toggle_gear(self.customer, shirt.pk)
        with patch("game.health.random.randrange", return_value=3):
            self.assertIsNone(maybe_contract_disease(self.customer.player_profile))
        ring = Gear.objects.create(user=self.customer, recipe="ring", slot=Gear.Slot.RING, enchantments=["effect"])
        toggle_gear(self.customer, ring.pk)
        self.customer.player_profile.refresh_from_db()
        self.assertEqual((self.customer.player_profile.health, self.customer.player_profile.max_health), (105, 105))
        toggle_gear(self.customer, ring.pk)
        self.customer.player_profile.refresh_from_db()
        self.assertEqual((self.customer.player_profile.health, self.customer.player_profile.max_health), (100, 100))

    def test_new_fisher_receives_a_personal_nontradeable_rod(self):
        self.client.logout()
        response = self.client.post(reverse("register"), {
            "username": "fisher-new", "first_name": "Рыбак", "profession": Profession.FISHER,
            "password1": "StrongPass!123", "password2": "StrongPass!123",
        })
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="fisher-new")
        rod = Gear.objects.get(user=user, recipe="fishing_rod", equipped=True)
        response = self.client.post(reverse("offers"), data=json.dumps({
            "offered_resource": "gear", "offered_quantity": 1, "offered_gear_id": rod.pk,
            "wanted_resource": "coins", "wanted_quantity": 5,
        }), content_type="application/json")
        self.assertEqual(response.status_code, 400)
