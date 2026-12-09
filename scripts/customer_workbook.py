"""Build a bilingual client workbook around the toolkit's single editable financial model."""
from __future__ import annotations

import json
import math
import textwrap
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from build_financial_model import GLOBAL_KEYS, build_workbook, run_model


def _read(study, name):
    return json.loads((study / name).read_text(encoding="utf-8-sig"))


def _text(cell, value):
    cell.value = str(value)
    cell.data_type = "s"


def _header(sheet, row, labels, widths):
    for i, (label, width) in enumerate(zip(labels, widths), 1):
        cell = sheet.cell(row, i)
        _text(cell, label)
        cell.font = Font(name="Arial", color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="194E54")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[get_column_letter(i)].width = width
    sheet.row_dimensions[row].height = 45


def _note(sheet, row, value, cols, warning=False):
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=cols)
    cell = sheet.cell(row, 1)
    _text(cell, value)
    rtl = sheet.sheet_view.rightToLeft
    cell.alignment = Alignment(horizontal="right" if rtl else "left", vertical="center",
                               readingOrder=2 if rtl else 1, wrap_text=True)
    cell.font = Font(name="Arial", size=11, color="754808" if warning else "193638")
    cell.fill = PatternFill("solid", fgColor="FFF0CF" if warning else "F1F6F5")
    sheet.row_dimensions[row].height = min(400, max(30, 18 * math.ceil(len(value) / 100)))


def _evidence(sheet, row, sections, idx, cols):
    for section in sections:
        row += 1
        _note(sheet, row, section[("en", "ar")[idx]], cols)
        sheet.cell(row, 1).font = Font(name="Arial", bold=True, color="15585B")
        warnings = set(section.get("warnings", ()))
        for j, pair in enumerate(section["rows"]):
            for line in textwrap.wrap(str(pair[idx]), width=550):
                row += 1
                _note(sheet, row, line, cols, j in warnings)
    return row


def _overview(book, idx, study_id):
    ar = bool(idx)
    sheet = book.create_sheet(("Summary EN", "الملخص العربي")[idx], idx)
    sheet.sheet_view.rightToLeft = ar
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "B5"
    _text(sheet["A1"], ("Commercial assessment", "التقييم التجاري")[idx] + "  |  " + study_id)
    sheet["A1"].font = Font(name="Arial", size=16, bold=True, color="194E54")
    sheet.row_dimensions[1].height = 34
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    return sheet


def _financial_summary(book, idx, doc, lane_inputs, mapping, sections):
    sheet = _overview(book, idx, str(doc["study_id"]))
    c, unit = doc["currency"], doc["unit"]
    price_cur = next(iter(lane_inputs.values()))["price_currency"]
    labels = (
        ["Market", "Price evidence", f"Required selling price ({price_cur}/{unit})",
         f"Margin at stated price ({c}/container)", f"Buyer landed cost ({c}/container)", "Verification at study date"],
        ["السوق", "أساس السعر", f"سعر البيع المطلوب ({price_cur}/{unit})",
         f"الهامش بالسعر المدخل ({c}/حاوية)", f"التكلفة الواصلة للمشتري ({c}/حاوية)", "التحقق في تاريخ الدراسة"]
    )[idx]
    sheet.merge_cells("A1:F1")
    _note(sheet, 2, ("Edit yellow model inputs in Assumptions and Lanes. Both summaries recalculate. "
                     "Evidence notes describe the issued study; recheck them after edits.",
                     "عدّل خلايا الإدخال الصفراء في Assumptions وLanes لتحديث الملخصين. "
                     "تصف ملاحظات التحقق الدراسة عند الإصدار ويجب مراجعتها بعد التعديل.")[idx], 6)
    _header(sheet, 4, labels, [13, 28, 22, 23, 25, 70])
    export = doc["perspective"] == "export"
    for i, iso in enumerate(doc["lanes"]):
        row = 5 + i
        lr = mapping["first_row"] + i
        def link(k):
            return f"Lanes!{mapping['cols'][k]}{lr}"
        sheet.cell(row, 1, iso)
        price = link("price") if export else "A_local_price_per_unit"
        req = link("req" if export else "req_price")
        margin, landed = link("margin"), link("landed")
        stated = ("Stated selling price", "سعر بيع مدخل")[idx]
        required = ("Target price only", "سعر مستهدف فقط")[idx]
        absent = ("Price missing", "السعر غير متاح")[idx]
        sheet.cell(row, 2, f'=IF(ISNUMBER({price}),"{stated}",IF(ISNUMBER({req}),"{required}","{absent}"))')
        sheet.cell(row, 3, f'=IF(ISNUMBER({req}),{req},"")')
        sheet.cell(row, 4, f'=IF(AND(ISNUMBER({price}),ISNUMBER({margin})),{margin},"")')
        sheet.cell(row, 5, f'=IF(ISNUMBER({landed}),{landed},"")')
        lane_sections = [s for s in sections if s.get("iso3", s.get("iso")) == iso]
        notices = [s["rows"][j][idx] for s in lane_sections for j in s.get("warnings", ())]
        notice = "\n".join(notices) or ("See dated evidence below.", "راجع الأدلة المؤرخة أدناه.")[idx]
        _text(sheet.cell(row, 6), notice)
        sheet.cell(row, 6).alignment = Alignment(wrap_text=True, vertical="center")
        if notices:
            sheet.cell(row, 6).fill = PatternFill("solid", fgColor="FFF0CF")
        sheet.row_dimensions[row].height = min(400, max(35, sum(max(1, math.ceil(len(line)/62)) for line in notice.splitlines()) * 18))
        for col in (3, 4, 5):
            sheet.cell(row, col).number_format = "#,##0.0000" if col == 3 else "#,##0.00"
    _evidence(sheet, 6 + len(doc["lanes"]), sections, idx, 6)


def _scan(book, study, inputs, sections, idx):
    analysis = _read(study, "analysis.json")
    selected = (set(_read(study, "selection.json").get("partners", []))
                if (study / "selection.json").exists() else set())
    year = analysis["meta"]["latest_complete_year"]
    sheet = _overview(book, idx, str(inputs.get("study_id") or study.name))
    sheet.merge_cells("A1:E1")
    _note(sheet, 2, ("Market scan. Enter commercial inputs on the bilingual intake tab for the next full study.",
                     "مسح للأسواق. أدخل البيانات التجارية في ورقة المدخلات ثنائية اللغة لإعداد دراسة كاملة لاحقاً.")[idx], 5)
    _header(sheet, 4, (["ISO3", f"Partner trade {year} (USD)", f"Home flow {year} (USD)", "Score / 100", "Selected"],
                       ["رمز الدولة", f"تجارة الشريك {year} (USD)", f"تدفق تجارة بلد الدراسة {year} (USD)", "النقاط من 100", "ضمن القائمة المختارة"])[idx],
            [20, 30, 32, 18, 23])
    for row, partner in enumerate(analysis.get("partners", []), 5):
        iso = partner["iso3"]
        for col, value in enumerate([iso, partner.get("partner_trade_latest_usd"), partner.get("home_flow_latest_usd"),
                                     partner.get("score"), (("Yes","نعم") if iso in selected else ("No","لا"))[idx]], 1):
            sheet.cell(row, col, value)
            if col in (2, 3):
                sheet.cell(row, col).number_format = "#,##0"
    _evidence(sheet, sheet.max_row + 1, sections, idx, 5)


def _localize_inputs(book, export):
    """Put Arabic labels alongside editable cells without moving formula targets."""
    labels = {
        'units_per_container': 'عدد الوحدات لكل حاوية', 'net_kg_per_unit': 'صافي وزن الوحدة بالكيلوغرام',
        'fx_cost_per_model': 'وحدات عملة التكلفة لكل وحدة من عملة النموذج',
        'fx_price_per_model': 'وحدات عملة السعر لكل وحدة من عملة النموذج',
        'insurance_rate_pct': 'نسبة التأمين', 'target_margin_pct': 'هامش الربح المستهدف',
        'cost_per_unit': 'تكلفة البضاعة للوحدة', 'local_price_per_unit': 'سعر البيع المحلي للوحدة',
        'credit_days': 'مدة الائتمان بالأيام', 'advance_pct': 'نسبة الدفعة المقدمة',
        'customer_credit_days': 'مدة ائتمان العميل بالأيام', 'production_lead_days': 'زمن الإنتاج بالأيام',
        'origin_dwell_days': 'مدة الانتظار في بلد المنشأ', 'clearance_days': 'مدة التخليص الجمركي',
        'inventory_days': 'مدة الاحتفاظ بالمخزون', 'fixed_annual': 'التكاليف الثابتة السنوية',
        'fixed_one_time': 'تكاليف تؤدى مرة واحدة',
    }
    ws = book['Assumptions']
    ws.column_dimensions['G'].width = 44
    ws['G4'] = 'بيان الفرضية'
    for row, label in enumerate(('سيناريو الشحن', 'تغير سعر البيع (%)', 'تغير تكلفة البضاعة (%)', 'تغير سعر الصرف (%)'), 5):
        ws.cell(row, 7, label)
    for key, _ in GLOBAL_KEYS:
        sheet, ref = next(book.defined_names['A_' + key].destinations)
        ws.cell(book[sheet][ref].row, 7, labels.get(key, key))
    ws = book['Lanes']
    arabic = ['الشريك', 'رمز الدولة', 'الحالة عند الإصدار', 'سعر البيع' if export else 'سعر الشراء',
              'الحاويات المخططة سنوياً', 'مدة العبور', 'الشحن المنخفض', 'الشحن الأساسي', 'الشحن المرتفع',
              'النقل الداخلي في المنشأ', 'الوثائق في المنشأ', 'مناولة ميناء المنشأ', 'مناولة ميناء الوصول',
              'التخليص الجمركي', 'النقل الداخلي في الوجهة', 'نسبة الرسوم الجمركية', 'رسوم أخرى',
              'أساس التقييم الجمركي', 'ضريبة القيمة المضافة', 'قابلية استرداد الضريبة']
    for i, label in enumerate(arabic, 1):
        cell = ws.cell(4, i)
        _text(cell, f'{cell.value}\n{label}')
    ws.row_dimensions[4].height = 86


def _guide(book, full):
    sheet = book.create_sheet("Input guide - دليل المدخلات")
    _header(sheet, 1, ["English", "العربية", "Editable location / موقع الإدخال" if full else "Value / القيمة"], [42, 45, 35])
    terms = [
        ("Freight scenario (low, base, high)", "سيناريو الشحن (منخفض، أساسي، مرتفع)", "Assumptions!B5"),
        ("Selling price shock (%)", "التغير في سعر البيع (%)", "Assumptions!B6"),
        ("Goods cost shock (%)", "التغير في تكلفة البضاعة (%)", "Assumptions!B7"),
        ("FX shock (%)", "التغير في سعر الصرف (%)", "Assumptions!B8"),
        ("Unit count per container", "عدد الوحدات لكل حاوية", "A_units_per_container"),
        ("Target margin (%)", "هامش الربح المستهدف (%)", "A_target_margin_pct"),
        ("Net weight per unit (kg)", "الوزن الصافي للوحدة بالكيلوغرام", "A_net_kg_per_unit"),
        ("Selling or purchase price per unit", "سعر بيع أو شراء الوحدة", "Lanes!D"),
        ("Freight range per container", "نطاق تكلفة الشحن لكل حاوية", "Lanes!G:I"),
        ("Duty rate (%)", "التعريفة الجمركية (%)", "Lanes!P"),
        ("Customs valuation basis", "أساس التقييم الجمركي", "Lanes!R"),
        ("Import VAT (%)", "ضريبة القيمة المضافة على الواردات (%)", "Lanes!S"),
        ("VAT recoverable (Yes / No)", "ضريبة القيمة المضافة قابلة للاسترداد (نعم / لا)", "Lanes!T"),
    ]
    for row, (en, ar, location) in enumerate(terms if full else terms[4:], 2):
        sheet.cell(row, 1, en)
        sheet.cell(row, 2, ar)
        sheet.cell(row, 3, location if full else None)
        if not full:
            sheet.cell(row, 3).fill = PatternFill("solid", fgColor="FFF2CC")
    sheet.freeze_panes = "A2"


def write_workbook(out: Path, study: Path, sections: list[dict]):
    """Write financial-model.xlsx into an existing delivery directory; study inputs remain read-only."""
    inputs = _read(study, "inputs.json")
    full = bool(inputs.get("commercial")) and inputs.get("depth") != "quick_scan"
    target = out / "financial-model.xlsx"
    if full:
        doc, lanes, canonical_inputs = run_model(study)
        with TemporaryDirectory(dir=out) as scratch:
            base = Path(scratch) / "model.xlsx"
            mapping = build_workbook(base, doc, lanes, canonical_inputs)
            book = load_workbook(base)
        _localize_inputs(book, doc['perspective'] == 'export')
        for idx in range(2):
            _financial_summary(book, idx, doc, lanes, mapping, sections)
    else:
        book = Workbook()
        book.remove(book.active)
        for idx in range(2):
            _scan(book, study, inputs, sections, idx)
    _guide(book, full)
    book.active = 0
    book.calculation.fullCalcOnLoad = True
    book.save(target)
    return target

