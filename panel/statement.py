"""Cash statement ("extrato"): every amount that came in or went out in a period, with a PDF to check the totals.

What counts as money moving through TravelPipa:
- In: deposits (Mercado Pago or typed in the panel) and payment links paid by customers.
- Settling with the partner when a service is closed: the rest of the commission received from the driver/guide
  (in) or, when the customer paid more to TravelPipa than the commission, what was passed on to them (out).
- Out: the expenses typed in Sales (Google Ads, fees...).
"""
import datetime
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO

from django.db.models import Q
from django.utils import timezone

from bookings.models import BookingRequest, Expense, PaymentLink

ZERO = Decimal("0")


@dataclass
class Entry:
    date: datetime.date
    kind: str
    name: str
    detail: str
    reference: str
    amount: Decimal  # positive = in, negative = out
    booking_id: int | None = None

    @property
    def is_in(self):
        return self.amount > 0

    @property
    def out_amount(self):
        return -self.amount if self.amount < 0 else ZERO


def _day(value, fallback=None):
    if value is None:
        return fallback
    if isinstance(value, datetime.datetime):
        return timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    return value


def entries(start, end):
    """Money movements between start and end (inclusive), oldest first."""
    out = []
    in_range = lambda d: d is not None and start <= d <= end  # noqa: E731

    bookings = (BookingRequest.objects.select_related("experience__category").prefetch_related("payment_links")
                .filter(Q(deposit_received__gt=0) | Q(payment_status=BookingRequest.PaymentStatus.PAID)
                        | Q(commission_received_at__isnull=False)))
    for b in bookings:
        service = b.service_title
        # Deposit
        if b.deposit_paid:
            online = b.payment_status == BookingRequest.PaymentStatus.PAID and b.paid_amount
            when = _day(b.paid_at if online else b.deposit_received_at, _day(b.created_at))
            if in_range(when):
                out.append(Entry(when, "Sinal (Mercado Pago)" if online else "Sinal", b.full_name, service,
                                 b.reference, b.deposit_paid, b.pk))
        # Payment links
        for link in b.payment_links.all():
            if link.status == PaymentLink.Status.PAID:
                when = _day(link.paid_at, _day(link.created_at))
                if in_range(when):
                    detail = f"{service} — {link.description}" if link.description else service
                    out.append(Entry(when, "Link de pagamento", b.full_name, detail, b.reference,
                                     link.paid_amount or link.amount, b.pk))
        # Settling with the driver / guide when the service was closed
        if b.commission_received_at and b.commission_received is not None:
            settle = b.commission_received - b.links_paid
            when = _day(b.commission_received_at)
            if settle and in_range(when):
                who = b.staff_word
                kind = f"Comissão recebida do {who}" if settle > 0 else f"Repasse ao {who}"
                out.append(Entry(when, kind, b.full_name, service, b.reference, settle, b.pk))

    for e in Expense.objects.filter(date__gte=start, date__lte=end):
        out.append(Entry(e.date, "Despesa", e.get_category_display(), e.description, "", -e.amount))

    out.sort(key=lambda x: (x.date, x.reference, x.kind))
    return out


def totals(items):
    money_in = sum((e.amount for e in items if e.amount > 0), ZERO)
    money_out = -sum((e.amount for e in items if e.amount < 0), ZERO)
    return {"in": money_in, "out": money_out, "balance": money_in - money_out, "count": len(items)}


def brl(value):
    sign = "-" if value < 0 else ""
    return f"{sign}R$ {abs(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pdf(items, start, end, title="TravelPipa"):
    """The statement as a PDF (bytes)."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ink, teal, orange, line = (colors.HexColor("#123B50"), colors.HexColor("#007F86"), colors.HexColor("#C2552A"),
                               colors.HexColor("#E4DCCD"))
    buf = BytesIO()
    page = landscape(A4)
    generated = timezone.localtime()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#6B7C86"))
        canvas.drawString(14 * mm, 9 * mm, f"{title} · extrato de {start:%d/%m/%Y} a {end:%d/%m/%Y} · "
                                           f"gerado em {generated:%d/%m/%Y %H:%M}")
        canvas.drawRightString(page[0] - 14 * mm, 9 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f"Extrato {title} {start:%d-%m-%Y} a {end:%d-%m-%Y}")
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=ink,
                        alignment=0, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#5A6B75"))
    cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=8.5, leading=10.5, textColor=ink)
    small = ParagraphStyle("small", parent=cell, fontSize=7.5, leading=9, textColor=colors.HexColor("#5A6B75"))
    num = ParagraphStyle("num", parent=cell, alignment=TA_RIGHT)

    t = totals(items)
    story = [Paragraph(f"{title} — Extrato de entradas e saídas", h1),
             Paragraph(f"Período: <b>{start:%d/%m/%Y}</b> a <b>{end:%d/%m/%Y}</b> · {t['count']} lançamento"
                       f"{'s' if t['count'] != 1 else ''}", sub),
             Spacer(1, 5 * mm)]

    summary = Table([["Entradas", "Saídas", "Saldo do período"],
                     [brl(t["in"]), brl(t["out"]), brl(t["balance"])]],
                    colWidths=[60 * mm, 60 * mm, 60 * mm], hAlign="LEFT")
    summary.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica", 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#5A6B75")),
        ("FONT", (0, 1), (-1, 1), "Helvetica-Bold", 14),
        ("TEXTCOLOR", (0, 1), (0, 1), teal), ("TEXTCOLOR", (1, 1), (1, 1), orange),
        ("TEXTCOLOR", (2, 1), (2, 1), ink if t["balance"] >= 0 else orange),
        ("BOX", (0, 0), (-1, -1), 0.6, line), ("INNERGRID", (0, 0), (-1, -1), 0.6, line),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FBF8F3")),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    story += [summary, Spacer(1, 6 * mm)]

    rows = [["Data", "Tipo", "Nome", "Serviço / descrição", "Reserva", "Entrada", "Saída", "Saldo"]]
    running = ZERO
    for e in items:
        running += e.amount
        rows.append([f"{e.date:%d/%m/%Y}", Paragraph(e.kind, cell), Paragraph(e.name or "—", cell),
                     Paragraph(e.detail or "—", small), e.reference or "",
                     Paragraph(brl(e.amount), num) if e.amount > 0 else "",
                     Paragraph(brl(-e.amount), num) if e.amount < 0 else "",
                     Paragraph(brl(running), num)])
    if not items:
        rows.append(["", Paragraph("Nenhuma entrada ou saída neste período.", cell), "", "", "", "", "", ""])
    rows.append(["", "", "", "", "TOTAL", Paragraph(f"<b>{brl(t['in'])}</b>", num),
                 Paragraph(f"<b>{brl(t['out'])}</b>", num), Paragraph(f"<b>{brl(t['balance'])}</b>", num)])
    widths = [21 * mm, 38 * mm, 42 * mm, 72 * mm, 25 * mm, 24 * mm, 24 * mm, 24 * mm]
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), ink), ("ALIGN", (5, 0), (-1, 0), "RIGHT"),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5), ("TEXTCOLOR", (0, 1), (-1, -1), ink),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, line),
        ("LINEABOVE", (0, -1), (-1, -1), 1, ink), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FBF8F3")),
        ("FONT", (4, -1), (4, -1), "Helvetica-Bold", 8.5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(1, len(rows) - 1):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#FDFBF8")))
    table.setStyle(TableStyle(style))
    story.append(table)
    story += [Spacer(1, 4 * mm), Paragraph(
        "Entradas: sinais e links de pagamento pagos pelos clientes, e o restante da comissão recebido do "
        "motorista/guia ao fechar o serviço. Saídas: despesas lançadas em Vendas e repasses ao motorista/guia "
        "quando o cliente pagou à TravelPipa mais que a comissão. A data de cada linha é o dia em que o dinheiro "
        "entrou ou saiu.", small)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
