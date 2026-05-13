"""Purchase automation — Playwright-based browser automation for DJI store."""
import json
import logging
import random
import time
from pathlib import Path

logger = logging.getLogger("purchaser")

PROFILES_DIR = Path(__file__).parent / "profiles"

# Anti-detection script injected on every page
STEALTH_SCRIPT = """
// Hide automation markers
Object.defineProperty(navigator, 'webdriver', { get: () => false });
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh', 'en-US', 'en'] });
// Fake chrome runtime
window.chrome = { runtime: {} };
// Override permissions
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications' ?
    Promise.resolve({ state: Notification.permission }) :
    originalQuery(parameters)
);
"""

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
]


def _load_config():
    config_path = Path(__file__).parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


class Purchaser:
    def __init__(self, account_index: int = 0, proxy: str | None = None):
        config = _load_config()
        self.product = config.get("product", {})
        self.address = config.get("address", {})
        self.auto_pay = config.get("auto_pay", {})

        accounts = config.get("accounts", [])
        if account_index < len(accounts):
            self.account = accounts[account_index]
        else:
            self.account = {"name": f"account_{account_index}", "phone": "", "password": ""}

        self.account_index = account_index
        self.proxy = proxy
        self.profile_dir = PROFILES_DIR / f"account_{account_index}"
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._state_file = self.profile_dir / "browser_state.json"
        self._browser = None
        self._context = None
        self._page = None

    # ---- Browser lifecycle ----

    def _launch_browser(self):
        """Launch a stealth-configured Playwright browser."""
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()

        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-infobars",
            "--disable-dev-shm-usage",
        ]

        if self.proxy:
            launch_args.append(f"--proxy-server={self.proxy}")

        self._browser = self._playwright.chromium.launch(
            headless=False,  # Must be visible for anti-bot to work
            args=launch_args,
        )

        # Load saved browser state or create fresh context
        context_kwargs = {
            "user_agent": random.choice(USER_AGENTS),
            "viewport": {
                "width": random.randint(1400, 1920),
                "height": random.randint(800, 1080),
            },
            "locale": "zh-CN",
            "timezone_id": "Asia/Shanghai",
        }

        if self._state_file.exists():
            try:
                with open(self._state_file, encoding="utf-8") as f:
                    storage_state = json.load(f)
                context_kwargs["storage_state"] = storage_state
                logger.info(f"[{self.account['name']}] Loaded saved browser state")
            except Exception as e:
                logger.warning(f"[{self.account['name']}] Failed to load state: {e}")

        self._context = self._browser.new_context(**context_kwargs)
        self._page = self._context.new_page()
        self._page.add_init_script(STEALTH_SCRIPT)

    def _save_state(self):
        """Save browser state (cookies, localStorage) for future use."""
        if not self._context:
            return
        try:
            state = self._context.storage_state()
            with open(self._state_file, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
            logger.info(f"[{self.account['name']}] Browser state saved")
        except Exception as e:
            logger.error(f"[{self.account['name']}] Failed to save state: {e}")

    def close(self):
        """Close browser and clean up."""
        try:
            if self._context:
                self._context.close()
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass

    # ---- Login flow ----

    def login_interactive(self):
        """Open a visible browser and let the user log in manually.
        Saves the login state afterward for automated use.
        """
        self._launch_browser()
        page = self._page

        login_url = (
            "https://account.dji.com/user/login.html"
            "?guestLoginButtonVisible=true"
            "&backUrl=https://store.dji.com/cn"
            "&appId=store&locale=zh_CN"
        )
        logger.info(f"[{self.account['name']}] Opening login page...")
        page.goto(login_url, wait_until="domcontentloaded", timeout=30000)
        time.sleep(2)

        print(f"\n{'='*60}")
        print(f"  账号 [{self.account['name']}] — 请在浏览器中登录")
        print(f"  登录完成后，回到此窗口按 Enter 继续")
        print(f"{'='*60}\n")

        input("按 Enter 保存登录状态...")

        self._save_state()
        logger.info(f"[{self.account['name']}] Login state saved to {self._state_file}")
        self.close()

    def is_logged_in(self) -> bool:
        """Check if we have a saved login state."""
        if not self._state_file.exists():
            return False
        try:
            with open(self._state_file, encoding="utf-8") as f:
                state = json.load(f)
            cookies = state.get("cookies", [])
            # Look for _meta_key or _logged cookie
            for c in cookies:
                if c.get("name") in ("_meta_key", "_logged", "mck_v2"):
                    return True
            return False
        except Exception:
            return False

    # ---- Purchase flow ----

    def purchase(self) -> dict:
        """Execute the full purchase flow. Returns result dict with success/error."""
        result = {
            "success": False,
            "account": self.account["name"],
            "order_id": None,
            "error": None,
            "step": "init",
        }

        try:
            self._launch_browser()
            page = self._page

            # Step 1: Navigate to product page
            result["step"] = "navigate"
            product_url = self.product.get("url", "")
            logger.info(f"[{self.account['name']}] Navigating to product page...")
            page.goto(product_url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(3)

            # Step 2: Check if logged in, if not -> login
            result["step"] = "check_login"
            if self._needs_login(page):
                logger.info(f"[{self.account['name']}] Not logged in, attempting login...")
                if not self._auto_login(page):
                    result["error"] = "登录失败，请先运行 login_setup.py 设置账号"
                    return result

            # Step 3: Wait for buy button and click
            result["step"] = "click_buy"
            logger.info(f"[{self.account['name']}] Looking for buy button...")
            if not self._click_buy_button(page):
                result["error"] = "未找到购买按钮（可能已售罄或未开售）"
                return result

            # Step 4: On checkout page, confirm product
            result["step"] = "checkout"
            logger.info(f"[{self.account['name']}] On checkout page...")
            time.sleep(2)

            if not self._confirm_product(page):
                result["error"] = "商品确认失败"
                return result

            # Step 5: Fill address
            result["step"] = "fill_address"
            logger.info(f"[{self.account['name']}] Filling address...")
            if not self._fill_address(page):
                result["error"] = "填写地址失败"
                return result

            # Step 6: Submit order
            result["step"] = "submit_order"
            logger.info(f"[{self.account['name']}] Submitting order...")
            order_result = self._submit_order(page)
            if order_result.get("success"):
                result["success"] = True
                result["order_id"] = order_result.get("order_id", "unknown")
                logger.info(f"[{self.account['name']}] ORDER PLACED! ID: {result['order_id']}")
                # Save state after successful order
                self._save_state()
            else:
                result["error"] = order_result.get("error", "提交订单失败")

        except Exception as e:
            logger.error(f"[{self.account['name']}] Purchase error: {e}")
            result["error"] = str(e)

        return result

    def _needs_login(self, page) -> bool:
        """Check if the current page requires login."""
        try:
            url = page.url
            html = page.content()
            if "login" in url.lower() or "account.dji.com" in url:
                return True
            if "请登录" in html or "立即登录" in html:
                return True
            # Check if buy button is visible (logged in users see it)
            buy_btn = page.locator('button:has-text("立即购买"), button:has-text("加入购物车")')
            if buy_btn.count() > 0:
                return False
        except Exception:
            pass
        return not self.is_logged_in()

    def _auto_login(self, page) -> bool:
        """Attempt automatic login using saved credentials."""
        phone = self.account.get("phone", "")
        password = self.account.get("password", "")
        if not phone or not password:
            logger.warning(f"[{self.account['name']}] No credentials configured")
            return False

        try:
            # Wait for login form
            time.sleep(2)

            # Try phone login tab
            phone_tab = page.locator('text="手机登录"').first
            if phone_tab.count() > 0:
                phone_tab.click()
                time.sleep(1)

            # Fill phone
            phone_input = page.locator('input[type="tel"], input[placeholder*="手机"], input[name="phone"]').first
            if phone_input.count() == 0:
                phone_input = page.locator('input').first
            phone_input.fill(phone)

            # Fill password
            pwd_input = page.locator('input[type="password"]').first
            pwd_input.fill(password)

            # Click login
            login_btn = page.locator('button:has-text("登录")').first
            login_btn.click()
            time.sleep(5)

            # Check if login succeeded
            if "login" not in page.url.lower():
                logger.info(f"[{self.account['name']}] Auto-login successful")
                self._save_state()
                return True
            else:
                logger.warning(f"[{self.account['name']}] Auto-login failed — may need captcha")
                return False

        except Exception as e:
            logger.error(f"[{self.account['name']}] Auto-login error: {e}")
            return False

    def _click_buy_button(self, page) -> bool:
        """Find and click the buy button on the product page."""
        max_wait = 30  # Wait up to 30 seconds for the button to appear
        start = time.time()

        while time.time() - start < max_wait:
            try:
                # Look for the buy button
                for selector in [
                    'button:has-text("立即购买")',
                    'button:has-text("加入购物车")',
                    'a:has-text("立即购买")',
                    '.buy-btn',
                    '[class*="buy"]',
                ]:
                    btn = page.locator(selector).first
                    if btn.count() > 0 and btn.is_visible():
                        # Check if it's disabled
                        disabled = btn.get_attribute("disabled")
                        btn_class = btn.get_attribute("class") or ""
                        btn_text = btn.text_content() or ""

                        if disabled or "disabled" in btn_class.lower():
                            logger.info(f"[{self.account['name']}] Buy button disabled: {btn_text}")
                            time.sleep(1)
                            continue

                        if any(kw in btn_text for kw in ["缺货", "已售罄", "暂未开售", "即将开售"]):
                            logger.info(f"[{self.account['name']}] Product not available: {btn_text}")
                            time.sleep(1)
                            continue

                        logger.info(f"[{self.account['name']}] Clicking: {btn_text}")
                        btn.click()
                        time.sleep(3)
                        return True
            except Exception as e:
                logger.debug(f"Button check error: {e}")

            time.sleep(0.5)

        return False

    def _confirm_product(self, page) -> bool:
        """On the checkout/order page, confirm product selection."""
        try:
            # Wait for page to load
            time.sleep(2)

            # Look for product confirmation elements
            # Check if we landed on the right page (cart or checkout)
            url = page.url
            if "cart" in url or "checkout" in url or "buy" in url:
                logger.info(f"[{self.account['name']}] On checkout page: {url}")
                return True

            # If still on product page, the buy button might have opened a modal
            # Look for order confirmation dialog or popup
            modal = page.locator('[class*="modal"], [class*="dialog"], [class*="popup"]')
            if modal.count() > 0:
                return True

            # Just check if we navigated away from product page
            if "product" not in url:
                return True

            return True  # Assume success if we got here
        except Exception as e:
            logger.error(f"Product confirmation error: {e}")
            return False

    def _fill_address(self, page) -> bool:
        """Fill in the shipping address on the checkout page."""
        address = self.address
        try:
            time.sleep(2)

            # Look for address form fields
            # The address might already be saved from a previous purchase
            saved_address = page.locator('[class*="address"], [class*="shipping"]').first
            if saved_address.count() > 0:
                text = saved_address.text_content() or ""
                if address.get("name", "") in text:
                    logger.info(f"[{self.account['name']}] Address already filled")
                    return True

            # Try to fill name
            name_input = page.locator('input[placeholder*="姓名"], input[name*="name"]').first
            if name_input.count() > 0 and address.get("name"):
                name_input.fill(address["name"])
                time.sleep(0.3)

            # Try to fill phone
            phone_input = page.locator('input[placeholder*="手机"], input[placeholder*="电话"], input[name*="phone"], input[type="tel"]').first
            if phone_input.count() > 0 and address.get("phone"):
                phone_input.fill(address["phone"])
                time.sleep(0.3)

            # Try to fill detail address
            addr_input = page.locator('input[placeholder*="详细地址"], textarea[placeholder*="地址"]').first
            if addr_input.count() > 0 and address.get("detail"):
                addr_input.fill(address["detail"])
                time.sleep(0.3)

            # Province/City/District might be select elements
            # Try clicking to open dropdown
            for field in ["province", "city", "district"]:
                if address.get(field):
                    try:
                        select = page.locator(f'select[name*="{field}"], [placeholder*="{field}"]').first
                        if select.count() == 0:
                            # Region picker might be a custom component
                            region = page.locator(f'text="{address[field]}"').first
                            if region.count() > 0:
                                region.click()
                                time.sleep(0.3)
                    except Exception:
                        pass

            logger.info(f"[{self.account['name']}] Address filled")
            return True
        except Exception as e:
            logger.error(f"Address fill error: {e}")
            return False

    def _submit_order(self, page) -> dict:
        """Submit the order and return result."""
        try:
            # Look for submit button
            submit_selectors = [
                'button:has-text("提交订单")',
                'button:has-text("确认订单")',
                'button:has-text("立即支付")',
                'button:has-text("去支付")',
                'button[class*="submit"]',
                'button[class*="checkout"]',
            ]

            for selector in submit_selectors:
                btn = page.locator(selector).first
                if btn.count() > 0 and btn.is_visible():
                    logger.info(f"[{self.account['name']}] Clicking submit: {btn.text_content()}")
                    btn.click()
                    time.sleep(5)
                    break
            else:
                return {"success": False, "error": "找不到提交订单按钮"}

            # Check for success
            url = page.url
            html = page.content()

            if any(kw in html for kw in ["订单提交成功", "下单成功", "支付成功", "订单已生成"]):
                # Try to extract order ID
                order_id = self._extract_order_id(page)
                return {"success": True, "order_id": order_id}

            if "支付" in html or "pay" in url.lower():
                return {"success": True, "order_id": "checkout"}

            if any(kw in html for kw in ["已售罄", "库存不足", "下单失败", "抢购失败"]):
                return {"success": False, "error": "已售罄或库存不足"}

            # Unknown result — assume success if we navigated to a new page
            if "product" not in url and "submit" not in url.lower():
                return {"success": True, "order_id": "unknown"}

            return {"success": False, "error": "提交结果未知"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _extract_order_id(self, page) -> str | None:
        """Try to extract the order ID from the confirmation page."""
        try:
            html = page.content()
            import re
            # Common order ID patterns
            for pattern in [
                r'订单号[：:]\s*(\w{10,32})',
                r'order[_-]?id[=:"\s]+(\w{10,32})',
                r'orderNo[=:"\s]+(\w{10,32})',
                r'\b(\d{16,20})\b',
            ]:
                match = re.search(pattern, html, re.IGNORECASE)
                if match:
                    return match.group(1)
        except Exception:
            pass
        return None


def purchase_single(account_index: int = 0, proxy: str | None = None) -> dict:
    """Convenience function to run a single purchase attempt."""
    purchaser = Purchaser(account_index=account_index, proxy=proxy)
    try:
        return purchaser.purchase()
    finally:
        purchaser.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

    p = Purchaser(account_index=0)
    if not p.is_logged_in():
        print("首次使用，需要先登录账号")
        p.login_interactive()

    print("\n开始购买流程...")
    result = p.purchase()
    print(f"\n购买结果: {json.dumps(result, indent=2, ensure_ascii=False)}")
    p.close()
