"""Notification module — Windows Toast + Server酱 WeChat push."""
import json
import logging
import threading
import urllib.request
import urllib.parse
from pathlib import Path

logger = logging.getLogger("notifier")


def _load_config():
    config_path = Path(__file__).parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


def send_notification(title: str, message: str):
    """Send notifications via all enabled channels."""
    config = _load_config()
    notif = config.get("notification", {})

    if notif.get("desktop_enabled", True):
        _notify_desktop(title, message)

    if notif.get("server_chan_key"):
        _notify_serverchan(notif["server_chan_key"], title, message)


def _notify_desktop(title: str, message: str):
    """Windows toast notification."""
    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id="DJI Bot",
            title=title,
            msg=message,
            duration="long",
        )

        config = _load_config()
        if config.get("notification", {}).get("desktop_sound", True):
            toast.set_audio(audio.Default, loop=False)

        toast.show()
        logger.info(f"Desktop notification sent: {title}")
    except ImportError:
        logger.warning("winotify not installed, skipping desktop notification")
        # Fallback: use Windows msg command
        import subprocess
        try:
            subprocess.run(
                ["msg", "*", f"{title}\n{message}"],
                capture_output=True,
                timeout=5,
            )
        except Exception:
            pass
    except Exception as e:
        logger.error(f"Desktop notification failed: {e}")


def _notify_serverchan(key: str, title: str, message: str):
    """Send notification via Server酱 (WeChat push)."""
    try:
        url = f"https://sctapi.ftqq.com/{key}.send"
        body = urllib.parse.urlencode({
            "title": title,
            "desp": message,
        }).encode()
        req = urllib.request.Request(url, data=body, method="POST")
        resp = urllib.request.urlopen(req, timeout=10)
        result = json.loads(resp.read())
        if result.get("code") == 0:
            logger.info("Server酱 notification sent successfully")
        else:
            logger.error(f"Server酱 notification failed: {result}")
    except Exception as e:
        logger.error(f"Server酱 notification error: {e}")


def play_alert_sound():
    """Play a system alert sound."""
    import winsound
    try:
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS)
    except Exception:
        pass


# Public wrappers for GUI


def notify_desktop(title: str, message: str):
    """Send desktop notification (public API for GUI)."""
    _notify_desktop(title, message)


def notify_server_chan(key: str, title: str, message: str):
    """Send Server酱 notification (public API for GUI)."""
    _notify_serverchan(key, title, message)


if __name__ == "__main__":
    send_notification(
        "DJI Bot 测试通知",
        "如果你看到这条消息，说明通知功能正常工作！"
    )
    play_alert_sound()
