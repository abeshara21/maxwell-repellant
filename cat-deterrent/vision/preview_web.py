"""Browser MJPEG preview (works with opencv-python-headless on the Pi)."""

from __future__ import annotations

import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
logger = logging.getLogger(__name__)


class _MJpegState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jpeg: bytes | None = None

    def set_frame(self, jpeg: bytes) -> None:
        with self._lock:
            self._jpeg = jpeg

    def get_frame(self) -> bytes | None:
        with self._lock:
            return self._jpeg


class PreviewWebServer:
    """Serves multipart/x-mixed-replace stream at ``/``."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8765) -> None:
        self.host = host
        self.port = port
        self._state = _MJpegState()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def publish_jpeg(self, jpeg: bytes) -> None:
        self._state.set_frame(jpeg)

    def start(self) -> None:
        state = self._state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *log_args: object) -> None:
                logger.debug(fmt, *log_args)

            def do_GET(self) -> None:
                if self.path not in ("/", "/index.html"):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header(
                    "Content-Type", "multipart/x-mixed-replace; boundary=frame"
                )
                self.end_headers()
                try:
                    while True:
                        jpg = state.get_frame()
                        if jpg:
                            self.wfile.write(b"--frame\r\n")
                            self.wfile.write(b"Content-Type: image/jpeg\r\n\r\n")
                            self.wfile.write(jpg)
                            self.wfile.write(b"\r\n")
                        self.wfile.flush()
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="preview-web", daemon=True
        )
        self._thread.start()
        logger.info("preview http://%s:%s/", self.host, self.port)

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd = None