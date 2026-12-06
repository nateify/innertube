from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Adaptor(Protocol):
    def dispatch(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        po_token: str | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError
