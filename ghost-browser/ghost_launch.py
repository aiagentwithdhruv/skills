#!/usr/bin/env python3
"""
Ghost Launch — prepare a real Chrome profile for agent control.

Quits Chrome, makes a clean login-carrying copy of the chosen profile, and relaunches real
Chrome on the CDP debug port so ghost_agent.py can attach to your logged-in session.

Why a copy: Chrome 136+ refuses the debug port on your normal profile dir (security), and it
locks the profile while running. The copy sidesteps both AND leaves your everyday Chrome untouched.

Usage:
    python ghost_launch.py aiv       # Ai with Dhruv profile
    python ghost_launch.py onsite
    python ghost_launch.py msbc
"""
import os
import sys
import time
import shutil
import subprocess

CHROME_ROOT = os.path.expanduser("~/Library/Application Support/Google/Chrome")
HERE = os.path.dirname(os.path.abspath(__file__))
CDP_PORT = 9222

# name -> Chrome profile directory (from Local State info_cache)
PROFILE_MAP = {
    "aiv":     "Profile 6",   # Ai with Dhruv (aiwithdhruv@gmail.com)
    "dhruv":   "Profile 2",   # Dhruv Tomar
    "onsite":  "Profile 4",   # dhruv.tomar@onsiteteams.com
    "msbc":    "Profile 12",
    "agi":     "Profile 8",   # agiwithdhruv@gmail.com
    "default": "Default",
}

EXCLUDES = ["Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache",
            "DawnWebGPUCache", "Service Worker", "IndexedDB", "blob_storage",
            "File System", "Application Cache"]


def clean_copy(src_profile: str, dest_root: str):
    src = os.path.join(CHROME_ROOT, src_profile)
    dest_default = os.path.join(dest_root, "Default")
    if os.path.exists(dest_root):
        shutil.rmtree(dest_root)
    os.makedirs(dest_default)
    # copy everything except heavy caches
    for item in os.listdir(src):
        if item in EXCLUDES:
            continue
        s = os.path.join(src, item)
        d = os.path.join(dest_default, item)
        try:
            if os.path.isdir(s):
                shutil.copytree(s, d, ignore=shutil.ignore_patterns(*EXCLUDES), dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)
        except Exception:
            pass
    ls = os.path.join(CHROME_ROOT, "Local State")
    if os.path.exists(ls):
        shutil.copy2(ls, os.path.join(dest_root, "Local State"))


def main():
    name = (sys.argv[1] if len(sys.argv) > 1 else "aiv").lower()
    if name not in PROFILE_MAP:
        print(f"Unknown profile '{name}'. Options: {', '.join(PROFILE_MAP)}")
        sys.exit(1)
    src_profile = PROFILE_MAP[name]
    dest_root = os.path.join(HERE, f".chrome-cdp-{name}")

    print(f"[1/4] Quitting Chrome...")
    subprocess.run(["osascript", "-e", 'quit app "Google Chrome"'], capture_output=True)
    time.sleep(3)

    print(f"[2/4] Clean-copying '{src_profile}' ({name}) — login carried, caches skipped...")
    clean_copy(src_profile, dest_root)

    print(f"[3/4] Relaunching real Chrome on debug port {CDP_PORT}...")
    subprocess.Popen(["open", "-a", "Google Chrome", "--args",
                      f"--user-data-dir={dest_root}", "--profile-directory=Default",
                      f"--remote-debugging-port={CDP_PORT}", "--no-first-run",
                      "--no-default-browser-check"])
    print(f"[4/4] Waiting for debug port...")
    import urllib.request
    for _ in range(20):
        time.sleep(1)
        try:
            urllib.request.urlopen(f"http://localhost:{CDP_PORT}/json/version", timeout=2)
            print(f"\n✅ READY — attached-able Chrome running as '{name}'. Run:")
            print(f'   ./.venv/bin/python ghost_agent.py "your task"')
            return
        except Exception:
            continue
    print("⚠️  Port did not come up — check Chrome launched.")


if __name__ == "__main__":
    main()
