from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit


def expires_at(url: str, fallback: int) -> int:
    """Read provider-declared expiry only. Malformed signed links are not reusable."""
    query = {k.lower(): v[0] for k, v in parse_qs(urlsplit(url).query, keep_blank_values=True).items()}
    try:
        dates = []
        for key in ("q-sign-time", "q-key-time"):
            if key in query:
                _, end = query[key].split(";")
                dates.append(int(end))
        for prefix in ("x-tos-", "x-amz-"):
            if prefix + "date" in query or prefix + "expires" in query:
                start = datetime.strptime(query[prefix + "date"], "%Y%m%dT%H%M%SZ")
                dates.append(int(start.replace(tzinfo=timezone.utc).timestamp()) + int(query[prefix + "expires"]))
        return min(dates) if dates else fallback
    except (KeyError, ValueError, OverflowError):
        return 0
