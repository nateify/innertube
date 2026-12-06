import dataclasses
import http
from collections.abc import Mapping
from http.cookiejar import CookieJar
from typing import Any, Literal
lazy import hashlib
lazy import time

from . import utils
from .locale import Locale
from .sentinels import AUTO

type StsVariant = Literal["main", "tcl"]


@dataclasses.dataclass(frozen=True, slots=True)
class Error:
    code: int
    message: str
    reason: str

    def __str__(self) -> str:
        return f"{self.code} {self.status.phrase}: {self.message}"

    @property
    def status(self) -> http.HTTPStatus:
        return http.HTTPStatus(self.code)


@dataclasses.dataclass(frozen=True, slots=True)
class ClientContext:
    client_name: str
    client_version: str
    device_make: str | None = None
    device_model: str | None = None
    android_sdk_version: int | None = None
    os_name: str | None = None
    os_version: str | None = None
    client_id: int | None = None
    api_key: str | None = None
    user_agent: str | None = None
    impersonate_target: str | None | AUTO = AUTO
    referer: str | None = None
    locale: Locale | None = None
    supports_cookies: bool = False
    require_js_player: bool = True
    sts_variant: StsVariant = "main"

    @property
    def payload_name(self) -> str:
        match self.client_name.upper():
            case "WEB_SAFARI":
                return "WEB"
            case "WEB_EMBEDDED":
                return "WEB_EMBEDDED_PLAYER"
            case "TV" | "TV_DOWNGRADED" | "TV_SAMSUNG":
                return "TVHTML5"
            case "TV_SIMPLY":
                return "TVHTML5_SIMPLY"
            case "WEB_MUSIC":
                return "WEB_REMIX"
            case other:
                return other

    @property
    def impersonate(self) -> str | None:
        if self.impersonate_target is not AUTO:
            return self.impersonate_target
        name = self.client_name.upper()
        if "IOS" in name and "VISIONOS" not in name:
            return "safari_ios"
        if "SAFARI" in name or "VISIONOS" in name or "EMBEDDED" in name:
            return "safari"
        return "chrome"

    @property
    def origin(self) -> str:
        if self.referer and "music.youtube.com" in self.referer:
            return "https://music.youtube.com"
        return "https://www.youtube.com"

    def params(self) -> dict[str, str]:
        return utils.filter(
            {
                "key": self.api_key,
                "prettyPrint": "false",
            }
        )

    def context(self) -> dict[str, Any]:
        return utils.filter(
            {
                "clientName": self.payload_name,
                "clientVersion": self.client_version,
                "deviceMake": self.device_make,
                "deviceModel": self.device_model,
                "androidSdkVersion": self.android_sdk_version,
                "osName": self.os_name,
                "osVersion": self.os_version,
                "gl": self.locale.location if self.locale is not None else "US",
                "hl": self.locale.language if self.locale is not None else "en",
                "userAgent": self.user_agent,
                "timeZone": "UTC",
                "utcOffsetMinutes": 0,
            }
        )

    def headers(self, *, visitor_data: str | None = None) -> dict[str, str]:
        return utils.filter(
            {
                "X-YouTube-Client-Name": str(self.client_id) if self.client_id is not None else None,
                "X-YouTube-Client-Version": self.client_version,
                "X-Goog-Visitor-Id": visitor_data,
                "Origin": self.origin,
                "User-Agent": self.user_agent,
                "Referer": self.referer,
                "Accept-Language": self.locale.accept_language() if self.locale is not None else None,
            }
        )


def extract_youtube_cookies(jar: CookieJar) -> dict[str, str]:
    """Return YouTube-scoped cookies from a CookieJar without flattening Google-domain cookies."""
    cookies: dict[str, str] = {}
    for cookie in jar:
        if cookie.value is None:
            continue
        domain = cookie.domain.lstrip(".").lower()
        if domain in ("youtube.com", "www.youtube.com"):
            # Prefer exact host or overwrite in iteration order
            cookies[cookie.name] = cookie.value
    return cookies


def parse_datasync_id(data_sync_id: str | None) -> tuple[str | None, str | None]:
    """Split 'delegated_session_id||user_session_id' (or 'user_session_id||')."""
    if not data_sync_id:
        return None, None
    first, sep, second = data_sync_id.partition("||")
    if not sep:
        return None, first or None
    return (first or None), (second or None)


def build_cookie_auth_headers(
    jar: CookieJar,
    *,
    origin: str = "https://www.youtube.com",
    data_sync_id: str | None = None,
    session_index: int | None = None,
) -> dict[str, str]:
    cookies = extract_youtube_cookies(jar)
    if "LOGIN_INFO" not in cookies:
        return {}

    sapisid = cookies.get("SAPISID") or cookies.get("__Secure-3PAPISID")
    p1 = cookies.get("__Secure-1PAPISID")
    p3 = cookies.get("__Secure-3PAPISID")
    if not any((sapisid, p1, p3)):
        return {}

    delegated_sid, user_sid = parse_datasync_id(data_sync_id)
    ts = str(round(time.time()))
    auths: list[str] = []

    for scheme, sid in (
        ("SAPISIDHASH", sapisid),
        ("SAPISID1PHASH", p1),
        ("SAPISID3PHASH", p3),
    ):
        if not sid:
            continue
        parts = [user_sid] if user_sid else []
        parts.extend((ts, sid, origin))
        digest = hashlib.sha1(" ".join(parts).encode()).hexdigest()
        token = f"{ts}_{digest}_u" if user_sid else f"{ts}_{digest}"
        auths.append(f"{scheme} {token}")

    headers: dict[str, str] = {
        "Authorization": " ".join(auths),
        "X-Origin": origin,
    }
    if delegated_sid:
        headers["X-Goog-PageId"] = delegated_sid
    if delegated_sid or session_index is not None:
        headers["X-Goog-AuthUser"] = str(session_index if session_index is not None else 0)
    return headers


@dataclasses.dataclass(frozen=True, slots=True)
class Config:
    base_url: str
    clients: tuple[ClientContext, ...]


@dataclasses.dataclass(slots=True)
class ResponseContext:
    @dataclasses.dataclass(slots=True)
    class Request:
        type: str | None = None
        id: str | None = None

    @dataclasses.dataclass(slots=True)
    class Client:
        name: str | None = None
        version: str | None = None

    @dataclasses.dataclass(slots=True)
    class Flags:
        logged_in: bool | None = None

    function: str | None = None
    browse_id: str | None = None
    context: str | None = None
    visitor_data: str | None = None
    client: Client = dataclasses.field(default_factory=Client)
    request: Request = dataclasses.field(default_factory=Request)
    flags: Flags = dataclasses.field(default_factory=Flags)


@dataclasses.dataclass(frozen=True, slots=True)
class ResponseFingerprint:
    request: str | None = None
    function: str | None = None
    browse_id: str | None = None
    context: str | None = None
    client: str | None = None
