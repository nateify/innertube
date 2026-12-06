import copy
import urllib.parse
from http.cookiejar import CookieJar, MozillaCookieJar
from pathlib import Path
from typing import Any

from curl_cffi import requests

from . import api
from .config import config
from .enums import Endpoint
from .errors import RequestError, ResponseError
from .models import (
    ClientContext,
    build_cookie_auth_headers,
    extract_youtube_cookies,
)
from .pot import PoTokenProvider

type CookieSource = str | Path | CookieJar


def load_cookie_jar(source: CookieSource) -> CookieJar:
    if isinstance(source, CookieJar):
        return source
    jar = MozillaCookieJar()
    jar.load(str(source), ignore_discard=True, ignore_expires=True)
    return jar


class InnerTubeAdaptor:
    context: ClientContext
    pot_provider: PoTokenProvider | None
    visitor_data: str | None
    data_sync_id: str | None
    proxies: dict[str, str] | None
    cookie_jar: CookieJar | None

    def __init__(
        self,
        context: ClientContext,
        session: requests.Session | None = None,
        pot_provider: PoTokenProvider | None = None,
        *,
        cookies: CookieSource | None = None,
        visitor_data: str | None = None,
    ) -> None:
        self.context = context
        self.pot_provider = pot_provider
        self.visitor_data = visitor_data
        self.data_sync_id = None
        self.proxies = dict(session.proxies) if (session and session.proxies) else None
        self.cookie_jar = load_cookie_jar(cookies) if cookies is not None else None
        self._sessions: dict[tuple[str | None, bool], requests.Session] = {}

        if session is not None:
            key = (context.impersonate, bool(self.cookie_jar and context.supports_cookies))
            self._sessions[key] = session

        self._passed_auth_cookies = self.is_authenticated

    def __repr__(self) -> str:
        return f"{type(self).__name__}(context={self.context!r})"

    def _get_session(self, ctx: ClientContext) -> requests.Session:
        use_cookies = self.cookie_jar is not None and ctx.supports_cookies
        key = (ctx.impersonate, use_cookies)
        if key not in self._sessions:
            self._sessions[key] = requests.Session(
                impersonate=ctx.impersonate,
                proxies=self.proxies,
                cookies=self.cookie_jar if use_cookies else None,
            )
        return self._sessions[key]

    @property
    def session(self) -> requests.Session:
        return self._get_session(self.context)

    @property
    def is_authenticated(self) -> bool:
        if self.cookie_jar is None:
            return False
        # Read from the active cookied session jar if already created so Set-Cookie rotation is visible
        use_jar = self.cookie_jar
        for (_, with_cookies), sess in self._sessions.items():
            if with_cookies:
                use_jar = sess.cookies.jar
                break
        yt = extract_youtube_cookies(use_jar)
        return "LOGIN_INFO" in yt and any(k in yt for k in ("SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID"))

    def set_context(self, context: ClientContext) -> None:
        self.context = context

    def ensure_visitor_data(self) -> str | None:
        if self.visitor_data is None:
            self.dispatch(Endpoint.VISITOR_ID)
        return self.visitor_data

    def _build_headers(self, ctx: ClientContext, sess: requests.Session) -> dict[str, str]:
        headers = ctx.headers(visitor_data=self.visitor_data)
        if ctx.supports_cookies and self.is_authenticated:
            headers.update(
                build_cookie_auth_headers(
                    sess.cookies.jar,
                    origin=ctx.origin,
                    data_sync_id=self.data_sync_id,
                )
            )
        return headers

    def dispatch(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        po_token: str | None = None,
        context_override: ClientContext | None = None,
    ) -> dict[str, Any]:
        ctx = context_override or self.context
        sess = self._get_session(ctx)

        req_params = ctx.params()
        if params:
            req_params.update(params)

        payload = api.contextualise(
            ctx,
            copy.deepcopy(body) if body else {},
            visitor_data=self.visitor_data,
        )
        if po_token:
            payload.setdefault("serviceIntegrityDimensions", {})["poToken"] = po_token

        url = urllib.parse.urljoin(config.base_url, endpoint)
        headers = self._build_headers(ctx, sess)

        response = sess.request(
            "POST",
            url,
            params=req_params,
            json=payload,
            headers=headers,
            timeout=15.0,
        )

        if self._passed_auth_cookies and ctx.supports_cookies and not self.is_authenticated:
            raise ResponseError(
                "YouTube account cookies were rotated/invalidated during session; re-export cookies.txt"
            )

        if not response.ok:
            raise ResponseError(f"HTTP {response.status_code}: {response.text[:200]}")

        content_type = response.headers.get("Content-Type")
        if content_type is not None and not content_type.lower().startswith("application/json"):
            raise ResponseError(f"Expected JSON response, got {content_type!r}")

        response_data: dict[str, Any] = response.json()
        resp_ctx = response_data.get("responseContext", {})
        if new_vd := resp_ctx.get("visitorData"):
            self.visitor_data = new_vd
        if new_ds := resp_ctx.get("mainAppWebResponseContext", {}).get("datasyncId"):
            self.data_sync_id = new_ds

        if err := response_data.get("error"):
            raise RequestError(api.error(err))

        return response_data
