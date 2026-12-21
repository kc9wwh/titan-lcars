"""Launch Firefox with the persistent, Titan-only development profile."""

import fcntl
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIREFOX = "/Applications/Firefox.app/Contents/MacOS/firefox"
ADDONS = ("theme", "newtab")
STARTUP_TAB = "about:blank#titan-dev"
DEV_PREFS = """
// Only the launcher's private Unix socket uses this debugger.
user_pref("devtools.debugger.prompt-connection", false);
// Firefox removes temporary add-ons at shutdown. Keep their local data and IDs.
user_pref("extensions.webextensions.keepStorageOnUninstall", true);
user_pref("extensions.webextensions.keepUuidOnUninstall", true);
"""


def prepare(profile):
    marker = profile / ".titan-dev-profile"
    if profile.is_symlink():
        raise RuntimeError(f"Refusing a symlinked Firefox profile: {profile}")
    if profile.exists():
        if marker.is_symlink() or not marker.is_file():
            raise RuntimeError(f"Refusing a profile not created by this launcher: {profile}")
    else:
        profile.mkdir(mode=0o700)
        marker.touch()

    # Firefox leaves .parentlock on disk after quitting. Check its actual macOS
    # record lock, not the file's existence, before replacing managed files.
    lock = profile / ".parentlock"
    if lock.is_symlink():
        raise RuntimeError(f"Refusing a symlinked Firefox lock: {lock}")
    if lock.exists():
        with lock.open("r+b") as file:
            try:
                fcntl.lockf(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Quit the Titan Firefox instance before restarting it.") from exc
            refresh_frame(profile)
    else:
        refresh_frame(profile)


def refresh_frame(profile):
    # Replace only the launcher-managed files. Leave prefs.js, session history,
    # and extension storage in place. Stage the new copy before moving the old.
    with TemporaryDirectory(prefix="frame-", dir=profile) as folder:
        stage = Path(folder)
        shutil.copytree(ROOT / "profile/chrome", stage / "chrome")
        prefs = (ROOT / "profile/user.js").read_text(encoding="utf-8") + DEV_PREFS
        (stage / "user.js").write_text(prefs, encoding="utf-8")
        chrome = profile / "chrome"
        if chrome.exists() or chrome.is_symlink():
            chrome.rename(stage / "previous-chrome")
        (stage / "chrome").rename(chrome)
        (stage / "user.js").replace(profile / "user.js")


def receive(stream):
    # Firefox DevTools frames each JSON packet with its UTF-8 byte length.
    prefix = bytearray()
    while (byte := stream.read(1)) != b":":
        if not byte:
            raise RuntimeError("Firefox disconnected during add-on setup.")
        if not byte.isdigit() or len(prefix) >= 8:
            raise RuntimeError("Invalid Firefox DevTools packet header.")
        prefix.extend(byte)
    if not prefix:
        raise RuntimeError("Missing Firefox DevTools packet length.")
    return json.loads(stream.read(int(prefix)))


def request(connection, stream, actor, method, **fields):
    data = json.dumps({"to": actor, "type": method, **fields}).encode("utf-8")
    connection.sendall(str(len(data)).encode("ascii") + b":" + data)
    while True:
        try:
            reply = receive(stream)
        except TimeoutError as exc:
            raise TimeoutError(f"{method}: no DevTools reply within 15s") from exc
        if reply.get("from") == actor:
            if "error" in reply:
                raise RuntimeError(f"{method}: {reply.get('message', reply['error'])}")
            return reply


def install_addons(process, socket_path):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(15)
        deadline = time.monotonic() + 20
        while True:
            if process.poll() is not None:
                raise RuntimeError(f"Firefox exited before setup (status {process.returncode}).")
            try:
                connection.connect(str(socket_path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("Timed out waiting for Firefox's private debugger socket.")
                time.sleep(0.1)

        # Keep the existing connection but prevent new connections, even from
        # local processes. The socket directory is private while it exists.
        socket_path.unlink()
        with connection.makefile("rb") as stream:
            if receive(stream).get("from") != "root":
                raise RuntimeError("Unexpected Firefox DevTools greeting.")
            root = request(connection, stream, "root", "getRoot")
            if not (addons_actor := root.get("addonsActor")):
                raise RuntimeError("Firefox did not provide its DevTools add-ons actor.")
            installed = {}
            for source in ADDONS:
                reply = request(connection, stream, addons_actor, "installTemporaryAddon",
                                addonPath=str(ROOT / source))
                addon_id = reply.get("addon", {}).get("id")
                if not addon_id:
                    raise RuntimeError(f"Firefox did not confirm the {source} install.")
                installed[source] = addon_id
                print(f"Loaded {source} from source", flush=True)
            open_dashboard(connection, stream, installed["newtab"])


def open_dashboard(connection, stream, addon_id):
    # Opening the dashboard is a convenience; the smoke test and users can
    # still navigate normally. A DevTools reply can be delayed or lost while
    # the first content process starts (seen on hosted macOS runners), so do
    # not fail the launcher when that happens.
    try:
        show_dashboard(connection, stream, addon_id)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Titan development: dashboard not opened: {error}", flush=True)


def show_dashboard(connection, stream, addon_id):
    # Replace only the blank startup tab, never a restored or navigated page.
    addons = request(connection, stream, "root", "listAddons")["addons"]
    dashboard = next((addon for addon in addons if addon.get("id") == addon_id), {})
    manifest = dashboard.get("manifestURL", "")
    if not manifest.startswith("moz-extension://"):
        return
    url = manifest.rsplit("/", 1)[0] + "/newtab.html"
    # The startup tab may not be selected yet when the debugger socket comes
    # up (and listTabs also reports tabs of hidden windows), so prefer the
    # exact startup URL, then any selected blank tab, and retry briefly.
    deadline = time.monotonic() + 10
    while True:
        tabs = request(connection, stream, "root", "listTabs")["tabs"]
        exact = [t for t in tabs if t.get("url") == STARTUP_TAB]
        selected = [t for t in tabs if t.get("selected") and (t.get("url") or "").startswith("about:blank")]
        blank = [t for t in tabs if (t.get("url") or "").startswith("about:blank")]
        target = next(iter(exact or selected or blank), None)
        if target:
            request(connection, stream, target["actor"], "navigateTo", url=url, waitForLoad=False)
            return
        if time.monotonic() >= deadline:
            print(f"Titan development: no startup tab to navigate; tabs: {[(t.get('url'), t.get('selected')) for t in tabs]}", flush=True)
            return
        time.sleep(0.2)


def launch(profile):
    firefox = os.environ.get("FIREFOX", DEFAULT_FIREFOX)
    # macOS Unix socket paths have a short length limit. A private /tmp
    # directory keeps this path short no matter where the repo or HOME lives.
    with TemporaryDirectory(prefix="titan-rdp-", dir="/tmp") as folder:
        socket_path = Path(folder) / "firefox.sock"
        process = subprocess.Popen([
            firefox, "-no-remote", "-new-instance", "-profile", str(profile),
            "--start-debugger-server", str(socket_path), STARTUP_TAB,
        ], start_new_session=True)
        try:
            install_addons(process, socket_path)
            print("Titan is ready. Quit this Firefox to stop the preview.", flush=True)
            return process.wait()
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    state = Path.home().resolve() / "Library/Application Support/Titan LCARS Firefox"
    if state.resolve() != state:
        raise RuntimeError(f"Refusing a symlinked development state path: {state}")
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Lock for the full session; failed or interrupted launches release it
    # automatically. Do not remove Firefox's own native profile lock.
    fd = os.open(state / ".launch.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Titan Firefox is already running. Quit it before relaunching.") from exc
        profile = state / "dev-profile"
        prepare(profile)
        print(f"Titan development profile: {profile}", flush=True)
        return launch(profile)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f"Titan development: {error}")
