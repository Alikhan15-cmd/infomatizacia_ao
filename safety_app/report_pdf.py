from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle


FONT_DIR = Path(__file__).with_name("fonts")
FONT = "BriefingsSans"
BOLD_FONT = "BriefingsSansBold"
# Встроенные шрифты одинаково отображают кириллицу в Windows и Linux.
pdfmetrics.registerFont(TTFont(FONT, FONT_DIR / "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont(BOLD_FONT, FONT_DIR / "DejaVuSans-Bold.ttf"))


def page_number(canvas, document):
    canvas.setFont(FONT, 8)
    canvas.setFillColor(colors.HexColor("#536472"))
    canvas.drawRightString(document.pagesize[0] - 24, 20, f"Страница {document.page}")


def build_report_pdf(title, headers, rows, column_widths):
    stream = BytesIO()
    document = SimpleDocTemplate(
        stream, pagesize=landscape(A4), title=title,
        leftMargin=24, rightMargin=24, topMargin=26, bottomMargin=34,
    )
    heading = ParagraphStyle(
        "report_title", fontName=BOLD_FONT, fontSize=17, leading=21,
        textColor=colors.HexColor("#162632"),
    )
    body = ParagraphStyle("report_cell", fontName=FONT, fontSize=8.5, leading=11.5)
    header = ParagraphStyle(
        "report_column", parent=body, fontName=BOLD_FONT, textColor=colors.white,
    )
    intro = "Система учёта инструктажей по технике безопасности"
    story = [Paragraph(intro, body), Spacer(1, 7), Paragraph(escape(title), heading),
             Spacer(1, 8), Paragraph(f"Строк: {len(rows)}", body), Spacer(1, 12)]

    table_data = [[Paragraph(escape(label), header) for label in headers]]
    for values in rows:
        # Перенос длинных ФИО и примечаний обрабатывает Paragraph.
        table_data.append([
            Paragraph(escape(" ".join(str(value).split()) or "—"), body) for value in values
        ])
    table = LongTable(table_data, colWidths=column_widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#284752")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F6F6")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D0DADB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    if not rows:
        story.extend([Spacer(1, 10), Paragraph("По выбранным условиям строки не найдены.", body)])
    document.build(story, onFirstPage=page_number, onLaterPages=page_number)
    return stream.getvalue()
