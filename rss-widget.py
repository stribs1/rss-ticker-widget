#!/usr/bin/env python3
import json
import os
import re
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

CONFIG_PATH = os.path.expanduser("~/.config/rss-feeds.json")

TRANSPARENT_CSS = b"""
window, .background, scrolledwindow, viewport, box {
    background-color: rgba(0, 0, 0, 0);
    background-image: none;
}
.feed-card {
    background-color: rgba(0, 0, 0, 0.55);
    background-image: none;
}
"""


# Title/body dim continuously across the ENTIRE display window (100% right
# after a rotation, down to FADE_MIN_ALPHA_PCT right before the next one) so
# opacity itself is an at-a-glance "how much time do I have left to read
# this" signal, not just a last-moment warning — reuses the same per-second
# tick that already drives the per-card countdown, no separate animation
# timer or crossfade widget needed. A fade confined to only the final 30s
# was tried first but was imperceptible until the last ~5s (45 percentage
# points spread over 30s is below the per-second JND at high alpha); this
# spreads the same range over the full cycle so the dimming is visible
# throughout. Floored at FADE_MIN_ALPHA_PCT so text stays legible right up
# to the rotation instead of fading to nothing — full 0% alpha at the end
# read as "too aggressive"/hard to read.
FADE_MIN_ALPHA_PCT = 55


class FeedSection:
    def __init__(self, feed, index, stagger_seconds):
        self.name = feed["name"]
        self.cache_path = os.path.expanduser(feed["cache"])
        self.refresh_seconds = feed.get("refresh_seconds", 45)
        self.index = 0
        self._alpha_pct = 100
        self._current_title = ""
        self._current_body = ""

        first_delay = stagger_seconds * (index + 1)
        self.next_rotation_at = time.monotonic() + first_delay

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        header = Gtk.Label()
        header.set_markup(
            f"<span font='Atkinson Hyperlegible 9' foreground='#cccccc'>{GLib.markup_escape_text(self.name)}</span>"
        )
        header.set_xalign(0)
        self.countdown = Gtk.Label()
        self.countdown.set_xalign(1)
        header_row.pack_start(header, True, True, 0)
        header_row.pack_end(self.countdown, False, False, 0)

        self.title = Gtk.Label()
        self.title.set_line_wrap(True)
        self.title.set_max_width_chars(60)
        self.title.set_xalign(0)
        self.title.set_justify(Gtk.Justification.LEFT)

        self.body = Gtk.Label()
        self.body.set_line_wrap(True)
        self.body.set_max_width_chars(80)
        self.body.set_xalign(0)
        self.body.set_justify(Gtk.Justification.LEFT)

        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.box.get_style_context().add_class("feed-card")
        self.box.set_margin_top(6)
        self.box.set_margin_bottom(6)
        self.box.set_margin_start(12)
        self.box.set_margin_end(12)
        self.box.pack_start(header_row, False, False, 0)
        self.box.pack_start(self.title, False, False, 0)
        self.box.pack_start(self.body, False, False, 0)

        self.advance()
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)

    def load_items(self):
        try:
            with open(self.cache_path) as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def advance(self):
        items = self.load_items()
        self._alpha_pct = 100
        if not items:
            self._current_title = ""
            self._current_body = "<span font='Atkinson Hyperlegible 12' foreground='white'>(no headlines cached yet)</span>"
            self.title.set_markup(self._current_title)
            self.body.set_markup(self._current_body)
            return
        self.index %= len(items)
        item = items[self.index]
        title_text = GLib.markup_escape_text(item["title"])
        body_text = GLib.markup_escape_text(item.get("excerpt", ""))
        self._current_title = f"<span font='Atkinson Hyperlegible Bold 16' foreground='white' alpha='100%'>{title_text}</span>"
        self._current_body = f"<span font='Atkinson Hyperlegible 12' foreground='white' alpha='100%'>{body_text}</span>"
        self.title.set_markup(self._current_title)
        self.body.set_markup(self._current_body)
        self.index += 1

    def _apply_fade(self, alpha_pct):
        if alpha_pct == self._alpha_pct:
            return
        self._alpha_pct = alpha_pct
        self.title.set_markup(re.sub(r"alpha='\d+%'", f"alpha='{alpha_pct}%'", self._current_title))
        self.body.set_markup(re.sub(r"alpha='\d+%'", f"alpha='{alpha_pct}%'", self._current_body))

    def tick(self):
        remaining = self.next_rotation_at - time.monotonic()
        if remaining <= 0:
            self.advance()
            self.next_rotation_at += self.refresh_seconds
            remaining = self.next_rotation_at - time.monotonic()

        frac = max(0, min(1, remaining / self.refresh_seconds))
        self._apply_fade(FADE_MIN_ALPHA_PCT + int((100 - FADE_MIN_ALPHA_PCT) * frac))

        mins, secs = divmod(max(0, int(remaining)), 60)
        self.countdown.set_markup(
            f"<span font='Atkinson Hyperlegible 8' foreground='#888888'>{mins}:{secs:02d}</span>"
        )
        return True


# All pixel values below (window position/size, panel heights, margins) were
# measured on one specific screen/window-manager layout (a portrait-rotated
# display with a camera-stream mpv window docked at the top and a taskbar +
# waybar docked at the bottom) — they will not be correct for a different
# screen resolution or layout. Treat every constant in this block as an
# example to replace with your own measurements.
PER_FEED_HEIGHT = 300
BASE_HEIGHT = 200
WINDOW_WIDTH = 1080
# Y-offset where this widget's window starts — set to the bottom edge of
# whatever occupies the top of your screen (e.g. a camera stream), or 0 if
# the widget should start at the top.
CAM_STREAM_BOTTOM = 384
WAYBAR_CONFIG_PATH = os.path.expanduser("~/.config/waybar/config")

# Height (in px) of any top-level taskbar/panel docked at the bottom of the
# screen that isn't captured by a readable config (e.g. wf-panel-pi on
# Raspberry Pi OS has no config height value at all) — measured empirically
# via a screenshot + pixel scan. Set to 0 if you have no such panel.
WF_PANEL_PI_HEIGHT = 45
# Extra buffer (px) added on top of any bottom-docked bar whose configured
# height understates its actual rendered size (e.g. a waybar module that
# renders multi-line text not clipped to its "height" setting). Set to 0 if
# not applicable.
BOTTOM_BAR_OVERFLOW_BUFFER = 100
SCREEN_MARGIN_FALLBACK = 220


def get_waybar_bottom_extent():
    # A bottom-anchored waybar bar overlaps the screen bottom by (height +
    # margin-bottom); if any of your bars have dynamic height, read the live
    # config instead of hardcoding a value that will go stale.
    try:
        with open(WAYBAR_CONFIG_PATH) as f:
            bars = json.load(f)
        return max(
            bar.get("height", 0) + bar.get("margin-bottom", 0)
            for bar in bars
            if bar.get("position") == "bottom"
        )
    except Exception:
        return 0


def main():
    with open(CONFIG_PATH) as f:
        feeds = json.load(f)

    screen = Gdk.Screen.get_default()
    screen_margin = max(
        SCREEN_MARGIN_FALLBACK,
        WF_PANEL_PI_HEIGHT + get_waybar_bottom_extent() + BOTTOM_BAR_OVERFLOW_BUFFER,
    )
    window_height = min(
        screen.get_height() - CAM_STREAM_BOTTOM - screen_margin,
        BASE_HEIGHT + PER_FEED_HEIGHT * len(feeds),
    )

    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    win.set_default_size(WINDOW_WIDTH, window_height)
    win.move(0, CAM_STREAM_BOTTOM)
    win.connect("destroy", Gtk.main_quit)

    visual = screen.get_rgba_visual()
    if visual:
        win.set_visual(visual)

    provider = Gtk.CssProvider()
    provider.load_from_data(TRANSPARENT_CSS)
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    # set_default_size() on the POPUP window is only an initial-show hint —
    # nothing enforces it afterward (no WM for override-redirect windows), so
    # once label text changes on a rotation tick the window renegotiates its
    # natural size and grows to fit content, overlapping whatever's docked
    # below it. A hard size_request on the scroller is what actually caps it.
    scroller.set_size_request(WINDOW_WIDTH, window_height)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    # Dedicated gap below whatever occupies the top of the screen, independent
    # of each card's own margin. Measured empirically (via screenshot + pixel
    # scan) against the actual rendered bottom edge of that content, which can
    # differ from its configured/nominal geometry.
    outer.set_margin_top(26)

    # Stagger interval is refresh_seconds/num_feeds, not a fixed constant —
    # a fixed 60s stagger with 7 feeds on a 300s cycle only has 5 unique
    # 60s slots, so cards 5 and 6 permanently collided with cards 0 and 1's
    # phase after the first rotation, breaking the top-to-bottom order the
    # user wanted (looked "random" once the cycle repeated). Dividing the
    # cycle evenly across however many feeds exist guarantees every card
    # gets its own permanent, non-colliding slot, so the top-to-bottom fade
    # order repeats identically forever. Assumes all feeds share the same
    # refresh_seconds (currently true — all 300s).
    shared_refresh = feeds[0].get("refresh_seconds", 300) if feeds else 300
    stagger_seconds = shared_refresh / len(feeds) if feeds else shared_refresh

    for i, feed in enumerate(feeds):
        if i > 0:
            outer.pack_start(Gtk.Separator(), False, False, 0)
        section = FeedSection(feed, i, stagger_seconds)
        outer.pack_start(section.box, False, False, 0)

    scroller.add(outer)
    win.add(scroller)

    win.show_all()
    win.move(0, CAM_STREAM_BOTTOM)
    Gtk.main()


if __name__ == "__main__":
    main()
