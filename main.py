"""DJI Bot — 大疆官网自动抢购工具

Usage:
    python main.py                    # 等待到配置的抢购时间，自动开始
    python main.py --now              # 立即开始（不等待定时）
    python main.py --check            # 仅检查库存状态
    python main.py --setup            # 打开登录设置向导
"""
import argparse
import json
import logging
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from monitor import StockMonitor
from notifier import send_notification, play_alert_sound

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")


def _load_config():
    config_path = Path(__file__).parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


def check_setup(config: dict) -> list[int]:
    """Check which accounts are properly set up (have saved login state)."""
    from purchaser import Purchaser

    unset = []
    for i in range(len(config.get("accounts", []))):
        p = Purchaser(account_index=i)
        if not p.is_logged_in():
            unset.append(i)

    return unset


def purchase_for_account(account_index: int, proxy: str | None, results: list):
    """Run purchase for a single account (called in a thread)."""
    from purchaser import Purchaser

    p = Purchaser(account_index=account_index, proxy=proxy)
    try:
        result = p.purchase()
        results.append(result)
        logger.info(f"[Account {account_index}] Purchase result: {result.get('success')}")

        if result.get("success"):
            # Auto-pay if enabled
            config = _load_config()
            if config.get("auto_pay", {}).get("enabled", False):
                logger.info(f"[Account {account_index}] 自动付款已启用，尝试支付...")
                from payment import auto_pay
                pay_result = auto_pay(p._page, result)
                result["payment"] = pay_result
                logger.info(f"[Account {account_index}] Payment: {pay_result}")
    finally:
        p.close()


def on_stock_available(status: dict):
    """Called when stock is detected. Launch parallel purchases across all accounts."""
    config = _load_config()
    accounts = config.get("accounts", [])
    proxy_config = config.get("proxy", {})

    logger.info("=" * 60)
    logger.info("检测到有货！开始多账号抢购...")
    logger.info(f"账号数: {len(accounts)}")
    logger.info("=" * 60)

    # Send initial notification
    send_notification(
        "DJI Bot - 检测到有货！",
        f"开始 {len(accounts)} 个账号并行抢购\n时间: {datetime.now().strftime('%H:%M:%S')}"
    )
    play_alert_sound()

    # Launch purchases in parallel threads
    threads = []
    results = []

    for i, account in enumerate(accounts):
        proxy = None
        if proxy_config.get("enabled"):
            from proxy_manager import ProxyManager
            pm = ProxyManager()
            proxy = pm.get_proxy(i)

        t = threading.Thread(
            target=purchase_for_account,
            args=(i, proxy, results),
            name=f"account-{i}",
        )
        threads.append(t)
        t.start()
        time.sleep(0.5)  # Stagger launches slightly

    # Wait for all threads
    for t in threads:
        t.join(timeout=120)

    # Summarize results
    success = [r for r in results if r.get("success")]
    failures = [r for r in results if not r.get("success")]

    logger.info("=" * 60)
    logger.info(f"抢购结束 — 成功: {len(success)}, 失败: {len(failures)}")
    logger.info("=" * 60)

    if success:
        success_msg = "\n".join([
            f"账号: {r['account']} | 订单号: {r.get('order_id', 'N/A')}"
            for r in success
        ])
        notification_title = f"抢购成功！({len(success)}/{len(accounts)} 个账号)"
        notification_msg = (
            f"时间: {datetime.now().strftime('%H:%M:%S')}\n"
            f"{success_msg}\n\n"
            f"请在 15 分钟内完成付款！"
        )
        send_notification(notification_title, notification_msg)
        play_alert_sound()

        # Auto-pay success summary
        for r in success:
            payment_result = r.get("payment", {})
            if payment_result.get("success"):
                logger.info(f"[{r['account']}] 自动付款成功！")
                send_notification(
                    f"DJI Bot - 自动付款成功",
                    f"账号: {r['account']}\n订单号: {r.get('order_id', 'N/A')}"
                )

    if failures:
        fail_msg = "\n".join([
            f"账号: {r['account']} | 错误: {r.get('error', 'unknown')}"
            for r in failures
        ])
        logger.warning(f"失败详情:\n{fail_msg}")


def run_scheduled():
    """Run the bot on a schedule (waits for target_time in config)."""
    config = _load_config()
    schedule = config.get("schedule", {})
    target_str = schedule.get("target_time", "11:00")
    monitor_before = schedule.get("monitor_before_seconds", 300)

    target_h, target_m = map(int, target_str.split(":"))
    now = datetime.now()
    target_time = now.replace(hour=target_h, minute=target_m, second=0, microsecond=0)

    # If target time already passed today, schedule for tomorrow
    if target_time < now:
        target_time += timedelta(days=1)

    start_monitor_time = target_time - timedelta(seconds=monitor_before)

    logger.info(f"目标时间: {target_time.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"开始监控: {start_monitor_time.strftime('%Y-%m-%d %H:%M:%S')}")

    # Check account setup
    unset = check_setup(config)
    if unset:
        logger.warning(
            f"以下账号未登录: {unset}。"
            f"请运行 python login_setup.py 设置账号。"
        )

    # Check current stock status
    monitor = StockMonitor()
    status = monitor.check_stock()
    logger.info(f"当前库存状态: {status.get('code')} — {status.get('text', '')}")

    # Wait until monitor start time
    now = datetime.now()
    if now < start_monitor_time:
        wait_sec = (start_monitor_time - now).total_seconds()
        logger.info(f"等待 {int(wait_sec)} 秒后开始监控...")
        time.sleep(wait_sec)

    # Start monitoring
    monitor.set_on_stock_callback(on_stock_available)
    monitor.run_until_stock()


def run_now():
    """Run immediately without waiting for schedule."""
    config = _load_config()

    # Check account setup
    unset = check_setup(config)
    if unset:
        logger.error(
            f"以下账号未登录: {unset}。"
            f"请先运行: python login_setup.py"
        )
        sys.exit(1)

    # Quick stock check
    monitor = StockMonitor()
    status = monitor.check_stock()
    logger.info(f"当前库存状态: {status.get('code')} — {status.get('text', '')}")

    if monitor.is_available():
        logger.info("检测到有货，直接开始购买！")
        on_stock_available(status)
    else:
        logger.info("当前无货，开始监控直到有货...")
        monitor.set_on_stock_callback(on_stock_available)
        monitor.run_until_stock()


def main():
    parser = argparse.ArgumentParser(description="DJI Bot - 大疆官网自动抢购工具")
    parser.add_argument("--now", action="store_true", help="立即开始（不等待定时）")
    parser.add_argument("--check", action="store_true", help="仅检查库存状态")
    parser.add_argument("--setup", action="store_true", help="打开登录设置向导")
    parser.add_argument("--status", action="store_true", help="显示配置和登录状态")
    args = parser.parse_args()

    if args.setup:
        from login_setup import setup_accounts
        setup_accounts()
        return

    if args.check:
        monitor = StockMonitor()
        status = monitor.check_stock()
        print(f"\n产品: {monitor.product_name}")
        print(f"EAN: {monitor.ean}")
        print(f"状态: {status.get('code')} — {status.get('text', '')}")
        print(f"是否有货: {'是' if monitor.is_available() else '否'}")
        return

    if args.status:
        config = _load_config()
        accounts = config.get("accounts", [])
        unset = check_setup(config)
        print(f"产品: {config['product']['name']}")
        print(f"目标时间: {config['schedule']['target_time']}")
        print(f"账号数: {len(accounts)}")
        for i, acc in enumerate(accounts):
            logged = "已登录" if i not in unset else "未登录"
            print(f"  [{i}] {acc['name']} ({acc['phone']}) — {logged}")
        print(f"自动付款: {'开启' if config['auto_pay']['enabled'] else '关闭'}")
        print(f"通知: {'桌面' if config['notification']['desktop_enabled'] else ''}"
              f"{' + Server酱' if config['notification']['server_chan_key'] else ''}")
        return

    if args.now:
        run_now()
    else:
        run_scheduled()


if __name__ == "__main__":
    main()
