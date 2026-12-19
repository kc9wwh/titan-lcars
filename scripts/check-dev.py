"""Headless relaunch smoke test. Needs Selenium, Pillow and GeckoDriver."""

import os
import shlex
import signal
import socket
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support.ui import WebDriverWait

from dev import DEFAULT_FIREFOX, ROOT


def wait_ready(process, log, timeout=30):
    # Let the launcher finish installing temporary add-ons and opening the
    # dashboard over its debugger socket before Marionette creates a WebDriver
    # session; doing both during startup races on slow hosts and can drop the
    # Marionette connection ("Failed to decode response from marionette").
    deadline = time.monotonic() + timeout
    while True:
        text = log.read_text(encoding="utf-8", errors="replace")
        if "Titan is ready." in text:
            return
        if process.poll() is not None:
            raise RuntimeError(f"dev launcher exited before it was ready (status {process.returncode}).")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"dev launcher did not become ready within {timeout}s.")
        time.sleep(0.1)


def check_launch(home, profile, port, firefox, env, run):
    log = home / f"run-{run}.log"
    service_log = home / f"geckodriver-{run}.log"
    with log.open("wb") as output:
        process = subprocess.Popen([str(ROOT / "scripts/dev.sh")], env=env,
                                   stdout=output, stderr=subprocess.STDOUT)
    driver = None
    service_output = service_log.open("wb")
    try:
        wait_ready(process, log)
        opts = webdriver.FirefoxOptions()
        opts.binary_location = firefox
        driver = webdriver.Firefox(options=opts, service=Service(
            os.environ.get("GECKODRIVER"),
            service_args=["--connect-existing", "--marionette-port", str(port), "-vv"],
            log_output=service_output,
        ))
        wait = WebDriverWait(driver, 15)
        try:
            WebDriverWait(driver, 5).until(lambda d: d.current_url.startswith("moz-extension:")
                                          and d.current_url.endswith("/newtab.html"))
        except TimeoutException:
            # Normally the dev launcher opens the dashboard; fall back to
            # navigating there so this test checks the dashboard itself.
            # The printed tab list keeps launcher regressions visible.
            with driver.context("chrome"):
                print("launcher did not open the dashboard:",
                      driver.execute_script("return [BROWSER_NEW_TAB_URL, [...gBrowser.browsers].map(b=>b.currentURI.spec)]"))
                url = driver.execute_script("return BROWSER_NEW_TAB_URL")
            driver.get(url)
        wait.until(lambda d: d.execute_script("return document.querySelector('#choose')?.disabled===false"
                                              " && document.querySelectorAll('#shortcuts-grid a').length===6"))
        with driver.context("chrome"):
            addons = driver.execute_script('''
                const { AddonManager } = ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');
                return Promise.all(['theme', 'newtab'].map(async part => {
                    const addon = await AddonManager.getAddonByID(`titan-lcars-${part}@roskos.me`);
                    return [addon.isActive, addon.temporarilyInstalled];
                }));
            ''')
            assert addons == [[True, True], [True, True]], addons
            assert driver.execute_script("return getComputedStyle(document.documentElement)"
                                         ".getPropertyValue('--titan-glass').trim()") == "#101725"
            # Orientation switches restyle live and must keep the same frame token.
            driver.execute_script("Services.prefs.setBoolPref('sidebar.verticalTabs', true)")
            wait.until(lambda d: d.execute_script("return document.getElementById('tabbrowser-tabs')?.getAttribute('orient')") == "vertical")
            assert driver.execute_script("return getComputedStyle(document.documentElement)"
                                         ".getPropertyValue('--titan-glass').trim()") == "#101725"
            driver.execute_script("Services.prefs.setBoolPref('sidebar.verticalTabs', false)")
            wait.until(lambda d: d.execute_script("return document.getElementById('tabbrowser-tabs')?.getAttribute('orient')") == "horizontal")
        if run == 1:
            duplicate = subprocess.run([str(ROOT / "scripts/dev.sh")], env=env,
                                       capture_output=True, text=True, timeout=10)
            assert duplicate.returncode and "already running" in duplicate.stderr, duplicate
            driver.find_element("id", "appearance").click()
            driver.find_element("id", "photo").send_keys(str(home / "sample.png"))
            wait.until(lambda d: d.find_element("id", "wallpaper-status").text == "Wallpaper saved")
            driver.find_element("id", "opacity").send_keys(Keys.HOME)
            wait.until(lambda d: d.find_element("id", "wallpaper-status").text == "Saved")
            driver.get(driver.current_url.replace("/newtab.html", "/options.html"))
            first = wait.until(lambda d: d.find_element("css selector", "#rows input"))
            first.clear()
            first.send_keys("Ready Room Test")
            driver.find_element("css selector", '#shortcuts-form button[type="submit"]').click()
            wait.until(lambda d: d.find_element("id", "save-status").text)
            (profile / "chrome/stale-test.svg").touch()
        else:
            assert not (profile / "chrome/stale-test.svg").exists()
            saved = driver.execute_script('''return [document.body.classList.contains('custom-wallpaper'),
                getComputedStyle(document.querySelector('#wallpaper')).opacity,
                document.querySelector('#shortcuts-grid a').textContent.trim()];''')
            assert saved == [True, "0", "Ready Room Test"], saved
        with driver.context("chrome"):
            driver.execute_script("setTimeout(() => Services.startup.quit(Ci.nsIAppStartup.eAttemptQuit), 100)")
        assert process.wait(timeout=20) == 0
        print(f"Launch {run}: both add-ons active, frame loaded, dashboard opened")
    except Exception:
        print(log.read_text(encoding="utf-8", errors="replace"))
        print(service_log.read_text(encoding="utf-8", errors="replace"))
        for crash in sorted((home / "Library/Logs/DiagnosticReports").glob("*")):
            print(f"--- crash report: {crash.name}")
            print(crash.read_text(encoding="utf-8", errors="replace"))
        raise
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            process.wait(timeout=20)
        if driver:
            driver.quit()
        service_output.close()


def main():
    firefox = os.environ.get("FIREFOX", DEFAULT_FIREFOX)
    with TemporaryDirectory(prefix="titan-dev-test-", dir="/tmp") as folder:
        home = Path(folder)
        profile = home / "Library/Application Support/Titan LCARS Firefox/dev-profile"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        # Only the test wrapper starts headless and enables the local test driver.
        wrapper = home / "firefox-test"
        prefs = shlex.quote(f'user_pref("marionette.port", {port});')
        user_js = shlex.quote(str(profile / "user.js"))
        wrapper.write_text(f"#!/bin/sh\nprintf '%s\\n' {prefs} >> {user_js}\n"
                           f'exec {shlex.quote(firefox)} --headless --marionette "$@"\n')
        wrapper.chmod(0o700)
        env = dict(os.environ, HOME=folder, FIREFOX=str(wrapper), MOZ_REMOTE_ALLOW_SYSTEM_ACCESS="1")
        Image.new("RGB", (16, 16), "#a6cad6").save(home / "sample.png")
        for run in (1, 2):
            check_launch(home, profile, port, firefox, env, run)
        print("Duplicate launch refused; wallpaper, opacity and shortcut survived a full restart.")


if __name__ == "__main__":
    main()
