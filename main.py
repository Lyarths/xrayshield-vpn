"""Application entry point with crash-safe proxy cleanup hooks."""

from __future__ import annotations

import atexit
import signal
import sys
import traceback

from PyQt6.QtWidgets import QApplication

from core.constants import APP_NAME
from core.proxy_manager import SystemProxyManager
from ui.main_window import MainWindow
from ui.styles import DARK_STYLESHEET


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(DARK_STYLESHEET)

    proxy_manager = SystemProxyManager()
    window = MainWindow(proxy_manager=proxy_manager)

    def safe_cleanup() -> None:
        window.shutdown_cleanup()

    # Register cleanup on normal exit, Qt quit, OS signals, and uncaught exceptions
    atexit.register(safe_cleanup)
    app.aboutToQuit.connect(safe_cleanup)

    def _signal_handler(_signum: int, _frame: object) -> None:
        safe_cleanup()
        app.quit()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _signal_handler)
            except Exception:
                pass

    orig_excepthook = sys.excepthook

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        safe_cleanup()
        traceback.print_exception(exc_type, exc_value, exc_tb)
        orig_excepthook(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
