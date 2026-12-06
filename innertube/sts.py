import threading
lazy import json
lazy import os
lazy import re
lazy import tempfile

from curl_cffi import requests

from .models import StsVariant

_VARIANT_PATHS: frozendict[StsVariant, str] = frozendict(
    {
        "main": "player_ias.vflset/en_US/base.js",
        "tcl": "player_ias_tcl.vflset/en_US/base.js",
    }
)


class StsResolver:
    def __init__(self, cache_file: str | None = None) -> None:
        self.cache_file = cache_file or os.path.join(tempfile.gettempdir(), "innertube_sts_cache.json")
        self._lock = threading.Lock()
        self.cache: dict[str, int] = self._load_cache()
        self._in_memory: dict[str, int] = {}

    def _load_cache(self) -> dict[str, int]:
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return {str(k): int(v) for k, v in data.items()}
            except Exception:
                pass
        return {}

    def _save_cache(self) -> None:
        try:
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump(self.cache, f)
        except Exception:
            pass

    def get_sts(
        self,
        *,
        variant: StsVariant = "main",
        impersonate: str | None = "chrome",
        proxies: dict[str, str] | None = None,
    ) -> int:
        with self._lock:
            if variant in self._in_memory:
                return self._in_memory[variant]

            resp = requests.get(
                "https://www.youtube.com/iframe_api",
                impersonate=impersonate,
                proxies=proxies,
                timeout=10.0,
            )
            resp.raise_for_status()

            hash_match = re.search(r"/s\\/player\\/([^/]+)\\/", resp.text)
            if not hash_match:
                raise RuntimeError("Could not extract player hash from iframe_api")

            player_hash = hash_match.group(1)
            cache_key = f"{player_hash}:{variant}"
            if cache_key in self.cache:
                sts = self.cache[cache_key]
                self._in_memory[variant] = sts
                return sts

            player_path = _VARIANT_PATHS[variant]
            player_url = f"https://www.youtube.com/s/player/{player_hash}/{player_path}"
            js_resp = requests.get(
                player_url,
                impersonate=impersonate,
                proxies=proxies,
                timeout=10.0,
            )
            js_resp.raise_for_status()

            sts_match = re.search(r"(?:signatureTimestamp|sts)\s*[=:]\s*(\d{5,8})", js_resp.text)
            if not sts_match:
                raise RuntimeError(f"Could not find signatureTimestamp in {player_url}")

            sts = int(sts_match.group(1))
            self.cache[cache_key] = sts
            self._save_cache()
            self._in_memory[variant] = sts
            return sts
