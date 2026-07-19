"""Where the meeting happens: video (Google Meet), a Maps place, or free text.

Meet links are minted only for video meetings. In dev we return a placeholder
so the app runs with no Google credentials; in production swap mint_meet_link()
for a real Meet REST API spaces.create call from your one authorised account.

Maps URLs are keyless deep links - no API call, just a URL that opens Google
Maps. (Places Autocomplete on the form, which gives a place_id, does need a
Maps API key; that's a frontend enhancement, noted in the README.)
"""
import os
import uuid
from urllib.parse import quote

VIDEO = "video"
PLACE = "place"
FREETEXT = "freetext"


def mint_meet_link() -> str:
    """Return a Google Meet URL.

    DEV: a clearly-fake placeholder so the app runs offline.
    PROD: replace the body with a call to the Meet REST API:
        POST https://meet.googleapis.com/v2/spaces  (body {})  -> space.meetingUri
    authorised once via OAuth on the product's Google account, accessType OPEN.
    """
    if os.getenv("MEET_BACKEND", "dev") == "dev":
        return f"https://meet.google.com/dev-{uuid.uuid4().hex[:10]}"
    raise NotImplementedError("Wire up Meet REST API spaces.create here.")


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
