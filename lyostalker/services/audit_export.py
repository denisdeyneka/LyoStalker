"""CSV and PDF exports for filtered audit events."""

import csv
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile
from typing import Any


CSV_FIELDS = (
    "event_id", "timestamp_utc", "user_id", "user_name", "user_role", "category",
    "event_type", "description", "object_type", "object_id", "outcome", "details",
    "previous_hash", "event_hash",
)


def write_csv(events: list[dict[str, Any]], path: str | Path) -> Path:
    target = Path(path)
    temporary = _temporary_path(target)
    try:
        with temporary.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, delimiter=";", extrasaction="ignore")
            writer.writeheader()
            for event in events:
                row = dict(event)
                row["details"] = json.dumps(event.get("details", {}), ensure_ascii=False, sort_keys=True)
                writer.writerow(row)
        os.replace(temporary, target)
        return target
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def write_pdf(events: list[dict[str, Any]], path: str | Path, filters: dict[str, str]) -> Path:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
    except ImportError as error:
        raise RuntimeError("Для PDF-експорту потрібно встановити залежність reportlab.") from error

    target = Path(path)
    temporary = _temporary_path(target)
    regular_font, bold_font = _register_unicode_font(pdfmetrics, TTFont)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("AuditTitle", parent=styles["Title"], fontName=bold_font, fontSize=17, leading=21, textColor=colors.HexColor("#0C3965"), alignment=TA_LEFT)
    body_style = ParagraphStyle("AuditBody", parent=styles["Normal"], fontName=regular_font, fontSize=7, leading=9, wordWrap="CJK")
    header_style = ParagraphStyle("AuditHeader", parent=body_style, fontName=bold_font, textColor=colors.white)
    filter_text = ", ".join(f"{key}: {value}" for key, value in filters.items() if value) or "без фільтрів"
    generated = datetime.now().astimezone().strftime("%d.%m.%Y %H:%M:%S %Z")
    rows = [[Paragraph(label, header_style) for label in ("ID події", "Дата/час UTC", "Користувач / роль", "Категорія / тип", "Опис", "Об’єкт", "Результат", "Деталі")]]
    for event in events:
        rows.append([
            _para(event.get("event_id")),
            _para(event.get("timestamp_utc")),
            _para(f"{event.get('user_name')} / {event.get('user_role')}"),
            _para(f"{event.get('category')} / {event.get('event_type')}"),
            _para(event.get("description")),
            _para(f"{event.get('object_type') or ''} {event.get('object_id') or ''}"),
            _para(event.get("outcome")),
            _para(json.dumps(event.get("details", {}), ensure_ascii=False, sort_keys=True)),
        ])
    table = LongTable(rows, colWidths=[18*mm, 27*mm, 29*mm, 31*mm, 43*mm, 28*mm, 18*mm, 77*mm], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0C3965")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#DCE4EC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6F9")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    def footer(canvas: Any, document: Any) -> None:
        canvas.saveState()
        canvas.setFont(regular_font, 8)
        canvas.setFillColor(colors.HexColor("#607487"))
        canvas.drawString(12*mm, 8*mm, "Аудиторський слід LyoStalker")
        canvas.drawRightString(landscape(A4)[0] - 12*mm, 8*mm, f"Сторінка {document.page}")
        canvas.restoreState()

    document = SimpleDocTemplate(str(temporary), pagesize=landscape(A4), rightMargin=10*mm, leftMargin=10*mm, topMargin=13*mm, bottomMargin=15*mm, title="Аудиторський слід")
    story = [Paragraph("Аудиторський слід", title_style), Spacer(1, 3*mm), Paragraph(f"Сформовано: {generated}", body_style), Paragraph(f"Фільтри: {_escape(filter_text)}", body_style), Paragraph(f"Кількість подій: {len(events)}", body_style), Spacer(1, 5*mm), table]
    try:
        document.build(story, onFirstPage=footer, onLaterPages=footer)
        os.replace(temporary, target)
        return target
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _temporary_path(target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=f".{target.stem}_", suffix=target.suffix, dir=target.parent)
    os.close(handle)
    return Path(name)


def _para(value: Any) -> Any:
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph

    style = ParagraphStyle("AuditCell", parent=getSampleStyleSheet()["Normal"], fontName="LyoAudit", fontSize=6.5, leading=8, textColor=colors.HexColor("#172B3D"), alignment=TA_LEFT, wordWrap="CJK")
    return Paragraph(_escape(value), style)


def _register_unicode_font(pdfmetrics: Any, font_type: Any) -> tuple[str, str]:
    candidates = (
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        (Path("/Library/Fonts/Arial.ttf"), Path("/Library/Fonts/Arial Bold.ttf")),
    )
    for regular, bold in candidates:
        if regular.exists() and bold.exists():
            pdfmetrics.registerFont(font_type("LyoAudit", str(regular)))
            pdfmetrics.registerFont(font_type("LyoAudit-Bold", str(bold)))
            return "LyoAudit", "LyoAudit-Bold"
    raise RuntimeError("Не знайдено Unicode-шрифт для PDF з кирилицею (потрібен Arial або DejaVu Sans).")


def _escape(value: Any) -> str:
    text = str(value if value is not None else "")
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
