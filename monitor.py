#!/usr/bin/env python3
"""
Sleduje rezervačný kalendár Ski Klubu Velké Meziříčí (skivm.jdesenato.cz)
a cez Telegram hlási zmeny v slotoch snowboardových inštruktorov
na najbližších N dní.

Premenné prostredia:
  TELEGRAM_BOT_TOKEN   token bota od @BotFather (povinné na posielanie)
  TELEGRAM_CHAT_ID     tvoje chat ID (povinné na posielanie)
  DAYS_AHEAD           koľko dní dopredu sledovať (predvolené 14)
  CATEGORY             2 = Snowboardingová škola (predvolené)
  SUBTYPE              ak je nastavené (napr. 9), sleduje len jedného inštruktora
  STATE_FILE           kde sa drží posledný stav (predvolené state.json)
  DRY_RUN              "1" = nič neposiela, len vypíše správu
"""

from __future__ import annotations

import html
import json
import time
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://skivm.jdesenato.cz/index.php"
TZ = ZoneInfo("Europe/Prague")

DAY_START_MIN = 7 * 60   # kalendár začína o 7:00
PX_PER_HOUR = 40         # 1 hodina = 40 px v tabuľke
STEP_MIN = 15            # rozlíšenie pri porovnávaní

STATUS_LABELS = {
    "closed": "zavreté",
    "free": "VOĽNO",
    "reserved": "rezervované",
    "group": "skupinová rez.",
    "unknown": "?",
}
STATUS_ICONS = {
    "closed": "⚫",
    "free": "🟢",
    "reserved": "🔴",
    "group": "🟠",
    "unknown": "⚪",
}
CZ_DAYS = ["po", "ut", "st", "št", "pi", "so", "ne"]


# --------------------------------------------------------------------------
# Stiahnutie a parsovanie
# --------------------------------------------------------------------------

FETCH_ATTEMPTS = 4
FETCH_WAIT_S = 20


class SiteUnavailable(Exception):
    """Stránka školy nie je dostupná (timeout, výpadok, 5xx)."""


def fetch_week(day: date) -> str:
    params = {
        "date": day.strftime("%d-%m-%Y"),
        "view": "reservations",
        "subview": "week",
        "type": "2",
    }
    subtype = os.environ.get("SUBTYPE")
    if subtype:
        params["subtype"] = subtype
    else:
        params["category"] = os.environ.get("CATEGORY", "2")

    last_err = None
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            r = requests.get(
                BASE_URL,
                params=params,
                timeout=(15, 30),  # (pripojenie, čítanie)
                headers={"User-Agent": "Mozilla/5.0 (snowboard-slot-monitor; osobne pouzitie)"},
            )
            if r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r.content.decode("cp1250", errors="replace")
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            last_err = e
            print(f"Pokus {attempt}/{FETCH_ATTEMPTS} zlyhal: {type(e).__name__}: {e}", file=sys.stderr)
            if attempt < FETCH_ATTEMPTS:
                time.sleep(FETCH_WAIT_S * attempt)
    raise SiteUnavailable(str(last_err))


def _px(style: str) -> int:
    m = re.search(r"width\s*:\s*(\d+)\s*px", style or "")
    return int(m.group(1)) if m else 0


def _classify(title: str) -> tuple[str, str]:
    """Vráti (stav, detail) podľa title atribútu bunky."""
    t = (title or "").strip()
    low = t.lower()
    if low.startswith("zavřeno") or "nelze rezervovat" in low:
        return "closed", ""
    if low.startswith("volný") or low.startswith("volny"):
        return "free", ""
    if "skupinov" in low.split(":")[0]:
        return "group", _detail(t)
    if low.startswith("rezervace") or "rezervace" in low.split(":")[0]:
        return "reserved", _detail(t)
    return "unknown", t


def _detail(title: str) -> str:
    m = re.search(r"\((.*)\)", title)
    return m.group(1).strip() if m else ""


def _hhmm_to_min(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def parse_week(page: str) -> dict:
    """
    Vráti {(inštruktor, 'YYYY-MM-DD'): [(start_min, end_min, stav, detail), ...]}
    """
    soup = BeautifulSoup(page, "html.parser")
    result: dict[tuple[str, str], list] = {}

    for row in soup.select('tr[id^="weekRow_"]'):
        title = row.get("title", "")
        if ">" not in title:
            continue
        school, instructor = [p.strip() for p in title.split(">", 1)]
        if "snowboard" not in school.lower():
            continue
        instructor = instructor.rstrip(". ").strip()

        link = row.select_one("a.week_view_subtype_label[href*='date=']")
        m = re.search(r"date=(\d{2})-(\d{2})-(\d{4})", link["href"] if link else "")
        if not m:
            continue
        d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))

        cells = row.select("table.reserv_week_view_day_row td.reserv_week_view_day_row_td")
        segments = []
        pos = DAY_START_MIN
        for cell in cells:
            width_min = _px(cell.get("style", "")) * 60 // PX_PER_HOUR
            status, detail = _classify(cell.get("title", ""))
            start, end = pos, pos + width_min
            tm = re.search(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", cell.get("title", ""))
            if tm:  # presné časy z tooltipu majú prednosť pred šírkou bunky
                start, end = _hhmm_to_min(tm.group(1)), _hhmm_to_min(tm.group(2))
            segments.append((start, end, status, detail))
            pos = max(pos + width_min, end)
        result[(instructor, d.isoformat())] = segments

    return result


def to_slots(segments: list) -> dict[int, list]:
    """Rozdelí segmenty na 15-minútové sloty: {minúta: [stav, detail]}."""
    slots = {}
    for start, end, status, detail in segments:
        t = start - start % STEP_MIN
        while t < end:
            if t >= start or t + STEP_MIN > start:
                slots[t] = [status, detail]
            t += STEP_MIN
    return slots


def collect(today: date, days_ahead: int) -> dict:
    """Stiahne potrebné týždne a vráti stav pre dni [today, today+days_ahead)."""
    last = today + timedelta(days=days_ahead - 1)
    week_starts = []
    d = today - timedelta(days=today.weekday())
    while d <= last:
        week_starts.append(d)
        d += timedelta(days=7)

    state: dict[str, dict] = {}
    for ws in week_starts:
        parsed = parse_week(fetch_week(ws))
        for (instructor, iso), segs in parsed.items():
            if not (today.isoformat() <= iso <= last.isoformat()):
                continue
            state.setdefault(iso, {})[instructor] = {
                str(k): v for k, v in sorted(to_slots(segs).items())
            }
    return state


# --------------------------------------------------------------------------
# Porovnanie
# --------------------------------------------------------------------------

def fmt_min(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def fmt_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{CZ_DAYS[d.weekday()]} {d.day}.{d.month}."


def merge_ranges(items: list[tuple[int, tuple]]) -> list[tuple[int, int, tuple]]:
    """Zlúči susedné sloty s rovnakým kľúčom do intervalov."""
    out = []
    for minute, key in sorted(items):
        if out and out[-1][1] == minute and out[-1][2] == key:
            out[-1] = (out[-1][0], minute + STEP_MIN, key)
        else:
            out.append((minute, minute + STEP_MIN, key))
    return out


def diff(old: dict, new: dict) -> list[dict]:
    """
    Porovná dva stavy. Porovnávajú sa len dni, ktoré sú v oboch
    (deň, ktorý práve vypadol z okna / pribudol, nie je zmena).
    """
    changes = []
    for iso in sorted(k for k in set(old) & set(new) if not k.startswith("_")):
        o_day, n_day = old[iso], new[iso]
        for instructor in sorted(set(o_day) | set(n_day)):
            o = o_day.get(instructor, {})
            n = n_day.get(instructor, {})
            changed = []
            for k in set(o) | set(n):
                ov = tuple(o.get(k, ["closed", ""]))
                nv = tuple(n.get(k, ["closed", ""]))
                if ov[0] != nv[0] or (nv[0] in ("reserved", "group") and ov[1] != nv[1]):
                    changed.append((int(k), (ov[0], nv[0], nv[1])))
            for start, end, (os_, ns, det) in merge_ranges(changed):
                changes.append({
                    "date": iso, "instructor": instructor,
                    "start": start, "end": end,
                    "old": os_, "new": ns, "detail": det,
                })
    return changes


def day_overview(day_slots: dict) -> str:
    """Krátky prehľad dňa, napr. '09–10 🔴 · 10–12 🔴 · 15–18 🟢'."""
    items = [(int(k), (v[0],)) for k, v in day_slots.items() if v[0] != "closed"]
    parts = []
    for s, e, (st,) in merge_ranges(items):
        parts.append(f"{fmt_min(s)}–{fmt_min(e)} {STATUS_ICONS.get(st, '')}")
    return " · ".join(parts) if parts else "nemá čas"


# --------------------------------------------------------------------------
# Správy a Telegram
# --------------------------------------------------------------------------

def build_change_message(changes: list[dict], new: dict) -> str:
    lines = ["🏂 <b>Zmena v rozpise snowboardu</b>", ""]
    by_key: dict[tuple, list] = {}
    for c in changes:
        by_key.setdefault((c["date"], c["instructor"]), []).append(c)
    for (iso, instructor), cs in by_key.items():
        lines.append(f"<b>{html.escape(instructor)}</b> – {fmt_date(iso)}")
        for c in cs:
            o, n = c["old"], c["new"]
            line = (f"  {fmt_min(c['start'])}–{fmt_min(c['end'])}: "
                    f"{STATUS_LABELS[o]} → {STATUS_ICONS[n]} <b>{STATUS_LABELS[n]}</b>")
            if c["detail"] and n in ("reserved", "group"):
                line += f" <i>({html.escape(c['detail'])})</i>"
            lines.append(line)
        lines.append(f"  <i>celý deň: {day_overview(new[iso].get(instructor, {}))}</i>")
        lines.append("")
    lines.append(f'<a href="{BASE_URL}?view=reservations&amp;type=2&amp;category=2">Otvoriť kalendár</a>')
    return "\n".join(lines)


def build_start_message(state: dict) -> str:
    lines = ["🏂 <b>Monitor snowboardu beží</b>",
             f"Sledujem {len(state)} dní dopredu. Aktuálne voľné sloty:", ""]
    any_free = False
    for iso in sorted(state):
        for instructor, slots in sorted(state[iso].items()):
            free = [(int(k), ("free",)) for k, v in slots.items() if v[0] == "free"]
            if free:
                any_free = True
                rng = ", ".join(f"{fmt_min(s)}–{fmt_min(e)}" for s, e, _ in merge_ranges(free))
                lines.append(f"🟢 {fmt_date(iso)} <b>{html.escape(instructor)}</b>: {rng}")
    if not any_free:
        lines.append("(žiadne)")
    return "\n".join(lines)


def send_telegram(text: str) -> None:
    if os.environ.get("DRY_RUN") == "1":
        print("---- DRY RUN, správa by bola: ----")
        print(text)
        return
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    # Telegram má limit 4096 znakov na správu
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > 3900:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        chunks.append(cur)
    for chunk in chunks:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": chunk, "parse_mode": "HTML",
                  "disable_web_page_preview": "true"},
            timeout=30,
        )
        if not r.ok:
            raise RuntimeError(f"Telegram chyba {r.status_code}: {r.text}")


# --------------------------------------------------------------------------

ALERT_AFTER_FAILURES = 3  # po koľkých nevydarených behoch za sebou poslať upozornenie


def load_state(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True),
                    encoding="utf-8")


def handle_unavailable(state_file: Path, old: dict | None, err: Exception) -> int:
    """Stránka nedostupná: nehlásiť hneď, až keď to trvá viac behov."""
    print(f"::warning::Stránka školy nie je dostupná: {err}")
    if old is None:
        return 0  # ešte nemáme ani prvý stav, skúsime nabudúce
    meta = old.setdefault("_meta", {})
    meta["failures"] = meta.get("failures", 0) + 1
    if meta["failures"] == ALERT_AFTER_FAILURES:
        send_telegram(f"⚠️ Monitor snowboardu sa už {ALERT_AFTER_FAILURES}× za sebou "
                      f"nevedel pripojiť na stránku školy. Skúšam ďalej, ozvem sa, "
                      f"keď to zase pôjde.")
    save_state(state_file, old)
    return 0


def main() -> int:
    days_ahead = int(os.environ.get("DAYS_AHEAD", "14"))
    state_file = Path(os.environ.get("STATE_FILE", "state.json"))
    today = datetime.now(TZ).date()
    old = load_state(state_file)

    try:
        new = collect(today, days_ahead)
    except SiteUnavailable as e:
        return handle_unavailable(state_file, old, e)

    n_rows = sum(len(v) for v in new.values())
    if n_rows == 0:
        # Stránka odpovedala, ale bez snowboardových riadkov = asi zmenila vzhľad.
        print("Nenašiel som žiadne snowboardové riadky – stav neukladám.", file=sys.stderr)
        return 1
    print(f"Načítané: {len(new)} dní, {n_rows} riadkov inštruktor×deň.")

    if old is None:
        send_telegram(build_start_message(new))
    else:
        if old.get("_meta", {}).get("failures", 0) >= ALERT_AFTER_FAILURES:
            send_telegram("✅ Stránka školy je znova dostupná, monitor pokračuje.")
        changes = diff(old, new)
        print(f"Zmien: {len(changes)}")
        if changes:
            send_telegram(build_change_message(changes, new))

    save_state(state_file, new)  # bez _meta = počítadlo chýb sa vynuluje
    return 0


if __name__ == "__main__":
    sys.exit(main())
