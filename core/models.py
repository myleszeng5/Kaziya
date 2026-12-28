from datetime import timedelta

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


phone_validator = RegexValidator(
    regex=r"^\+243[0-9]{9}$",
    message="Numéro invalide. Format attendu : +243XXXXXXXXX (9 chiffres après +243).",
)


class UserManager(BaseUserManager):
    def create_user(self, phone, password=None, **extra_fields):
        if not phone:
            raise ValueError("Le numéro WhatsApp est obligatoire.")
        phone = phone.strip()
        user = self.model(phone=phone, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", User.ROLE_ADMIN)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Un superutilisateur doit avoir is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Un superutilisateur doit avoir is_superuser=True.")
        return self.create_user(phone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_CANDIDAT = "candidat"
    ROLE_ENTREPRISE = "entreprise"
    ROLE_ADMIN = "admin"

    ROLE_CHOICES = (
        (ROLE_CANDIDAT, "Candidat / Prestataire"),
        (ROLE_ENTREPRISE, "Entreprise / Recruteur"),
        (ROLE_ADMIN, "Administrateur"),
    )

    phone = models.CharField(
        max_length=20,
        unique=True,
        validators=[phone_validator],
        verbose_name="Numéro WhatsApp",
    )
    full_name = models.CharField(max_length=150, blank=True, verbose_name="Nom complet")
    company_name = models.CharField(max_length=150, blank=True, verbose_name="Raison sociale")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_CANDIDAT)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    subscription_expires_at = models.DateTimeField(
        null=True, blank=True, verbose_name="Abonnement actif jusqu'au"
    )

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "Utilisateur"
        verbose_name_plural = "Utilisateurs"
        ordering = ["-date_joined"]

    def __str__(self):
        label = self.company_name or self.full_name or self.phone
        return f"{label} ({self.get_role_display()})"

    @property
    def is_candidat(self):
        return self.role == self.ROLE_CANDIDAT

    @property
    def is_entreprise(self):
        return self.role == self.ROLE_ENTREPRISE

    @property
    def has_active_subscription(self):
        if not self.is_entreprise:
            return False
        if not self.subscription_expires_at:
            return False
        return self.subscription_expires_at > timezone.now()

    @property
    def subscription_days_left(self):
        if not self.has_active_subscription:
            return 0
        delta = self.subscription_expires_at - timezone.now()
        return max(delta.days, 0)


class CandidatProfile(models.Model):
    VILLE_CHOICES = (
        ("Lubudi", "Lubudi"),
        ("Fungurume", "Fungurume"),
        ("Kolwezi", "Kolwezi"),
        ("Likasi", "Likasi"),
        ("Lubumbashi", "Lubumbashi"),
    )

    METIER_CHOICES = (
        ("chauffeur_pl", "Chauffeur Poids Lourd / Benne"),
        ("mecanicien_engins", "Mécanicien Engins Lourds"),
        ("soudeur", "Soudeur"),
        ("electricien_indus", "Électricien Industriel"),
        ("genie_civil", "Génie Civil"),
        ("sous_traitant_arsp", "Sous-traitant ARSP"),
        ("autre", "Autre métier"),
    )

    DISPONIBILITE_CHOICES = (
        ("immediate", "Disponible immédiatement"),
        ("preavis_7j", "Sous préavis de 7 jours"),
        ("preavis_30j", "Sous préavis de 30 jours"),
        ("non_disponible", "Non disponible pour le moment"),
    )

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="candidat_profile"
    )
    metier = models.CharField(max_length=40, choices=METIER_CHOICES)
    ville = models.CharField(max_length=40, choices=VILLE_CHOICES)
    annees_experience = models.PositiveIntegerField(default=0, verbose_name="Années d'expérience")
    disponibilite = models.CharField(
        max_length=20, choices=DISPONIBILITE_CHOICES, default="immediate"
    )
    presentation = models.TextField(
        blank=True,
        max_length=600,
        verbose_name="Présentation courte",
        help_text="Décrivez votre expérience, les engins conduits ou les chantiers réalisés.",
    )
    document = models.FileField(
        upload_to="documents/permis/",
        blank=True,
        null=True,
        verbose_name="Permis / Attestation",
    )
    is_verified = models.BooleanField(default=False, verbose_name="Profil vérifié")
    verified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Profil candidat"
        verbose_name_plural = "Profils candidats"
        ordering = ["-is_verified", "-updated_at"]

    def __str__(self):
        return f"{self.user.full_name or self.user.phone} — {self.get_metier_display()} ({self.ville})"

    @property
    def whatsapp_link(self):
        from urllib.parse import quote

        message = (
            f"Bonjour {self.user.full_name or ''}, "
            f"je vous contacte via Kaziya au sujet de votre profil de "
            f"{self.get_metier_display()} à {self.ville}."
        )
        number = self.user.phone.replace("+", "").replace(" ", "")
        return f"https://wa.me/{number}?text={quote(message)}"


class Annonce(models.Model):
    STATUT_OUVERTE = "ouverte"
    STATUT_POURVUE = "pourvue"
    STATUT_ANNULEE = "annulee"

    STATUT_CHOICES = (
        (STATUT_OUVERTE, "Ouverte"),
        (STATUT_POURVUE, "Pourvue"),
        (STATUT_ANNULEE, "Annulée"),
    )

    entreprise = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="annonces",
        limit_choices_to={"role": User.ROLE_ENTREPRISE},
    )
    titre = models.CharField(max_length=150)
    metier = models.CharField(max_length=40, choices=CandidatProfile.METIER_CHOICES)
    ville = models.CharField(max_length=40, choices=CandidatProfile.VILLE_CHOICES)
    description = models.TextField(max_length=1500)
    nombre_postes = models.PositiveIntegerField(default=1)
    salaire_indicatif = models.CharField(
        max_length=80,
        blank=True,
        help_text="Optionnel : ex. « 400 USD / mois » ou « selon profil ».",
    )
    date_debut = models.DateField(null=True, blank=True)
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_OUVERTE)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Annonce"
        verbose_name_plural = "Annonces"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.titre} — {self.entreprise.company_name or self.entreprise.phone}"


class Transaction(models.Model):
    STATUS_PENDING = "pending"
    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = (
        (STATUS_PENDING, "En attente"),
        (STATUS_SUCCESS, "Réussie"),
        (STATUS_FAILED, "Échouée"),
        (STATUS_CANCELLED, "Annulée"),
    )

    TYPE_BADGE = "badge"
    TYPE_SUBSCRIPTION = "subscription"

    TYPE_CHOICES = (
        (TYPE_BADGE, "Badge Profil Vérifié"),
        (TYPE_SUBSCRIPTION, "Accès Recruteur 30 jours"),
    )

    NETWORK_CHOICES = (
        ("vodacom_cd", "Vodacom M-Pesa"),
        ("airtel_cd", "Airtel Money"),
        ("orange_cd", "Orange Money"),
    )

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="transactions"
    )
    transaction_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    amount_cdf = models.PositiveIntegerField(verbose_name="Montant (CDF)")
    network = models.CharField(max_length=20, choices=NETWORK_CHOICES)
    phone_number = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    saspay_payment_id = models.CharField(max_length=120, blank=True, db_index=True)
    saspay_reference = models.CharField(max_length=120, blank=True)
    idempotency_key = models.CharField(max_length=80, blank=True)
    raw_response = models.JSONField(default=dict, blank=True)
    webhook_payload = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Transaction SasPay"
        verbose_name_plural = "Transactions SasPay"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_transaction_type_display()} — {self.amount_cdf} CDF — {self.phone_number} — {self.status}"

    def mark_success(self, payload=None):
        self.status = self.STATUS_SUCCESS
        self.paid_at = timezone.now()
        if payload:
            self.webhook_payload = payload
        self.save()

        if self.transaction_type == self.TYPE_BADGE:
            profile = getattr(self.user, "candidat_profile", None)
            if profile:
                profile.is_verified = True
                profile.verified_at = timezone.now()
                profile.save()
        elif self.transaction_type == self.TYPE_SUBSCRIPTION:
            from django.conf import settings

            now = timezone.now()
            current = self.user.subscription_expires_at
            base = current if (current and current > now) else now
            self.user.subscription_expires_at = base + timedelta(days=settings.SUBSCRIPTION_DAYS)
            self.user.save()