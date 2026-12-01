from django.urls import path

from . import views

urlpatterns = [
    path("", views.game, name="game"),
    path("api/state/", views.api_state, name="api_state"),
    path("api/profession/choose/", views.choose_profession, name="choose_profession"),
    path("api/action/", views.perform_action, name="perform_action"),
    path("api/projects/contribute/", views.contribute_project, name="contribute_project"),
    path("api/offers/", views.offers, name="offers"),
    path("api/offers/<int:offer_id>/accept/", views.accept_offer, name="accept_offer"),
    path("api/offers/<int:offer_id>/cancel/", views.cancel_offer, name="cancel_offer"),
    path("api/history/clear/", views.clear_history, name="clear_history"),
    path("api/demo/reset/", views.reset_demo, name="reset_demo"),
]
