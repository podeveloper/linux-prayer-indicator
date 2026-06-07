"""GTK AppIndicator app: top-bar countdown to the next prayer."""

from __future__ import annotations

import signal
import sys
from datetime import date, datetime, timedelta

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Notify", "0.7")

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator3
except (ValueError, ImportError):  # pragma: no cover - fallback for old systems
    gi.require_version("AppIndicator3", "0.1")
    from gi.repository import AppIndicator3  # type: ignore[no-redef]

from gi.repository import GLib, Gtk, Notify  # noqa: E402

from . import __version__
from .config import Config, load
from .praytimes import PRAYER_KEYS, compute_prayer_times, hours_to_dt

# Colored circle glyphs prefixed to the label.
COLOR_RED = "\U0001F534"     # 🔴
COLOR_YELLOW = "\U0001F7E1"  # 🟡
COLOR_GREEN = "\U0001F7E2"   # 🟢

ONE_HOUR_SECONDS = 3600

LABELS = {
    "tr": {
        "fajr": "İmsak",
        "sunrise": "Güneş",
        "dhuhr": "Öğle",
        "asr": "İkindi",
        "maghrib": "Akşam",
        "isha": "Yatsı",
        "next": "Sonraki",
        "refresh": "Yenile",
        "about": "Hakkında",
        "quit": "Çıkış",
        "title": "Namaz Vakti",
        "enter": "{name} vakti girdi",
        "before": "{name} vaktine {minutes} dk kaldı",
        "about_body": (
            "Linux Prayer Indicator v{version}\n"
            "Konum: {location}\n\n"
            "Vakitler yerel astronomik hesapla (PrayTimes.org) "
            "bulunur. İnternet/API gerekmez.\n\n"
            "https://github.com/podeveloper/linux-prayer-indicator"
        ),
    },
    "en": {
        "fajr": "Fajr",
        "sunrise": "Sunrise",
        "dhuhr": "Dhuhr",
        "asr": "Asr",
        "maghrib": "Maghrib",
        "isha": "Isha",
        "next": "Next",
        "refresh": "Refresh",
        "about": "About",
        "quit": "Quit",
        "title": "Prayer Time",
        "enter": "{name} has started",
        "before": "{minutes} min until {name}",
        "about_body": (
            "Linux Prayer Indicator v{version}\n"
            "Location: {location}\n\n"
            "Prayer times are computed locally using the PrayTimes.org "
            "algorithm. No network is used.\n\n"
            "https://github.com/podeveloper/linux-prayer-indicator"
        ),
    },
}


class PrayerIndicator:
    APP_ID = "linux-prayer-indicator"
    ICON = "appointment-soon"

    def __init__(self, config: Config) -> None:
        self.config = config
        self.strings = LABELS.get(config.display.language, LABELS["en"])

        Notify.init(self.strings["title"])

        self.indicator = AppIndicator3.Indicator.new(
            self.APP_ID,
            self.ICON,
            AppIndicator3.IndicatorCategory.APPLICATION_STATUS,
        )
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        self.indicator.set_title(self.strings["title"])
        self.indicator.set_label("--:--", f"{COLOR_GREEN} 00:00")

        self._build_menu()
        self._notified: set[tuple[str, str, str]] = set()

        self.update()
        GLib.timeout_add_seconds(self.config.display.tick_seconds, self._tick)

    # ----- UI construction --------------------------------------------

    def _build_menu(self) -> None:
        self.menu = Gtk.Menu()

        self.next_item = Gtk.MenuItem(label=f"{self.strings['next']}: …")
        self.next_item.set_sensitive(False)
        self.menu.append(self.next_item)
        self.menu.append(Gtk.SeparatorMenuItem())

        self.prayer_items: dict[str, Gtk.MenuItem] = {}
        for key in PRAYER_KEYS:
            item = Gtk.MenuItem(label=f"{self.strings[key]}: …")
            item.set_sensitive(False)
            self.menu.append(item)
            self.prayer_items[key] = item

        self.menu.append(Gtk.SeparatorMenuItem())

        refresh = Gtk.MenuItem(label=self.strings["refresh"])
        refresh.connect("activate", lambda *_: self.update())
        self.menu.append(refresh)

        about = Gtk.MenuItem(label=self.strings["about"])
        about.connect("activate", self._on_about)
        self.menu.append(about)

        quit_item = Gtk.MenuItem(label=self.strings["quit"])
        quit_item.connect("activate", lambda *_: Gtk.main_quit())
        self.menu.append(quit_item)

        self.menu.show_all()
        self.indicator.set_menu(self.menu)

    # ----- tick loop --------------------------------------------------

    def _tick(self) -> bool:
        self.update()
        return True

    def update(self) -> None:
        now = datetime.now()
        today = now.date()
        yesterday = today - timedelta(days=1)
        tomorrow = today + timedelta(days=1)

        cfg = self.config
        yesterday_times = compute_prayer_times(yesterday, cfg.location, cfg.method, cfg.temkin)
        today_times = compute_prayer_times(today, cfg.location, cfg.method, cfg.temkin)
        tomorrow_times = compute_prayer_times(tomorrow, cfg.location, cfg.method, cfg.temkin)

        for key in PRAYER_KEYS:
            dt = hours_to_dt(today, today_times[key])
            self.prayer_items[key].set_label(
                f"{self.strings[key]}: {dt.strftime('%H:%M')}"
            )

        sequence: list[tuple[datetime, str, date]] = []
        for d, times in (
            (yesterday, yesterday_times),
            (today, today_times),
            (tomorrow, tomorrow_times),
        ):
            for key in PRAYER_KEYS:
                sequence.append((hours_to_dt(d, times[key]), key, d))
        sequence.sort(key=lambda x: x[0])

        prev_dt: datetime | None = None
        next_dt: datetime | None = None
        next_key: str | None = None
        next_date: date | None = None
        for dt, key, d in sequence:
            if dt <= now:
                prev_dt = dt
            else:
                next_dt, next_key, next_date = dt, key, d
                break

        assert next_dt is not None and next_key is not None and next_date is not None
        assert prev_dt is not None

        remaining_seconds = (next_dt - now).total_seconds()
        interval_seconds = (next_dt - prev_dt).total_seconds()
        elapsed_seconds = interval_seconds - remaining_seconds

        glyph = self._color_glyph(remaining_seconds, elapsed_seconds, interval_seconds)

        total_min = int(remaining_seconds // 60)
        hours = total_min // 60
        minutes = total_min % 60
        label = f"{glyph} {hours:02d}:{minutes:02d}"

        self.indicator.set_label(label, f"{COLOR_GREEN} 00:00")
        self.next_item.set_label(
            f"{self.strings['next']}: {self.strings[next_key]} "
            f"({next_dt.strftime('%H:%M')})"
        )

        self._maybe_notify(now, next_dt, next_key, next_date)

    @staticmethod
    def _color_glyph(
        remaining_seconds: float,
        elapsed_seconds: float,
        interval_seconds: float,
    ) -> str:
        if remaining_seconds < ONE_HOUR_SECONDS:
            return COLOR_RED
        if elapsed_seconds < interval_seconds / 2.0:
            return COLOR_GREEN
        return COLOR_YELLOW

    # ----- notifications ----------------------------------------------

    def _maybe_notify(
        self,
        now: datetime,
        next_dt: datetime,
        next_key: str,
        next_date: date,
    ) -> None:
        delta_min = (next_dt - now).total_seconds() / 60.0
        date_iso = next_date.isoformat()
        before = float(self.config.display.notify_before_minutes)

        if before > 0 and (before - 1.0) <= delta_min <= before:
            key = (date_iso, next_key, f"pre{int(before)}")
            if key not in self._notified:
                self._notified.add(key)
                self._notify(
                    self.strings["before"].format(
                        name=self.strings[next_key],
                        minutes=int(before),
                    ),
                    next_dt.strftime("%H:%M"),
                )

        if -0.5 <= delta_min <= 0.5:
            key = (date_iso, next_key, "enter")
            if key not in self._notified:
                self._notified.add(key)
                self._notify(
                    self.strings["enter"].format(name=self.strings[next_key]),
                    next_dt.strftime("%H:%M"),
                )

        cutoff = (now.date() - timedelta(days=3)).isoformat()
        self._notified = {k for k in self._notified if k[0] >= cutoff}

    def _notify(self, title: str, body: str) -> None:
        try:
            n = Notify.Notification.new(title, body, self.ICON)
            n.set_urgency(Notify.Urgency.NORMAL)
            n.show()
        except Exception as exc:  # pragma: no cover
            print(f"[prayer-indicator] notify failed: {exc}", file=sys.stderr)

    # ----- about ------------------------------------------------------

    def _on_about(self, *_args: object) -> None:
        dlg = Gtk.MessageDialog(
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=self.strings["title"],
        )
        dlg.format_secondary_text(
            self.strings["about_body"].format(
                version=__version__,
                location=self.config.location.name,
            )
        )
        dlg.run()
        dlg.destroy()


def main() -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    config = load()
    PrayerIndicator(config)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
