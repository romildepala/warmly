"""Where the meeting happens: video (Google Meet), a Maps place, or free text.

Meet links:
  - If GOOGLE_MEET_SERVICE_ACCOUNT_JSON is set, creates a real Meet space via
    the Meet REST API (spaces.create) using a service account.
  - Otherwise returns a clearly-fake dev placeholder so the app runs offline.

Maps URLs are keyless deep links — no API call, just a URL that opens Google
Maps. Places Autocomplete (which gives a place_id for a nicer pin) needs a
Maps JS API key; that is loaded from GOOGLE_MAPS_API_KEY by app.py.
"""
import json
import os
import uuid
from urllib.parse import quote
from urllib.request import Request as UReq, urlopen

VIDEO = "video"
PLACE = "place"
FREETEXT = "freetext"

_SA_SCOPES = ["https://www.googleapis.com/auth/meetings.space.created"]


def _create_meet_space(sa_json: str) -> str:
    """Use a service-account credential to create a Meet space and return its URI."""
    from google.oauth2.service_account import Credentials
    from google.auth.transport.requests import Request as GRequest

    info = json.loads(sa_json)
    subject = os.getenv("ORGANIZER_EMAIL", "") or None
    creds = Credentials.from_service_account_info(info, scopes=_SA_SCOPES, subject=subject)
    creds.refresh(GRequest())

    req = UReq(
        "https://meet.googleapis.com/v2/spaces",
        data=b"{}",
        headers={
            "Authorization": f"Bearer {creds.token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(req) as resp:
        return json.loads(resp.read())["meetingUri"]


def mint_meet_link() -> str:
    """Return a Google Meet URL.

    Uses the Meet REST API when GOOGLE_MEET_SERVICE_ACCOUNT_JSON is set;
    falls back to a clearly-fake dev placeholder.
    """
    sa_json = os.getenv("GOOGLE_MEET_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_json:
        try:
            return _create_meet_space(sa_json)
        except Exception as exc:
            print(f"[meet] real link failed ({exc}); using placeholder")
    return f"https://meet.google.com/dev-{uuid.uuid4().hex[:10]}"


def maps_url(where_type: str, where_text: str, place_id: str | None = None) -> str | None:
    """Keyless Google Maps link for in-person meetings; None for video."""
    if where_type == VIDEO or not where_text:
        return None
    base = "https://www.google.com/maps/search/?api=1&query=" + quote(where_text)
    if place_id:
        base += "&query_place_id=" + quote(place_id)
    return base


def resolve_where(where_type: str, where_text: str, place_id: str | None = None):
    """Return (location_string, meet_url, maps_link) for the three modes."""
    if where_type == VIDEO:
        link = mint_meet_link()
        return link, link, None
    link = maps_url(where_type, where_text, place_id)
    return where_text, None, link
