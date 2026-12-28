from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("inscription/", views.inscription, name="inscription"),
    path("connexion/", views.connexion, name="connexion"),
    path("deconnexion/", views.deconnexion, name="deconnexion"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("paiement/", views.paiement, name="paiement"),
    path("paiement/retour/", views.paiement_retour, name="paiement_retour"),
    path("annonces/", views.annonces, name="annonces"),
    path("annonces/creer/", views.annonce_creer, name="annonce_creer"),
    path("annonces/<int:pk>/", views.annonce_detail, name="annonce_detail"),
    path("annonces/<int:pk>/toggle/", views.annonce_toggle, name="annonce_toggle"),
    path("api/webhooks/saspay/", views.webhook_saspay, name="webhook_saspay"),
]