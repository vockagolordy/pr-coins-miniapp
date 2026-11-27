from io import BytesIO

from xlsxwriter import Workbook


def export_workbook(snapshot, winners, recorded_at):
    output = BytesIO()
    with Workbook(
        output, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    ) as book:
        title = book.add_format({"bold": True, "font_size": 16, "font_color": "#18463B"})
        header = book.add_format(
            {
                "bold": True,
                "font_color": "#FFFFFF",
                "bg_color": "#18463B",
                "text_wrap": True,
                "valign": "vcenter",
            }
        )
        activities = snapshot["activities"]
        rows = snapshot["participants"]
        sheet = book.add_worksheet("Участники")
        sheet.write("A1", "Итоги форума", title)
        sheet.write("A2", "Зафиксировано " + recorded_at.isoformat(timespec="seconds"))
        columns = ["ФИО", "Telegram ID", "Баланс", "Клипы", "Сторис", "Блокировка"]
        columns.extend(f"{p['title']} · №{p['id']}" for p in activities)
        sheet.write_row(3, 0, columns, header)
        sheet.set_row(3, 42)
        sheet.set_column(0, 0, 36)
        sheet.set_column(1, 1, 22)
        sheet.set_column(2, 5, 15)
        if activities:
            sheet.set_column(6, len(columns) - 1, 26)
        for index, person in enumerate(rows, 4):
            values = [
                person["full_name"],
                str(person["telegram_id"]),
                person["balance"],
                person["clips"],
                person["stories"],
                "Да" if person["blocked"] else "Нет",
            ]
            values.extend(person["points"].get(str(p["id"]), 0) for p in activities)
            sheet.write_row(index, 0, values)
        sheet.freeze_panes(4, 2)
        sheet.autofilter(3, 0, 3 + len(rows), len(columns) - 1)
        top = book.add_worksheet("Топ-10")
        top.write("A1", "Топ-10 форума", title)
        top.write_row(3, 0, ["Место", "Участник", "Баланс"], header)
        top.set_column(0, 0, 10)
        top.set_column(1, 1, 36)
        top.set_column(2, 2, 14)
        for index, award in enumerate(winners, 4):
            person = award["winner"]
            top.write_row(index, 0, [award["place"], person["full_name"], person["balance"]])
    return output.getvalue()
