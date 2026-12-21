from django.urls import path

from . import views

# Связывает игровые страницы и API-маршруты с их обработчиками.
urlpatterns = [
    path("", views.game, name="game"),
    path("api/state/", views.api_state, name="api_state"),
    path("api/profession/choose/", views.choose_profession, name="choose_profession"),
    path("api/action/", views.perform_action, name="perform_action"),
    path("api/support/", views.api_support, name="api_support"),
    path("api/economy/", views.api_economy, name="api_economy"),
    path("api/gear/", views.api_gear, name="api_gear"),
    path("api/enchant/", views.api_enchant, name="api_enchant"),
    path("api/battle/strike/", views.api_strike, name="api_strike"),
    path("api/projects/contribute/", views.contribute_project, name="contribute_project"),
    path("api/settlements/create/", views.create_village, name="create_settlement"),
    path("api/settlements/join/", views.join_village, name="join_settlement"),
    path("api/offers/", views.offers, name="offers"),
    path("api/offers/<int:offer_id>/accept/", views.accept_offer, name="accept_offer"),
    path("api/offers/<int:offer_id>/cancel/", views.cancel_offer, name="cancel_offer"),
    path("api/history/clear/", views.clear_history, name="clear_history"),
]
