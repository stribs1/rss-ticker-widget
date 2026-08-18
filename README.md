# rss-ticker-widget

A transparent, borderless GTK3 overlay that shows rotating RSS headlines with
per-article excerpts, on-screen countdowns, and a continuous fade as each
article approaches rotation. Built for an always-on kiosk display (e.g. a
Raspberry Pi driving a screen with a camera feed and a waybar status bar) —
it's meant to sit as an overlay on top of other content, not run as a normal
window.

Two independent parts:

- **`rss-fetch.py`** — polls each configured feed, extracts a plain-text
  excerpt from the article body (handling both `content:encoded` feeds and
  bare `<description>`), and writes a small JSON cache per feed. Meant to
  run on a timer (cron/systemd timer), separate from the display process.
- **`rss-widget.py`** — a GTK3 popup window that reads those JSON caches and
  rotates through headlines with a per-card countdown and fade, staggered so
  multiple feed cards don't all change at once.

## Requirements

- Python 3
- GTK3 + PyGObject (`python3-gi`, `gir1.2-gtk-3.0` on Debian/Ubuntu/Raspberry
  Pi OS)
- No third-party Python packages — both scripts use only the standard
  library plus PyGObject for the display half.

## Setup

1. Copy `rss-feeds.json.example` to `~/.config/rss-feeds.json` and edit it:
   each entry needs a `name`, feed `url`, and a local `cache` path. Add
   `"fetch_full_text": true` on a feed if its RSS body is too thin and you
   want the fetcher to pull the full article page instead (currently only
   implemented for one specific site's page structure in `rss-fetch.py` —
   treat that function as a template, not a generic full-text fetcher).

2. Run the fetcher on a schedule (cron or a systemd timer), e.g. every
   5 minutes:
   ```bash
   python3 rss-fetch.py
   ```

3. Run the widget:
   ```bash
   python3 rss-widget.py
   ```

## Before you run the widget

The window geometry in `rss-widget.py` (`PER_FEED_HEIGHT`, `BASE_HEIGHT`,
`WINDOW_WIDTH`, `CAM_STREAM_BOTTOM`, `WF_PANEL_PI_HEIGHT`,
`BOTTOM_BAR_OVERFLOW_BUFFER`, `SCREEN_MARGIN_FALLBACK`) was measured for one
specific screen resolution and window-manager layout (a portrait display with
a camera stream docked at the top and a taskbar/waybar docked at the bottom).
These are **not auto-detected** — treat every constant near the top of
`main()` as a starting point to re-measure for your own screen and layout.
