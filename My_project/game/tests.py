import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Inventory, Profession, TradeOffer, TradeReceipt


class GameApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="StrongPass!123")
        self.neighbor = User.objects.create_user(username="neighbor", password="StrongPass!123")
        self.owner_profile = self.owner.player_profile
        self.client.force_login(self.owner)

    def post_json(self, url, payload=None):
        return self.client.post(
            url,
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    def quantity(self, user, resource):
        return Inventory.objects.get(user=user, resource=resource).quantity

    def test_game_page_and_state_api_are_ready_for_the_client(self):
        page = self.client.get(reverse("game"))
        state = self.client.get(reverse("api_state"))

        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="csrf-token-form"')
        self.assertContains(page, "/static/js/app.js")
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json()["inventory"]["herbs"], 5)
        self.assertEqual(state.json()["profile"]["profession"], Profession.HERBALIST)

    def test_registration_creates_a_profile_and_initial_inventory(self):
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
        self.assertEqual(self.quantity(player, Inventory.Resource.FISH), 5)

    def test_profession_action_persists_inventory_and_xp(self):
        response = self.post_json(reverse("perform_action"), {"action": "gather_herbs"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(self.owner, Inventory.Resource.HERBS), 6)
        self.owner_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.level, 5)
        self.assertEqual(self.owner_profile.xp, 0)

    def test_second_profession_unlocks_at_level_five(self):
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

    def test_trade_acceptance_moves_both_resources_and_creates_private_receipts(self):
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
