"""The single predefined certificate template (landscape A4).

The design lives here, separate from the code that saves files, so changing
how the certificate looks never touches the processing logic.

Normal-length text is drawn at exactly the same positions and sizes as the
original design. Text that is too wide is first shrunk and, if it still does
not fit, wrapped onto extra lines; everything below it moves down so nothing
is ever drawn off the page or on top of another element.
"""

from dataclasses import dataclass
from datetime import date

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

PAGE_SIZE = landscape(A4)
NAVY = HexColor("#1F3A5F")
GOLD = HexColor("#B8903A")
GREY = HexColor("#555555")

# Horizontal space available to centred text (80 pt margin on each side).
USABLE_WIDTH = PAGE_SIZE[0] - 160
LINE_SPACING = 1.15


@dataclass(frozen=True)
class CertificateData:
    """Everything the template needs to fill in one certificate."""

    certificate_id: str
    recipient_name: str
    event_name: str
    event_date: date
    issuer_name: str


def fit_text(
    text: str,
    font: str,
    max_size: int,
    min_size: int,
    max_width: float,
    max_lines: int = 2,
) -> tuple[int, list[str]]:
    """Choose a font size and line split so ``text`` fits inside ``max_width``.

    1. Use the largest size (stepping down by 2) at which the text fits on
       one line.
    2. Otherwise use the largest size at which it fits on ``max_lines`` lines.
    3. Otherwise use ``min_size`` with as many lines as needed.
    """
    for size in range(max_size, min_size - 1, -2):
        if stringWidth(text, font, size) <= max_width:
            return size, [text]
    for size in range(max_size, min_size - 1, -2):
        lines = simpleSplit(text, font, size, max_width)
        if len(lines) <= max_lines and all(
            stringWidth(line, font, size) <= max_width for line in lines
        ):
            return size, lines
    return min_size, _hard_wrap(text, font, min_size, max_width)


def _hard_wrap(text: str, font: str, size: int, max_width: float) -> list[str]:
    """Wrap on spaces, and break single words that are wider than a line."""
    lines: list[str] = []
    for line in simpleSplit(text, font, size, max_width):
        current = ""
        for char in line:
            if current and stringWidth(current + char, font, size) > max_width:
                lines.append(current)
                current = char
            else:
                current += char
        if current:
            lines.append(current)
    return lines or [text]


def _draw_lines(
    pdf: Canvas, centre: float, first_baseline: float, size: int, lines: list[str]
) -> float:
    """Draw centred lines top-down. Returns the extra height used beyond one line."""
    leading = size * LINE_SPACING
    for index, line in enumerate(lines):
        pdf.drawCentredString(centre, first_baseline - index * leading, line)
    return (len(lines) - 1) * leading


def draw_certificate(pdf: Canvas, data: CertificateData) -> None:
    width, height = PAGE_SIZE
    centre = width / 2

    # Double border.
    pdf.setStrokeColor(NAVY)
    pdf.setLineWidth(4)
    pdf.rect(30, 30, width - 60, height - 60)
    pdf.setStrokeColor(GOLD)
    pdf.setLineWidth(1.5)
    pdf.rect(42, 42, width - 84, height - 84)

    # Title.
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 38)
    pdf.drawCentredString(centre, height - 120, "CERTIFICATE OF PARTICIPATION")
    pdf.setStrokeColor(GOLD)
    pdf.setLineWidth(2)
    pdf.line(centre - 150, height - 138, centre + 150, height - 138)

    # Recipient. ``shift`` grows when a block needs more than one line.
    shift = 0.0
    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 16)
    pdf.drawCentredString(centre, height - 185, "This is to certify that")

    name_size, name_lines = fit_text(
        data.recipient_name, "Helvetica-Bold", 34, 12, USABLE_WIDTH
    )
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", name_size)
    shift += _draw_lines(pdf, centre, height - 235, name_size, name_lines)

    # Event.
    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 16)
    pdf.drawCentredString(centre, height - 280 - shift, "has successfully participated in")

    event_size, event_lines = fit_text(
        data.event_name, "Helvetica-Bold", 26, 12, USABLE_WIDTH
    )
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", event_size)
    shift += _draw_lines(pdf, centre, height - 320 - shift, event_size, event_lines)

    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 14)
    pdf.drawCentredString(
        centre, height - 350 - shift, f"held on {data.event_date.strftime('%d %B %Y')}"
    )

    # Issuer. The last issuer line stays at its original baseline (95) and
    # extra lines grow upwards, pushing the signature line up with them.
    issuer_size, issuer_lines = fit_text(
        data.issuer_name, "Helvetica-Bold", 14, 9, USABLE_WIDTH
    )
    issuer_leading = issuer_size * LINE_SPACING
    issuer_extra = (len(issuer_lines) - 1) * issuer_leading

    pdf.setStrokeColor(NAVY)
    pdf.setLineWidth(1)
    pdf.line(centre - 100, 115 + issuer_extra, centre + 100, 115 + issuer_extra)
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", issuer_size)
    _draw_lines(pdf, centre, 95 + issuer_extra, issuer_size, issuer_lines)
    pdf.setFillColor(GREY)
    pdf.setFont("Helvetica", 10)
    pdf.drawCentredString(centre, 80, "Issued by")

    # Footer: certificate ID so the document can be traced back to the database.
    pdf.setFont("Helvetica", 9)
    pdf.drawCentredString(centre, 55, f"Certificate ID: {data.certificate_id}")
