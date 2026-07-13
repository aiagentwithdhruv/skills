#!/usr/bin/env python3
"""
Ghost Chrome — drives your REAL Google Chrome profile (logged in everywhere),
with stealth patches so automation isn't detected. Upgrade over cookie-based headless.

Uses channel="chrome" (actual Google Chrome, not bundled Chromium) so your Google-encrypted
cookies decrypt via the macOS Keychain and your logged-in sessions Just Work.

Works on a *copy* of your profile so your everyday Chrome is never touched or locked.
"""
import os
import time
import random
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PROFILE_COPY = os.path.join(HERE, ".chrome-profile")

# Stealth: remove the biggest automation tells before any page script runs.
STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
Object.defineProperty(navigator, 'languages', {get: () => ['en-US','en']});
window.chrome = window.chrome || { runtime: {} };
"""


class GhostChrome:
    def __init__(self, profile_dir=DEFAULT_PROFILE_COPY, headless=False, slow_mo=120):
        self.profile_dir = profile_dir
        self.headless = headless
        self.slow_mo = slow_mo
        self.pw = None
        self.context = None
        self.page = None

    def start(self):
        self.pw = sync_playwright().start()
        # persistent context = real profile, keeps you logged in
        self.context = self.pw.chromium.launch_persistent_context(
            self.profile_dir,
            channel="chrome",                # real Google Chrome -> cookies decrypt
            headless=self.headless,
            slow_mo=self.slow_mo,
            viewport={"width": 1360, "height": 860},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
                "--profile-directory=Default",
            ],
        )
        self.context.add_init_script(STEALTH_JS)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        return self

    # --- human-like helpers ---
    def human_type(self, selector, text, click_first=True):
        if click_first:
            self.page.click(selector)
        for ch in text:
            self.page.type(selector, ch, delay=random.randint(55, 155))
        time.sleep(random.uniform(0.3, 0.8))

    def human_pause(self, lo=0.6, hi=1.8):
        time.sleep(random.uniform(lo, hi))

    def goto(self, url, wait="domcontentloaded", settle=2.0):
        self.page.goto(url, wait_until=wait, timeout=45000)
        time.sleep(settle)

    def shot(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.page.screenshot(path=path)
        return path

    def close(self):
        if self.context:
            self.context.close()
        if self.pw:
            self.pw.stop()

    def __enter__(self):
        return self.start()

    def __exit__(self, *a):
        self.close()
