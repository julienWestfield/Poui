"""The assistant window (GTK 4 + libadwaita).

The AI runs on a worker thread. Everything that touches the window goes back
to the main thread through GLib.idle_add.
"""
import html
import re
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import config  # noqa: E402
from .agent import Agent  # noqa: E402
from .ollama import Ollama, OllamaError  # noqa: E402

APP_ID = "org.desktopai.Assistant"

CSS = """
@define-color accent_bg_color #167A7D;
@define-color accent_color #1E9296;
.ask-user { background: alpha(@accent_bg_color, .16); border-radius: 16px 16px 5px 16px; padding: 9px 14px; }
.ask-reply { padding: 2px 4px; }
.ask-step { font-size: .9em; opacity: .7; }
.ask-step.error { color: @error_color; opacity: 1; }
.ask-card { background: @card_bg_color; border: 1px solid alpha(@accent_bg_color, .55);
            border-radius: 16px 16px 5px 16px; padding: 14px; }
.ask-bar { background: @card_bg_color; border: 1px solid alpha(currentColor, .14); border-radius: 24px; padding: 4px 5px 4px 16px; }
.ask-bar:focus-within { border-color: @accent_bg_color; }
.ask-bar entry, .ask-bar entry:focus-within { background: none; border: none; box-shadow: none; outline: none; min-height: 36px; }
.ask-idea { border-radius: 14px 14px 4px 14px; padding: 10px 14px; font-weight: normal; }
"""

IDEAS = [
    ("Find a file", "Find my most recent PDF about "),
    ("Summarise a document", "Summarise the file ~/Documents/"),
    ("Switch to dark mode", "Switch to dark mode"),
    ("How is this computer doing?", "How much disk space and memory do I have left?"),
]


def markup(text: str) -> str:
    """Turn the bits of Markdown small models like into Pango markup."""
    out = []
    for i, block in enumerate(re.split(r"```[\w+-]*\n?", text)):
        block = html.escape(block, quote=False)
        if i % 2:
            out.append(f"<tt>{block.rstrip()}</tt>")
            continue
        block = re.sub(r"`([^`\n]+)`", r"<tt>\1</tt>", block)
        block = re.sub(r"\*\*([^*\n<>]+)\*\*", r"<b>\1</b>", block)
        block = re.sub(r"(?m)^#{1,6} +([^<>\n]+)$", r"<b>\1</b>", block)
        block = re.sub(r"(?m)^(\s*)[-*] +", r"\1•  ", block)
        out.append(block)
    return "".join(out)


class Window(Adw.ApplicationWindow):
    def __init__(self, app, cfg, client):
        super().__init__(application=app, title="Ask", default_width=620, default_height=560)
        self.cfg, self.client = cfg, client
        self.busy, self.reply, self.reply_text, self.waiting = False, None, "", None
        self.set_hide_on_close(True)
        self.new_agent()

        self.fresh = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="New conversation")
        self.fresh.connect("clicked", lambda *_: self.reset())
        header = Adw.HeaderBar(decoration_layout="close:", title_widget=Adw.WindowTitle(
            title="Ask", subtitle="Runs privately on this computer"))
        header.pack_end(self.fresh)

        self.log = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                           margin_top=12, margin_bottom=12, margin_start=20, margin_end=20)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.scroll.set_child(Adw.Clamp(child=self.log, maximum_size=720))
        self.follow = True
        adj = self.scroll.get_vadjustment()
        adj.connect("value-changed", lambda a: setattr(
            self, "follow", a.get_value() + a.get_page_size() >= a.get_upper() - 60))
        adj.connect("changed", lambda a: self.follow and a.set_value(a.get_upper()))

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(self.welcome(), "welcome")
        self.stack.add_named(self.scroll, "chat")
        self.setup = Adw.StatusPage(icon_name="desktop-ai")
        self.stack.add_named(self.setup, "setup")

        self.entry = Gtk.Entry(placeholder_text="Ask a question or give me something to do", hexpand=True)
        self.entry.connect("activate", lambda *_: self.send())
        self.go = Gtk.Button(icon_name="go-up-symbolic", tooltip_text="Send", valign=Gtk.Align.CENTER,
                             css_classes=["circular", "suggested-action"])
        self.go.connect("clicked", lambda *_: self.stop() if self.busy else self.send())
        self.bar = Gtk.Box(spacing=6, css_classes=["ask-bar"], margin_start=20, margin_end=20, margin_bottom=18)
        self.bar.append(self.entry)
        self.bar.append(self.go)

        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        view.add_bottom_bar(Adw.Clamp(child=self.bar, maximum_size=760))
        self.set_content(view)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.check_model()

    # ------------------------------------------------------------ screens

    def welcome(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER, margin_start=20, margin_end=20)
        box.append(Gtk.Image(icon_name="desktop-ai", pixel_size=84, margin_bottom=6))
        box.append(Gtk.Label(label="What can I do for you?", css_classes=["title-1"]))
        box.append(Gtk.Label(label="I'll always ask before changing anything.", css_classes=["dim-label"], margin_bottom=16))
        grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
        for i, (label, text) in enumerate(IDEAS):
            b = Gtk.Button(css_classes=["ask-idea"], child=Gtk.Label(label=label, xalign=0, wrap=True))
            b.connect("clicked", lambda _b, t=text: self.idea(t))
            grid.attach(b, i % 2, i // 2, 1, 1)
        box.append(grid)
        return Adw.Clamp(child=box, maximum_size=560)

    def idea(self, text):
        self.entry.set_text(text)
        if text.endswith((" ", "/")):           # needs finishing by the person
            self.entry.grab_focus()
            self.entry.set_position(-1)
        else:
            self.send()

    def check_model(self):
        def work():
            try:
                state = "ready" if self.client.has(self.cfg.model) else "missing"
            except OllamaError as e:
                state = str(e)
            GLib.idle_add(self.show_state, state)
        threading.Thread(target=work, daemon=True).start()

    def show_state(self, state):
        ready = state == "ready"
        self.bar.set_sensitive(ready)
        if ready:
            self.stack.set_visible_child_name("chat" if self.log.get_first_child() else "welcome")
            self.entry.grab_focus()
            return
        missing = state == "missing"
        self.setup.set_title("One download to go" if missing else "The AI isn't available")
        self.setup.set_description(
            f"The AI model ({self.cfg.model}) needs a one-time download of a few GB. After that it works offline."
            if missing else html.escape(state))
        b = Gtk.Button(label="Download" if missing else "Try Again", halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])
        b.connect("clicked", lambda *_: self.download() if missing else self.check_model())
        self.setup.set_child(b)
        self.stack.set_visible_child_name("setup")

    def download(self):
        progress = Gtk.ProgressBar(show_text=True, text="Starting…", margin_start=60, margin_end=60)
        self.setup.set_child(progress)

        def show(text, part):
            progress.set_text(text[:60])
            progress.pulse() if part is None else progress.set_fraction(part)

        def work():
            try:
                for status, part in self.client.pull(self.cfg.model):
                    text = "Downloading, " + f"{part:.0%}" if part is not None else status.capitalize()
                    GLib.idle_add(show, text, part)
            except OllamaError as e:
                GLib.idle_add(self.show_state, f"The download stopped: {e}")
                return
            self.check_model()
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ conversation

    def new_agent(self):
        """Callbacks carry the conversation they belong to, so a reply that is
        still arriving after "New conversation" is dropped, not shown."""
        self.run_id = getattr(self, "run_id", 0) + 1
        rid = self.run_id
        self.agent = Agent(self.client, self.cfg,
                           lambda s: GLib.idle_add(self.add_text, rid, s),
                           lambda *a: GLib.idle_add(self.add_step, rid, *a),
                           lambda *a: self.approve(rid, *a))

    def reset(self):
        self.stop()
        self.new_agent()
        while child := self.log.get_first_child():
            self.log.remove(child)
        self.reply, self.reply_text = None, ""
        self.set_busy(False)
        self.stack.set_visible_child_name("welcome")
        self.entry.grab_focus()

    def set_busy(self, busy):
        self.busy = busy
        self.go.set_icon_name("media-playback-stop-symbolic" if busy else "go-up-symbolic")
        self.go.set_tooltip_text("Stop" if busy else "Send")

    def label(self, *classes, **kw):
        lab = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True, css_classes=list(classes), **kw)
        self.log.append(lab)
        return lab

    def send(self):
        text = self.entry.get_text().strip()
        if not text or self.busy:
            return
        self.entry.set_text("")
        self.stack.set_visible_child_name("chat")
        self.follow = True
        self.label("ask-user", label=text, halign=Gtk.Align.END, margin_start=60)
        self.set_busy(True)
        self.reply, self.reply_text = None, ""
        self.spinner = Gtk.Spinner(spinning=True, halign=Gtk.Align.START, margin_start=4)
        self.log.append(self.spinner)
        agent, rid = self.agent, self.run_id

        def work():
            error = None
            try:
                agent.ask(text)
            except OllamaError as e:
                error = str(e)
            except Exception as e:
                error = f"Something went wrong: {e}"
            GLib.idle_add(self.finish, rid, error)
        threading.Thread(target=work, daemon=True).start()

    def drop_spinner(self):
        if getattr(self, "spinner", None) and self.spinner.get_parent() is self.log:
            self.log.remove(self.spinner)
        self.spinner = None

    def finish(self, rid, error):
        if rid != self.run_id:
            return
        self.drop_spinner()
        if error:
            self.label("ask-step", "error", label=error)
        self.set_busy(False)
        self.entry.grab_focus()

    def add_text(self, rid, piece):
        if rid != self.run_id:
            return
        if self.reply is None:
            piece = piece.lstrip()
            if not piece:
                return
            self.drop_spinner()
            self.reply, self.reply_text = self.label("ask-reply"), ""
        self.reply_text += piece
        self.reply.set_markup(markup(self.reply_text.rstrip()))
        if self.reply.get_label() == "":        # malformed markup: show it plain
            self.reply.set_text(self.reply_text)

    def add_step(self, rid, label, state, text):
        if rid != self.run_id:
            return
        self.reply = None                       # later text starts a new paragraph
        self.drop_spinner()
        if state == "run":
            self.step = self.label("ask-step", label=f"{label}…")
        elif state == "ok" and getattr(self, "step", None):
            self.step.set_text("✓  " + (text or label))
            self.step = None
        elif state == "error":
            if getattr(self, "step", None):
                self.log.remove(self.step)
                self.step = None
            self.label("ask-step", "error", label=text)
        elif state == "denied":
            self.label("ask-step", label=f"Skipped: {label}")
        self.spinner = Gtk.Spinner(spinning=True, halign=Gtk.Align.START, margin_start=4)
        self.log.append(self.spinner)

    # ------------------------------------------------------------ approvals

    def approve(self, rid, _tool, args, text):
        """Called on the worker thread: show a card and wait for an answer."""
        answer = {"yes": False, "event": threading.Event()}
        GLib.idle_add(self.show_card, rid, text, answer)
        answer["event"].wait()
        return args if answer["yes"] else None

    def show_card(self, rid, text, answer):
        if rid != self.run_id or self.agent.stopped:
            answer["event"].set()
            return
        self.drop_spinner()
        self.reply, self.waiting = None, answer
        head, _, rest = text.partition("\n")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["ask-card"])
        card.append(Gtk.Label(label=head, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, css_classes=["heading"]))
        if rest.strip():
            card.append(Gtk.Label(label=rest.strip(), xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR))
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=4)
        no, yes = Gtk.Button(label="Don't Allow"), Gtk.Button(label="Allow", css_classes=["suggested-action"])

        def decide(ok):
            if answer["event"].is_set():
                return
            self.waiting = None
            card.remove(row)
            card.set_opacity(.65)
            answer["yes"] = ok
            answer["event"].set()
        answer["decide"] = decide
        no.connect("clicked", lambda *_: decide(False))
        yes.connect("clicked", lambda *_: decide(True))
        row.append(no)
        row.append(yes)
        card.append(row)
        self.log.append(card)
        self.follow = True
        # Focus the safe choice, so a stray Enter never approves anything.
        no.grab_focus()

    def stop(self):
        self.agent.stopped = True
        if self.waiting:
            self.waiting["decide"](False)

    def on_key(self, _c, key, _code, mods):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        if key in (Gdk.KEY_n, Gdk.KEY_N) and mods & Gdk.ModifierType.CONTROL_MASK:
            self.reset()
            return True
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.win = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_data(CSS.encode()) if Gtk.get_minor_version() < 12 else css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        # Pressing the shortcut again hides the window, like a launcher.
        if self.win and self.win.get_visible() and self.win.is_active():
            self.win.close()
            return
        if not self.win:
            cfg = config.load()
            self.win = Window(self, cfg, Ollama(cfg.url))
        elif not self.win.busy:
            self.win.check_model()
        self.win.present()


def main():
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
