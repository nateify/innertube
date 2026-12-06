import re
from typing import Any

from . import models
from .config import config
from .models import ClientContext, ResponseContext

type JsonDict = dict[str, Any]


def get_context(client_name: str, /) -> ClientContext | None:
    target = client_name.upper()
    for context in config.clients:
        if context.client_name.upper() == target:
            return context
    return None


def fingerprint(data: JsonDict, /) -> models.ResponseFingerprint | None:
    response_context = get_response_context(data)
    if response_context is None:
        return None

    return models.ResponseFingerprint(
        request=response_context.request.type or None,
        function=response_context.function or None,
        browse_id=response_context.browse_id or None,
        context=response_context.context or None,
        client=response_context.client.name or None,
    )


def get_response_context(data: JsonDict, /) -> ResponseContext | None:
    response_context: JsonDict | None = data.get("responseContext")
    if response_context is None:
        return None

    services: dict[str, dict[str, str]] = {}
    for tracker in response_context.get("serviceTrackingParams", ()):
        for param in tracker.get("params", ()):
            services.setdefault(tracker["service"], {})[param["key"]] = param["value"]

    request_type: str | None = None
    request_id: str | None = None
    for key, value in services.get("CSI", {}).items():
        if match := re.match(r"Get(.+)_rid", key):
            request_type = match.group(1)
            request_id = value

    logged_in_raw = services.get("GFEEDBACK", {}).get("logged_in")
    return ResponseContext(
        function=services.get("CSI", {}).get("yt_fn"),
        browse_id=services.get("GFEEDBACK", {}).get("browse_id"),
        context=services.get("GFEEDBACK", {}).get("context"),
        visitor_data=response_context.get("visitorData"),
        request=ResponseContext.Request(type=request_type, id=request_id),
        client=ResponseContext.Client(
            name=services.get("CSI", {}).get("c"),
            version=services.get("CSI", {}).get("cver"),
        ),
        flags=ResponseContext.Flags(
            logged_in=bool(int(logged_in_raw)) if logged_in_raw is not None else None,
        ),
    )


def error(err: JsonDict, /) -> models.Error:
    return models.Error(code=err["code"], message=err["message"], reason=err["status"])


def contextualise(
    client_context: ClientContext,
    data: JsonDict,
    visitor_data: str | None = None,
) -> JsonDict:
    context_client = client_context.context()
    if visitor_data is not None:
        context_client["visitorData"] = visitor_data

    ctx = data.setdefault("context", {})
    ctx.setdefault("client", {}).update(context_client)

    if "EMBEDDED" in client_context.payload_name.upper():
        # Preserve any existing thirdParty keys (e.g. embeddedPlayerContext)
        ctx.setdefault("thirdParty", {}).setdefault("embedUrl", client_context.referer)

    return data
