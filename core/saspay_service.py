import hashlib
import hmac
import logging
import uuid
from urllib.parse import urlparse

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class SasPayError(Exception):
    pass


class SasPayClient:
    def __init__(self, secret_key=None, api_url=None, timeout=20):
        self.secret_key = secret_key or settings.SASPAY_SECRET_KEY
        self.api_url = (api_url or settings.SASPAY_API_URL).rstrip("/")
        self.timeout = timeout

    def _headers(self, idempotency_key=None):
        headers = {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def initiate_payment(
        self,
        amount_cdf,
        network,
        phone_number,
        reference,
        description,
        callback_url=None,
        idempotency_key=None,
    ):
        if network not in ("vodacom_cd", "airtel_cd", "orange_cd"):
            raise SasPayError("Réseau Mobile Money non supporté.")

        idempotency_key = idempotency_key or str(uuid.uuid4())

        payload = {
            "country": "CD",
            "currency": "CDF",
            "amount": int(amount_cdf),
            "network": network,
            "phone_number": phone_number,
            "reference": reference,
            "description": description,
        }
        if callback_url:
            payload["callback_url"] = callback_url

        try:
            response = requests.post(
                f"{self.api_url}/payments/",
                json=payload,
                headers=self._headers(idempotency_key=idempotency_key),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.exception("Erreur réseau SasPay : %s", exc)
            raise SasPayError("Le service de paiement est momentanément indisponible.")

        try:
            data = response.json()
        except ValueError:
            data = {"raw": response.text}

        if response.status_code >= 400:
            message = (
                data.get("message")
                or data.get("error")
                or f"Erreur SasPay ({response.status_code})."
            )
            raise SasPayError(message)

        return {
            "idempotency_key": idempotency_key,
            "payment_id": data.get("id") or data.get("payment_id") or "",
            "reference": data.get("reference") or reference,
            "status": data.get("status", "pending"),
            "raw": data,
            "checkout_url": data.get("checkout_url") or data.get("payment_url") or "",
        }

    def verify_payment(self, payment_id):
        if not payment_id:
            raise SasPayError("Identifiant de paiement manquant.")

        try:
            response = requests.get(
                f"{self.api_url}/payments/{payment_id}/verify/",
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.exception("Erreur réseau SasPay (verify) : %s", exc)
            raise SasPayError("Vérification du paiement impossible.")

        try:
            data = response.json()
        except ValueError:
            data = {"raw": response.text}

        if response.status_code >= 400:
            raise SasPayError(
                data.get("message") or f"Erreur verify SasPay ({response.status_code})."
            )

        return data


def build_callback_url():
    site_url = settings.SITE_URL.rstrip("/")
    parsed = urlparse(site_url)
    scheme = parsed.scheme or "https"
    host = parsed.netloc or site_url
    return f"{scheme}://{host}/api/webhooks/saspay/"


def verify_webhook_signature(payload_body, signature_header):
    secret = settings.SASPAY_WEBHOOK_SECRET
    if not secret:
        return True
    if not signature_header:
        return False

    expected = hmac.new(
        secret.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected, signature_header)