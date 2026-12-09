"""Render customer study sections into two PDFs, an editable DOCX and offline HTML."""
import html
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from build_dashboard import TEMPLATE, build_data


LABELS = {
    'title': ('Trade feasibility study', 'دراسة جدوى التجارة الدولية'),
    'market': ('Market', 'السوق'), 'all': ('All markets', 'جميع الأسواق'),
    'scenario': ('Freight scenario', 'سيناريو الشحن'),
    'low': ('Low', 'منخفض'), 'base': ('Base', 'أساسي'), 'high': ('High', 'مرتفع'),
    'cost': ('Modeled cost per container', 'التكلفة التقديرية للحاوية'),
    'needed': ('Required selling price per unit', 'سعر البيع المطلوب للوحدة'),
    'margin': ('Modeled margin per container', 'هامش الربح التقديري للحاوية'),
    'missing': ('Requires verification', 'يتطلب التحقق'),
    'scenario_note': ('Planning scenario. Review the selected market’s evidence below before quoting.',
                      'سيناريو تخطيطي. راجع أدلة السوق المحدد أدناه قبل تقديم عرض السعر.'),
}

CSS = """
*{box-sizing:border-box}body{margin:0;background:#f4f6f2;color:#1e3436;font:16px/1.62 Arial,Tahoma,sans-serif}
main{background:white;max-width:920px;margin:32px auto;padding:clamp(20px,6vw,64px);border-top:7px solid #21605a}
h1{font-size:clamp(28px,5vw,43px);line-height:1.22;margin:0 0 .25em;color:#173e3c}
h2{font-size:1.35em;line-height:1.4;color:#173e3c;margin:1.45em 0 .4em;break-after:avoid}
p{margin:.42em 0;overflow-wrap:anywhere;white-space:pre-line}
.meta{color:#465b58;font-size:.9em;margin-bottom:1.8em}
.warning{background:#fff4d9;border-inline-start:4px solid #b47712;padding:.4em .75em;color:#5c4317}
nav,.controls{display:flex;gap:1em;align-items:center;flex-wrap:wrap}
nav{justify-content:space-between;border-bottom:1px solid #cbd9d2;padding-bottom:1em}
button,select{font:inherit;color:#173e3c;background:white;padding:.25em .65em;border:1px solid #8aa9a2;border-radius:4px}
label span{margin-inline-end:.5em}aside{background:#ecf3ef;padding:.8em 1em;margin-block:1em}
[hidden]{display:none!important}
@page{size:A4;margin:18mm 17mm 18mm}
@media print{body,main{background:white;margin:0}main{padding:0;border-top:3px solid #21605a}
h1{font-size:25pt;margin-top:10pt}h2{font-size:15pt}body{font-size:11pt}
p{orphans:2;widows:2}nav,.controls{display:none}section{break-inside:auto}.warning{print-color-adjust:exact}}
"""


def paragraph(doc, value, lang, style=None, warning=False):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.widow_control = True
    if lang == 'ar':
        p._p.get_or_add_pPr().append(OxmlElement('w:bidi'))
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = p.add_run(value)
    run.font.name = 'Arial'
    run.font.rtl = lang == 'ar'
    run._element.get_or_add_rPr().rFonts.set(qn('w:cs'), 'Arial')
    if warning:
        run.font.color.rgb = RGBColor.from_string('694700')
        shade = OxmlElement('w:shd')
        shade.set(qn('w:fill'), 'FFF4D9')
        p._p.get_or_add_pPr().append(shade)
    return p


def word(out, sections, meta):
    doc = Document()
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = Cm(2)
    page.top_margin = page.bottom_margin = Cm(1.9)
    normal = doc.styles['Normal']
    normal.font.name, normal.font.size = 'Arial', Pt(11)
    for idx, lang in enumerate(('en', 'ar')):
        if idx:
            doc.add_page_break()
        paragraph(doc, LABELS['title'][idx], lang, 'Title')
        paragraph(doc, meta, lang)
        for section in sections:
            paragraph(doc, section[lang], lang, 'Heading 1')
            for i, row in enumerate(section['rows']):
                paragraph(doc, str(row[idx]), lang, warning=i in section.get('warnings', ()))
    doc.save(out / 'study-bilingual.docx')


def localized(key):
    en, ar = LABELS[key]
    return f'<span lang="en">{en}</span><span lang="ar" hidden>{ar}</span>'


def article(lang, sections, meta, dashboard):
    idx = int(lang == 'ar')
    parts = [f'<article lang="{lang}" dir="{("rtl" if idx else "ltr")}"'
             + (' hidden' if dashboard and idx else '') + '>',
             f'<h1>{LABELS["title"][idx]}</h1><p class="meta">{html.escape(meta)}</p>']
    for section in sections:
        iso = html.escape(str(section.get('iso') or ''), quote=True)
        parts.append(f'<section data-iso="{iso}"><h2>{html.escape(section[lang])}</h2>')
        for i, row in enumerate(section['rows']):
            cls = ' class="warning"' if i in section.get('warnings', ()) else ''
            parts.append(f'<p{cls}>{html.escape(str(row[idx]))}</p>')
        parts.append('</section>')
    return ''.join(parts) + '</article>'


def page(body, lang='en'):
    direction = 'rtl' if lang == 'ar' else 'ltr'
    return (f'<!doctype html><html lang="{lang}" dir="{direction}"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{LABELS["title"][int(lang == "ar")]}</title><style>{CSS}</style>'
            f'<main>{body}</main></html>')


def browser():
    paths = [os.environ.get('TSP_BROWSER'), shutil.which('chromium'), shutil.which('google-chrome'),
             shutil.which('chromium-browser'), shutil.which('msedge'),
             shutil.which('chrome'), '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    for base in ('PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA'):
        if os.environ.get(base):
            for suffix in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'):
                paths.append(Path(os.environ[base]) / suffix)
    for candidate in paths:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise RuntimeError('Install Chromium, Chrome or Edge, or set TSP_BROWSER to its executable.')


def dashboard(data, sections, meta):
    lanes = data['lanes']
    markets = (data.get('selection') or {}).get('partners') or list(lanes)
    options = ''.join(f'<option>{html.escape(code)}</option>' for code in markets)
    toolbar = ('<nav><button id="language" type="button" lang="ar">العربية</button>'
               '<label>' + localized('market') + '<select id="market"><option value=""></option>'
               + options + '</select></label></nav>')
    controls = ('<aside id="scenarioBox" hidden><label class="controls">' + localized('scenario') +
                '<select id="scenario"><option value="low"></option><option value="base" selected></option>'
                '<option value="high"></option></select></label><p id="metric" aria-live="polite"></p><p>'
                + localized('scenario_note') + '</p></aside>')
    articles = ''.join(article(lang, sections, meta, True) for lang in ('en', 'ar'))
    engine = TEMPLATE.read_text(encoding='utf-8').split('/*ENGINE-START*/', 1)[1].split('/*ENGINE-END*/', 1)[0]
    payload = json.dumps({'labels': LABELS, 'lanes': lanes}, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c')
    js = """
const byId = id => document.getElementById(id);
let idx = 0;
function sync() {
  const code = byId('market').value, lang = idx ? 'ar' : 'en';
  const label = key => payload.labels[key][idx];
  document.documentElement.lang = lang;
  document.documentElement.dir = idx ? 'rtl' : 'ltr';
  document.title = label('title');
  byId('language').textContent = idx ? 'English' : 'العربية';
  byId('language').lang = idx ? 'en' : 'ar';
  document.querySelectorAll('article[lang],span[lang]').forEach(el => el.hidden = el.lang !== lang);
  document.querySelectorAll('section[data-iso]').forEach(el =>
    el.hidden = Boolean(code && el.dataset.iso && el.dataset.iso !== code));
  byId('market').options[0].textContent = label('all');
  for (const option of byId('scenario').options) option.textContent = label(option.value);
  const lane = payload.lanes[code];
  byId('scenarioBox').hidden = !lane;
  if (lane) {
    const result = ENGINE.computeLane(lane, {scenario:byId('scenario').value});
    const format = (v, cur) => v == null ? label('missing') :
      new Intl.NumberFormat(lang, {maximumFractionDigits:4}).format(v) + ' ' + (cur || '');
    const required = result.price_basis === 'required_at_target_margin';
    const requiredPrice = lane.perspective === 'import' ? result.required_local_price_per_unit : result.required_price_per_unit;
    byId('metric').textContent = label('cost') + ' · ' + format(result.user_cost, lane.model_currency)
      + '   |   ' + label(required ? 'needed' : 'margin') + ' · '
      + format(required ? requiredPrice : result.margin,
               required ? lane.price_currency : lane.model_currency);
  }
}
byId('language').onclick = () => {idx = 1 - idx; sync();};
byId('market').onchange = byId('scenario').onchange = sync;
sync();
"""
    return page(toolbar + controls + articles + '<script>' + engine + '\nconst payload=' + payload + ';' + js + '</script>')


def write_documents(out: Path, study: Path, sections: list[dict]):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = build_data(study)
    inputs = data['inputs']
    meta = '  ·  '.join(str(x) for x in (inputs['study_id'], inputs.get('date_prepared'),
                                          'HS ' + str(inputs['product']['hs_code'])) if x)
    executable = browser()
    with tempfile.TemporaryDirectory(dir=out.resolve(), ignore_cleanup_errors=True) as tmp:
        work = Path(tmp).resolve()
        word(work, sections, meta)
        (work / 'dashboard.html').write_text(dashboard(data, sections, meta), encoding='utf-8')
        for lang in ('en', 'ar'):
            source = work / f'study-{lang}.html'
            source.write_text(page(article(lang, sections, meta, False), lang), encoding='utf-8')
            pdf = source.with_suffix('.pdf')
            args = [executable, '--headless', '--no-first-run', '--disable-gpu',
                    '--no-pdf-header-footer',
                    f'--user-data-dir={work / ("profile-" + lang)}', f'--print-to-pdf={pdf}', source.as_uri()]
            subprocess.run(args, check=True, timeout=60)
            if not pdf.exists() or pdf.read_bytes()[:5] != b'%PDF-':
                raise RuntimeError(f'Browser failed to render {pdf.name}')
        for name in ('dashboard.html', 'study-en.pdf', 'study-ar.pdf', 'study-bilingual.docx'):
            shutil.copyfile(work / name, out / name)
