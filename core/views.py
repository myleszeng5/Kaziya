import json
import logging
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .forms import (
    InscriptionCandidatForm,
    InscriptionEntrepriseForm,
    ConnexionForm,
    CandidatProfileForm,
    AnnonceForm,
)
from .models import User, CandidatProfile, Transaction, Annonce
from .saspay_service import (
    SasPayClient,
    SasPayError,
    build_callback_url,
    verify_webhook_signature,
)

logger = logging.getLogger(__name__)


def index(request):
    metier = request.GET.get("metier", "").strip()
    ville = request.GET.get("ville", "").strip()
    verifies_only = request.GET.get("verifies") == "1"

    qs = CandidatProfile.objects.select_related("user").filter(user__is_active=True)
    if metier:
        qs = qs.filter(metier=metier)
    if ville:
        qs = qs.filter(ville=ville)
    if verifies_only:
        qs = qs.filter(is_verified=True)

    profils = qs.order_by("-is_verified", "-updated_at")[:60]

    is_entreprise_active = (
        request.user.is_authenticated
        and request.user.is_entreprise
        and request.user.has_active_subscription
    )

    annonces_recentes = Annonce.objects.select_related("entreprise").filter(
        statut=Annonce.STATUT_OUVERTE
    ).order_by("-created_at")[:6]

    context = {
        "profils": profils,
        "metier": metier,
        "ville": ville,
        "verifies_only": verifies_only,
        "metiers": CandidatProfile.METIER_CHOICES,
        "villes": CandidatProfile.VILLE_CHOICES,
        "is_entreprise_active": is_entreprise_active,
        "nb_profils": CandidatProfile.objects.count(),
        "nb_verifies": CandidatProfile.objects.filter(is_verified=True).count(),
        "annonces_recentes": annonces_recentes,
    }
    return render(request, "core/index.html", context)


def inscription(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    role = request.GET.get("role") or request.POST.get("role") or User.ROLE_CANDIDAT

    if request.method == "POST":
        if role == User.ROLE_ENTREPRISE:
            form = InscriptionEntrepriseForm(request.POST)
            if form.is_valid():
                user = User.objects.create_user(
                    phone=form.cleaned_data["phone"],
                    password=form.cleaned_data["password"],
                    full_name=form.cleaned_data["full_name"],
                    company_name=form.cleaned_data["company_name"],
                    role=User.ROLE_ENTREPRISE,
                )
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                messages.success(
                    request,
                    "Compte entreprise créé. Activez l'accès recruteur pour contacter les profils.",
                )
                return redirect("paiement")
            else:
                messages.error(request, "Vérifiez les informations saisies.")
        else:
            form = InscriptionCandidatForm(request.POST, request.FILES)
            if form.is_valid():
                user = User.objects.create_user(
                    phone=form.cleaned_data["phone"],
                    password=form.cleaned_data["password"],
                    full_name=form.cleaned_data["full_name"],
                    role=User.ROLE_CANDIDAT,
                )
                profile = CandidatProfile.objects.create(
                    user=user,
                    metier=form.cleaned_data["metier"],
                    ville=form.cleaned_data["ville"],
                    annees_experience=form.cleaned_data["annees_experience"],
                    disponibilite=form.cleaned_data["disponibilite"],
                    presentation=form.cleaned_data.get("presentation", ""),
                )
                if request.FILES.get("document"):
                    profile.document = request.FILES["document"]
                    profile.save()
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                messages.success(
                    request,
                    "Profil créé. Votre fiche est en ligne. Faites vérifier votre permis pour obtenir le badge.",
                )
                return redirect("dashboard")
            else:
                messages.error(request, "Vérifiez les informations saisies.")
    else:
        if role == User.ROLE_ENTREPRISE:
            form = InscriptionEntrepriseForm()
        else:
            form = InscriptionCandidatForm()

    return render(request, "core/inscription.html", {"form": form, "role": role})


def connexion(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = ConnexionForm(request=request, data=request.POST)
        if form.is_valid():
            login(
                request,
                form.cleaned_data["user"],
                backend="django.contrib.auth.backends.ModelBackend",
            )
            return redirect("dashboard")
    else:
        form = ConnexionForm(request=request)

    return render(request, "core/connexion.html", {"form": form})


def deconnexion(request):
    logout(request)
    return redirect("index")


@login_required
def dashboard(request):
    user = request.user
    profile = getattr(user, "candidat_profile", None) if user.is_candidat else None

    if request.method == "POST" and user.is_candidat:
        form = CandidatProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.user = user
            obj.is_verified = profile.is_verified if profile else False
            obj.verified_at = profile.verified_at if profile else None
            obj.save()
            messages.success(request, "Profil mis à jour.")
            return redirect("dashboard")
    else:
        form = CandidatProfileForm(instance=profile) if user.is_candidat else None

    transactions = Transaction.objects.filter(user=user).order_by("-created_at")[:10]
    mes_annonces = (
        Annonce.objects.filter(entreprise=user).order_by("-created_at")
        if user.is_entreprise
        else Annonce.objects.none()
    )

    context = {
        "user": user,
        "profile": profile,
        "form": form,
        "transactions": transactions,
        "mes_annonces": mes_annonces,
        "has_subscription": user.has_active_subscription,
        "badge_price": settings.BADGE_PRICE_CDF,
        "subscription_price": settings.SUBSCRIPTION_PRICE_CDF,
    }
    return render(request, "core/dashboard.html", context)


@login_required
def paiement(request):
    user = request.user
    plan = request.GET.get("plan") or request.POST.get("plan") or ""

    if user.is_candidat:
        default_plan = Transaction.TYPE_BADGE
    elif user.is_entreprise:
        default_plan = Transaction.TYPE_SUBSCRIPTION
    else:
        default_plan = Transaction.TYPE_BADGE

    if plan not in (Transaction.TYPE_BADGE, Transaction.TYPE_SUBSCRIPTION):
        plan = default_plan

    if plan == Transaction.TYPE_BADGE and not user.is_candidat:
        messages.error(request, "Le badge vérifié est réservé aux candidats.")
        return redirect("dashboard")
    if plan == Transaction.TYPE_SUBSCRIPTION and not user.is_entreprise:
        messages.error(request, "Cet abonnement est réservé aux entreprises.")
        return redirect("dashboard")

    amount = (
        settings.BADGE_PRICE_CDF
        if plan == Transaction.TYPE_BADGE
        else settings.SUBSCRIPTION_PRICE_CDF
    )

    if request.method == "POST":
        network = request.POST.get("network", "")
        phone = request.POST.get("phone_number", "").strip()

        if not phone.startswith("+243") or len(phone) != 13:
            messages.error(request, "Numéro WhatsApp invalide. Format : +243XXXXXXXXX.")
            return render(
                request,
                "core/paiement.html",
                {"plan": plan, "amount": amount, "networks": Transaction.NETWORK_CHOICES},
            )

        tx = Transaction.objects.create(
            user=user,
            transaction_type=plan,
            amount_cdf=amount,
            network=network,
            phone_number=phone,
            idempotency_key=str(uuid.uuid4()),
        )

        description = (
            "Badge Profil Vérifié Kaziya"
            if plan == Transaction.TYPE_BADGE
            else "Accès Recruteur 30 jours Kaziya"
        )

        client = SasPayClient()
        try:
            result = client.initiate_payment(
                amount_cdf=amount,
                network=network,
                phone_number=phone,
                reference=f"KAZIYA-{tx.pk}-{tx.idempotency_key[:8]}",
                description=description,
                callback_url=build_callback_url(),
                idempotency_key=tx.idempotency_key,
            )
        except SasPayError as exc:
            tx.status = Transaction.STATUS_FAILED
            tx.raw_response = {"error": str(exc)}
            tx.save()
            messages.error(request, f"Le paiement n'a pas pu être lancé : {exc}")
            return render(
                request,
                "core/paiement.html",
                {
                    "plan": plan,
                    "amount": amount,
                    "networks": Transaction.NETWORK_CHOICES,
                    "last_error": str(exc),
                },
            )

        tx.saspay_payment_id = result.get("payment_id", "")
        tx.saspay_reference = result.get("reference", "")
        tx.raw_response = result.get("raw", {})
        tx.save()

        if result.get("checkout_url"):
            return redirect(result["checkout_url"])

        messages.success(
            request,
            "Paiement initié. Confirmez la transaction sur votre téléphone, "
            "puis attendez la notification de confirmation.",
        )
        return redirect("dashboard")

    return render(
        request,
        "core/paiement.html",
        {
            "plan": plan,
            "amount": amount,
            "networks": Transaction.NETWORK_CHOICES,
        },
    )


@csrf_exempt
@require_http_methods(["POST"])
def webhook_saspay(request):
    raw_body = request.body or b""
    signature = request.headers.get("X-SasPay-Signature", "") or request.headers.get(
        "X-Signature", ""
    )

    if not verify_webhook_signature(raw_body, signature):
        logger.warning("Webhook SasPay : signature invalide.")
        return JsonResponse({"ok": False, "error": "invalid_signature"}, status=401)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        logger.warning("Webhook SasPay : JSON invalide.")
        return JsonResponse({"ok": False, "error": "invalid_json"}, status=400)

    payment_id = (
        payload.get("id")
        or payload.get("payment_id")
        or payload.get("data", {}).get("id")
        or ""
    )

    if not payment_id:
        logger.warning("Webhook SasPay : payment_id absent.")
        return JsonResponse({"ok": False, "error": "missing_payment_id"}, status=400)

    tx = Transaction.objects.filter(saspay_payment_id=payment_id).first()
    if not tx:
        logger.warning("Webhook SasPay : transaction inconnue (%s).", payment_id)
        return JsonResponse({"ok": False, "error": "unknown_transaction"}, status=404)

    client = SasPayClient()
    try:
        verification = client.verify_payment(payment_id)
    except SasPayError as exc:
        logger.exception("Webhook SasPay : verify_payment a échoué : %s", exc)
        return JsonResponse({"ok": False, "error": "verify_failed"}, status=502)

    verified_status = (
        verification.get("status")
        or verification.get("data", {}).get("status")
        or ""
    ).lower()

    success_states = {"success", "succeeded", "paid", "completed", "confirmed"}
    failure_states = {"failed", "cancelled", "canceled", "rejected", "expired"}

    if verified_status in success_states:
        tx.mark_success(payload=verification)
        logger.info("Webhook SasPay : transaction %s confirmée.", tx.pk)
        return JsonResponse({"ok": True, "status": "success"})

    if verified_status in failure_states:
        tx.status = Transaction.STATUS_FAILED
        tx.webhook_payload = verification
        tx.save()
        logger.info("Webhook SasPay : transaction %s échouée (%s).", tx.pk, verified_status)
        return JsonResponse({"ok": True, "status": "failed"})

    return JsonResponse({"ok": True, "status": "pending"})


@login_required
def paiement_retour(request):
    last_tx = (
        Transaction.objects.filter(user=request.user).order_by("-created_at").first()
    )
    return render(
        request,
        "core/paiement.html",
        {
            "plan": last_tx.transaction_type if last_tx else Transaction.TYPE_BADGE,
            "amount": last_tx.amount_cdf if last_tx else settings.BADGE_PRICE_CDF,
            "networks": Transaction.NETWORK_CHOICES,
            "last_tx": last_tx,
            "retour": True,
        },
    )


@login_required
def annonces(request):
    qs = Annonce.objects.select_related("entreprise").filter(statut=Annonce.STATUT_OUVERTE)
    ville = request.GET.get("ville", "").strip()
    metier = request.GET.get("metier", "").strip()
    if ville:
        qs = qs.filter(ville=ville)
    if metier:
        qs = qs.filter(metier=metier)

    context = {
        "annonces": qs[:60],
        "metier": metier,
        "ville": ville,
        "metiers": CandidatProfile.METIER_CHOICES,
        "villes": CandidatProfile.VILLE_CHOICES,
    }
    return render(request, "core/annonces.html", context)


@login_required
def annonce_creer(request):
    if not request.user.is_entreprise:
        messages.error(request, "Seules les entreprises peuvent publier des annonces.")
        return redirect("dashboard")

    if not request.user.has_active_subscription:
        messages.error(
            request,
            "Activez l'accès recruteur pour publier des annonces.",
        )
        return redirect("paiement")

    if request.method == "POST":
        form = AnnonceForm(request.POST)
        if form.is_valid():
            annonce = form.save(commit=False)
            annonce.entreprise = request.user
            annonce.save()
            messages.success(request, "Annonce publiée. Elle est visible par les candidats.")
            return redirect("annonces")
    else:
        form = AnnonceForm()

    return render(request, "core/annonce_form.html", {"form": form})


@login_required
def annonce_detail(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk)
    return render(request, "core/annonce_detail.html", {"annonce": annonce})


@login_required
def annonce_toggle(request, pk):
    annonce = get_object_or_404(Annonce, pk=pk, entreprise=request.user)
    if annonce.statut == Annonce.STATUT_OUVERTE:
        annonce.statut = Annonce.STATUT_POURVUE
        messages.success(request, "Annonce marquée comme pourvue.")
    else:
        annonce.statut = Annonce.STATUT_OUVERTE
        messages.success(request, "Annonce réouverte.")
    annonce.save()
    return redirect("dashboard")