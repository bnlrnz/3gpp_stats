"""3GPP portal session handling."""

from __future__ import annotations

import os
import time

import requests

URL_LOGIN = "https://portal.3gpp.org/ETSIPages/LoginEOL.ashx"
URL_MEETINGS = "https://portal.3gpp.org/webservices/Rest/Meetings.svc/GetMeetings"
URL_PARTICIPANTS = "https://portal.3gpp.org/webservices/Rest/Meetings.svc/GetParticipants"

HEADERS = {
    "Content-Type": "application/json; charset=UTF-8",
    "Accept": "*/*",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
}


class PortalError(RuntimeError):
    pass


def portal_password(username: str) -> str | None:
    """Portal password from the environment (sops/systemd) or the keyring.

    ``GPPSTATS_PASSWORD`` wins — headless services have no keyring — and
    the keyring remains the fallback for interactive local use.
    """
    password = os.environ.get("GPPSTATS_PASSWORD")
    if password:
        return password
    import keyring

    return keyring.get_password("3gpp", username)


class Client:
    def __init__(self, username: str, delay: float = 0.2):
        self.username = username
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def login(self) -> None:
        password = portal_password(self.username)
        if not password:
            raise PortalError(
                f"no portal password for {self.username!r}: set "
                "GPPSTATS_PASSWORD or run:\n"
                f"  python -c \"import keyring; keyring.set_password('3gpp', "
                f"'{self.username}', '...')\""
            )
        r = self.session.post(URL_LOGIN, json={"username": self.username,
                                               "password": password},
                              allow_redirects=False, timeout=30)
        if r.status_code not in (200, 302):
            raise PortalError(f"login failed: HTTP {r.status_code}")
        cookie = ";".join(c for c in r.headers.get("Set-Cookie", "").split(",")
                          if ".DOTNETNUKE" in c)
        if not cookie:
            raise PortalError("login returned no .DOTNETNUKE cookie")
        self.session.headers["cookie"] = cookie.replace("HttpOnly", "").strip()

    def post(self, url: str, body: dict, retries: int = 3) -> list | dict:
        last = None
        for attempt in range(retries):
            try:
                r = self.session.post(url, json=body, allow_redirects=False, timeout=60)
                if r.status_code == 200:
                    time.sleep(self.delay)
                    return r.json()
                last = PortalError(f"HTTP {r.status_code} from {url}")
            except requests.RequestException as exc:  # network glitch
                last = exc
            time.sleep(self.delay * (2 ** attempt))
        raise PortalError(str(last))
