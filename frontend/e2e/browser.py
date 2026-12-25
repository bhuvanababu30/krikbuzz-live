"""Drives an installed Edge or Chrome through its debugging port."""
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from websockets.sync.client import connect

PROGRAMS = [
    os.environ.get("BROWSER_PATH", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    *(shutil.which(name) or "" for name in (
        "google-chrome", "chromium", "chromium-browser", "microsoft-edge")),
]
PROGRAM = next((path for path in PROGRAMS if path and Path(path).exists()), None)


def wait_until(check, what, seconds=15):
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end, f"waited too long for {what}"
        time.sleep(0.03)
    return found


class Browser:
    def __init__(self):
        self.folder = Path(tempfile.mkdtemp(prefix="krikbuzz-e2e-"))
        self.process = subprocess.Popen(
            [PROGRAM, "--headless=new", "--remote-debugging-port=0",
             f"--user-data-dir={self.folder}", "--no-first-run",
             "--disable-background-timer-throttling", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        file = self.folder / "DevToolsActivePort"
        wait_until(lambda: file.exists() and "\n" in file.read_text(),
                   "the browser", 40)
        port, path = file.read_text().split("\n")[:2]
        httpx.get(f"http://127.0.0.1:{port}/json/version").raise_for_status()
        # Messages are only read while a command waits for its reply, so during a
        # long pause a keep-alive reply would go unseen and end the connection.
        self.ws = connect(
            f"ws://127.0.0.1:{port}{path}", max_size=None, legacy=True,
            ping_interval=None)
        self.sent, self.pages = 0, {}

    def send(self, method, session=None, **params):
        self.sent += 1
        message = {"id": self.sent, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        self.ws.send(json.dumps(message))
        while True:
            reply = json.loads(self.ws.recv(timeout=30))
            if reply.get("id") == self.sent:
                assert "error" not in reply, (method, reply)
                return reply["result"]
            self._note(reply)

    def _note(self, event):
        page = self.pages.get(event.get("sessionId"))
        if page and event.get("method") == "Runtime.exceptionThrown":
            details = event["params"]["exceptionDetails"]
            page.errors.append(details.get("exception", {}).get(
                "description", details["text"]))

    def close(self):
        try:
            self.send("Browser.close")
        except Exception:
            self.process.kill()
        self.process.wait(20)
        shutil.rmtree(self.folder, ignore_errors=True)


class Page:
    """One separate visitor, with their own storage, like a private window."""

    def __init__(self, browser, width=1280, height=900):
        self.browser, self.errors = browser, []
        context = browser.send("Target.createBrowserContext")["browserContextId"]
        self.context = context
        target = browser.send("Target.createTarget", url="about:blank",
                              browserContextId=context)["targetId"]
        self.session = browser.send("Target.attachToTarget", targetId=target,
                                    flatten=True)["sessionId"]
        browser.pages[self.session] = self
        self.send("Runtime.enable")
        self.send("Page.enable")
        self.send("Network.enable")
        self.resize(width, height)

    def send(self, method, **params):
        return self.browser.send(method, self.session, **params)

    def close(self):
        self.browser.send("Target.disposeBrowserContext",
                          browserContextId=self.context)

    def resize(self, width, height=900):
        self.send("Emulation.setDeviceMetricsOverride", width=width,
                  height=height, deviceScaleFactor=1, mobile=width < 700)

    def open(self, url):
        self.send("Page.navigate", url=url)
        wait_until(lambda: self.js("document.readyState") == "complete", url)

    def reload(self):
        self.js("window.__old = true")
        self.send("Page.reload")
        wait_until(lambda: self.js(
            "!window.__old && document.readyState === 'complete'"), "reload")

    def js(self, code):
        result = self.send("Runtime.evaluate", expression=code,
                           returnByValue=True, awaitPromise=True)
        assert "exceptionDetails" not in result, (code, result)
        return result["result"].get("value")

    def text(self, selector="body"):
        """What can be seen, on one line."""
        return self.js(
            f"[...document.querySelectorAll({json.dumps(selector)})]"
            ".map(e => e.innerText.replace(/\\s+/g, ' ').trim()).join(' | ')")

    def sees(self, text, selector="body", seconds=15):
        try:
            wait_until(lambda: text.lower() in self.text(selector).lower(),
                       text, seconds)
        except AssertionError:
            raise AssertionError(
                f"{text!r} is not in {selector}: {self.text(selector)[:900]}"
            ) from None

    def has(self, text, selector="body"):
        return text.lower() in self.text(selector).lower()

    def _control(self, name, kinds):
        return (
            "[...document.querySelectorAll(" + json.dumps(kinds) + ")]"
            ".filter(e => e.offsetParent !== null).find(e => "
            f"(e.innerText.trim() || '') === {json.dumps(name)})")

    def click(self, name, kinds="button, summary"):
        """Click the visible button with exactly this text, once enabled."""
        find = self._control(name, kinds)
        wait_until(lambda: self.js(f"{{const e = {find}; !!e && !e.disabled}}"),
                   f"button {name!r}")
        self.js(f"{find}.click()")

    def disabled(self, name):
        return self.js(f"{self._control(name, 'button')}?.disabled")

    def _labelled(self, label):
        return (
            "[...document.querySelectorAll('label')]"
            ".filter(l => l.offsetParent !== null)"
            f".find(l => l.innerText.trim().startsWith({json.dumps(label)}))"
            ".control")

    def fill(self, label, value):
        """Fill in the visible field with this label, as typing would."""
        self.js(f"""(() => {{
            const e = {self._labelled(label)};
            Object.getOwnPropertyDescriptor(
                Object.getPrototypeOf(e), 'value').set.call(e, {json.dumps(str(value))});
            e.dispatchEvent(new Event(
                e.tagName === 'SELECT' ? 'change' : 'input', {{bubbles: true}}));
        }})()""")

    def pick(self, label):
        self.js(f"{self._labelled(label)}.click()")

    def value(self, label):
        return self.js(f"{self._labelled(label)}.value")

    def press(self, key, code=0):
        for kind in ("keyDown", "keyUp"):
            self.send("Input.dispatchKeyEvent", type=kind, key=key, code=key,
                      windowsVirtualKeyCode=code,
                      **({"text": "\r"} if key == "Enter" and kind == "keyDown"
                         else {}))

    def block(self, *patterns):
        self.send("Network.setBlockedURLs", urls=list(patterns))

    def screenshot(self, path):
        import base64
        Path(path).write_bytes(base64.b64decode(
            self.send("Page.captureScreenshot")["data"]))
