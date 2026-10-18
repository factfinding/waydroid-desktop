#!/usr/bin/python3
"""Exercise real GTK callbacks as a desktop user; no fake installation or status.

Run on the test desktop after installing the package. --runtime additionally
starts Android, lists apps, toggles seamless mode and stops the session.
"""

import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, "/usr/lib/waydroid-desktop")
from waydroid_desktop.app import Application, GLib, Gtk


parser = argparse.ArgumentParser()
parser.add_argument("--runtime", action="store_true")
parser.add_argument("--keep-running", action="store_true", help="Leave Android running after runtime checks")
parser.add_argument("--launch-settings", action="store_true", help="Activate the Settings application row")
parser.add_argument("--page", choices=("home", "install", "apps", "logs"), default="install")
args = parser.parse_args()
if os.geteuid() == 0:
    raise SystemExit("Run as the logged-in desktop user")
app = Application()
app.set_application_id("io.github.factfinding.WaydroidDesktop.Validation")
stage = 0
started = time.monotonic()
deadline = started + (600 if args.runtime else 20)
failure = []
original_seamless = False


def buttons(widget):
    child = widget.get_first_child()
    while child:
        if isinstance(child, Gtk.Button):
            yield child
        yield from buttons(child)
        child = child.get_next_sibling()


def poll():
    global stage, original_seamless
    try:
        window = app.get_active_window()
        if time.monotonic() > deadline:
            raise AssertionError(f"GUI validation timed out at stage {stage}")
        if window is None or window.refreshing or window.busy:
            return True
        if stage == 0:
            assert len(window.check_rows) == 10
            assert window.stack.get_pages().get_n_items() == 4
            if window.runtime_failures:
                assert not window.start_button.get_sensitive()
            window.stack.set_visible_child_name(args.page)
            app.inhibit(window, Gtk.ApplicationInhibitFlags.IDLE, "Waydroid Desktop GUI validation")
            print(json.dumps(dict(stage="ui", checks=len(window.check_rows),
                                  pages=4, state=window.status_data,
                                  blockers=[item["id"] for item in window.runtime_failures]), ensure_ascii=False), flush=True)
            if args.runtime:
                assert window.start_button.get_sensitive()
                window.start_button.emit("clicked")
            stage = 1
        elif not args.runtime:
            if time.monotonic() - started >= 15:
                app.quit()
                return False
        elif stage == 1 and window.status_data.get("boot"):
            assert window.stop_button.get_sensitive()
            window.stack.set_visible_child_name("apps")
            window.apps_button.emit("clicked")
            stage = 2
        elif stage == 2:
            assert window.app_rows, "Android returned no application rows"
            print(json.dumps(dict(stage="apps", count=len(window.app_rows), state=window.status_data)), flush=True)
            if args.launch_settings:
                row = next(row for row in window.app_rows if row.get_subtitle() == "com.android.settings")
                next(button for button in buttons(row) if button.get_label() == "打开").emit("clicked")
            stage = 20
        elif stage == 20:
            original_seamless = window.seamless.get_state()
            window.toggle_seamless(window.seamless, not original_seamless)
            stage = 3
        elif stage == 3:
            assert window.seamless.get_state() != original_seamless
            window.toggle_seamless(window.seamless, original_seamless)
            stage = 4
        elif stage == 4:
            assert window.seamless.get_state() == original_seamless
            if args.keep_running:
                print(json.dumps(dict(stage="complete_running", state=window.status_data)), flush=True)
                app.quit()
                return False
            window.stop_button.emit("clicked")
            stage = 5
        elif stage == 5 and window.status_data.get("session") == "STOPPED":
            assert not window.stop_button.get_sensitive()
            print(json.dumps(dict(stage="complete", state=window.status_data)), flush=True)
            app.quit()
            return False
    except Exception as exc:
        failure.append(str(exc))
        print(json.dumps(dict(error=str(exc), stage=stage)), flush=True)
        app.quit()
        return False
    return True


GLib.timeout_add_seconds(2, poll)
app.run([])
raise SystemExit(1 if failure else 0)
