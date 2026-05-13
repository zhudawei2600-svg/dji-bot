"""First-time login setup wizard — pre-logs accounts and saves browser state.

Usage:
    python login_setup.py              # Setup ALL accounts from config.json
    python login_setup.py 0            # Setup account index 0 only
    python login_setup.py 0 1 2        # Setup specific accounts
"""
import json
import sys
from pathlib import Path

from purchaser import Purchaser


def setup_accounts(indices: list[int] | None = None):
    """Open browser for each account so user can log in manually."""
    config_path = Path(__file__).parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)

    accounts = config.get("accounts", [])
    if not accounts:
        print("错误: config.json 中没有配置账号。请先编辑 config.json 填入账号信息。")
        return

    if indices is None:
        indices = list(range(len(accounts)))

    for i in indices:
        if i >= len(accounts):
            print(f"账号索引 {i} 超出范围（共 {len(accounts)} 个账号）")
            continue

        account = accounts[i]
        if not account.get("phone"):
            print(f"账号 [{account['name']}] 未填写手机号，请在 config.json 中配置。")
            response = input("是否仍然打开浏览器手动登录？(y/n): ")
            if response.lower() != "y":
                continue

        p = Purchaser(account_index=i)
        p.login_interactive()

    print(f"\n所有账号设置完成！浏览器状态已保存到 profiles/ 目录。")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        indices = [int(arg) for arg in sys.argv[1:]]
        setup_accounts(indices)
    else:
        setup_accounts()
