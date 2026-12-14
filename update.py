#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Розклад уроків 9 групи ВХПТУ №5 (м. Вінниця) -> JSON для KWGT-віджета.

Пишеться з нуля, тільки стандартна бібліотека Python.

Що робить:
  1. Тягне сторінку розкладу https://vhptu5.vn.ua/rozklad-zanyat/
  2. Знаходить таблицю потрібної групи (заголовок "<n> група" перед таблицею)
  3. Тягне сторінку замін https://vhptu5.vn.ua/zaminy/
     і витягує рядки виду "9 гр. – 1,2 Пилявець М.С."
  4. Пише data/w1.json ... data/w7.json, де число = df(f) у KWGT
     (ISO день тижня: 1 = понеділок ... 7 = неділя)
  5. У кожному файлі головне поле .list — готовий текст для віджета:
       "1. Тен.монтажу СТСіУ Дремлюга С О · каб. 108"
     Заміна повністю замінює урок. Скрипт сам шукає по всьому розкладу
     коледжу, які уроки веде викладач-замінник, і підставляє його предмет
     та найчастіший для нього кабінет:
       "1. Географія Пилявець М.С. · каб. 205"
     Якщо такого викладача в розкладі немає — лишається тільки його ім'я.

Заміни застосовуються, тільки якщо дата на сторінці замін — сьогодні
або завтра за Києвом. Вчорашні заміни (сторінку ще не оновили) не чіпають,
щоб не зіпсувати такий самий день наступного тижня.

KWGT-формула для віджета:
  $wg("https://raw.githubusercontent.com/Jelezkaa/Roskladyrokov/main/data/w"+df(f)+".json", json, ".list")$
"""

import collections
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEDULE_URL = os.environ.get("SCHEDULE_URL", "https://vhptu5.vn.ua/rozklad-zanyat/")
SUBSTITUTIONS_URL = os.environ.get(
    "SUBSTITUTIONS_URL", "https://vhptu5.vn.ua/zaminy/")
GROUP = os.environ.get("GROUP", "9").strip()
OUT_DIR = Path(os.environ.get("OUT_DIR", "data"))


def kyiv_today():
    """Сьогоднішня дата за Києвом (з fallback без tzdata, напр. у Termux)."""
    try:
        return datetime.now(ZoneInfo("Europe/Kyiv")).date()
    except Exception:
        import calendar

        now_utc = datetime.now(timezone.utc)

        def last_sunday(year, month):
            day = calendar.monthrange(year, month)[1]
            while datetime(year, month, day).weekday() != 6:  # 6 = неділя
                day -= 1
            return day

        dst_start = datetime(now_utc.year, 3, last_sunday(now_utc.year, 3), 1)
        dst_end = datetime(now_utc.year, 10, last_sunday(now_utc.year, 10), 1)
        offset = 3 if dst_start <= now_utc.replace(tzinfo=None) < dst_end else 2
        return (now_utc + timedelta(hours=offset)).date()

DAY_NAMES = {
    1: "Понеділок",
    2: "Вівторок",
    3: "Середа",
    4: "Четвер",
    5: "П’ятниця",
    6: "Субота",
    7: "Неділя",
}


def fetch(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Roskladyrokov/1.0 (+github-actions)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def clean(text):
    """Прибирає службові бек-слеші сайту і зводить пробіли в один."""
    text = text.replace("\xa0", " ")
    text = text.replace("\\", "/")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*/\s*", "/", text)
    return text.strip().strip("/").strip()


class PageParser(HTMLParser):
    """Збирає всі таблиці сторінки разом із заголовками '<n> група' перед ними."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []        # [(group_or_None, [[cell, ...], ...]), ...]
        self.all_text = []      # весь текст сторінки (для дати замін)
        self._strong = None
        self._pending_group = None
        self._table_group = None
        self._table = None
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "strong":
            self._strong = []
        elif tag == "table":
            self._table_group = self._pending_group
            self._pending_group = None
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append("\n")

    def handle_endtag(self, tag):
        if tag == "strong" and self._strong is not None:
            text = clean("".join(self._strong))
            m = re.fullmatch(r"(\d+)\s+група", text)
            if m:
                self._pending_group = m.group(1)
            self._strong = None
        elif tag == "table" and self._table is not None:
            self.tables.append((self._table_group, self._table))
            self._table = None
            self._table_group = None
        elif tag == "tr" and self._row is not None:
            self._table.append(self._row)
            self._row = None
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append("".join(self._cell))
            self._cell = None

    def handle_data(self, data):
        self.all_text.append(data)
        if self._strong is not None:
            self._strong.append(data)
        if self._cell is not None:
            self._cell.append(data)


def parse_page(html):
    parser = PageParser()
    parser.feed(html)
    parser.close()
    return parser


def parse_schedule(html, group):
    """Повертає {weekday 1..5: [{n, subject, room}, ...]} для групи group."""
    parser = parse_page(html)
    table = None
    for table_group, rows in parser.tables:
        if table_group != group or not rows:
            continue
        header = [clean(c).upper() for c in rows[0]]
        if len(header) >= 11 and "ПОНЕДІЛОК" in header[1]:
            table = rows
            break
    if table is None:
        raise RuntimeError(f"таблицю групи {group!r} не знайдено на сторінці розкладу")

    days = {weekday: [] for weekday in range(1, 6)}
    for row in table[1:]:
        number = clean(row[0]) if row else ""
        if not number.isdigit():
            continue
        n = int(number)
        for weekday in range(1, 6):
            subj_idx = 1 + (weekday - 1) * 2
            room_idx = subj_idx + 1
            subject = clean(row[subj_idx]) if len(row) > subj_idx else ""
            room = clean(row[room_idx]) if len(row) > room_idx else ""
            days[weekday].append({"n": n, "subject": subject, "room": room})
    return days


INITIALS_RE = re.compile(r"[A-ZА-ЯІЇЄҐ]\.?(?:[A-ZА-ЯІЇЄҐ]\.?)?")


def normalize_key(text):
    """'Пилявець М.С.' / 'Пилявець М С' -> 'пилявецьмс' (для пошуку викладача)."""
    return re.sub(r"[^a-zа-яіїєґ0-9]", "", text.lower())


def split_subject_teacher(text):
    """'Географія Пилявець М С' -> ('Географія', 'Пилявець М С').

    Викладач у кінці клітинки: прізвище (може бути парою через /) плюс
    ініціали літерами з крапками. Без викладача ('Виховна година',
    'Виробниче навчання') повертає None.
    """
    toks = clean(text).split()
    if len(toks) < 2:
        return None
    i = len(toks)
    while i > 0 and INITIALS_RE.fullmatch(toks[i - 1]):
        i -= 1
    if i == len(toks):
        # ініціалів немає: викладач — останній токен (є / або з великої)
        last = toks[-1]
        if "/" in last or (last[0].isupper() and len(last) > 1):
            i -= 1
        else:
            return None
    elif i == 0:
        return None
    else:
        last = toks[i - 1]
        if "/" in last or (last[0].isupper() and len(last) > 1):
            i -= 1
        else:
            return None
    if i <= 0 or i >= len(toks):
        return None
    return " ".join(toks[:i]), " ".join(toks[i:])


def build_teacher_directory(html):
    """{ключ викладача: Counter({(предмет, кабінет): кількість})}

    По всіх групах сторінки розкладу: саме так знаходиться предмет із
    кабінетом для викладача-замінника, якого у нашій групі в розкладі
    може взагалі не бути (як Пилявець у 9 групі).
    """
    parser = parse_page(html)
    directory = collections.defaultdict(collections.Counter)
    for _group, rows in parser.tables:
        for row in rows[1:]:
            for idx in range(1, len(row), 2):
                parsed = split_subject_teacher(row[idx])
                if not parsed:
                    continue
                subject, teacher = parsed
                room = clean(row[idx + 1]) if idx + 1 < len(row) else ""
                directory[normalize_key(teacher)][(subject, room)] += 1
    return dict(directory)


def split_replacement_who(who):
    """'Цопа С.Л. (фізкультура)' -> ('Цопа С.Л.', 'фізкультура')."""
    match = re.search(r"\(([^)]+)\)\s*$", who)
    if match:
        return who[:match.start()].strip(), match.group(1).strip()
    return who.strip(), None


def lookup_replacement(who, directory):
    """Знайти предмет+кабінет викладача-замінника в довіднику розкладу.

    Повертає (предмет, кабінет, ім'я як на сторінці замін) або None,
    якщо викладача в розкладі коледжу немає.
    """
    display_who, subject_hint = split_replacement_who(who)
    if not directory:
        return None
    counter = directory.get(normalize_key(display_who))
    if counter is None:
        # запасний шлях: збіг тільки за прізвищем (без ініціалів тощо)
        surname = normalize_key(
            re.split(r"[\s/]+", display_who.strip())[0]) if display_who else ""
        counter = collections.Counter()
        for key, values in directory.items():
            if surname and key.startswith(surname):
                counter.update(values)
        if not counter:
            return None
    items = list(counter.items())
    if subject_hint:
        hint = normalize_key(subject_hint)
        hinted = [(pair, count) for pair, count in items
                  if hint and hint in normalize_key(pair[0])]
        if hinted:
            items = hinted
    (subject, room), _count = sorted(
        items, key=lambda item: (-item[1], item[0][0], item[0][1]))[0]
    return subject, room, display_who


# "9 гр. – 1,2 Пилявець М.С." / "9 гр.- 3 Цопа С.Л. (фізкультура)" /
# "2/18 гр. -3 Волинець З.Г." (група 18 у такому рядку нас не цікавить)
SUB_LINE_RE = re.compile(
    r"(?P<group>\d+)\s*гр\.?\s*[–—-]\s*"
    r"(?P<lessons>\d+(?:\s*,\s*\d+)*)\s+(?P<who>.+)$")


def parse_substitutions(html, group):
    """Повертає (дата замін або None, {номер уроку: хто веде})."""
    parser = parse_page(html)
    whole_text = clean(" ".join(parser.all_text))
    date = None
    m = re.search(
        r"Заміни на\s*(\d{2})\.(\d{2})\.(\d{4})", whole_text, re.IGNORECASE)
    if m:
        date = datetime.strptime(
            f"{m.group(1)}.{m.group(2)}.{m.group(3)}", "%d.%m.%Y").date()

    replacements = {}
    for _group, rows in parser.tables:
        for row in rows:
            for cell in row:
                for raw_line in cell.splitlines():
                    for line in raw_line.split(";"):
                        line = clean(line)
                        match = SUB_LINE_RE.search(line)
                        if not match or match.group("group") != group:
                            continue
                        who = match.group("who").strip()
                        # службовий хвіст типу "10 гр. – 6 Палій Л.О. 6."
                        who = re.sub(r"\s+\d+\.\s*$", ".", who).strip()
                        for num in match.group("lessons").split(","):
                            num = int(num.strip())
                            if num in replacements and replacements[num] != who:
                                replacements[num] += f"; {who}"
                            else:
                                replacements[num] = who
    return date, replacements


def format_lesson(lesson, replacement=None, directory=None):
    """Заміна повністю замінює урок.

    Спершу шукаємо в довіднику розкладу, які уроки веде викладач-замінник,
    і пишемо його предмет та кабінет («3. Фіз.культура Цопа С.Л. · каб. с/з»).
    Якщо викладача в розкладі коледжу немає — лишаємо тільки ім'я зі
    сторінки замін («3. Цопа С.Л. (фізкультура)» як було в заміннику).
    """
    n = lesson["n"]
    if replacement:
        resolved = lookup_replacement(replacement, directory or {})
        if resolved:
            subject, room, who = resolved
            line = f"{n}. {subject} {who}"
            if room:
                line += f" · каб. {room}"
            return line
        return f"{n}. {replacement}"
    subject = lesson["subject"]
    room = lesson["room"]
    line = f"{n}. {subject}".rstrip()
    if room:
        line += f" · каб. {room}"
    return line


def build_files(schedule, subs_date, replacements, today, directory=None):
    """Збирає вміст data/w1.json..w7.json як dict-и."""
    apply_subs = (
        subs_date is not None
        and today <= subs_date <= today + timedelta(days=1))
    applied = replacements if apply_subs else {}
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    files = {}
    for weekday in range(1, 8):
        if weekday == 6:
            lesson_list = "Вихідний"
        elif weekday == 7:
            lesson_list = "Вихідний"
        else:
            lines = []
            for lesson in schedule.get(weekday, []):
                replacement = None
                if apply_subs and subs_date.isoweekday() == weekday:
                    replacement = applied.get(lesson["n"])
                if not lesson["subject"] and not replacement:
                    continue
                lines.append(format_lesson(lesson, replacement, directory))
            lesson_list = "\n".join(lines)

        files[f"w{weekday}.json"] = {
            "group": GROUP,
            "weekday": weekday,
            "day": DAY_NAMES[weekday],
            "updated_at": updated_at,
            "substitutions_date": subs_date.isoformat() if subs_date else None,
            "replacements_applied": bool(
                apply_subs and subs_date and subs_date.isoweekday() == weekday
                and applied),
            "list": lesson_list,
        }
    return files


def write_files(files):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        path = OUT_DIR / name
        # Не переписывать файл (і не плодити коміт у Actions кожні 30 хв),
        # якщо все, крім updated_at, лишилося як було.
        if path.exists():
            try:
                old = json.loads(path.read_text(encoding="utf-8"))
                old.pop("updated_at", None)
                new = dict(data)
                new.pop("updated_at", None)
                if old == new:
                    continue
            except Exception:
                pass
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8")
        tmp.replace(path)


def main():
    today = kyiv_today()
    schedule_html = fetch(SCHEDULE_URL)
    schedule = parse_schedule(schedule_html, GROUP)
    if not any(schedule.values()):
        print(f"ERROR: розклад групи {GROUP} порожній", file=sys.stderr)
        return 2

    try:
        subs_html = fetch(SUBSTITUTIONS_URL)
        subs_date, replacements = parse_substitutions(subs_html, GROUP)
    except Exception as exc:  # заміни — бонус, без них розклад теж корисний
        print(f"WARNING: заміни не вдалося отримати: {exc}", file=sys.stderr)
        subs_date, replacements = None, {}

    try:
        directory = build_teacher_directory(schedule_html)
    except Exception as exc:  # довідник — для замін; без нього є fallback
        print(f"WARNING: довідник викладачів не побудовано: {exc}",
              file=sys.stderr)
        directory = {}

    files = build_files(schedule, subs_date, replacements, today, directory)
    write_files(files)

    for name in sorted(files):
        data = files[name]
        first = data["list"].splitlines()[0] if data["list"] else "(порожньо)"
        print(f"{name}: {data['day']}, "
              f"уроків={len(data['list'].splitlines()) if data['list'] else 0}, "
              f"заміни={data['replacements_applied']}, перший: {first}")
    print(f"subs_date={subs_date} replacements={replacements}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
