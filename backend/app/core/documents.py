"""Branded Word and PDF output. Colours, name and removed fields come from the client configuration."""
import io
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..db import now
from ..settings import AGENCY, REGIONS

A = AGENCY["agency"]
BRAND = A["brand_color"]
MADE_UP = "Demo document. Fictional agency and generated data."


def _rgb(h):
    return RGBColor(int(h[:2], 16), int(h[2:4], 16), int(h[4:], 16))


def _rule(par, color):
    b = OxmlElement("w:pBdr")
    e = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "8"), ("space", "4"), ("color", color)):
        e.set(qn(f"w:{k}"), v)
    b.append(e)
    par._p.get_or_add_pPr().append(b)


def pack_docx(p):
    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2.2)
    s.top_margin, s.bottom_margin = Cm(2), Cm(1.8)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    st.paragraph_format.space_after = Pt(4)
    head = s.header.paragraphs[0]
    run = head.add_run(A["name"])
    run.bold, run.font.size, run.font.color.rgb = True, Pt(12), _rgb(BRAND)
    _rule(head, BRAND)
    foot = s.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    f = foot.add_run(MADE_UP)
    f.font.size, f.font.color.rgb = Pt(8), RGBColor(110, 110, 110)

    def h(text, size=12.5, before=12):
        x = d.add_paragraph()
        x.paragraph_format.space_before, x.paragraph_format.keep_with_next = Pt(before), True
        rr = x.add_run(text)
        rr.bold, rr.font.size, rr.font.color.rgb = True, Pt(size), _rgb(BRAND)

    h(p["name"], 20, 0)
    d.add_paragraph(f"{p['title']} | Submitted for {p['job']}, {p['client']}")
    h("Summary against your requirements")
    for c in p["claims"]:
        x = d.add_paragraph(style="List Bullet")
        x.add_run(f"{c['requirement']}: ").bold = True
        x.add_run(c["claim"])
    if p["gaps"]:
        h("Points to discuss at interview")
        for g in p["gaps"]:
            d.add_paragraph(g, style="List Bullet")
    d.add_page_break()
    h("Curriculum vitae", 15, 0)
    d.add_paragraph(p["cv"]["profile"])
    h("Skills")
    d.add_paragraph(", ".join(p["cv"]["skills"]))
    if p["cv"]["experience"]:
        h("Experience")
    for e in p["cv"]["experience"]:
        x = d.add_paragraph()
        x.paragraph_format.keep_with_next, x.paragraph_format.space_before = True, Pt(6)
        x.add_run(f"{e['title']}, {e['company']}").bold = True
        x.add_run(f"\n{e['dates']}").font.color.rgb = RGBColor(90, 90, 90)
        for b in e["points"]:
            d.add_paragraph(b, style="List Bullet")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _styles():
    brand = colors.HexColor(f"#{BRAND}")
    base = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=14.5, textColor=colors.HexColor("#1c2320"))
    return {"brand": brand, "b": base, "h1": ParagraphStyle("h1", base, fontName="Helvetica-Bold", fontSize=19, leading=24, textColor=brand),
            "h2": ParagraphStyle("h2", base, fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=brand, spaceBefore=12, spaceAfter=4, keepWithNext=1),
            "li": ParagraphStyle("li", base, leftIndent=12, bulletIndent=2, spaceAfter=3), "mute": ParagraphStyle("m", base, textColor=colors.HexColor("#5b655f")),
            "cell": ParagraphStyle("c", base, fontSize=9, leading=12)}


def _pdf(story, title):
    out = io.BytesIO()
    brand = colors.HexColor(f"#{BRAND}")

    def frame(cv, doc):
        cv.saveState()
        cv.setFont("Helvetica-Bold", 11)
        cv.setFillColor(brand)
        cv.drawString(2.2 * cm, A4[1] - 1.4 * cm, A["name"])
        cv.setStrokeColor(brand)
        cv.line(2.2 * cm, A4[1] - 1.65 * cm, A4[0] - 2.2 * cm, A4[1] - 1.65 * cm)
        cv.setFont("Helvetica", 7.5)
        cv.setFillColor(colors.HexColor("#6b736e"))
        cv.drawString(2.2 * cm, 1.1 * cm, MADE_UP)
        cv.drawRightString(A4[0] - 2.2 * cm, 1.1 * cm, f"Page {doc.page}")
        cv.restoreState()

    SimpleDocTemplate(out, pagesize=A4, title=title, author=A["name"], leftMargin=2.2 * cm, rightMargin=2.2 * cm, topMargin=2.3 * cm, bottomMargin=1.9 * cm).build(
        story, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()


def pack_pdf(p):
    from reportlab.platypus import PageBreak
    s, e = _styles(), escape

    def li(t):
        return Paragraph(t, s["li"], bulletText="•")

    story = [Paragraph(e(p["name"]), s["h1"]), Paragraph(e(f"{p['title']} | Submitted for {p['job']}, {p['client']}"), s["mute"]), Paragraph("Summary against your requirements", s["h2"])]
    story += [li(f"<b>{e(c['requirement'])}:</b> {e(c['claim'])}") for c in p["claims"]]
    if p["gaps"]:
        story += [Paragraph("Points to discuss at interview", s["h2"])] + [li(e(g)) for g in p["gaps"]]
    story += [PageBreak(), Paragraph("Curriculum vitae", s["h1"]), Spacer(1, 4), Paragraph(e(p["cv"]["profile"]), s["b"]), Paragraph("Skills", s["h2"]),
              Paragraph(e(", ".join(p["cv"]["skills"])), s["b"]), Paragraph("Experience", s["h2"])]
    for x in p["cv"]["experience"]:
        story.append(KeepTogether([Paragraph(f"<b>{e(x['title'])}, {e(x['company'])}</b>", s["b"]), Paragraph(e(x["dates"]), s["mute"]), *[li(e(b)) for b in x["points"]], Spacer(1, 6)]))
    return _pdf(story, f"Candidate submission: {p['job']}")


def _table(rows, widths, s):
    t = Table([[Paragraph(escape(str(c)), s["cell"]) for c in r] for r in rows], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#d5dbd7")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9efeb")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def audit_report(sm):
    s = _styles()
    total = max(1, sm["total"])
    st = list(sm["counts"])
    story = [Paragraph("Candidate database audit", s["h1"]), Paragraph(f"{sm['total']:,} records, {now():%d %B %Y}", s["mute"]), Paragraph("Status of every record", s["h2"]),
             _table([["Status", "Records", "Share"]] + [[k, f"{v:,}", f"{v / total:.0%}"] for k, v in sm["counts"].items()], [7 * cm, 4 * cm, 4 * cm], s),
             Paragraph("By country", s["h2"]),
             _table([["Country", *st]] + [[REGIONS[c]["name"], *[f"{v.get(k, 0):,}" for k in st]] for c, v in sorted(sm["by_country"].items())], [4.2 * cm] + [3 * cm] * 4, s),
             Paragraph("Rules applied", s["h2"]),
             _table([["Country", "Retention", "Consent needed to message", "Confirmed by counsel"]] +
                    [[r["name"], f"{r['retention_months']['value']} months", "Yes" if r["candidate_message_needs_consent"]["value"] else "No", r["retention_months"]["confirmed_on"] or "Not yet"]
                     for r in REGIONS.values()], [4.2 * cm, 3 * cm, 5 * cm, 4 * cm], s),
             Spacer(1, 8), Paragraph("Retention periods are placeholders until the client's counsel confirms them. The CSV export lists every record with its reason.", s["mute"])]
    return _pdf(story, "Candidate database audit")
