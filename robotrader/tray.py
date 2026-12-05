"""The installed Windows app: dashboard and daily robo in the background, with an icon by the clock.

No black window. Right-click the icon for: Open dashboard, Stop the robo, Resume, Quit.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser

from . import config


def _port_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def icon_image(size: int = 64):
    """The Robo Trader face: a green robot head with an antenna (same as the website logo)."""
    from PIL import Image, ImageDraw
    k = size / 40
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(20 * k, 3 * k), (20 * k, 11 * k)], fill=(20, 20, 20, 255), width=max(2, int(3 * k)))
    d.ellipse([17 * k, 1 * k, 23 * k, 7 * k], fill=(0, 200, 5, 255))
    d.rounded_rectangle([4 * k, 10 * k, 36 * k, 36 * k], radius=10 * k, fill=(0, 200, 5, 255))
    for cx in (14, 26):
        d.ellipse([(cx - 4) * k, 19 * k, (cx + 4) * k, 27 * k], fill=(0, 0, 0, 255))
    return img


def main(argv: list[str]) -> int:
    os.chdir(config.HOME)
    logs = config.HOME / "logs"
    logs.mkdir(exist_ok=True)
    if sys.stdout is None or getattr(sys, "frozen", False):  # windowed app: write output to a log file
        f = open(logs / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    print(f"\n--- Robo Trader started {time.strftime('%Y-%m-%d %H:%M:%S')} · data folder {config.HOME}")

    from . import app
    url = f"http://127.0.0.1:{app.PORT}/"
    files = [a for a in argv if not a.startswith("--")]
    if _port_busy(app.PORT):  # already running: just show it
        webbrowser.open(url)
        return 0
    server = threading.Thread(target=app.serve, kwargs={"open_browser": False, "robo_path": files[0] if files else None}, daemon=True)
    server.start()
    if "--no-browser" not in argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        import pystray
    except ImportError:
        server.join()
        return 0

    def open_dash(icon=None, item=None):
        webbrowser.open(url)

    def stop(icon, item):
        app.stop_robo("the tray icon")
        icon.notify("Robo stopped. It will not trade until you press Resume.", "Robo Trader")

    def resume(icon, item):
        app.resume_robo()
        icon.notify("Robo resumed.", "Robo Trader")

    def quit_app(icon, item):
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open dashboard", open_dash, default=True),
        pystray.MenuItem("Stop the robo", stop, visible=lambda item: not app.trader.STOP.exists()),
        pystray.MenuItem("Resume the robo", resume, visible=lambda item: app.trader.STOP.exists()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Robo Trader (it will not trade while closed)", quit_app),
    )
    pystray.Icon("RoboTrader", icon_image(64), "Robo Trader", menu).run()
    if app.SERVER["srv"]:
        app.SERVER["srv"].shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
