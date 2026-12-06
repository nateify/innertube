from typing import Any

from curl_cffi.requests import Session


class PoTokenError(RuntimeError):
    pass


class PoTokenProvider:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:4416",
        session: Session | None = None,
    ) -> None:
        if not base_url.startswith(("http://", "https://")):
            base_url = f"http://{base_url}"
        self.base_url = base_url.rstrip("/")
        self.session = session or Session()

    def ping(self, *, timeout: float = 2.0) -> bool:
        try:
            resp = self.session.get(f"{self.base_url}/ping", timeout=timeout)
            return resp.ok
        except Exception:
            return False

    def get_po_token(
        self,
        content_binding: str,
        innertube_context: dict[str, Any] | None = None,
        *,
        proxy: str | None = None,
        bypass_cache: bool = False,
        timeout: float = 20.0,
    ) -> str:
        payload: dict[str, Any] = {
            "content_binding": content_binding,
            "bypass_cache": bypass_cache,
        }
        if innertube_context is not None:
            payload["innertube_context"] = innertube_context
        if proxy is not None:
            payload["proxy"] = proxy

        response = self.session.post(
            f"{self.base_url}/get_pot",
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()

        data = response.json()
        if "error" in data:
            raise PoTokenError(f"PoTokenProvider error: {data["error"]}")

        po_token = data.get("poToken")
        if not isinstance(po_token, str) or not po_token:
            raise PoTokenError("PoTokenProvider did not return a poToken")

        return po_token
