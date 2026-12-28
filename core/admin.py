from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils import timezone
from .models import User, CandidatProfile, Transaction, Annonce
from .models import User, CandidatProfile, Transaction


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = (
        "phone",
        "full_name",
        "company_name",
        "role",
        "is_active",
        "subscription_expires_at",
        "has_subscription_badge",
        "date_joined",
    )
    list_filter = ("role", "is_active")
    search_fields = ("phone", "full_name", "company_name")
    ordering = ("-date_joined",)

    @admin.display(description="Abonnement actif ?")
    def has_subscription_badge(self, obj):
        if obj.has_active_subscription:
            return format_html(
                '<span style="background:#16a34a;color:white;padding:2px 8px;border-radius:4px;">Actif</span>'
            )
        return format_html(
            '<span style="background:#94a3b8;color:white;padding:2px 8px;border-radius:4px;">Inactif</span>'
        )


@admin.register(CandidatProfile)
class CandidatProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user_phone",
        "user_name",
        "metier",
        "ville",
        "annees_experience",
        "disponibilite",
        "is_verified",
        "document_link",
        "verify_action",
    )
    list_filter = ("is_verified", "ville", "metier", "disponibilite")
    search_fields = ("user__phone", "user__full_name")
    readonly_fields = ("verified_at", "created_at", "updated_at")
    actions = ("activate_badge", "revoke_badge")

    @admin.display(description="WhatsApp")
    def user_phone(self, obj):
        return obj.user.phone

    @admin.display(description="Nom")
    def user_name(self, obj):
        return obj.user.full_name or "—"

    @admin.display(description="Document")
    def document_link(self, obj):
        if obj.document:
            return format_html(
                '<a href="{}" target="_blank" rel="noopener" '
                'style="background:#0f172a;color:white;padding:4px 10px;border-radius:4px;text-decoration:none;">'
                'Ouvrir le permis</a>',
                obj.document.url,
            )
        return "—"

    @admin.display(description="Action")
    def verify_action(self, obj):
        if obj.is_verified:
            return format_html('<span style="color:#16a34a;font-weight:600;">✔ Vérifié</span>')
        url = reverse("admin:core_candidatprofile_change", args=[obj.pk])
        return format_html(
            '<a href="{}" style="background:#d97706;color:white;padding:4px 10px;border-radius:4px;text-decoration:none;">'
            'Vérifier</a>',
            url,
        )

    @admin.action(description="Activer le badge Vérifié")
    def activate_badge(self, request, queryset):
        count = queryset.update(is_verified=True, verified_at=timezone.now())
        self.message_user(request, f"{count} profil(s) marqué(s) comme vérifié(s).")

    @admin.action(description="Retirer le badge Vérifié")
    def revoke_badge(self, request, queryset):
        count = queryset.update(is_verified=False, verified_at=None)
        self.message_user(request, f"{count} profil(s) démarqué(s).")


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user_phone",
        "transaction_type",
        "amount_cdf",
        "network",
        "status_colored",
        "phone_number",
        "created_at",
        "paid_at",
        "saspay_payment_id",
    )
    list_filter = ("status", "transaction_type", "network", "created_at")
    search_fields = ("phone_number", "saspay_payment_id", "saspay_reference", "user__phone")
    ordering = ("-created_at",)
    readonly_fields = (
        "idempotency_key",
        "raw_response",
        "webhook_payload",
        "created_at",
        "updated_at",
        "paid_at",
    )

    @admin.display(description="Utilisateur")
    def user_phone(self, obj):
        return obj.user.phone

    @admin.display(description="Statut")
    def status_colored(self, obj):
        colors = {
            "pending": "#d97706",
            "success": "#16a34a",
            "failed": "#dc2626",
            "cancelled": "#64748b",
        }
        color = colors.get(obj.status, "#64748b")
        return format_html(
            '<span style="background:{};color:white;padding:2px 8px;border-radius:4px;">{}</span>',
            color,
            obj.get_status_display(),
        )
@admin.register(Annonce)
class AnnonceAdmin(admin.ModelAdmin):
    list_display = ("titre", "entreprise_name", "metier", "ville", "nombre_postes", "statut", "created_at")
    list_filter = ("statut", "metier", "ville", "created_at")
    search_fields = ("titre", "entreprise__company_name", "entreprise__phone")

    @admin.display(description="Entreprise")
    def entreprise_name(self, obj):
        return obj.entreprise.company_name or obj.entreprise.phone