import dataclasses
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import mediate
from curl_cffi import requests

from . import api, utils
from .adaptor import CookieSource, InnerTubeAdaptor, load_cookie_jar
from .enums import Endpoint
from .locale import Locale
from .models import ClientContext
from .pot import PoTokenProvider
from .sentinels import AUTO, UNSET
from .sts import StsResolver

type ProxyConfig = str | dict[str, str]

_sts_resolver = StsResolver()


@dataclasses.dataclass(slots=True)
class Client:
    adaptor: InnerTubeAdaptor
    middleware: mediate.Middleware = dataclasses.field(default_factory=mediate.Middleware, repr=False, init=False)

    def __call__(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        po_token: str | None = None,
        *,
        context_override: ClientContext | None = None,
    ) -> dict[str, Any]:
        @self.middleware.bind
        def process(data: dict[str, Any], /) -> dict[str, Any]:
            return data

        response = process(
            self.adaptor.dispatch(
                endpoint,
                params=params,
                body=body,
                po_token=po_token,
                context_override=context_override,
            )
        )
        response.pop("responseContext", None)
        return response


@dataclasses.dataclass(init=False, slots=True)
class InnerTube(Client):
    def __init__(
        self,
        client_name: str = "VISIONOS",
        client_version: str | UNSET = UNSET,
        *,
        api_key: str | None | UNSET = UNSET,
        user_agent: str | None | UNSET = UNSET,
        referer: str | None | UNSET = UNSET,
        locale: Locale | None | UNSET = UNSET,
        auto: bool = True,
        proxy: ProxyConfig | None = None,
        cookies: CookieSource | None = None,
        pot_provider_url: str | None = None,
    ) -> None:
        if not client_name:
            raise ValueError("Precondition failed: Missing client name")

        overrides: dict[str, Any] = {
            k: v
            for k, v in {
                "client_version": client_version,
                "api_key": api_key,
                "user_agent": user_agent,
                "referer": referer,
                "locale": locale,
            }.items()
            if v is not UNSET
        }

        if auto and (auto_context := api.get_context(client_name)):
            context = dataclasses.replace(auto_context, **overrides)
        else:
            if client_version is UNSET:
                raise ValueError("Precondition failed: Missing client version")
            context = ClientContext(client_name=client_name, **overrides)

        proxies = {"http": proxy, "https": proxy} if isinstance(proxy, str) else proxy
        cookie_jar = load_cookie_jar(cookies) if cookies is not None else None
        session = requests.Session(
            impersonate=context.impersonate,
            proxies=proxies,
            cookies=cookie_jar if context.supports_cookies else None,
        )

        pot_provider = PoTokenProvider(base_url=pot_provider_url) if pot_provider_url else None

        super().__init__(
            adaptor=InnerTubeAdaptor(
                context=context,
                session=session,
                pot_provider=pot_provider,
                cookies=cookie_jar,
            )
        )

    def _call_player(
        self,
        video_id: str,
        *,
        ctx: ClientContext,
        params: str | None = None,
        signature_timestamp: int | None | AUTO = AUTO,
        po_token: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "videoId": video_id,
            "contentCheckOk": True,
            "racyCheckOk": True,
        }
        if params is not None:
            body["params"] = params

        sts: int | None
        if signature_timestamp is not AUTO:
            sts = signature_timestamp
        elif ctx.require_js_player:
            sts = _sts_resolver.get_sts(
                variant=ctx.sts_variant,
                impersonate=ctx.impersonate,
                proxies=self.adaptor.proxies,
            )
        else:
            sts = None

        content_playback_context: dict[str, Any] = {"html5Preference": "HTML5_PREF_WANTS"}
        if sts is not None:
            content_playback_context["signatureTimestamp"] = sts

        body["playbackContext"] = {"contentPlaybackContext": content_playback_context}
        override = ctx if ctx is not self.adaptor.context else None
        return self(Endpoint.PLAYER, body=body, po_token=po_token, context_override=override)

    def player(
        self,
        video_id: str,
        *,
        params: str | None = None,
        signature_timestamp: int | None | AUTO = AUTO,
        allow_fallbacks: bool = True,
    ) -> dict[str, Any]:
        ctx = self.adaptor.context
        response = self._call_player(
            video_id,
            ctx=ctx,
            params=params,
            signature_timestamp=signature_timestamp,
        )
        if not allow_fallbacks:
            return response

        playability = response.get("playabilityStatus", {})
        status = playability.get("status", "")
        reason = playability.get("reason", "").lower()

        # VISIONOS -> IOS_PRODUCER fallback
        if ctx.client_name.upper() == "VISIONOS" and status in ("UNPLAYABLE", "ERROR"):
            if ios_producer := api.get_context("IOS_PRODUCER"):
                fallback = self._call_player(
                    video_id,
                    ctx=dataclasses.replace(ios_producer, locale=ctx.locale),
                    params=params,
                    signature_timestamp=None,
                )
                if fallback.get("playabilityStatus", {}).get("status") == "OK":
                    return fallback

        # Optional PO token retry for IP bot check
        is_bot_check = status == "LOGIN_REQUIRED" and (
            "not a bot" in reason or ("confirm" in reason and "age" not in reason)
        )
        if is_bot_check and self.adaptor.pot_provider is not None:
            self.adaptor.ensure_visitor_data()
            mock_ctx = {"client": ctx.context()}
            if self.adaptor.visitor_data:
                mock_ctx["client"]["visitorData"] = self.adaptor.visitor_data
            proxy_url = (self.adaptor.proxies or {}).get("https") or (self.adaptor.proxies or {}).get("http")
            try:
                po_token = self.adaptor.pot_provider.get_po_token(
                    content_binding=video_id,
                    innertube_context=mock_ctx,
                    proxy=proxy_url,
                )
                return self._call_player(
                    video_id,
                    ctx=ctx,
                    params=params,
                    signature_timestamp=signature_timestamp,
                    po_token=po_token,
                )
            except Exception:
                pass

        # Age gate -> pure-Innertube cookie-authenticated clients (WEB / TV_SAMSUNG / WEB_CREATOR)
        is_age_gated = (
            bool(playability.get("desktopLegacyAgeGateReason"))
            or "confirm your age" in reason
            or "age-restricted" in reason
            or status in ("AGE_CHECK_REQUIRED", "AGE_VERIFICATION_REQUIRED")
        )
        if is_age_gated and self.adaptor.is_authenticated:
            for client_id in ("WEB", "TV_SAMSUNG", "WEB_CREATOR"):
                if ctx.client_name.upper() == client_id:
                    continue
                if alt_ctx := api.get_context(client_id):
                    alt_resp = self._call_player(
                        video_id,
                        ctx=dataclasses.replace(alt_ctx, locale=ctx.locale),
                        params=params,
                        signature_timestamp=AUTO,
                    )
                    if alt_resp.get("playabilityStatus", {}).get("status") == "OK":
                        return alt_resp

        return response

    def next(
        self,
        video_id: str | None = None,
        playlist_id: str | None = None,
        *,
        params: str | None = None,
        index: int | None = None,
        continuation: str | None = None,
        context_override: ClientContext | None = None,
    ) -> dict[str, Any]:
        return self(
            Endpoint.NEXT,
            body=utils.filter(
                dict(
                    params=params,
                    playlistId=playlist_id,
                    videoId=video_id,
                    playlistIndex=index,
                    continuation=continuation,
                )
            ),
            context_override=context_override,
        )

    def video_metadata(self, video_id: str) -> dict[str, Any]:
        web_ctx = api.get_context("WEB")
        next_override = (
            dataclasses.replace(web_ctx, locale=self.adaptor.context.locale)
            if web_ctx and self.adaptor.context.client_name.upper() != "WEB"
            else None
        )
        next_body = {"videoId": video_id, "contentCheckOk": True, "racyCheckOk": True}

        # On first authenticated call, run /next first so responseContext populates datasyncId (Brand Accounts)
        if self.adaptor.is_authenticated and self.adaptor.data_sync_id is None:
            next_data = self(Endpoint.NEXT, body=next_body, context_override=next_override)
            player_data = self.player(video_id)
            return {"player": player_data, "next": next_data}

        with ThreadPoolExecutor(max_workers=2) as pool:
            player_future = pool.submit(self.player, video_id)
            next_future = pool.submit(self, Endpoint.NEXT, body=next_body, context_override=next_override)
            return {"player": player_future.result(), "next": next_future.result()}
