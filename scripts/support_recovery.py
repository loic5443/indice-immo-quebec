"""Explicit operator-requested recovery, once per job; no authentication bypass."""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from repositories.sqlite_repository import SQLiteRepository
from services.password_recovery_service import request_recovery


def run_support_recovery(environment, database_path, *, requester=request_recovery, opener=urlopen):
    email = environment.get("CENLIO_SUPPORT_RECOVERY_EMAIL", "").strip().lower()
    job = environment.get("CENLIO_SUPPORT_RECOVERY_JOB", "")
    if not email or not re.fullmatch(r"[a-zA-Z0-9_-]{8,80}", job):
        return
    marker = Path(database_path).parent / (".support-recovery-" + job)
    try:
        descriptor = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        descriptor = None
    if descriptor is not None:
        os.close(descriptor)
        user = SQLiteRepository(database_path).get_user_by_email(email)
        print("Support recovery account: " + ("found" if user else "not_found"), flush=True)
        if user:
            ok, _ = requester(email, database_path, environment=environment)
            print("Support recovery request: " + ("processed" if ok else "unavailable_or_throttled"), flush=True)
    # Read provider delivery metadata only, never email content or reset links.
    query = urlencode({"email": email, "days": 1, "limit": 20, "sort": "desc"})
    try:
        request = Request("https://api.brevo.com/v3/smtp/statistics/events?" + query,
                          headers={"api-key": environment.get("BREVO_API_KEY", ""), "accept": "application/json"})
        with opener(request, timeout=10) as response:
            events = json.load(response).get("events", [])
        print("Support recovery delivery events: " + json.dumps([
            {"date": event.get("date"), "event": event.get("event")} for event in events]), flush=True)
    except HTTPError as error:
        print("Support recovery delivery check: http_" + str(error.code), flush=True)
    except (OSError, URLError, ValueError, TypeError):
        print("Support recovery delivery check: unavailable", flush=True)
