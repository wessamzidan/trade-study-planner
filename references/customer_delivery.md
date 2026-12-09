# English and Arabic customer delivery

Use this workflow at stage 7 for a commissioning exporter or importer. Keep commercial costs, prices and the editable model private. Use only synthetic data in a public sample.

## Prepare the study

Complete the normal seven stages first. Generate freight again after changing quotes. The current freight builder records validity dates of the rates used. Legacy data without these dates produces a validity reminder. Rebuild the financial model and stage-7 outputs after changes. Use a six-digit HS code confirmed by the client.

Prepare `customer-copy.json` inside the study. Draft both editions from the checked narrative, covering the executive decision, scope, data sources and dates, market evidence, competition, risks and next steps. For each selected country explain the reason for selection, any conflicting evidence and the immediate commercial action. Use the same facts, units, names, dates and qualifications in both languages. Retain official source titles and references in their original language. The generator requires paired text and does not call an online translation service.

```json
{
  "title": {"en": "Market study", "ar": "دراسة السوق"},
  "summary": [{"en": "Executive decision", "ar": "القرار التنفيذي"}],
  "sections": [{
    "en": "Evidence and next steps", "ar": "الأدلة والخطوات التالية",
    "paragraphs": [{"en": "Study-specific finding", "ar": "نتيجة خاصة بالدراسة"}]
  }],
  "lanes": {
    "KEN": {
      "title": {"en": "Kenya", "ar": "كينيا"},
      "paragraphs": [{"en": "Reason for selecting Kenya", "ar": "سبب اختيار كينيا"}]
    }
  }
}
```

For an agreement under consideration add a lane-level `origin` object. Record `agreement`, the dated official `source`, `url`, `as_of`, and four bilingual objects named `rule`, `documents`, `received` and `outstanding`. Write full sentences identifying the applicable HS line and shipment. Use explicit unknowns if the rule or evidence is unavailable. Do not infer origin from the shipping port. Source the preferential and standard rates separately in tariff.json. For quick scans put identified agreement conditions and outstanding verification in the lane narrative.

## Build and release

From the toolkit root, use Python with the project dependencies and Chromium or Microsoft Edge for PDF generation.

```powershell
python scripts/customer_package.py --study-dir D:/Export/studies/my-study --out D:/Export/studies/my-study/delivery-v1
```

Use a new output directory per revision. The generator validates stage 7, builds in a temporary directory and publishes all five files together. The financial workbook and customer narrative use the canonical model. The scan workbook includes market comparisons and a bilingual commercial-input sheet. A dash means a value is unavailable.

Compare both editions, open the workbook in a recalculating spreadsheet application and test the HTML offline. Inspect printed Arabic, line breaks, scenario labels, source dates and currency units. Test a target-only selling price, an expired freight quote, missing VAT and conditional origin treatment. Release only the completed delivery directory to its intended recipient.

