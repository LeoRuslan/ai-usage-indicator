#!/usr/bin/env python3
"""Codex quota indicator for Ubuntu panels."""

import math
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("AppIndicator3", "0.1")
gi.require_version("Notify", "0.7")
from gi.repository import AppIndicator3, GLib, Gtk, Notify

from codex_usage import latest_quota, scan_stats

REFRESH_SECONDS = 60
STATS_SECONDS = 900
WARN, DANGER = 75, 90
SPARK = "▁▂▃▄▅▆▇█"
MODEL_NAMES = {
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.2-astra": "GPT-6.2 Astra",
    "gpt-6-astra": "GPT-6 Astra",
    "gpt-6-sol": "GPT-6 Sol",
    "gpt-6.1-sol": "GPT-6.1 Sol",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6-luna": "GPT-6 Luna",
    "gpt-5.6-sol": "GPT-5.6 Sol",
    "gpt-5.6-terra": "GPT-5.6 Terra",
    "gpt-5.6-luna": "GPT-5.6 Luna",
}


def icon(percent):
    percent = max(0, min(100, percent))
    color = "#10a37f" if percent < WARN else "#d97706"
    if percent >= DANGER:
        color = "#dc2626"
    circle = 2 * math.pi * 14
    filled = circle * percent / 100
    directory = Path("/tmp/codex-usage-icons")
    directory.mkdir(exist_ok=True)
    path = directory / f"icon_{percent}.svg"
    path.write_text(f'''<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32">
<circle cx="16" cy="16" r="14" fill="none" stroke="#ffffff22" stroke-width="3"/>
<circle cx="16" cy="16" r="14" fill="none" stroke="{color}" stroke-width="3"
 stroke-dasharray="{filled:.1f} {circle-filled:.1f}" transform="rotate(-90 16 16)"/>
<text x="16" y="20" text-anchor="middle" font-size="9" fill="white">{percent}%</text></svg>''')
    return str(path)


def bar(percent, width=14):
    filled = min(width, int(percent * width / 100))
    return "█" * filled + "░" * (width - filled) + f" {percent}%"


def window_label(minutes):
    if minutes and minutes % 1440 == 0:
        return f"{minutes // 1440}-денна"
    if minutes and minutes % 60 == 0:
        return f"{minutes // 60}-годинна"
    return "Квота"


def window_short(minutes):
    if minutes and minutes % 1440 == 0:
        return f"{minutes // 1440}д"
    if minutes and minutes % 60 == 0:
        return f"{minutes // 60}г"
    return "квота"


def tokens(value):
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.0f}K"
    return str(value)


def spark(values):
    maximum = max(values, default=0)
    return " ".join(SPARK[min(7, int(value * 8 / maximum))] if maximum else "▁" for value in values)


def model_name(model):
    return next((name for key, name in MODEL_NAMES.items()
                 if model == key or model.startswith(key + "-")), model)


def _open_target(target):
    target = str(target)
    if sys.platform == "darwin":
        subprocess.Popen(["open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _format_cost(cost, unpriced):
    if unpriced and not cost:
        return "ціна —"
    return f"${cost:.2f}"


class Indicator:
    def __init__(self):
        self.lock = threading.Lock()
        self.last_stats = 0
        self.warned = self.dangered = False
        Notify.init("Codex Usage")
        self.indicator = AppIndicator3.Indicator.new(
            "codex-usage-indicator", icon(0), AppIndicator3.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        self._menu()
        threading.Thread(target=self._loop, daemon=True).start()

    def _menu(self):
        self.menu = Gtk.Menu()
        title = Gtk.MenuItem(label="📊 Codex Usage Monitor")
        title.set_sensitive(False)
        self.menu.append(title)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.primary = Gtk.MenuItem(label="Квота: —")
        self.primary_reset = Gtk.MenuItem(label="  ↻ —")
        self.secondary = Gtk.MenuItem(label="Додаткова квота: —")
        self.secondary_reset = Gtk.MenuItem(label="  ↻ —")
        self.plan = Gtk.MenuItem(label="План: —")
        for item in (self.primary, self.primary_reset): self.menu.append(item)
        self.menu.append(Gtk.SeparatorMenuItem())
        for item in (self.secondary, self.secondary_reset, self.plan): self.menu.append(item)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.stats_title = Gtk.MenuItem(label="📈 Токени та API-equivalent ціна")
        self.stats_title.set_sensitive(False)
        self.menu.append(self.stats_title)
        waiting = Gtk.MenuItem(label="  ⏳ сканування…")
        self.menu.append(waiting)
        self.stats_items = [waiting]
        self.menu.append(Gtk.SeparatorMenuItem())
        self.status = Gtk.MenuItem(label="⏳ Оновлення…")
        self.status.set_sensitive(False)
        self.menu.append(self.status)
        self.menu.append(Gtk.SeparatorMenuItem())
        refresh = Gtk.MenuItem(label="🔄  Оновити")
        refresh.connect("activate", lambda _: threading.Thread(target=self._refresh, args=(True,), daemon=True).start())
        self.menu.append(refresh)
        dashboard = Gtk.MenuItem(label="🌐  Відкрити вебпанель")
        dashboard.connect("activate", lambda _: threading.Thread(target=self._open_dashboard, daemon=True).start())
        self.menu.append(dashboard)
        sessions = Gtk.MenuItem(label="📁  Відкрити сесії Codex")
        sessions.connect("activate", lambda _: _open_target(Path.home() / ".codex/sessions"))
        self.menu.append(sessions)
        quit_item = Gtk.MenuItem(label="✕  Вийти")
        quit_item.connect("activate", lambda _: Gtk.main_quit())
        self.menu.append(quit_item)
        self.menu.show_all()
        self.indicator.set_menu(self.menu)

    def _open_dashboard(self):
        port = int(os.environ.get("CODEX_DASHBOARD_PORT", 8765))
        url = f"http://127.0.0.1:{port}/"
        probe_url = f"http://127.0.0.1:{port}/api/history"
        is_running = False
        try:
            req = urllib.request.Request(probe_url, method="HEAD")
            with urllib.request.urlopen(req, timeout=0.8):
                is_running = True
        except urllib.error.HTTPError as err:
            if err.code in (200, 503):
                is_running = True
        except OSError:
            pass

        if not is_running:
            subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("dashboard.py")), "--no-browser", "--port", str(port)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            time.sleep(0.5)

        _open_target(url)

    def _loop(self):
        while True:
            self._refresh()
            time.sleep(REFRESH_SECONDS)

    def _refresh(self, force_stats=False):
        if not self.lock.acquire(False):
            return
        try:
            GLib.idle_add(self._show_quota, latest_quota())
            now = time.monotonic()
            if force_stats or now - self.last_stats >= STATS_SECONDS:
                GLib.idle_add(self._show_stats, scan_stats())
                self.last_stats = now
        except Exception as error:
            print(f"[codex-usage] {error}", file=sys.stderr)
            GLib.idle_add(self.status.set_label, "❌ Не вдалося прочитати логи")
        finally:
            self.lock.release()

    def _show_quota(self, quota):
        if not quota:
            self.indicator.set_label("⚠ Codex", "")
            self.status.set_label("❌ Дані Codex не знайдено")
            return False
        first, second = quota["primary"], quota["secondary"]
        used = first["used"]
        self.indicator.set_icon_full(icon(used), f"{used}%")
        self.indicator.set_label(f"{window_short(first['minutes'])}:{first['used']}%" + (
            f" {window_short(second['minutes'])}:{second['used']}%" if second['minutes'] else ""), "")
        self.primary.set_label(f"{window_label(first['minutes'])}: {bar(first['used'])}")
        self.primary_reset.set_label(f"  ↻  {bar(first['remaining'])} (через {first['reset'] or '—'})")
        if second["minutes"]:
            self.secondary.set_label(f"{window_label(second['minutes'])}: {bar(second['used'])}")
            self.secondary_reset.set_label(f"  ↻  {bar(second['remaining'])} (через {second['reset'] or '—'})")
            self.secondary.set_no_show_all(False)
            self.secondary_reset.set_no_show_all(False)
            self.secondary.show()
            self.secondary_reset.show()
        else:
            self.secondary.set_no_show_all(True)
            self.secondary_reset.set_no_show_all(True)
            self.secondary.hide()
            self.secondary_reset.hide()
        self.plan.set_label(f"План: {quota['plan'] or 'невідомо'}")
        stamp = quota["snapshot"].astimezone().strftime("%H:%M:%S") if quota["snapshot"] else "—"
        self.status.set_label(f"✓ snapshot {stamp}")
        self._notify(used)
        return False

    def _show_stats(self, stats):
        for item in self.stats_items: self.menu.remove(item)
        self.stats_items = []
        position = self.menu.get_children().index(self.stats_title) + 1
        if stats:
            rows = [(None, f"  7д: {spark(stats['spark'])}"),
                    ("today", "📅 Сьогодні"), ("week", "📆 Тиждень"),
                    ("month", "🗓 Місяць")]
            rows.extend((f"previous_{index}", f"📁 {stats['previous_names'][f'previous_{index}']}")
                        for index in range(1, 4))
            for key, label in rows:
                if key:
                    values = stats[key]
                    total = values.get("input", 0) + values.get("output", 0)
                    cost_str = _format_cost(values.get("cost", 0.0), values.get("unpriced_calls", 0))
                    label = (f"  {label}: {tokens(total)} · кеш {tokens(values.get('cached', 0))}"
                             f" / {cost_str}")
                item = Gtk.MenuItem(label=label)
                self.menu.insert(item, position)
                self.stats_items.append(item)
                position += 1
                if key:
                    details = Gtk.Menu()
                    for model in values["models"]:
                        total = model["input"] + model["output"]
                        cost = _format_cost(model.get("cost", 0.0), model.get("unpriced_calls", 0))
                        detail = Gtk.MenuItem(label=(
                            f"      {model_name(model['model'])}: {tokens(total)}"
                            f" · кеш {tokens(model['cached'])} / {cost}"))
                        details.append(detail)
                    item.set_submenu(details)
        self.menu.show_all()
        return False

    def _notify(self, used):
        if used >= DANGER and not self.dangered:
            self.warned = self.dangered = True
            note = Notify.Notification.new("🔴 Codex: критичне використання", f"Використано {used}% квоти.", "dialog-warning")
            note.set_urgency(Notify.Urgency.CRITICAL); note.show()
        elif used >= WARN and not self.warned:
            self.warned = True
            Notify.Notification.new("🟡 Codex: високе використання", f"Використано {used}% квоти.", "dialog-information").show()
        elif used < WARN:
            self.warned = self.dangered = False


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    Indicator()
    Gtk.main()


if __name__ == "__main__":
    main()
