"""Browser smoke test for the Lovelace card against the local preview page."""

from __future__ import annotations

import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import ConsoleMessage, Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PREVIEW_PATH = "/dev/card-preview.html"
MINIMUM_PAINTED_PIXELS = 1_000


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def _wait_until_painted_or_message(page: Page) -> None:
    page.wait_for_function(
        """() => {
          const card = document.querySelector("spot-of-shade-card");
          const root = card && card.shadowRoot;
          if (!root) return false;
          const message = root.querySelector(".msg");
          if (message && !message.hidden && message.classList.contains("error")) {
            return true;
          }
          const canvas = root.querySelector("canvas");
          if (!canvas || !canvas.width || !canvas.height) return false;
          const context = canvas.getContext("2d");
          if (!context) return false;
          const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
          for (let index = 3; index < pixels.length; index += 4) {
            if (pixels[index]) return true;
          }
          return false;
        }""",
        timeout=5_000,
    )


def _painted_pixels(page: Page) -> int:
    return page.evaluate(
        """() => {
          const card = document.querySelector("spot-of-shade-card");
          const canvas = card && card.shadowRoot.querySelector("canvas");
          if (!canvas) return 0;
          const context = canvas.getContext("2d");
          if (!context) return 0;
          const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
          let opaque = 0;
          for (let index = 3; index < pixels.length; index += 4) {
            if (pixels[index]) opaque += 1;
          }
          return opaque;
        }"""
    )


class CardPreviewTest(unittest.TestCase):
    def test_preview_renders_and_shows_a_tooltip(self) -> None:
        handler = partial(_QuietHandler, directory=str(ROOT))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}{PREVIEW_PATH}"
        page_errors: list[str] = []
        info_messages: list[str] = []
        page_warnings: list[str] = []

        def record_console(message: ConsoleMessage) -> None:
            if message.type == "info":
                info_messages.append(message.text)
            elif message.type == "warning":
                page_warnings.append(message.text)

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    page = browser.new_page(viewport={"width": 900, "height": 700})
                    page.on("pageerror", lambda error: page_errors.append(str(error)))
                    page.on("console", record_console)
                    page.goto(url, wait_until="domcontentloaded")

                    _wait_until_painted_or_message(page)

                    self.assertTrue(
                        any(
                            "SPOT-OF-SHADE-CARD" in text and "API 4" in text
                            for text in info_messages
                        ),
                        info_messages,
                    )
                    message = page.locator("spot-of-shade-card .msg")
                    self.assertFalse(
                        message.is_visible(), message.text_content() or ""
                    )
                    self.assertGreater(
                        _painted_pixels(page), MINIMUM_PAINTED_PIXELS
                    )

                    canvas = page.locator("spot-of-shade-card canvas")
                    box = canvas.bounding_box()
                    if box is None:
                        self.fail("card canvas has no layout box")
                    canvas.hover(
                        position={"x": box["width"] / 2, "y": box["height"] / 2}
                    )
                    tip = page.locator("spot-of-shade-card .tip")
                    tip.wait_for(state="visible", timeout=2_000)
                    self.assertIn("W", tip.text_content() or "")
                    self.assertEqual(
                        [
                            warning
                            for warning in page_warnings
                            if "getImageData" in warning
                            or "willReadFrequently" in warning
                        ],
                        [],
                        page_warnings,
                    )
                    self.assertEqual(page_errors, [])
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
