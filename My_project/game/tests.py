import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .constants import LEVEL_REWARDS
from .models import (
    Inventory,
    PlayerProfile,
    PlayerQuest,
    Profession,
    ProfessionAction,
    ProjectRequirement,
    SettlementContribution,
    SettlementProject,
    TradeOffer,
    TradeReceipt,
)


class GameApiTests(TestCase):
    """Проверяет API, игровые правила и сохранение состояния аккаунтов."""

    def setUp(self):
        """Создаёт двух игроков и авторизует владельца для каждого сценария."""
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
        self.assertEqual(len(state.json()["professions"]), 10)
        self.assertEqual(len(state.json()["resources"]), 25)
        self.assertEqual(len(state.json()["level_rewards"]), len(LEVEL_REWARDS))
        self.assertFalse(state.json()["profile"]["can_choose_third"])
        self.assertTrue(
            all(len(profession["actions"]) >= 2 for profession in state.json()["professions"])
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

    def test_level_rewards_are_granted_on_each_milestone(self):
        """Награды выдаются один раз при переходе через уровни 10–100."""
        quest = PlayerQuest.objects.get(user=self.owner, key="craftsman")
        quest.completed_at = timezone.now()
        quest.save(update_fields=("completed_at",))
        self.owner_profile.second_profession = Profession.FISHER
        self.owner_profile.save(update_fields=("second_profession",))

        for target_level, (reward_type, quantity, description) in LEVEL_REWARDS.items():
            with self.subTest(level=target_level):
                self.owner_profile.refresh_from_db()
                self.owner_profile.level = target_level - 1
                self.owner_profile.xp = self.owner_profile.xp_required - 24
                self.owner_profile.save(update_fields=("level", "xp"))
                ProfessionAction.objects.filter(user=self.owner).delete()
                coins_before = self.owner_profile.coins
                resource_before = None
                if reward_type not in ("coins", "third_profession"):
                    resource_before = self.quantity(self.owner, reward_type)

                response = self.post_json(
                    reverse("perform_action"),
                    {"action": "gather_herbs"},
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn(description, response.json()["message"])
                self.owner_profile.refresh_from_db()
                self.assertEqual(self.owner_profile.level, target_level)
                if reward_type == "coins":
                    self.assertEqual(self.owner_profile.coins, coins_before + quantity)
                elif reward_type == "third_profession":
                    state = self.client.get(reverse("api_state")).json()
                    self.assertTrue(state["profile"]["can_choose_third"])
                else:
                    self.assertEqual(
                        self.quantity(self.owner, reward_type),
                        resource_before + quantity,
                    )
                if target_level == 10:
                    coins_at_level_ten = self.owner_profile.coins
                    repeat_response = self.post_json(
                        reverse("perform_action"),
                        {"action": "gather_herbs"},
                    )
                    self.assertEqual(repeat_response.status_code, 200)
                    self.owner_profile.refresh_from_db()
                    self.assertEqual(self.owner_profile.coins, coins_at_level_ten)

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
        self.assertEqual(self.owner_profile.xp, 24)

        use_response = self.post_json(
            reverse("perform_action"),
            {"action": "use_wisdom_potion"},
        )

        self.assertEqual(use_response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.WISDOM_POTIONS), 0)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.xp, 48)
        self.assertEqual(ProfessionAction.objects.filter(user=self.owner).count(), 2)
        quota = self.client.get(reverse("api_state")).json()["action_quota"]
        self.assertEqual((quota["used"], quota["remaining"]), (2, 3))

        unavailable_response = self.post_json(
            reverse("perform_action"),
            {"action": "use_wisdom_potion"},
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

    def test_action_limit_is_five_per_rolling_hour_and_shared_with_crafting(self):
        """Сбор и крафт используют общий лимит, который сервер проверяет."""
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
        self.assertIn("5 действий с опытом за час", blocked_response.json()["error"])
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
