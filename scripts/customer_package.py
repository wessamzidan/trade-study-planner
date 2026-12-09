"""Build a versioned private English/Arabic customer package from a validated study."""
import argparse
import csv
import hashlib
import json
import tempfile
from datetime import date
from pathlib import Path

import common
import model_core
from build_financial_model import run_model
from validate_study import validate


def read(folder, name, required=False):
    return common.read_json(folder / (name + ".json"), required=required) or {}


def number(value):
    return f"{value:,.2f}" if value is not None else "—"


def section(en, ar, iso=None):
    return {"en": en, "ar": ar, "rows": [], "warnings": [], "iso": iso, "iso3": iso}


def line(block, en, ar, warning=False):
    if warning:
        block["warnings"].append(len(block["rows"]))
    block["rows"].append((en, ar))


def paired(value):
    return isinstance(value, dict) and all(isinstance(value.get(k), str) and value[k].strip() for k in ("en", "ar"))


def add_text(block, value, warning=False):
    if not paired(value):
        raise ValueError("Every editorial item needs nonempty en and ar text")
    line(block, value["en"], value["ar"], warning)


def market_data(folder, flow):
    years = {}
    with (folder / "flows.csv").open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if row["flow"] == flow and row["partner_iso3"] == "W00" and row["value_usd"]:
                years.setdefault(int(row["year"]), {})[row["reporter_iso3"]] = float(row["value_usd"])
    return years


def citation(sv):
    return " · ".join(str(sv[k]) for k in ("source", "as_of", "url") if sv.get(k))


def financial_lines(block, inputs, fin, tariff, freight, raw, evidence, as_of):
    fr = freight.get("freight") or {}
    fv = number(fr.get("value"))
    expiries = freight.get("selected_rate_expiries") or []
    expired = any(d and d < as_of for d in expiries)
    if fr.get("tier") == "quote":
        line(block, f"Quoted freight per container: USD {fv}.", f"عرض الشحن للحاوية: {fv} دولار أمريكي.")
        if expired:
            limit = min(d for d in expiries if d)
            line(block, f"Quote expired {limit}. Renew it before using freight-dependent totals.", f"انتهت صلاحية عرض الشحن في {limit}. اطلب تجديده قبل اعتماد أي إجمالي يتضمن الشحن.", True)
        elif not expiries or not all(expiries):
            line(block, "Confirm quote validity for the planned sailing.", "تحقق من صلاحية عرض الشحن لموعد الإبحار المخطط.", True)
    else:
        line(block, f"Planning freight per container (USD): {fv}. Obtain a shipment-specific quote.", f"الشحن التقديري للحاوية بالدولار: {fv}. اطلب عرضاً خاصاً بالشحنة.", True)
    if citation(fr):
        line(block, "Freight source: " + citation(fr), "مصدر الشحن: " + citation(fr))
    spread = freight.get("freight_usd") or {}
    if spread.get("low") is not None and spread.get("high") is not None and spread["low"] != spread["high"]:
        band = f"{number(spread['low'])} – {number(spread['high'])}"
        line(block, f"Freight scenario range per container: USD {band}.", f"نطاق سيناريو الشحن للحاوية بالدولار: {band}.", True)
    curr = (inputs["commercial"].get("currencies") or {})
    currency = curr.get("model", "")
    price_currency = curr.get("price", "")
    required = fin.get("price_basis") == "required_at_target_margin"
    if required:
        amount = number(fin.get("required_price_per_unit") if inputs["perspective"] == "export" else fin.get("required_local_price_per_unit"))
        line(block, f"Required selling price per unit: {amount} {price_currency}. Validate buyer acceptance.", f"سعر البيع المطلوب للوحدة: {amount} {price_currency}. تحقق من قبول المشتري.", True)
    elif fin.get("margin") is not None:
        line(block, f"Estimated margin per container at the supplied selling price: {number(fin['margin'])} {currency}.", f"هامش الحاوية التقديري وفق سعر البيع المُدخل: {number(fin['margin'])} {currency}.", fr.get("tier") != "quote" or expired or not expiries or not all(expiries))
    if fin.get("status") != "modelled":
        line(block, "Commercial inputs are incomplete. Obtain the outstanding costs before quoting.", "المدخلات التجارية غير مكتملة. استكمل التكاليف قبل التسعير.", True)
    vat = tariff.get("import_vat_pct") or {}
    if vat.get("value") is None or not vat.get("source") or not vat.get("as_of"):
        line(block, "Import VAT rate unverified. Cash due at clearance is unresolved.", "لم يُتحقق من نسبة ضريبة القيمة المضافة على الاستيراد. المبلغ النقدي عند التخليص غير محسوم.", True)
    else:
        line(block, f"Import VAT rate: {vat['value']:g}%. {citation(vat)}", f"نسبة ضريبة القيمة المضافة عند الاستيراد: {vat['value']:g}%. {citation(vat)}")
    if tariff.get("vat_recoverable") is None:
        line(block, "VAT recovery unverified. Confirm the importer's treatment before relying on economic landed cost.", "لم يُتحقق من إمكانية استرداد الضريبة. راجع وضع المستورد قبل اعتماد التكلفة الاقتصادية.", True)
    basis = tariff.get("valuation_basis")
    line(block, f"Confirm customs valuation basis ({basis or '—'}) against the destination schedule.", f"تحقق من أساس التقييم الجمركي ({basis or '—'}) وفق جدول بلد المقصد.", True)
    pref = tariff.get("preference") or {}
    if pref.get("agreement") or evidence.get("agreement"):
        agreement = evidence.get("agreement") or pref["agreement"]
        line(block, f"{agreement}: preferential duty is conditional on shipment eligibility.", f"{agreement}: تطبيق الرسم التفضيلي مشروط باستحقاق الشحنة.", True)
        for field in ("rule", "documents", "received", "outstanding"):
            if evidence.get(field):
                add_text(block, evidence[field])
        if not all(evidence.get(k) for k in ("rule", "documents", "received", "outstanding", "source", "as_of")):
            line(block, "Confirm the product-specific origin rule, proof required and evidence held for this shipment with the importer or broker.", "تحقق مع المستورد أو المخلص من قاعدة المنشأ الخاصة بالمنتج، والمستند المطلوب، والأدلة المتاحة لهذه الشحنة.", True)
        if evidence.get("source"):
            line(block, "Origin reference: " + citation(evidence), "مرجع المنشأ: " + citation(evidence))
        for sv, en, ar in ((tariff.get("mfn_rate_pct"), "Standard", "العادي"), (pref.get("rate_pct"), "Conditional preferential", "التفضيلي المشروط")):
            if sv and sv.get("value") is not None and sv.get("source") and sv.get("as_of") and raw:
                adjusted = dict(raw, duty_rate_pct=sv["value"])
                result = model_core.compute_lane(adjusted)
                cost = result.get("buyer_landed") if inputs["perspective"] == "export" else result.get("user_cost")
                line(block, f"{en} duty {sv['value']:g}% · estimated landed cost/container {number(cost)} {currency}. {citation(sv)}",
                     f"الرسم {ar} {sv['value']:g}% · تكلفة الوصول التقديرية للحاوية {number(cost)} {currency}. {citation(sv)}", True)
    else:
        duty = tariff.get("duty_rate_pct") or {}
        line(block, f"Duty rate (%): {number(duty.get('value'))}. {citation(duty)}", f"الرسم الجمركي (%): {number(duty.get('value'))}. {citation(duty)}", duty.get("value") is None)


def build_sections(folder, copy, as_of):
    inputs, analysis, selection = [read(folder, k, True) for k in ("inputs", "analysis", "selection")]
    tariff, freight = [read(folder, k) for k in ("tariff", "freight")]
    financial, raw = {}, {}
    if inputs.get("commercial") and inputs.get("depth") != "quick_scan":
        financial, raw, _ = run_model(folder)
    title = copy["title"]
    if not paired(title) or not copy.get("summary"):
        raise ValueError("A bilingual title and executive summary are required")
    intro = section(title["en"], title["ar"])
    result = [intro]
    for paragraph in copy["summary"]:
        add_text(intro, paragraph)
    year = analysis["meta"]["latest_complete_year"]
    hs = inputs["product"]["hs_code"]
    line(intro, f"HS {hs} · {inputs['home_country']} · reference year {year} · review date {as_of}", f"البند {hs} · {inputs['home_country']} · سنة المقارنة {year} · تاريخ المراجعة {as_of}")
    export = inputs["perspective"] == "export"
    observations = market_data(folder, "M" if export else "X")
    current, prev = observations.get(year, {}), observations.get(year-1, {})
    line(intro, f"Reporting economies: {len(current)} in {year}, {len(prev)} in {year-1}, {len(current.keys() & prev.keys())} in both. Coverage changes can shift rankings.", f"الاقتصادات المبلغة: {len(current)} في {year} و{len(prev)} في {year-1}، منها {len(current.keys() & prev.keys())} في السنتين. قد يؤثر تغير التغطية على الترتيب.")
    for item in copy.get("sections", []):
        b = section(item["en"], item["ar"])
        for paragraph in item["paragraphs"]:
            add_text(b, paragraph)
        result.append(b)
    for iso in selection["partners"]:
        details = copy["lanes"][iso]
        title = details["title"]
        if not paired(title):
            raise ValueError("Missing bilingual lane title: " + iso)
        b = section(title["en"], title["ar"], iso)
        result.append(b)
        for paragraph in details["paragraphs"]:
            add_text(b, paragraph)
        for y, records in ((year-1, prev), (year, current)):
            if iso in records:
                val = records[iso]
                rank = 1 + sum(v > val for v in records.values())
                label = "imports" if export else "exports"
                arabic = "الواردات" if export else "الصادرات"
                line(b, f"{y} reported {label}: USD {number(val)} · rank {rank} of {len(records)} reporters.", f"{arabic} المبلغ عنها في {y}: {number(val)} دولار · الترتيب {rank} من {len(records)} اقتصاداً مبلغاً.")
            else:
                line(b, f"{y}: partner world total unavailable. Market size is unresolved.", f"{y}: إجمالي تجارة الشريك مع العالم غير متاح. حجم السوق غير محسوم.", True)
        if financial:
            financial_lines(b, inputs, financial.get("lanes", {}).get(iso, {}), tariff.get("lanes", {}).get(iso, {}), freight.get("lanes", {}).get(iso, {}), raw.get(iso), details.get("origin", {}), as_of)
        else:
            line(b, "Before quoting, obtain freight, verify duty and VAT, and confirm product-specific origin requirements and documents. Profitability has not been assessed.", "قبل التسعير، احصل على عرض شحن وتحقق من الرسوم والضريبة وقاعدة المنشأ الخاصة بالمنتج ومستنداتها. الربحية لم تُقيّم.", True)
    return result


def build(study, out, copy_path, as_of):
    from customer_documents import write_documents
    from customer_workbook import write_workbook

    study, out = Path(study).resolve(), Path(out).resolve()
    if out.exists():
        raise ValueError(f"Use a new delivery directory to preserve the previous revision: {out}")
    qa = validate(study, stage=7, recalc=False)
    if qa["errors"]:
        raise ValueError("Study validation failed: " + " | ".join(qa["errors"]))
    copy = common.read_json(copy_path)
    sections = build_sections(study, copy, as_of)
    revision = hashlib.sha256(json.dumps(sections, ensure_ascii=False).encode()).hexdigest()[:12]
    line(sections[0], f"Study edition {revision}", f"إصدار الدراسة {revision}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "delivery"
        stage.mkdir()
        write_workbook(stage, study, sections)
        write_documents(stage, study, sections)
        expected = {"study-en.pdf", "study-ar.pdf", "study-bilingual.docx", "financial-model.xlsx", "dashboard.html"}
        if {p.name for p in stage.iterdir()} != expected or any(p.stat().st_size == 0 for p in stage.iterdir()):
            raise ValueError("Five-file delivery validation failed")
        stage.rename(out)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study-dir", required=True, type=Path)
    p.add_argument("--copy", type=Path, help="Bilingual customer narrative JSON")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--as-of", default=date.today().isoformat(), type=lambda x: date.fromisoformat(x).isoformat())
    args = p.parse_args()
    print(build(args.study_dir, args.out, args.copy or args.study_dir / "customer-copy.json", args.as_of))

