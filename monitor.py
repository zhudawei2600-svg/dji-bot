"""Inventory monitor — polls the DJI variants/status API to detect stock changes."""
import json
import logging
import time
import urllib.request
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("monitor")

API_URL = "https://dofs-api-cn.dji.com/variants/status"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"


def _load_config():
    config_path = Path(__file__).parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


class StockMonitor:
    def __init__(self):
        config = _load_config()
        product = config.get("product", {})
        schedule = config.get("schedule", {})
        self.ean = product.get("ean", "")
        self.vid = product.get("vid", "")
        self.product_name = product.get("name", "Unknown")
        self.poll_interval = schedule.get("poll_interval_seconds", 3)
        self._previous_code: str | None = None
        self._on_stock_callback = None

    def check_stock(self) -> dict:
        """Check current stock status for the configured EAN.

        Returns dict with keys: ean, code, text, onSaleCode, onSaleText, success
        """
        url = f"{API_URL}?country=cn&language=zh-CN&eans={self.ean}&platform=pc"

        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Referer": "https://store.dji.com/cn/",
            })
            resp = urllib.request.urlopen(req, timeout=10)
            data = json.loads(resp.read())

            if data.get("success") and data.get("data"):
                item = data["data"][0]
                return {
                    "ean": item.get("ean", ""),
                    "code": item.get("code", ""),
                    "text": item.get("text", ""),
                    "onSaleCode": item.get("onSaleCode", ""),
                    "onSaleText": item.get("onSaleText", ""),
                    "success": True,
                }
            else:
                return {"ean": self.ean, "code": "error", "text": "API error", "onSaleCode": "", "onSaleText": "", "success": False}
        except Exception as e:
            logger.error(f"Stock check failed: {e}")
            return {"ean": self.ean, "code": "error", "text": str(e), "onSaleCode": "", "onSaleText": "", "success": False}

    def is_available(self) -> bool:
        """Check if product is currently available for purchase."""
        status = self.check_stock()
        code = status.get("code", "")
        # Codes that indicate availability
        available_codes = ["in_stock", "on_sale", "available"]
        # Codes that indicate sold out / not yet on sale
        unavailable_codes = ["out_of_stock", "sold_out", "off_sale"]
        if code in available_codes:
            return True
        if code in unavailable_codes:
            return False
        # Unknown code — log and treat as unavailable
        logger.warning(f"Unknown stock code: {code} ({status.get('text', '')})")
        return False

    def set_on_stock_callback(self, callback):
        """Set callback function to call when stock becomes available."""
        self._on_stock_callback = callback

    def run_until_stock(self, start_time: datetime | None = None):
        """Poll continuously until stock is detected, then call callback.

        Args:
            start_time: If set, don't start polling until this time.
        """
        if start_time:
            now = datetime.now()
            if now < start_time:
                wait_seconds = (start_time - now).total_seconds()
                logger.info(f"Waiting until {start_time.strftime('%H:%M:%S')} ({int(wait_seconds)}s)")
                if wait_seconds > 0:
                    time.sleep(wait_seconds)

        logger.info(f"Starting stock monitor for {self.product_name} (EAN: {self.ean})")
        logger.info(f"Poll interval: {self.poll_interval}s")

        check_count = 0
        while True:
            check_count += 1
            status = self.check_stock()
            current_code = status.get("code", "unknown")
            now = datetime.now().strftime("%H:%M:%S")

            if self._previous_code != current_code:
                logger.info(f"[{now}] Stock status: {current_code} — {status.get('text', '')} (check #{check_count})")
                self._previous_code = current_code

            # Print periodic update every 20 checks
            if check_count % 20 == 0:
                logger.info(f"[{now}] Still monitoring... status={current_code} (check #{check_count})")

            if self.is_available():
                logger.info(f"STOCK AVAILABLE at {now}! Status: {current_code}")
                if self._on_stock_callback:
                    self._on_stock_callback(status)
                return status

            # Random jitter to avoid detection
            import random
            jitter = random.uniform(0, 1.0)
            time.sleep(self.poll_interval + jitter)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
    monitor = StockMonitor()
    status = monitor.check_stock()
    print(f"Current stock status: {json.dumps(status, indent=2, ensure_ascii=False)}")
    print(f"Available: {monitor.is_available()}")
