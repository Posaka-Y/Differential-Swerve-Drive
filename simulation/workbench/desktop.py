"""Own the local server and present a single Ubuntu application window."""
import errno
import json
import threading
from urllib.request import urlopen

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2


def workbench_available(url):
    try:
        with urlopen(url + "/state", timeout=2) as response:
            return json.load(response).get("app") == "dsd-workbench"
    except (OSError, ValueError, AttributeError):
        return False


def run_window(start_server, url, job_lock):
    app = Gtk.Application(application_id="org.differentialswerve.Workbench",
                          flags=Gio.ApplicationFlags.FLAGS_NONE)
    server = None
    waiting = False

    def release_after_job():
        nonlocal waiting
        if job_lock.locked():
            return GLib.SOURCE_CONTINUE
        waiting = False
        app.release()
        return GLib.SOURCE_REMOVE

    def closing(window, event):
        nonlocal waiting
        if job_lock.locked():
            dialog = Gtk.MessageDialog(transient_for=window, modal=True,
                                       message_type=Gtk.MessageType.QUESTION,
                                       text="実験を続けたまま画面を閉じますか？")
            dialog.format_secondary_text("結果を保存してから自動で終了します。アイコンから途中経過も確認できます。")
            dialog.add_button("画面に戻る", Gtk.ResponseType.CANCEL)
            dialog.add_button("閉じる", Gtk.ResponseType.OK)
            response = dialog.run()
            dialog.destroy()
            if response != Gtk.ResponseType.OK:
                return True
            if not waiting:
                app.hold()
                waiting = True
                GLib.timeout_add(250, release_after_job)
        return False

    def activate(application):
        nonlocal server
        window = application.get_active_window()
        if window:
            window.present()
            return
        if server is None:
            try:
                server = start_server()
            except (OSError, ValueError, KeyError) as error:
                if isinstance(error, OSError) and error.errno == errno.EADDRINUSE and workbench_available(url):
                    # A local headless SimSync service may already own the server.
                    server = None
                else:
                    dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,
                                               buttons=Gtk.ButtonsType.CLOSE,
                                               text="SimSyncを起動できませんでした。")
                    dialog.format_secondary_text(str(error))
                    dialog.run()
                    dialog.destroy()
                    return
            if server is not None:
                threading.Thread(target=server.serve_forever, daemon=True).start()
        window = Gtk.ApplicationWindow(application=application, title="SimSync")
        window.set_default_size(1160, 790)
        window.set_icon_name("applications-science")
        view = WebKit2.WebView()
        window.add(view)
        window.connect("delete-event", closing)
        window.show_all()
        view.load_uri(url)

    app.connect("activate", activate)
    try:
        app.run([])
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
