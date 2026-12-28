"""Stripe subscription boundary: a browser redirect never grants Premium.

Only Stripe objects retrieved by the server can change subscription rights.
No card details, full webhook payloads or provider exception messages are stored.
"""

import hashlib
import logging
import os
import re
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from urllib.parse import urlsplit

import stripe

from repositories.sqlite_repository import SQLiteRepository
from services.billing_risk_service import RISK_EVENTS, affected_subscriptions
from services.pilot_offer_service import PILOT_AMOUNT, PILOT_METADATA, eligible_in_connection


class BillingError(Exception):
    """Safe message suitable for a user; never wrap raw provider errors."""


@dataclass(frozen=True)
class BillingConfig:
    secret_key: str
    webhook_secret: str
    price_id: str
    app_url: str
    mode: str
    automatic_tax: bool = False
    professional_tax_code: str | None = None


def billing_config(environment=None):
    env = os.environ if environment is None else environment
    if env.get("IMMORADAR_BILLING_ENABLED") != "1":
        return None
    mode = env.get("IMMORADAR_BILLING_MODE", "test")
    key = env.get("STRIPE_SECRET_KEY", "")
    hook = env.get("STRIPE_WEBHOOK_SECRET", "")
    price = env.get("STRIPE_PREMIUM_PRICE_ID", "")
    url = env.get("IMMORADAR_PUBLIC_URL", "").rstrip("/")
    parsed = urlsplit(url)
    # Restricted keys are preferred; claimable sandboxes issue rkcs_test_ keys.
    # A claimable sandbox key must never be accepted for live billing.
    key_prefixes = (f"sk_{mode}_", f"rk_{mode}_")
    if mode == "test":
        key_prefixes += ("rkcs_test_",)
    if (mode not in {"test", "live"} or not key.startswith(key_prefixes)
            or not hook.startswith("whsec_") or not price.startswith("price_")
            or parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise BillingError("La configuration des abonnements est incomplète. Aucun paiement n’est proposé.")
    tax = env.get("IMMORADAR_STRIPE_AUTOMATIC_TAX_ENABLED", "0")
    if tax not in {"0", "1"}:
        raise BillingError("La configuration des taxes est invalide.")
    professional_tax_code = env.get("CENLIO_STRIPE_PROFESSIONAL_TAX_CODE", "").strip() if tax == "1" else ""
    if professional_tax_code and not re.fullmatch(r"txcd_[0-9]{8}", professional_tax_code):
        raise BillingError("La catégorie fiscale professionnelle est invalide. Aucun paiement n’est proposé.")
    return BillingConfig(key, hook, price, url, mode, tax == "1", professional_tax_code or None)


def _provider(config):
    return stripe.StripeClient(config.secret_key, max_network_retries=2, http_client=stripe.RequestsClient(timeout=10))


def _call(operation, *args, **kwargs):
    try:
        result = operation(*args, **kwargs)
        return result.to_dict() if isinstance(result, stripe.StripeObject) else result
    except stripe.StripeError:
        raise BillingError("Le service de paiement est momentanément indisponible. Réessayez plus tard.") from None


def _id(value):
    return value if isinstance(value, str) else (value or {}).get("id")


def _mode_matches(obj, config):
    return obj.get("livemode") is (config.mode == "live")


def _price(config, client):
    price = _call(client.v1.prices.retrieve, config.price_id)
    recurring = price.get("recurring") or {}
    if (not _mode_matches(price, config) or not price.get("active")
            or price.get("currency") != "cad" or recurring.get("interval") != "month"
            or recurring.get("interval_count") != 1 or not isinstance(price.get("unit_amount"), int)
            or price["unit_amount"] <= 0 or price.get("type") != "recurring"):
        raise BillingError("L’offre Premium n’est pas encore disponible à l’achat.")
    return price


def premium_offer(environment=None, client=None):
    config = billing_config(environment)
    if config is None:
        return None
    price = _price(config, client or _provider(config))
    amount = f"{price['unit_amount'] / 100:.2f}".replace(".", ",")
    return {"price_label": f"{amount} $ CA / mois", "mode": config.mode,
            "tax_inclusive": price.get("tax_behavior") == "inclusive", "automatic_tax": config.automatic_tax}


PRO_LOOKUP_KEY = 'cenlio_professional_199_cad_month_v1'


def _is_professional_price(price, approved=False, annual=False, pilot=False):
    return (isinstance(price, dict) and (not pilot or annual)
            and (approved or (not annual and price.get('lookup_key') == PRO_LOOKUP_KEY))
            and price.get('unit_amount') == (PILOT_AMOUNT if pilot else (199900 if annual else 19900)) and price.get('currency') == 'cad'
            and (not pilot or price.get('tax_behavior') == 'exclusive')
            and (price.get('recurring') or {}).get('interval') == ('year' if annual else 'month')
            and (price.get('recurring') or {}).get('interval_count', 1) == 1)


def _professional_price_data(annual=False, pilot=False, *, config):
    # Inline price_data creates a new Stripe product for each Checkout. When
    # automatic taxes are enabled, the operator must explicitly configure the
    # verified professional tax category; never infer it from another product.
    if config.automatic_tax and not config.professional_tax_code:
        raise BillingError("La catégorie fiscale professionnelle doit être confirmée avant de proposer un paiement.")
    if annual:
        name = 'Cenlio Professionnel — annuel pilote privé' if pilot else 'Cenlio Professionnel — annuel avec Dossiers IA'
        amount, interval = (PILOT_AMOUNT if pilot else 199900), 'year'
    else:
        name = 'Cenlio Professionnel — Dossiers IA et 5 dossiers immobiliers par mois'
        amount, interval = 19900, 'month'
    product = {'name': name}
    if config.automatic_tax:
        product['tax_code'] = config.professional_tax_code
    return {'currency': 'cad', 'unit_amount': amount, 'recurring': {'interval': interval},
            'tax_behavior': 'exclusive', 'product_data': product}


def _remember_professional_price(connection, session, config, annual=False, pilot=False, user_id=None):
    items = (session.get('line_items') or {}).get('data', [])
    price = items[0].get('price') if len(items) == 1 else None
    if (len(items) != 1 or items[0].get('quantity') != 1
            or not _is_professional_price(price, approved=True, annual=annual, pilot=pilot) or not _mode_matches(price, config)):
        raise BillingError('Le tarif professionnel n’a pas pu être confirmé.')
    if pilot:
        if not eligible_in_connection(connection, user_id):
            raise BillingError("Cette invitation privée n’est pas associée à votre compte.")
        connection.execute("INSERT OR IGNORE INTO professional_pilot_prices(price_id,mode,user_id,created_at) VALUES(?,?,?,?)",
                           (price["id"],config.mode,user_id,int(time.time())))
        if not connection.execute("SELECT 1 FROM professional_pilot_prices WHERE price_id=? AND mode=? AND user_id=?",
                                  (price["id"],config.mode,user_id)).fetchone():
            raise BillingError("Le tarif pilote ne correspond pas à votre compte.")
        return price
    table='annual_professional_prices' if annual else 'professional_prices'
    connection.execute(f'INSERT OR IGNORE INTO {table}(price_id,mode,created_at) VALUES(?,?,?)',
                       (price['id'],config.mode,int(time.time())))
    return price


def professional_price(config, client, database_path=None, annual=False):
    """Preflight the actual Checkout path without needing catalog-write rights.

    Inline prices are not reused for sales. Only server-created, verified price
    IDs are accepted by the subscription entitlement boundary.
    """
    price_data = _professional_price_data(annual, config=config)
    if database_path is None:
        from data.database import DATABASE_PATH
        database_path = DATABASE_PATH
    with closing(SQLiteRepository(database_path)._connect()) as db:
        table='annual_professional_prices' if annual else 'professional_prices'
        row = db.execute(f'SELECT price_id FROM {table} WHERE mode=? ORDER BY created_at DESC LIMIT 1', (config.mode,)).fetchone()
    if row:
        price = _call(client.v1.prices.retrieve, row['price_id'])
        if _is_professional_price(price, approved=True, annual=annual) and _mode_matches(price, config):
            return price
        legacy_annual = (annual and _mode_matches(price, config)
                         and price.get('unit_amount') == 99900
                         and price.get('currency') == 'cad'
                         and (price.get('recurring') or {}).get('interval') == 'year')
        if not legacy_annual:
            raise BillingError('Le tarif professionnel n’a pas pu être confirmé.')
    customer = session = None
    stage = 'customer'
    try:
        customer = _call(client.v1.customers.create, {'name':'Cenlio — vérification technique professionnelle', 'metadata':{'purpose':'cenlio_professional_preflight'}})
        stage = 'checkout'
        session = _call(client.v1.checkout.sessions.create, {
            'mode':'subscription', 'customer':customer['id'], 'locale':'fr-CA',
            'integration_identifier':'cenlio-pro-probe-' + uuid.uuid4().hex[:8],
            'line_items':[{'price_data':price_data,'quantity':1}],
            'metadata':{'purpose':'cenlio_professional_preflight'}, 'expand':['line_items'],
            'success_url':config.app_url+'/?pros=1', 'cancel_url':config.app_url+'/?pros=1',
            'billing_address_collection':'required', 'customer_update':{'address':'auto'},
            'automatic_tax':{'enabled':config.automatic_tax}}, options={'idempotency_key':str(uuid.uuid4())})
        # No payment or subscription is made: close the unpaid session first.
        stage = 'expire_unpaid_checkout'
        _call(client.v1.checkout.sessions.expire, session['id'])
        stage = 'validate_price'
        with closing(SQLiteRepository(database_path)._connect()) as db, db:
            price = _remember_professional_price(db, session, config, annual)
        return price
    except BillingError:
        logging.getLogger('uvicorn.error').warning('Cenlio: professional Checkout preflight blocked at %s.', stage)
        raise
    finally:
        if customer:
            _call(client.v1.customers.delete, customer['id'])


def billing_account(user_id, database_path):
    with closing(SQLiteRepository(database_path)._connect()) as connection:
        row = connection.execute("SELECT * FROM billing_accounts WHERE user_id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def effective_plan(user_id, legacy_plan, database_path, now=None, environment=None):
    """Commercial accounts cannot inherit unverified beta Premium rights."""
    env = os.environ if environment is None else environment
    account = billing_account(user_id, database_path)
    if account is None:
        return "free" if env.get("IMMORADAR_BILLING_ENABLED") == "1" else legacy_plan
    if account["mode"] != env.get("IMMORADAR_BILLING_MODE", "test"):
        return "free"
    paid = account["status"] in {"active", "trialing"} and account["access_until"] > (time.time() if now is None else now)
    return "premium" if paid else "free"


def create_checkout(user_id, database_path, environment=None, client=None, offer="premium"):
    config = billing_config(environment)
    if config is None:
        raise BillingError("Les abonnements ne sont pas encore ouverts.")
    pilot = offer == 'professional_annual_pilot'
    annual = offer == 'professional_annual' or pilot
    if annual:offer='professional'
    if offer not in {"premium", "professional"}:
        raise BillingError("Offre inconnue.")
    pro_price_data = _professional_price_data(annual, pilot, config=config) if offer == "professional" else None
    client = client or _provider(config)
    # The private price is created only inside the authorized Checkout, then
    # validated and bound to that exact account. No extra preflight purchase.
    price = None if pilot else (professional_price(config, client, database_path, annual) if offer == "professional" else _price(config, client))
    if offer == "professional" and not pilot and price['unit_amount'] != (199900 if annual else 19900):
        raise BillingError("Le tarif professionnel n’a pas pu être confirmé.")
    # Serialize attempts for one account, including provider idempotency keys.
    with closing(SQLiteRepository(database_path)._connect()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute("SELECT id,email FROM users WHERE id=?", (user_id,)).fetchone()
        if user is None:
            raise BillingError("Connectez-vous pour choisir Premium.")
        if pilot and not eligible_in_connection(connection, user_id):
            raise BillingError("Cette invitation privée n’est pas associée à votre compte.")
        account = connection.execute("SELECT * FROM billing_accounts WHERE user_id=?", (user_id,)).fetchone()
        if account is None:
            customer = _call(client.v1.customers.create,
                             {"email": user["email"], "metadata": {"immoradar_user_id": str(user_id)}},
                             options={"idempotency_key": f"immoradar-customer-{config.mode}-{user_id}"})
            connection.execute("INSERT INTO billing_accounts(user_id,customer_id,mode) VALUES(?,?,?)", (user_id, customer["id"], config.mode))
            customer_id = customer["id"]
        else:
            if account["mode"] != config.mode:
                raise BillingError("Le compte de test doit être séparé du compte de production.")
            customer_id = account["customer_id"]
        # Check Stripe too: a delayed webhook must not allow a second purchase.
        subscriptions = _call(client.v1.subscriptions.list, {"customer": customer_id, "status": "all", "limit": 100})
        if subscriptions.get("has_more") or any(s.get("status") not in {"canceled", "incomplete_expired"}
                                                for s in subscriptions.get("data", [])):
            raise BillingError("Un abonnement existe déjà. Gérez-le depuis votre espace Premium.")
        attempt = connection.execute("SELECT * FROM billing_checkouts WHERE user_id=?", (user_id,)).fetchone()
        if attempt and attempt["session_id"]:
            session = _call(client.v1.checkout.sessions.retrieve, attempt["session_id"])
            if session.get("status") == "open":
                pending_offer = (session.get('metadata') or {}).get('cenlio_offer', 'premium')
                pending_pilot = (session.get('metadata') or {}).get('cenlio_pilot') == PILOT_METADATA
                if pending_offer != offer or ((session.get('metadata') or {}).get('cenlio_interval')=='year') != annual or pending_pilot != pilot:
                    raise BillingError('Un paiement pour une autre offre est déjà ouvert. Contactez Cenlio pour le fermer avant de changer d’offre.')
                if offer == 'professional':
                    expanded = _call(client.v1.checkout.sessions.retrieve, session['id'], {'expand':['line_items']})
                    _remember_professional_price(connection, expanded, config, annual, pilot, user_id)
                connection.commit()
                return _safe_url(session.get("url"), "checkout.stripe.com")
            if session.get("status") == "complete":
                raise BillingError("Votre paiement est en cours de vérification. Actualisez votre abonnement.")
        # Persist the key before the API call. A timeout can safely reuse it.
        if not attempt or attempt["session_id"] or attempt["created_at"] < time.time() - 23 * 3600:
            request_key = str(uuid.uuid4())
            connection.execute("INSERT INTO billing_checkouts(user_id,request_key,created_at) VALUES(?,?,?) "
                               "ON CONFLICT(user_id) DO UPDATE SET request_key=excluded.request_key,session_id=NULL,created_at=excluded.created_at",
                               (user_id, request_key, int(time.time())))
        else:
            request_key = attempt["request_key"]
        connection.commit()
        # Keep the flow tag stable when an idempotent request is retried.
        flow_suffix = "".join(chr(97 + byte % 26) for byte in hashlib.sha256(request_key.encode()).digest()[:8])
        from services.creator_service import referral_metadata
        creator_tags = referral_metadata(connection, user_id) if offer == "premium" else {}
        if offer == "professional":
            creator_tags = {"cenlio_offer": "professional"}
            if annual:creator_tags["cenlio_interval"]="year"
            if pilot:creator_tags["cenlio_pilot"]=PILOT_METADATA
        session = _call(client.v1.checkout.sessions.create, {
            "mode": "subscription", "customer": customer_id,
            "locale": "fr-CA", "integration_identifier": "immoradar-premium-" + flow_suffix,
            "client_reference_id": str(user_id), "line_items": [{"price_data": pro_price_data, "quantity": 1}] if offer == 'professional' else [{"price": config.price_id, "quantity": 1}],
            "expand": ['line_items'] if offer == 'professional' else [],
            "metadata": creator_tags,
            "subscription_data": {"metadata": {"immoradar_user_id": str(user_id), **creator_tags}},
            "success_url": config.app_url + "/?billing=success&session_id={CHECKOUT_SESSION_ID}" + ('&pros=1' if offer == 'professional' else ''),
            "cancel_url": config.app_url + "/?billing=cancel" + ('&pros=1' if offer == 'professional' else ''),
            # Customers are created before Checkout without an address. Tax must
            # use and save the billing address collected on the hosted page.
            "billing_address_collection": "required", "customer_update": {"address": "auto"},
            "automatic_tax": {"enabled": config.automatic_tax},
        }, options={"idempotency_key": request_key})
        with connection:
            if offer == 'professional':
                _remember_professional_price(connection, session, config, annual, pilot, user_id)
            connection.execute("UPDATE billing_checkouts SET session_id=? WHERE user_id=? AND request_key=?",
                               (session["id"], user_id, request_key))
        return _safe_url(session.get("url"), "checkout.stripe.com")


def _safe_url(url, hostname):
    parsed = urlsplit(url or "")
    if parsed.scheme != "https" or parsed.hostname != hostname or parsed.username or parsed.password:
        raise BillingError("Le lien de paiement n’a pas pu être créé. Réessayez plus tard.")
    return url


def create_portal(user_id, database_path, environment=None, client=None):
    config = billing_config(environment)
    if config is None:
        raise BillingError("Les abonnements ne sont pas encore ouverts.")
    account = billing_account(user_id, database_path)
    if account is None or account["mode"] != config.mode:
        raise BillingError("Aucun abonnement n’est associé à votre compte.")
    client = client or _provider(config)
    session = _call(client.v1.billing_portal.sessions.create,
                    {"customer": account["customer_id"], "return_url": config.app_url + "/?billing=portal" + ('&pros=1' if account.get('purchased_offer') == 'professional' else ''), "locale": "fr-CA"})
    return _safe_url(session.get("url"), "billing.stripe.com")


def _save_subscription(connection, subscription, config, client=None):
    """Validate both ownership and the purchased price before granting rights."""
    customer_id = _id(subscription.get("customer"))
    account = connection.execute("SELECT * FROM billing_accounts WHERE customer_id=?", (customer_id,)).fetchone()
    if account is None:
        return False  # Another Stripe product/customer is outside this app.
    if (account["mode"] != config.mode or not _mode_matches(subscription, config)
            or str(subscription.get("metadata", {}).get("immoradar_user_id")) != str(account["user_id"])):
        raise BillingError("L’abonnement ne correspond pas à ce compte.")
    items = (subscription.get("items") or {}).get("data", [])
    purchased_price = _id(items[0].get("price")) if len(items) == 1 else ""
    annual=subscription.get('metadata',{}).get('cenlio_interval')=='year'
    pilot = subscription.get('metadata',{}).get('cenlio_pilot') == PILOT_METADATA
    if pilot:
        approved = bool(annual and purchased_price and eligible_in_connection(connection, account["user_id"])
                        and connection.execute("SELECT 1 FROM professional_pilot_prices WHERE price_id=? AND mode=? AND user_id=?",
                                               (purchased_price,config.mode,account["user_id"])).fetchone())
    else:
        table='annual_professional_prices' if annual else 'professional_prices'
        approved = bool(purchased_price and connection.execute(f'SELECT 1 FROM {table} WHERE price_id=? AND mode=?', (purchased_price,config.mode)).fetchone())
    professional = len(items) == 1 and _is_professional_price(items[0].get('price'), approved, annual, pilot) and subscription.get('metadata', {}).get('cenlio_offer') == 'professional'
    eligible = len(items) == 1 and (purchased_price == config.price_id or professional) and bool(purchased_price) and items[0].get("quantity") == 1
    status = subscription.get("status", "unknown") if eligible else "ineligible"
    until = int(items[0].get("current_period_end") or subscription.get("current_period_end") or 0) if eligible else 0
    if professional and (status == 'active' or (pilot and status == 'trialing')):
        invoice = subscription.get('latest_invoice') or {}
        if isinstance(invoice, str):
            invoice = _call(client.v1.invoices.retrieve, invoice) if client else {}
        # A debit payment can leave a subscription active before funds settle.
        # The latest invoice must be paid before professional access is granted.
        if ((pilot and status == 'trialing') or invoice.get('status') != 'paid' or not _mode_matches(invoice, config)
                or _id(invoice.get('customer')) != customer_id):
            status, until = 'payment_pending', 0
    # Do not let an old canceled subscription overwrite a replacement.
    if account["subscription_id"] and account["subscription_id"] != subscription["id"]:
        if status in {"canceled", "incomplete_expired"}:
            return False
        if account["status"] not in {"none", "canceled", "incomplete_expired"}:
            raise BillingError("Un autre abonnement est déjà associé au compte.")
    connection.execute("UPDATE billing_accounts SET subscription_id=?,status=?,access_until=?,cancel_at_period_end=?,updated_at=? WHERE user_id=?",
                       (subscription["id"], status, until, int(bool(subscription.get("cancel_at_period_end"))), int(time.time()), account["user_id"]))
    connection.execute("UPDATE billing_accounts SET purchased_price_id=?,period_start=? WHERE user_id=?",
                       (purchased_price or '', int(items[0].get('current_period_start') or subscription.get('current_period_start') or 0) if eligible else 0, account['user_id']))
    connection.execute('UPDATE billing_accounts SET purchased_offer=? WHERE user_id=?', ('professional' if professional else 'premium', account['user_id']))
    if status in {"active", "trialing", "canceled", "incomplete_expired"}:
        connection.execute("DELETE FROM billing_checkouts WHERE user_id=?", (account["user_id"],))
    return True


def confirm_checkout(user_id, session_id, database_path, environment=None, client=None):
    config = billing_config(environment)
    if config is None:
        raise BillingError("Les abonnements ne sont pas encore ouverts.")
    client = client or _provider(config)
    session = _call(client.v1.checkout.sessions.retrieve, session_id)
    account = billing_account(user_id, database_path)
    if (account is None or account["mode"] != config.mode or not _mode_matches(session, config) or session.get("mode") != "subscription"
            or session.get("client_reference_id") != str(user_id)
            or _id(session.get("customer")) != account["customer_id"]):
        raise BillingError("Ce paiement ne correspond pas à votre compte.")
    if session.get("status") != "complete" or session.get("payment_status") not in {"paid", "no_payment_required"}:
        return False
    subscription_id = _id(session.get("subscription"))
    if not subscription_id:
        return False
    with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        subscription = _call(client.v1.subscriptions.retrieve, subscription_id)
        _save_subscription(connection, subscription, config, client)
    return effective_plan(user_id, "free", database_path, environment=environment) == "premium"


def refresh_subscription(user_id, database_path, environment=None, client=None):
    config = billing_config(environment)
    account = billing_account(user_id, database_path)
    if config is None or not account:
        return False
    if account["mode"] != config.mode:
        raise BillingError("Le compte de test doit être séparé du compte de production.")
    client = client or _provider(config)
    if account["subscription_id"]:
        with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            subscription = _call(client.v1.subscriptions.retrieve, account["subscription_id"])
            _save_subscription(connection, subscription, config, client)
    else:
        subscriptions = _call(client.v1.subscriptions.list, {"customer": account["customer_id"], "status": "all", "limit": 100})
        for subscription in subscriptions.get("data", []):
            if subscription.get("status") not in {"canceled", "incomplete_expired"}:
                with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
                    _save_subscription(connection, subscription, config, client)
                break
    return effective_plan(user_id, "free", database_path, environment=environment) == "premium"


def process_webhook(payload, signature, database_path, environment=None, client=None):
    config = billing_config(environment)
    if config is None:
        raise BillingError("Les abonnements ne sont pas encore ouverts.")
    try:
        event = stripe.Webhook.construct_event(payload, signature, config.webhook_secret).to_dict()
    except (ValueError, stripe.SignatureVerificationError):
        raise BillingError("Signature de paiement invalide.") from None
    if not _mode_matches(event, config):
        raise BillingError("Mode de paiement incompatible.")
    client = client or _provider(config)
    with closing(SQLiteRepository(database_path)._connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM billing_events WHERE event_id=?", (event["id"],)).fetchone():
            return "duplicate"
        obj = event["data"]["object"]
        kind = event["type"]
        subscription_id = None
        if kind in RISK_EVENTS:
            for risk_subscription_id in affected_subscriptions(kind, obj, client, config):
                subscription = _call(client.v1.subscriptions.retrieve, risk_subscription_id)
                from services.creator_service import hold_subscription
                hold_subscription(connection, risk_subscription_id, config.mode)
                if _save_subscription(connection, subscription, config, client):
                    connection.execute("INSERT INTO billing_risk_reviews(event_id,subscription_id,reason,created_at) VALUES(?,?,?,?)",
                                       (event["id"], risk_subscription_id, kind, int(time.time())))
                    logging.getLogger("uvicorn.error").warning("Cenlio: billing risk review required in Administration.")
        if kind.startswith("customer.subscription."):
            subscription_id = obj.get("id")
        elif kind in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
            subscription_id = _id(obj.get("subscription"))
        elif kind in {"invoice.paid", "invoice.payment_failed", "invoice.payment_action_required"}:
            subscription_id = _id(obj.get("subscription")) or _id((obj.get("parent") or {}).get("subscription_details", {}).get("subscription"))
        if subscription_id:
            # Retrieve current state, rather than trusting an out-of-order event.
            subscription = _call(client.v1.subscriptions.retrieve, subscription_id)
            _save_subscription(connection, subscription, config, client)
        if (kind == "invoice.paid" and subscription_id and subscription.get('metadata', {}).get('cenlio_offer') != 'professional' and connection.execute(
                "SELECT 1 FROM creator_referrals r JOIN billing_accounts b ON b.user_id=r.user_id WHERE b.customer_id=?",
                (_id(subscription.get("customer")),)).fetchone()):
            from services.creator_service import record_invoice
            invoice = _call(client.v1.invoices.retrieve, obj["id"])
            history = _call(client.v1.invoices.list, {"customer": _id(subscription.get("customer")), "status": "paid", "limit": 100})
            if not history.get("has_more") and not any(
                    other.get("id") != invoice.get("id") and other.get("amount_paid", 0) > 0
                    and other.get("created", 0) <= invoice.get("created", 0)
                    for other in history.get("data", [])):
                record_invoice(connection, invoice, subscription, config)
        connection.execute("INSERT INTO billing_events VALUES(?,?,?)", (event["id"], kind, int(time.time())))
    if (kind == "customer.created" and config.mode == "live"
            and obj.get("metadata", {}).get("purpose") == "cenlio_launch_probe"):
        logging.getLogger("uvicorn.error").info("Cenlio live webhook probe: signature and delivery verified.")
    return "processed"
