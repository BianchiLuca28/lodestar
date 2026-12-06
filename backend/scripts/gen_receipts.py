"""Synthetic receipt photos for the receipt eval set (issue #140, design §6.5).

Usage: make receipt-samples  (writes evals/datasets/receipts/: the images and cases.jsonl)

Fake shops and amounts only (invariant 5), drawn as Italian "documento commerciale" receipts in a
few layouts (supermarket, bar, pharmacy, filling station, restaurant), some rotated, blurred or
shot on a grey table like a phone photo. Reproducible: a fixed seed and Pillow's bundled font, so
the same images come out on any machine.
"""

import json
import random
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).parents[2]
OUTPUT = ROOT / "evals" / "datasets" / "receipts"
WIDTH = 460
MARGIN = 22


@dataclass(frozen=True)
class Receipt:
    id: str
    layout: str  # supermarket · bar · pharmacy · fuel · restaurant
    merchant: str  # as printed on top
    expected_merchant: str  # the name the user would recognise
    address: str
    date_text: str  # as printed, with the time when the layout prints one
    expected_date: str  # ISO
    items: tuple[tuple[str, str], ...]  # (description, amount as printed)
    total: str  # as printed, "42,10"
    payment: str | None  # cash · card · None when the receipt doesn't say
    sent_at: str  # when the photo is "sent": dates resolve against it
    rotate: float = 0.0
    blur: float = 0.0
    photo: bool = False  # on a grey table, with a shadow
    faded: bool = False  # old thermal paper: grey ink, low contrast
    small: bool = False  # a low-resolution photo, half the size
    category: str | None = None  # the draft's category; by default the layout's (#156)


def _total(items: tuple[tuple[str, str], ...]) -> str:
    total = sum(Decimal(a.replace(",", ".")) for _, a in items)
    return f"{total:.2f}".replace(".", ",")


def r(
    id: str,
    layout: str,
    merchant: str,
    address: str,
    date_text: str,
    expected_date: str,
    items: tuple[tuple[str, str], ...],
    payment: str | None,
    expected_merchant: str | None = None,
    sent_on: str | None = None,  # when the photo is sent, if later than the receipt's day
    category: str | None = None,
    **look: float | bool,
) -> Receipt:
    sent = f"{sent_on or expected_date}T21:00:00+01:00"
    return Receipt(id, layout, merchant, expected_merchant or merchant, address, date_text,
                   expected_date, items, _total(items), payment, sent,
                   category=category or CATEGORY[layout], **look)  # type: ignore[arg-type]  # fmt: skip


CATEGORY = {  # config.example's categories
    "supermarket": "🥦 Spesa",
    "bar": "🍝 Ristoranti",
    "pharmacy": "🩺 Salute",
    "fuel": "🚲 Trasporti",
    "restaurant": "🍝 Ristoranti",
}

# fmt: off
RECEIPTS = [
    r("super-card", "supermarket", "SUPERMERCATO IL GIRASOLE S.R.L.", "Via Saragozza 12 - Bologna",
      "03/11/2026 18:42", "2026-11-03",
      (("LATTE INTERO 1L", "1,39"), ("PANE COMUNE", "2,10"), ("MELE GOLDEN", "3,48"),
       ("PASTA PENNE 500G", "0,99"), ("PARMIGIANO", "6,90")), "card",
      "Supermercato Il Girasole"),
    r("super-cash-rotated", "supermarket", "MERCATO FRESCO SPA", "Piazza Aldrovandi 3 - Bologna",
      "07/11/2026 10:15", "2026-11-07",
      (("ZUCCHINE", "2,35"), ("POMODORI", "3,10"), ("UOVA X6", "2,49")), "cash",
      "Mercato Fresco", rotate=4.0),
    r("super-long-blur", "supermarket", "SUPERMERCATO IL GIRASOLE S.R.L.",
      "Via Saragozza 12 - Bologna",
      "12/11/2026 19:03", "2026-11-12",
      (("ACQUA NAT. 6X1,5L", "2,94"), ("BISCOTTI", "2,79"), ("CAFFE MACINATO", "4,59"),
       ("DETERSIVO PIATTI", "1,89"), ("YOGURT X4", "2,15"), ("PROSCIUTTO COTTO", "3,80"),
       ("INSALATA", "1,29"), ("BANANE", "1,96")), "card",
      "Supermercato Il Girasole", blur=1.2),
    r("super-photo", "supermarket", "MERCATO FRESCO SPA", "Piazza Aldrovandi 3 - Bologna",
      "15/11/26 11:20", "2026-11-15",
      (("FARINA 00 1KG", "0,89"), ("LIEVITO", "0,45"), ("MOZZARELLA", "1,99"),
       ("PASSATA", "1,15")), "card", "Mercato Fresco", photo=True, rotate=-3.0),
    r("bar-cash", "bar", "BAR CENTRALE", "Via Indipendenza 40 - Bologna",
      "04/11/2026 08:12", "2026-11-04",
      (("CAFFE", "1,30"), ("CORNETTO", "1,50")), "cash"),
    r("bar-card-rotated", "bar", "CAFFETTERIA DUE TORRI SNC", "Strada Maggiore 5 - Bologna",
      "06/11/2026 16:47", "2026-11-06",
      (("CAPPUCCINO", "1,80"), ("SPREMUTA", "3,50"), ("TRAMEZZINO", "3,20")), "card",
      "Caffetteria Due Torri", rotate=-6.0),
    r("bar-no-payment", "bar", "BAR CENTRALE", "Via Indipendenza 40 - Bologna",
      "10/11/2026 07:55", "2026-11-10",
      (("CAFFE", "1,30"),), None),
    r("bar-photo-blur", "bar", "GELATERIA LA FRAGOLA", "Via San Vitale 21 - Bologna",
      "09.11.2026 21:30", "2026-11-09",
      (("COPPETTA MEDIA", "3,50"), ("CONO PICCOLO", "2,50")), "cash",
      "Gelateria La Fragola", photo=True, blur=0.9, rotate=2.5),
    r("pharma-card", "pharmacy", "FARMACIA SAN LUCA DR. VERDI", "Via Andrea Costa 88 - Bologna",
      "05-11-2026 17:22", "2026-11-05",
      (("PARACETAMOLO 500MG", "4,90"), ("CEROTTI", "3,60")), "card", "Farmacia San Luca"),
    r("pharma-cash-rotated", "pharmacy", "FARMACIA COMUNALE N. 4",
      "Via Emilia Ponente 102 - Bologna",
      "11-11-26 09:40", "2026-11-11",
      (("SCIROPPO TOSSE", "8,50"), ("SPRAY NASALE", "6,20"), ("VITAMINA C", "7,90")), "cash",
      "Farmacia Comunale N. 4", rotate=5.0),
    r("pharma-photo", "pharmacy", "FARMACIA SAN LUCA DR. VERDI", "Via Andrea Costa 88 - Bologna",
      "18/11/2026 12:05", "2026-11-18",
      (("IBUPROFENE 400MG", "5,40"),), "card", "Farmacia San Luca", photo=True),
    r("fuel-card", "fuel", "STAZIONE DI SERVIZIO ROSSI CARBURANTI",
      "Via del Lavoro 7 - Casalecchio",
      "08/11/2026 13:11", "2026-11-08",
      (("BENZINA SELF 24,15 L", "42,00"),), "card", "Rossi Carburanti"),
    r("fuel-cash-blur", "fuel", "DISTRIBUTORE AURORA PETROLI", "SS 64 Porrettana km 3",
      "13/11/2026 07:48", "2026-11-13",
      (("GASOLIO SELF 18,40 L", "30,00"),), "cash", "Aurora Petroli", blur=1.0),
    r("fuel-photo-rotated", "fuel", "STAZIONE DI SERVIZIO ROSSI CARBURANTI",
      "Via del Lavoro 7 - Casalecchio",
      "20/11/2026 18:30", "2026-11-20",
      (("BENZINA SELF 34,50 L", "60,00"),), "card", "Rossi Carburanti", photo=True, rotate=-4.5),
    r("rest-card", "restaurant", "TRATTORIA DA NELLO", "Via Mascarella 14 - Bologna",
      "02/11/2026 22:10", "2026-11-02",
      (("COPERTO X2", "4,00"), ("TAGLIATELLE RAGU", "12,00"), ("TORTELLINI BRODO", "13,00"),
       ("ACQUA", "2,50"), ("VINO ROSSO 1/2", "8,00")), "card", "Trattoria Da Nello"),
    r("rest-cash", "restaurant", "PIZZERIA ZI NENE", "Via del Pratello 30 - Bologna",
      "14/11/2026 21:05", "2026-11-14",
      (("MARGHERITA", "7,50"), ("DIAVOLA", "9,00"), ("BIRRA MEDIA X2", "10,00")), "cash",
      "Pizzeria Zi Nene"),
    r("rest-photo-blur", "restaurant", "OSTERIA DEL SOLE SAS", "Vicolo Ranocchi 1 - Bologna",
      "16/11/2026 20:40", "2026-11-16",
      (("TAGLIERE MISTO", "14,00"), ("VINO CALICE X2", "9,00")), "card",
      "Osteria del Sole", photo=True, blur=1.1),
    r("rest-no-payment-rotated", "restaurant", "PIZZERIA ZI NENE", "Via del Pratello 30 - Bologna",
      "19/11/2026 13:15", "2026-11-19",
      (("PIZZA DEL GIORNO", "8,00"), ("ACQUA", "1,50"), ("CAFFE", "1,20")), None,
      "Pizzeria Zi Nene", rotate=-2.0),
    r("super-late-sent", "supermarket", "SUPERMERCATO IL GIRASOLE S.R.L.",
      "Via Saragozza 12 - Bologna",
      "28/10/2026 17:50", "2026-10-28",
      (("RISO CARNAROLI", "2,99"), ("BRODO GRANULARE", "1,79"), ("OLIO EVO 1L", "8,90")), "card",
      "Supermercato Il Girasole", sent_on="2026-11-02"),
    r("bar-two-digit-year", "bar", "CAFFETTERIA DUE TORRI SNC", "Strada Maggiore 5 - Bologna",
      "17/11/26 10:02", "2026-11-17",
      (("CAFFE DECAFFEINATO", "1,40"), ("BRIOCHE VUOTA", "1,30")), "card",
      "Caffetteria Due Torri"),
    # Hard ones: what a quick phone photo of an old receipt looks like.
    r("hard-blur", "supermarket", "MERCATO FRESCO SPA", "Piazza Aldrovandi 3 - Bologna",
      "21/10/2026 18:05", "2026-10-21",
      (("PANE INTEGRALE", "2,40"), ("LATTE PS 1L", "1,25"), ("CAROTE", "1,10")), "card",
      "Mercato Fresco", sent_on="2026-10-22", blur=2.2, photo=True),
    r("hard-angle", "restaurant", "TRATTORIA DA NELLO", "Via Mascarella 14 - Bologna",
      "23/10/2026 21:40", "2026-10-23",
      (("COPERTO", "2,00"), ("LASAGNE", "11,00"), ("ACQUA", "2,50")), "cash",
      "Trattoria Da Nello", rotate=11.0, photo=True),
    r("hard-faded", "pharmacy", "FARMACIA COMUNALE N. 4", "Via Emilia Ponente 102 - Bologna",
      "25-10-26 10:30", "2026-10-25",
      (("CREMA MANI", "9,90"), ("GARZE STERILI", "3,40")), "card",
      "Farmacia Comunale N. 4", faded=True, blur=0.8),
    r("hard-small", "fuel", "DISTRIBUTORE AURORA PETROLI", "SS 64 Porrettana km 3",
      "27/10/2026 08:20", "2026-10-27",
      (("BENZINA SELF 28,90 L", "50,00"),), "card", "Aurora Petroli",
      small=True, rotate=-7.0, photo=True),
    # Names that don't say what was sold: only the items tell the category (#156).
    r("opaque-pub", "restaurant", "SPACE-ARENA DI ROSSI & BIANCHI SNC", "Via Zamboni 9 - Bologna",
      "21/11/2026 22:35", "2026-11-21",
      (("HAMBURGER CLASSICO", "11,50"), ("PATATINE FRITTE", "4,00"), ("BIRRA MEDIA X2", "11,00")),
      "card", "Space-Arena di Rossi & Bianchi"),
    r("opaque-clothes", "supermarket", "EMPORIO LUNA SRL", "Via Rizzoli 2 - Bologna",
      "22/11/2026 17:10", "2026-11-22",
      (("T-SHIRT COTONE", "12,90"), ("JEANS SLIM", "39,90")), "card", "Emporio Luna",
      category="🛍️ Shopping"),
    r("opaque-games", "supermarket", "LA TANA DEL DRAGO SAS", "Via Belle Arti 17 - Bologna",
      "23/11/2026 18:45", "2026-11-23",
      (("GIOCO DA TAVOLO", "34,90"), ("BUSTINE CARTE X3", "13,50")), "cash", "La Tana del Drago",
      category="🎬 Svago"),
    r("opaque-bakery", "supermarket", "DA GINO", "Via San Felice 50 - Bologna",
      "24/11/2026 08:05", "2026-11-24",
      (("PANE CASERECCIO 1KG", "4,20"), ("FOCACCIA", "3,00"), ("GRISSINI", "2,10")), "cash",
      category="🥦 Spesa", photo=True, rotate=3.0),
]
# fmt: on


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def _lines(receipt: Receipt) -> list[tuple[str, str, int, bool]]:
    """(left, right, size, bold-ish) rows from top to bottom."""
    rows: list[tuple[str, str, int, bool]] = [
        (receipt.merchant, "", 22, True),
        (receipt.address, "", 15, False),
        ("P.IVA 01234567890", "", 15, False),
        ("", "", 10, False),
        ("DOCUMENTO COMMERCIALE", "", 17, True),
        ("di vendita o prestazione", "", 15, False),
        ("", "", 10, False),
        ("DESCRIZIONE", "PREZZO(EUR)", 15, False),
    ]
    rows += [(desc, amount, 17, False) for desc, amount in receipt.items]
    totals = {"fuel": "IMPORTO", "restaurant": "TOTALE EURO"}
    label = totals.get(receipt.layout, "TOTALE COMPLESSIVO")
    rows += [("", "", 10, False), (label, receipt.total, 21, True)]
    if receipt.payment == "card":
        rows.append(("Pagamento elettronico", receipt.total, 16, False))
    elif receipt.payment == "cash":
        rows += [("Pagamento contante", receipt.total, 16, False), ("Resto", "0,00", 16, False)]
    rows += [
        ("", "", 10, False),
        (receipt.date_text, "", 16, False),
        (f"DOCUMENTO N. {sum(map(ord, receipt.id)) % 9000 + 1000:04d}", "", 15, False),
        ("GRAZIE E ARRIVEDERCI", "", 16, False),
    ]
    return rows


def draw(receipt: Receipt, rng: random.Random) -> Image.Image:
    rows = _lines(receipt)
    height = MARGIN * 2 + sum(size + 9 for *_, size, _ in rows)
    paper = Image.new("RGB", (WIDTH, height), (250, 249, 244))
    pen = ImageDraw.Draw(paper)
    y = MARGIN
    for left, right, size, bold in rows:
        font = _font(size)
        ink = (20, 20, 20) if bold else (45, 45, 45)
        if right:
            pen.text((MARGIN, y), left, font=font, fill=ink)
            pen.text((WIDTH - MARGIN, y), right, font=font, fill=ink, anchor="ra")
        elif left:
            pen.text((WIDTH // 2, y), left, font=font, fill=ink, anchor="ma")
        y += size + 9
    if receipt.faded:
        paper = paper.point(lambda v: 150 + v * 100 // 255)
    image = paper
    if receipt.photo:  # on a grey table with a soft shadow, a bit darker overall
        table = Image.new("RGB", (WIDTH + 160, height + 160), (118, 116, 112))
        shadow = Image.new("RGB", paper.size, (70, 70, 70))
        table.paste(shadow, (88, 92))
        table.paste(paper, (80, 80))
        image = table.point(lambda v: int(v * 0.9))
    if receipt.rotate:
        image = image.rotate(receipt.rotate, expand=True, fillcolor=(118, 116, 112))
    if receipt.small:
        image = image.resize((image.width // 2, image.height // 2))
    if receipt.blur:
        image = image.filter(ImageFilter.GaussianBlur(receipt.blur))
    noise = Image.effect_noise(image.size, 12).convert("RGB")
    return Image.blend(image, noise, 0.04 + rng.random() * 0.03)


# Invoices and bills (#157): an A4 page each, with the customer's name printed (the issuer must
# never be taken for them), a taxable amount and VAT besides the total, and a bill's due date.
A4 = (1240, 1754)  # px, 150 dpi
Row = tuple[str, str, int]  # (left, right, size): a row of text, its amount on the right


@dataclass(frozen=True)
class Invoice:
    id: str
    form: str  # photo (a phone photo of the paper) · text-pdf (a digital bill) · scan-pdf
    pages: tuple[tuple[Row, ...], ...]
    expected_merchant: str
    expected_date: str  # the due date when printed (the user's decision, 06/12/2026)
    total: str  # as printed
    payment: str | None
    category: str
    sent_on: str


CUSTOMER: tuple[Row, ...] = (
    ("Intestatario:", "", 22), ("Giulia Verdi", "", 26), ("Via Po 3 - 40100 Bologna", "", 22),
)  # fmt: skip

# fmt: off
INVOICES = [
    Invoice("invoice-bike-photo", "photo", ((
        ("CICLOFFICINA BASSI SNC", "", 40), ("Via del Pratello 21 - Bologna", "", 22),
        ("P.IVA 09876543210", "", 22), ("", "", 20),
        ("Spett.le", "", 22), ("Giulia Verdi", "", 26), ("Via Po 3 - Bologna", "", 22),
        ("", "", 20), ("FATTURA N. 112/2026 del 02/12/2026", "", 28), ("", "", 20),
        ("Descrizione", "Importo", 22),
        ("Tagliando bicicletta", "45,08", 24), ("Pastiglie freni", "18,03", 24),
        ("Camera d'aria", "8,20", 24), ("", "", 20),
        ("Imponibile", "71,31", 24), ("IVA 22%", "15,69", 24),
        ("TOTALE FATTURA EUR", "87,00", 32), ("", "", 20),
        ("Pagamento: Bancomat", "", 22),
    ),), "Ciclofficina Bassi", "2026-12-02", "87,00", "card", "🚲 Trasporti", "2026-12-03"),
    Invoice("bill-electricity-pdf", "text-pdf", ((
        ("ENERGIA CHIARA S.p.A.", "", 34), ("Casella Postale 100 - 20100 Milano", "", 20),
        ("P.IVA 11223344556", "", 20), ("", "", 20),
        *CUSTOMER, ("", "", 20),
        ("Bolletta n. 2026/884512 del 10/11/2026", "", 24),
        ("Periodo di fornitura: 01/09/2026 - 31/10/2026", "", 22),
        ("Fornitura di energia elettrica", "", 22), ("", "", 20),
        ("Spesa per la materia energia", "52,10", 22), ("Spesa per il trasporto", "17,64", 22),
        ("Oneri di sistema", "6,00", 22), ("Totale imponibile", "75,74", 22),
        ("IVA 10%", "7,57", 22), ("Canone RAI", "9,00", 22), ("", "", 20),
        ("TOTALE DA PAGARE", "92,31", 30), ("Scadenza: 28/11/2026", "", 26),
        ("Modalita' di pagamento: addebito diretto SEPA", "", 22),
    ), (
        ("Dettaglio consumi", "", 28),
        ("Consumo fatturato 01/09/2026 - 31/10/2026: 210 kWh", "", 20),
        ("Consumo annuo: 1.480 kWh", "", 20), ("Lettura del 31/10/2026: 12.840 kWh", "", 20),
        ("Prossima bolletta: entro il 10/01/2027", "", 20),
    )), "Energia Chiara", "2026-11-28", "92,31", None, "💡 Bollette", "2026-11-12"),
    Invoice("bill-phone-scan", "scan-pdf", ((
        ("TELEFONIA ONDA S.p.A.", "", 34), ("Via Larga 8 - 00100 Roma", "", 20), ("", "", 20),
        *CUSTOMER, ("", "", 20),
        ("Conto telefonico n. T-55210 del 20/11/2026", "", 24),
        ("Periodo: novembre 2026", "", 22), ("", "", 20),
        ("Offerta Casa Fibra", "24,58", 22), ("Traffico extra soglia", "1,64", 22),
        ("Imponibile", "26,22", 22), ("IVA 22%", "5,77", 22),
        ("Saldo bolletta precedente (pagata)", "29,40", 22), ("", "", 20),
        ("IMPORTO DA PAGARE", "31,99", 30), ("Da pagare entro il 15/12/2026", "", 26),
    ), (
        ("Condizioni dell'offerta", "", 28), ("Costo attivazione rateizzato: 4,99 al mese", "", 20),
        ("Modem in comodato d'uso", "", 20), ("Assistenza: 190 190", "", 20),
    )), "Telefonia Onda", "2026-12-15", "31,99", None, "💡 Bollette", "2026-11-25"),
]
# fmt: on


def draw_page(rows: tuple[Row, ...]) -> Image.Image:
    page = Image.new("RGB", A4, (255, 255, 255))
    pen = ImageDraw.Draw(page)
    y = 90
    for left, right, size in rows:
        pen.text((100, y), left, font=_font(size), fill=(25, 25, 25))
        if right:
            pen.text((A4[0] - 100, y), right, font=_font(size), fill=(25, 25, 25), anchor="ra")
        y += size + 16
    return page


def _pdf_text(value: str) -> bytes:
    raw = value.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


TEXT = b"BT /F1 %.1f Tf %.1f %.1f Td (%s) Tj ET\n"  # a line of text at a point, in a PDF


def text_pdf(pages: tuple[tuple[Row, ...], ...]) -> bytes:
    """A digital PDF with a text layer, as a utility's bill comes: Helvetica text, no image.
    Written by hand (a few PDF objects), so no PDF library is needed to make it."""
    width, height = 595, 842  # A4 in points
    scale = width / A4[0]
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
               b" /Encoding /WinAnsiEncoding >>"]  # fmt: skip
    kids = []
    for rows in pages:
        stream, y = b"", 90.0
        for left, right, size in rows:
            pt = size * scale
            top = height - (y + size) * scale
            stream += TEXT % (pt, 100 * scale, top, _pdf_text(left))
            if right:
                x = (A4[0] - 100) * scale - 0.5 * pt * len(right)
                stream += TEXT % (pt, x, top, _pdf_text(right))
            y += size + 16
        objects.append(b"<< /Length %d >>\nstream\n%sendstream" % (len(stream), stream))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R"
                       b" /Resources << /Font << /F1 3 0 R >> >> >>"
                       % (width, height, len(objects)))  # fmt: skip
        kids.append(len(objects))
    refs = b" ".join(b"%d 0 R" % k for k in kids)
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (refs, len(kids))
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref)  # fmt: skip
    return out


def write_invoice(invoice: Invoice, rng: random.Random) -> str:
    """The invoice as its form says, in OUTPUT; returns the file's name."""
    if invoice.form == "text-pdf":
        name = f"{invoice.id}.pdf"
        (OUTPUT / name).write_bytes(text_pdf(invoice.pages))
        return name
    scans = []
    for rows in invoice.pages:
        tilt = 0.4 if invoice.form == "scan-pdf" else 0.0
        page = draw_page(rows).rotate(tilt, expand=True, fillcolor=(255, 255, 255))
        noise = Image.effect_noise(page.size, 14).convert("RGB")
        scans.append(Image.blend(page, noise, 0.05 + rng.random() * 0.03))
    if invoice.form == "scan-pdf":
        name = f"{invoice.id}.pdf"
        scans[0].save(OUTPUT / name, "PDF", resolution=150, save_all=True,
                      append_images=scans[1:])  # fmt: skip
        return name
    name = f"{invoice.id}.jpg"  # a phone photo of the paper on a grey table
    paper = scans[0].resize((A4[0] // 2, A4[1] // 2))
    table = Image.new("RGB", (paper.width + 120, paper.height + 120), (118, 116, 112))
    table.paste(paper, (60, 60))
    table.rotate(-1.2, expand=True, fillcolor=(118, 116, 112)).save(OUTPUT / name, quality=82)
    return name


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(140)
    cases = []
    for receipt in RECEIPTS:
        name = f"{receipt.id}.jpg"
        draw(receipt, rng).save(OUTPUT / name, quality=82, optimize=True)
        cases.append(
            {
                "id": receipt.id,
                "image": name,
                "sent_at": receipt.sent_at,
                "expected": {
                    "merchant": receipt.expected_merchant,
                    "date": receipt.expected_date,
                    "total": receipt.total.replace(",", "."),
                    "payment": receipt.payment,
                    "category": receipt.category,
                },
            }
        )
    for invoice in INVOICES:
        cases.append(
            {
                "id": invoice.id,
                "image": write_invoice(invoice, rng),
                "sent_at": f"{invoice.sent_on}T21:00:00+01:00",
                "expected": {
                    "merchant": invoice.expected_merchant,
                    "date": invoice.expected_date,
                    "total": invoice.total.replace(",", "."),
                    "payment": invoice.payment,
                    "category": invoice.category,
                },
            }
        )
    text = "\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n"
    (OUTPUT / "cases.jsonl").write_text(text, encoding="utf-8")
    print(f"{len(cases)} documents in {OUTPUT}")


if __name__ == "__main__":
    main()
