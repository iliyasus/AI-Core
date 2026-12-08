from django.contrib import admin

from .models import Inventory, PlayerProfile, TradeOffer, TradeReceipt


# Делает игровые профили, запасы и сделки доступными для администрирования.
@admin.register(PlayerProfile)
class PlayerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "profession", "second_profession", "level", "xp", "coins")
    search_fields = ("user__username", "user__first_name", "user__last_name")


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = ("user", "resource", "quantity")
    list_filter = ("resource",)
    search_fields = ("user__username",)


@admin.register(TradeOffer)
class TradeOfferAdmin(admin.ModelAdmin):
    list_display = ("owner", "offered_resource", "offered_quantity", "wanted_resource", "wanted_quantity", "status")
    list_filter = ("status", "offered_resource", "wanted_resource")


@admin.register(TradeReceipt)
class TradeReceiptAdmin(admin.ModelAdmin):
    list_display = ("user", "offer", "created_at")
    search_fields = ("user__username",)
