"""Auto-payment module — optionally completes payment after order is placed.

Supports: Alipay, WeChat Pay, credit/debit card.
The auto_pay.enabled flag in config.json controls whether this runs.
"""
import json
import logging
import time
from pathlib import Path

logger = logging.getLogger("payment")


def _load_config():
    config_path = Path(__file__).parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


def auto_pay(page, order_result: dict) -> dict:
    """Attempt to pay for an order automatically.

    Args:
        page: Playwright page object (already on order success/payment page).
        order_result: Order result dict from purchaser.

    Returns:
        dict with success, message, method used.
    """
    config = _load_config()
    auto_pay_config = config.get("auto_pay", {})
    if not auto_pay_config.get("enabled", False):
        return {"success": False, "message": "自动付款未启用"}

    method = auto_pay_config.get("method", "alipay")
    password = auto_pay_config.get("password", "")

    logger.info(f"自动付款已启用，支付方式: {method}")

    try:
        time.sleep(2)  # Wait for page to stabilize

        if method == "alipay":
            return _pay_alipay(page, password)
        elif method == "wechat":
            return _pay_wechat(page, password)
        elif method == "card":
            return _pay_card(page, auto_pay_config)
        else:
            return {"success": False, "message": f"不支持的支付方式: {method}"}

    except Exception as e:
        logger.error(f"自动付款失败: {e}")
        return {"success": False, "message": str(e)}


def _pay_alipay(page, password: str) -> dict:
    """Handle Alipay payment flow."""
    try:
        # Step 1: Select Alipay as payment method
        alipay_radio = page.locator('text="支付宝", [value="alipay"], [class*="alipay"]').first
        if alipay_radio.count() > 0:
            alipay_radio.click()
            time.sleep(1)

        # Step 2: Click pay button
        pay_btn = page.locator(
            'button:has-text("去支付"), button:has-text("确认支付"), '
            'button:has-text("立即支付"), button:has-text("付款")'
        ).first
        if pay_btn.count() > 0:
            pay_btn.click()
            time.sleep(3)

        # Step 3: Check if we're on the Alipay payment page
        url = page.url

        # If redirected to Alipay
        if "alipay" in url.lower() or "支付宝" in page.content():
            logger.info("已跳转到支付宝支付页面")
            if password:
                return _handle_alipay_password(page, password)
            else:
                return {"success": False, "message": "未配置支付宝密码，请手动支付"}

        # If DJI handled payment internally
        if any(kw in page.content() for kw in ["支付成功", "付款成功", "订单已支付"]):
            return {"success": True, "message": "支付成功（内部处理）"}

        return {"success": False, "message": "支付页面跳转异常，请手动支付"}

    except Exception as e:
        return {"success": False, "message": f"支付宝支付异常: {e}"}


def _handle_alipay_password(page, password: str) -> dict:
    """Handle Alipay password input page."""
    try:
        # Alipay may show a password input (6-digit PIN)
        time.sleep(3)

        # Look for password input
        pwd_input = page.locator('input[type="password"], input[placeholder*="密码"]').first
        if pwd_input.count() > 0:
            pwd_input.fill(password)
            time.sleep(0.5)

            # Click confirm
            confirm_btn = page.locator('button:has-text("确定"), button:has-text("确认"), button:has-text("支付")').first
            if confirm_btn.count() > 0:
                confirm_btn.click()
                time.sleep(5)

        # Check result
        if any(kw in page.content() for kw in ["支付成功", "付款成功"]):
            return {"success": True, "message": "支付宝支付成功"}
        else:
            return {"success": False, "message": "支付宝密码验证失败或需要短信验证"}

    except Exception as e:
        return {"success": False, "message": f"支付宝密码输入异常: {e}"}


def _pay_wechat(page, password: str) -> dict:
    """Handle WeChat Pay payment flow."""
    try:
        # Select WeChat Pay
        wechat_radio = page.locator('text="微信支付", [value="wechat"], [class*="wechat"]').first
        if wechat_radio.count() > 0:
            wechat_radio.click()
            time.sleep(1)

        # Click pay
        pay_btn = page.locator(
            'button:has-text("去支付"), button:has-text("确认支付"), button:has-text("立即支付")'
        ).first
        if pay_btn.count() > 0:
            pay_btn.click()
            time.sleep(3)

        # WeChat Pay usually shows a QR code — can't auto-scan
        # But if user has WeChat on the same machine, we might try to trigger it
        if "weixin" in page.url.lower() or "payapp" in page.url.lower():
            logger.info("已跳转到微信支付页面（需扫码）")
            return {"success": False, "message": "微信支付需要扫码，请手动支付"}

        return {"success": False, "message": "微信支付需要手动操作"}

    except Exception as e:
        return {"success": False, "message": f"微信支付异常: {e}"}


def _pay_card(page, config: dict) -> dict:
    """Handle credit/debit card payment."""
    try:
        # Select card payment
        card_radio = page.locator(
            'text="银行卡", text="信用卡", text="借记卡", [value="card"], [class*="card"]'
        ).first
        if card_radio.count() > 0:
            card_radio.click()
            time.sleep(1)

        # Fill card details
        card_number = config.get("card_number", "")
        card_expiry = config.get("card_expiry", "")
        card_cvv = config.get("card_cvv", "")

        if card_number:
            card_input = page.locator('input[placeholder*="卡号"], input[name*="card"]').first
            if card_input.count() > 0:
                card_input.fill(card_number)
                time.sleep(0.3)

        if card_expiry:
            expiry_input = page.locator('input[placeholder*="有效期"], input[name*="expiry"]').first
            if expiry_input.count() > 0:
                expiry_input.fill(card_expiry)

        if card_cvv:
            cvv_input = page.locator('input[placeholder*="CVV"], input[name*="cvv"]').first
            if cvv_input.count() > 0:
                cvv_input.fill(card_cvv)

        # Click pay
        pay_btn = page.locator(
            'button:has-text("支付"), button:has-text("确认"), button:has-text("付款")'
        ).first
        if pay_btn.count() > 0:
            pay_btn.click()
            time.sleep(5)

        if any(kw in page.content() for kw in ["支付成功", "付款成功"]):
            return {"success": True, "message": "银行卡支付成功"}

        return {"success": False, "message": "银行卡支付结果未知，请检查"}

    except Exception as e:
        return {"success": False, "message": f"银行卡支付异常: {e}"}
