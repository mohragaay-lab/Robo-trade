"""The installed Windows app: Mo Green's screens and daily trading in the background, with an icon by the clock.

No black window. Right-click the icon for: Open Mo Green, Stop trading, Resume, Quit.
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
    """The Mo Green logo: a green rounded square with a rising line (same as the builder and the screens)."""
    from PIL import Image, ImageDraw
    k = size / 40
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, 40 * k - 1, 40 * k - 1], radius=11 * k, fill=(0, 200, 5, 255))
    w = max(2, int(3.4 * k))
    d.line([(8 * k, 27 * k), (16 * k, 19 * k), (21 * k, 23 * k), (31 * k, 12 * k)], fill=(0, 0, 0, 255), width=w, joint="curve")
    d.line([(25 * k, 12 * k), (31 * k, 12 * k), (31 * k, 18 * k)], fill=(0, 0, 0, 255), width=w, joint="curve")
    return img


def main(argv: list[str]) -> int:
    os.chdir(config.HOME)
    logs = config.HOME / "logs"
    logs.mkdir(exist_ok=True)
    if sys.stdout is None or getattr(sys, "frozen", False):  # windowed app: write output to a log file
        f = open(logs / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    print(f"\n--- Mo Green started {time.strftime('%Y-%m-%d %H:%M:%S')} · data folder {config.HOME}")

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
        app.stop_trading("the tray icon")
        icon.notify("Mo Green stopped. It will not trade until you press Resume.", "Mo Green")

    def resume(icon, item):
        app.resume_trading()
        icon.notify("Mo Green resumed.", "Mo Green")

    def quit_app(icon, item):
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open Mo Green", open_dash, default=True),
        pystray.MenuItem("Stop trading", stop, visible=lambda item: not app.trader.STOP.exists()),
        pystray.MenuItem("Resume trading", resume, visible=lambda item: app.trader.STOP.exists()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Mo Green (it will not trade while closed)", quit_app),
    )
    pystray.Icon("MoGreen", icon_image(64), "Mo Green", menu).run()
    if app.SERVER["srv"]:
        app.SERVER["srv"].shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
