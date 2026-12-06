"""Private startup diagnostics: no recipients, credentials, or recovery links."""
import json
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from services.password_recovery_service import recovery_ready


def check_recovery_delivery(environment, *, opener=urlopen):
    if not recovery_ready(environment):
        return {"status": "not_configured"}
    headers = {"api-key": environment["BREVO_API_KEY"], "accept": "application/json"}
    try:
        with opener(Request("https://api.brevo.com/v3/account", headers=headers), timeout=10) as response:
            account = json.load(response)
        with opener(Request("https://api.brevo.com/v3/senders", headers=headers), timeout=10) as response:
            senders = json.load(response).get("senders", [])
        sender = next((item for item in senders if item.get("email", "").lower() == environment["BREVO_SENDER_EMAIL"].lower()), None)
        return {"status": "verified", "relay_enabled": account.get("relay", {}).get("enabled"),
                "sender_active": bool(sender and sender.get("active")),
                "credits": [plan.get("credits") for plan in account.get("plan", []) if plan.get("type") in {"free", "subscription", "payAsYouGo"}]}
    except HTTPError as error:
        return {"status": "credentials_rejected" if error.code in {401, 403} else "provider_unavailable", "http_status": error.code}
    except (OSError, URLError, ValueError, TypeError):
        return {"status": "provider_unavailable"}


def log_recovery_delivery(environment):
    print("Recovery delivery health: " + json.dumps(check_recovery_delivery(environment)), flush=True)
    if not recovery_ready(environment):
        return
    # Event counts only: do not fetch email content or expose recipients.
    try:
        request = Request("https://api.brevo.com/v3/smtp/statistics/events?days=1&limit=100&sort=desc",
                          headers={"api-key": environment["BREVO_API_KEY"], "accept": "application/json"})
        with urlopen(request, timeout=10) as response:
            events = json.load(response).get("events", [])
        print("Recovery recent mail events: " + json.dumps(dict(Counter(str(event.get("event", "unknown")) for event in events))), flush=True)
    except (OSError, URLError, ValueError, TypeError):
        print("Recovery recent mail events: unavailable", flush=True)
