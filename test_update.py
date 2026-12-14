#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Офлайн-тести парсерів update.py на міні-HTML у форматі vhptu5.vn.ua.

Запуск: python3 -m unittest test_update -v
"""
import unittest
from datetime import date

import update

SCHEDULE_HTML = """
<html><body>
<p><strong>8 група</strong></p>
<table><tr><th>№</th><th>ПОНЕДІЛОК</th><th>№ каб.</th></tr>
<tr><td>1</td><td>Чужий предмет</td><td>111</td></tr></table>

<p><strong>9 група</strong></p>
<table>
<tr><th>№</th><th>ПОНЕДІЛОК</th><th>№ каб.</th><th>ВІВТОРОК</th><th>№ каб.</th>
<th>СЕРЕДА</th><th>№ каб.</th><th>ЧЕТВЕР</th><th>№ каб.</th><th>П’ЯТНИЦЯ</th><th>№ каб.</th></tr>
<tr><td>1</td><td>Технології Дремлюга С О</td><td>108</td>
<td>Креслення Дремлюга С О</td><td>108</td><td>Фізика Ніколіна С М</td><td>306</td>
<td>Історія Лірник Л.А.</td><td>302</td><td>Інформатика Ковальчук С В</td><td>103</td></tr>
<tr><td>2</td><td>Хімія<br>Слободянюк С О</td><td>304</td>
<td>Укр.мова Цопа/Муравська</td><td>210/209</td><td></td><td></td>
<td>Матеріалознавство Стешин Є.І.</td><td>308</td><td></td><td></td></tr>
</table>
</body></html>
"""

SUBS_HTML = """
<html><body>
<h1>Заміни на 14.12.2026 р.</h1>
<table><tr>
<td>Розклад гр. № 11<br>1 – 8 Дремлюга С.О.</td>
<td>Перестановка<br>
9 гр. – 1,2 Пилявець М.С.<br>
9 гр. – 3 Цопа С.Л. (фізкультура)<br>
10 гр.- 6 Палій Л.О. 6.<br>
9 гр. – 5 Слободянюк С.О.</td>
</tr></table>
</body></html>
"""


class ParseScheduleTest(unittest.TestCase):
    def test_picks_9_group_table(self):
        days = update.parse_schedule(SCHEDULE_HTML, "9")
        self.assertEqual(days[1][0]["subject"], "Технології Дремлюга С О")
        self.assertEqual(days[1][0]["room"], "108")
        # <br> всередині клітинки та слеші кабінетів
        self.assertEqual(days[1][1]["subject"], "Хімія Слободянюк С О")
        self.assertEqual(days[2][1]["room"], "210/209")
        self.assertEqual(days[3][1]["subject"], "")
        self.assertEqual(days[5][0]["n"], 1)

    def test_unknown_group_raises(self):
        with self.assertRaises(RuntimeError):
            update.parse_schedule(SCHEDULE_HTML, "77")


class ParseSubstitutionsTest(unittest.TestCase):
    def test_group_9_only(self):
        subs_date, replacements = update.parse_substitutions(SUBS_HTML, "9")
        self.assertEqual(subs_date, date(2026, 12, 14))
        self.assertEqual(replacements[1], "Пилявець М.С.")
        self.assertEqual(replacements[2], "Пилявець М.С.")
        self.assertEqual(replacements[3], "Цопа С.Л. (фізкультура)")
        self.assertEqual(replacements[5], "Слободянюк С.О.")
        self.assertNotIn(6, replacements)  # це 10 група, не 9


TEACHER_HTML = """
<html><body>
<p><strong>1 група</strong></p>
<table>
<tr><th>№</th><th>ПОНЕДІЛОК</th><th>№ каб.</th><th>ВІВТОРОК</th><th>№ каб.</th>
<th>СЕРЕДА</th><th>№ каб.</th><th>ЧЕТВЕР</th><th>№ каб.</th><th>П’ЯТНИЦЯ</th><th>№ каб.</th></tr>
<tr><td>1</td><td>Географія Пилявець М С</td><td>205</td>
<td>Хімія Слободянюк С О</td><td>304</td>
<td>Іноземна мова Поліщук/Титаренко</td><td>301/204</td>
<td>Фіз.культура Цопа С Л</td><td>с/з</td>
<td>Фізична культура Цопа С Л</td><td>206</td></tr>
</table>
</body></html>
"""


class TeacherDirectoryTest(unittest.TestCase):
    def test_split_subject_teacher(self):
        self.assertEqual(
            update.split_subject_teacher("Географія Пилявець М С"),
            ("Географія", "Пилявець М С"))
        self.assertEqual(
            update.split_subject_teacher("Іноземна мова Поліщук/Титаренко"),
            ("Іноземна мова", "Поліщук/Титаренко"))
        self.assertEqual(
            update.split_subject_teacher("Осн.композиції Муравко О.О."),
            ("Осн.композиції", "Муравко О.О."))
        self.assertIsNone(update.split_subject_teacher("Виховна година"))
        self.assertIsNone(update.split_subject_teacher("Виробниче навчання"))

    def test_lookup_by_replacement_who(self):
        directory = update.build_teacher_directory(TEACHER_HTML)
        self.assertEqual(
            update.lookup_replacement("Пилявець М.С.", directory),
            ("Географія", "205", "Пилявець М.С."))
        self.assertEqual(
            update.lookup_replacement("Слободянюк С.О.", directory),
            ("Хімія", "304", "Слободянюк С.О."))
        self.assertEqual(
            update.lookup_replacement("Поліщук/Титаренко", directory),
            ("Іноземна мова", "301/204", "Поліщук/Титаренко"))
        # підказка в дужках звужує пошук до предмета фізкультури (каб. с/з, не 206)
        self.assertEqual(
            update.lookup_replacement("Цопа С.Л. (фізкультура)", directory),
            ("Фіз.культура", "с/з", "Цопа С.Л."))
        self.assertIsNone(
            update.lookup_replacement("Невідомий В.В.", directory))

    def test_build_files_resolves_replacement_subject_and_room(self):
        days = update.parse_schedule(SCHEDULE_HTML, "9")
        directory = update.build_teacher_directory(TEACHER_HTML)
        files = update.build_files(
            days, date(2026, 12, 14),
            {1: "Пилявець М.С.", 2: "Пилявець М.С."},
            date(2026, 12, 14), directory)
        self.assertIn("1. Географія Пилявець М.С. · каб. 205",
                      files["w1.json"]["list"])


class BuildFilesTest(unittest.TestCase):
    def test_today_substitutions_applied_monday_only(self):
        days = update.parse_schedule(SCHEDULE_HTML, "9")
        subs_date, replacements = update.parse_substitutions(SUBS_HTML, "9")
        # 14.12.2026 — понеділок; "сьогодні" в тесті теж понеділок 14.12.2026
        files = update.build_files(days, subs_date, replacements, date(2026, 12, 14))
        monday = files["w1.json"]["list"]
        # Заміна повністю замінює урок: старого предмета/кабінету немає.
        self.assertIn("1. Пилявець М.С.", monday)
        self.assertIn("2. Пилявець М.С.", monday)
        self.assertNotIn("Технології Дремлюга", monday)
        self.assertNotIn("→", monday)
        self.assertTrue(files["w1.json"]["replacements_applied"])
        self.assertFalse(files["w2.json"]["replacements_applied"])
        self.assertEqual(files["w6.json"]["list"], "Вихідний")
        self.assertEqual(files["w7.json"]["list"], "Вихідний")

    def test_stale_substitutions_not_applied(self):
        days = update.parse_schedule(SCHEDULE_HTML, "9")
        subs_date, replacements = update.parse_substitutions(SUBS_HTML, "9")
        # Сайт не оновив заміни (дата вчорашнього понеділка), а сьогодні вівторок
        files = update.build_files(days, subs_date, replacements, date(2026, 12, 15))
        self.assertIn("1. Технології Дремлюга С О · каб. 108", files["w1.json"]["list"])
        self.assertNotIn("Пилявець", files["w1.json"]["list"])
        self.assertFalse(files["w1.json"]["replacements_applied"])


if __name__ == "__main__":
    unittest.main()
