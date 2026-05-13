"""Proxy pool manager — validates and rotates proxy IPs."""
import json
import logging
import random
import threading
import time
import urllib.request
from pathlib import Path

logger = logging.getLogger("proxy_manager")

# Free proxy sources (for reference, free proxies are unreliable)
FREE_PROXY_SOURCES = [
    "https://api.proxyscrape.com/v3/free-proxy-list?protocols=http&limit=50",
    "https://proxylist.geonode.com/api/proxy-list?limit=50&page=1&sort_by=lastChecked&sort_type=desc&protocols=http",
]

TEST_URL = "https://store.dji.com/cn"
TEST_TIMEOUT = 8


class ProxyManager:
    def __init__(self):
        config_path = Path(__file__).parent / "config.json"
        with open(config_path, encoding="utf-8") as f:
            cfg = json.load(f)
        proxy_cfg = cfg.get("proxy", {})
        self.enabled = proxy_cfg.get("enabled", False)
        self._proxies: list[str] = proxy_cfg.get("proxy_list", [])
        self._valid_proxies: list[str] = []
        self._lock = threading.Lock()

    def validate_all(self) -> list[str]:
        """Validate all configured proxies, return list of working ones."""
        if not self.enabled or not self._proxies:
            return []

        valid = []
        for proxy in self._proxies:
            if self._test_proxy(proxy):
                valid.append(proxy)
                logger.info(f"Proxy OK: {proxy[:50]}...")

        with self._lock:
            self._valid_proxies = valid

        logger.info(f"Valid proxies: {len(valid)}/{len(self._proxies)}")
        return valid

    def get_proxy(self, account_index: int) -> str | None:
        """Get a proxy for a specific account. Returns None if no valid proxy available."""
        if not self.enabled:
            return None

        with self._lock:
            if not self._valid_proxies:
                # Re-validate
                self.validate_all()
            if not self._valid_proxies:
                return None
            # Assign consistently by account index
            idx = account_index % len(self._valid_proxies)
            return self._valid_proxies[idx]

    def get_random_proxy(self) -> str | None:
        """Get a random valid proxy."""
        if not self.enabled:
            return None
        with self._lock:
            if not self._valid_proxies:
                return None
            return random.choice(self._valid_proxies)

    @staticmethod
    def _test_proxy(proxy: str) -> bool:
        """Test if a proxy is working."""
        try:
            proxy_handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            opener = urllib.request.build_opener(proxy_handler)
            req = urllib.request.Request(TEST_URL)
            resp = opener.open(req, timeout=TEST_TIMEOUT)
            return resp.status == 200
        except Exception:
            return False

    def fetch_free_proxies(self) -> list[str]:
        """Fetch proxies from free sources. Use with caution — free proxies are unreliable."""
        proxies = []
        for source in FREE_PROXY_SOURCES:
            try:
                req = urllib.request.Request(
                    source,
                    headers={"User-Agent": "Mozilla/5.0"}
                )
                resp = urllib.request.urlopen(req, timeout=15)
                data = json.loads(resp.read())

                if "proxylist" in source:
                    # GeoNode format
                    for item in data.get("data", []):
                        ip = item.get("ip")
                        port = item.get("port")
                        proto = item.get("protocols", ["http"])[0]
                        if ip and port:
                            proxies.append(f"{proto}://{ip}:{port}")
                else:
                    # ProxyScrape format
                    for item in data.get("proxies", []):
                        ip = item.get("ip")
                        port = item.get("port")
                        proto = item.get("protocol", "http")
                        if ip and port:
                            proxies.append(f"{proto}://{ip}:{port}")
            except Exception as e:
                logger.warning(f"Failed to fetch from {source}: {e}")

        logger.info(f"Fetched {len(proxies)} proxies from free sources")
        return proxies


if __name__ == "__main__":
    pm = ProxyManager()
    print(f"Proxy enabled: {pm.enabled}")
    print(f"Configured proxies: {len(pm._proxies)}")
    if pm._proxies:
        valid = pm.validate_all()
        print(f"Valid: {len(valid)}")
