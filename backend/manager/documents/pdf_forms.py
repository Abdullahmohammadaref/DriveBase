"""
Fillable PDF forms (27 Nov 2026): read the named boxes, check an upload, fill, flatten, join copies.

How filling works: for every box the app draws the finished value itself at the box's position
(reportlab, the same drawing tool the first dealer's code uses), merges that onto the page, and then
removes the form layer. So the result is flat (nothing can be edited), looks the same in every
viewer and printer, and the dealer's lines, logos and fonts do not move.

- Font: Helvetica, Times or Courier, whichever the box asks for (others fall back to Helvetica).
- Size: the size set in the box. A box with "auto" size shrinks long text to fit (down to 6 pt).
- Two-line (multi-line) boxes wrap words.
- Tick boxes get a tick when the linked yes/no value is yes.
- A value that does not fit its box is reported back (box name), so the preview can warn.

Uploads: size limit, must really be a PDF, must have boxes; scripts (/JavaScript, /OpenAction, /AA)
are removed before the file is stored, and the finished PDF has no form layer at all.
"""
import io
import re

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, NameObject

MAX_BYTES = 10 * 1024 * 1024
MIN_FONT_SIZE = 6.0
AUTO_MAX_FONT_SIZE = 12.0
PADDING = 2.0

_FONT_MAP = {
    'helv': 'Helvetica', 'helvetica': 'Helvetica', 'arial': 'Helvetica',
    'helveticabold': 'Helvetica-Bold', 'helvbold': 'Helvetica-Bold', 'arialbold': 'Helvetica-Bold',
    'arialblack': 'Arial-Black',
    'tiro': 'Times-Roman', 'times': 'Times-Roman', 'timesroman': 'Times-Roman', 'timesnewroman': 'Times-Roman',
    'cour': 'Courier', 'courier': 'Courier', 'couriernew': 'Courier',
}
_DA_FONT = re.compile(r'/([^\s/]+)\s+([\d.]+)\s+Tf')
_DA_RGB = re.compile(r'([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg')
_DA_GRAY = re.compile(r'(?:^|\s)([\d.]+)\s+g(?:\s|$)')
_SCRIPT_KEYS = ('/JavaScript', '/OpenAction', '/AA', '/JS')


class PdfFormError(Exception):
    """Upload problems, as codes the screen translates."""

    def __init__(self, problems):
        super().__init__(", ".join(problems))
        self.problems = problems


# =============================================================================
# Reading boxes
# =============================================================================

def _inherited(obj, key):
    """A form value that may sit on the widget or on one of its parents."""
    seen = 0
    while obj is not None and seen < 20:
        if key in obj:
            return obj[key]
        parent = obj.get('/Parent')
        obj = parent.get_object() if parent is not None else None
        seen += 1
    return None


def _full_name(obj):
    parts = []
    seen = 0
    while obj is not None and seen < 20:
        title = obj.get('/T')
        if title is not None:
            parts.append(str(title))
        parent = obj.get('/Parent')
        obj = parent.get_object() if parent is not None else None
        seen += 1
    return ".".join(reversed(parts)).strip()


def _font_from_da(da):
    if not da:
        return 'Helvetica', 0.0
    match = _DA_FONT.search(str(da))
    if not match:
        return 'Helvetica', 0.0
    name = re.sub(r'[^a-z]', '', match.group(1).lower())
    font = _FONT_MAP.get(name)
    if font is None:
        if 'arialblack' in name or ('black' in name and 'arial' in name):
            font = 'Arial-Black'
        else:
            font = 'Times-Roman' if 'times' in name else 'Courier' if 'cour' in name else 'Helvetica'
            if 'bold' in name and font == 'Helvetica':
                font = 'Helvetica-Bold'
    return font, float(match.group(2))


def _color_from_da(da):
    if not da:
        return [0.0, 0.0, 0.0]
    text = str(da)
    m_rgb = _DA_RGB.search(text)
    if m_rgb:
        return [max(0.0, min(1.0, float(m_rgb.group(i)))) for i in (1, 2, 3)]
    m_gray = _DA_GRAY.search(text)
    if m_gray:
        g = max(0.0, min(1.0, float(m_gray.group(1))))
        return [g, g, g]
    return [0.0, 0.0, 0.0]


def _open(data):
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(''):
            raise PdfFormError(['encrypted'])
        _ = len(reader.pages)
        return reader
    except PdfFormError:
        raise
    except Exception as exc:  # pypdf raises many kinds of errors on broken files
        raise PdfFormError(['unreadable']) from exc


def read_boxes(reader):
    """Every named box on every page: name, type, page, rect, font, font size, multi-line, alignment."""
    default_da = None
    acro = reader.trailer['/Root'].get('/AcroForm')
    if acro is not None:
        default_da = acro.get_object().get('/DA')

    boxes = []
    for page_index, page in enumerate(reader.pages):
        annots = page.get('/Annots')
        if annots is None:
            continue
        for ref in annots.get_object():
            obj = ref.get_object()
            if obj.get('/Subtype') != '/Widget':
                continue
            name = _full_name(obj)
            if not name:
                continue
            field_type = _inherited(obj, '/FT')
            flags = int(_inherited(obj, '/Ff') or 0)
            if field_type == '/Btn':
                if flags & (1 << 16):
                    continue  # push button: nothing to fill
                kind = 'radio' if flags & (1 << 15) else 'checkbox'
            elif field_type in ('/Tx', '/Ch'):
                kind = 'text'
            else:
                continue  # signatures and unknown types are left alone
            rect = [float(v) for v in obj.get('/Rect', [0, 0, 0, 0])]
            x1, y1, x2, y2 = min(rect[0], rect[2]), min(rect[1], rect[3]), max(rect[0], rect[2]), max(rect[1], rect[3])
            da = _inherited(obj, '/DA') or default_da
            font, size = _font_from_da(da)
            color = _color_from_da(da)
            mk = obj.get('/MK')
            check_char = ''
            if mk is not None and '/CA' in mk.get_object():
                check_char = str(mk.get_object()['/CA'])[:1]
            boxes.append({
                'name': name,
                'type': kind,
                'page': page_index,
                'rect': [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
                'font': font,
                'font_size': size,
                'color': color,
                'multiline': bool(kind == 'text' and flags & (1 << 12)),
                'align': int(_inherited(obj, '/Q') or 0),
                'max_len': int(_inherited(obj, '/MaxLen') or 0),
                'check_char': check_char,
            })
    return boxes


def box_names(boxes):
    return sorted({b['name'] for b in boxes})


# =============================================================================
# Upload check
# =============================================================================

def _strip_scripts(writer):
    """Remove scripts and automatic actions everywhere they can hide."""
    root = writer._root_object
    for key in ('/OpenAction', '/AA'):
        if key in root:
            del root[key]
    names = root.get('/Names')
    if names is not None:
        names = names.get_object()
        if '/JavaScript' in names:
            del names['/JavaScript']
    acro = root.get('/AcroForm')
    if acro is not None:
        acro = acro.get_object()
        if '/XFA' in acro:
            del acro['/XFA']
    for page in writer.pages:
        if '/AA' in page:
            del page['/AA']
        annots = page.get('/Annots')
        if annots is None:
            continue
        for ref in annots.get_object():
            obj = ref.get_object()
            for key in ('/AA', '/A'):
                action = obj.get(key)
                if action is None:
                    continue
                action_obj = action.get_object()
                # Keep plain links (/URI, /GoTo); drop scripts and every additional action
                if key == '/AA' or action_obj.get('/S') in ('/JavaScript', '/Launch', '/SubmitForm', '/ImportData'):
                    del obj[key]


def check_upload(data, file_name=''):
    """Validate and clean an uploaded PDF form. Returns (clean bytes, boxes). Raises PdfFormError."""
    if not data:
        raise PdfFormError(['empty'])
    if len(data) > MAX_BYTES:
        raise PdfFormError(['too_big'])
    if not data.lstrip()[:5] == b'%PDF-':
        raise PdfFormError(['not_pdf'])
    reader = _open(data)
    writer = PdfWriter(clone_from=reader)
    _strip_scripts(writer)
    out = io.BytesIO()
    writer.write(out)
    clean = out.getvalue()
    # Phase 4: a PDF without form boxes is fine now; the boxes can be placed in the app.
    # Activation still needs at least one box.
    boxes = read_boxes(_open(clean))
    return clean, boxes


def page_sizes(data):
    """[left, bottom, right, top] of every page, in PDF points (for placing boxes in the app)."""
    reader = _open(data)
    return [[float(p.mediabox.left), float(p.mediabox.bottom), float(p.mediabox.right), float(p.mediabox.top)]
            for p in reader.pages]


def has_scripts(data):
    """True if the file still carries a script or automatic action (used by tests and the check)."""
    reader = _open(data)
    root = reader.trailer['/Root']
    if '/OpenAction' in root or '/AA' in root:
        return True
    names = root.get('/Names')
    if names is not None and '/JavaScript' in names.get_object():
        return True
    for page in reader.pages:
        if '/AA' in page:
            return True
        for ref in (page.get('/Annots') or []):
            obj = ref.get_object()
            if '/AA' in obj:
                return True
            action = obj.get('/A')
            if action is not None and action.get_object().get('/S') == '/JavaScript':
                return True
    return False


# =============================================================================
# Filling
# =============================================================================

_FALLBACK_FONTS = {}
_CUSTOM_FONTS = {}


def _ensure_arial_black():
    if 'Arial-Black' in _CUSTOM_FONTS:
        return _CUSTOM_FONTS['Arial-Black']
    import os
    from django.conf import settings
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    path = os.path.join(settings.BASE_DIR, 'static', 'fonts', 'ariblk.ttf')
    if not os.path.isfile(path):
        _CUSTOM_FONTS['Arial-Black'] = 'Helvetica-Bold'
        return 'Helvetica-Bold'
    if 'Arial-Black' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('Arial-Black', path))
    _CUSTOM_FONTS['Arial-Black'] = 'Arial-Black'
    return 'Arial-Black'


def _font_for(text, font):
    """The box's font, or Bitstream Vera (shipped with reportlab) for letters the standard PDF fonts
    cannot show, such as Turkish Ş, ğ, ı. Without this they would print as black squares."""
    if font == 'Arial-Black':
        try:
            str(text).encode('cp1252')
            return _ensure_arial_black()
        except UnicodeEncodeError:
            pass
    try:
        str(text).encode('cp1252')
        return font
    except UnicodeEncodeError:
        pass
    bold = font.endswith('-Bold') or font == 'Arial-Black'
    name = 'DocVeraBold' if bold else 'DocVera'
    if name not in _FALLBACK_FONTS:
        import os

        import reportlab
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        path = os.path.join(os.path.dirname(reportlab.__file__), 'fonts', 'VeraBd.ttf' if bold else 'Vera.ttf')
        pdfmetrics.registerFont(TTFont(name, path))
        _FALLBACK_FONTS[name] = path
    return name


def _wrap(text, font, size, width):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    lines = []
    for paragraph in str(text).split('\n'):
        words = paragraph.split(' ')
        line = ''
        for word in words:
            candidate = f"{line} {word}".strip() if line else word
            if stringWidth(candidate, font, size) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            # A single word longer than the box is broken by letters
            while stringWidth(word, font, size) > width and len(word) > 1:
                cut = len(word)
                while cut > 1 and stringWidth(word[:cut], font, size) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def _fit_single(text, box, width, height, font):
    """(font size, fits) for a one-line box."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    if box['font_size']:
        size = box['font_size']
        return size, stringWidth(text, font, size) <= width
    size = min(AUTO_MAX_FONT_SIZE, max(MIN_FONT_SIZE, height * 0.7))
    while size > MIN_FONT_SIZE and stringWidth(text, font, size) > width:
        size -= 0.25
    return size, stringWidth(text, font, size) <= width


def _fit_multi(text, box, width, height, font):
    """(font size, lines, fits) for a multi-line box."""
    sizes = [box['font_size']] if box['font_size'] else []
    if not sizes:
        size = AUTO_MAX_FONT_SIZE
        while size >= MIN_FONT_SIZE:
            sizes.append(size)
            size -= 0.5
    for size in sizes:
        lines = _wrap(text, font, size, width)
        if len(lines) * size * 1.15 <= height + 0.01:
            return size, lines, True
    size = sizes[-1]
    return size, _wrap(text, font, size, width), False


def _draw_text(canvas, box, text):
    """Draw one value in its box. Returns False when it does not fit."""
    x1, y1, x2, y2 = box['rect']
    width, height = x2 - x1 - 2 * PADDING, y2 - y1
    if width <= 0 or height <= 0 or text == '':
        return True
    font = _font_for(text, box['font'])

    canvas.saveState()
    clip = canvas.beginPath()
    clip.rect(x1, y1, x2 - x1, y2 - y1)
    canvas.clipPath(clip, stroke=0, fill=0)
    rgb = box.get('color') or (0, 0, 0)
    canvas.setFillColorRGB(float(rgb[0]), float(rgb[1]), float(rgb[2]))

    if box['multiline']:
        size, lines, fits = _fit_multi(text, box, width, height - 2 * PADDING, font)
        canvas.setFont(font, size)
        y = y2 - PADDING - size * 0.85
        for line in lines:
            _draw_aligned(canvas, box, line, y)
            y -= size * 1.15
    else:
        single = text.replace('\n', ' ')
        size, fits = _fit_single(single, box, width, height, font)
        canvas.setFont(font, size)
        baseline = y1 + (height - size) / 2 + size * 0.22
        _draw_aligned(canvas, box, single, baseline)
    canvas.restoreState()
    return fits


def _draw_aligned(canvas, box, text, y):
    x1, _, x2, _ = box['rect']
    if box['align'] == 1:
        canvas.drawCentredString((x1 + x2) / 2, y, text)
    elif box['align'] == 2:
        canvas.drawRightString(x2 - PADDING, y, text)
    else:
        canvas.drawString(x1 + PADDING, y, text)


def _draw_tick(canvas, box):
    """Draws the mark as lines (not a font letter), so it looks the same in every viewer.
    The box's own style is followed: ZapfDingbats '8' = cross, 'l'/'u' = dot, 'n' = square, else a tick."""
    x1, y1, x2, y2 = box['rect']
    side = min(x2 - x1, y2 - y1)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    left, bottom = cx - side / 2, cy - side / 2
    char = box.get('check_char') or '4'
    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setFillColorRGB(0, 0, 0)
    canvas.setLineWidth(max(0.8, side * 0.12))
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    if char == '8':
        inset = side * 0.22
        canvas.line(left + inset, bottom + inset, left + side - inset, bottom + side - inset)
        canvas.line(left + inset, bottom + side - inset, left + side - inset, bottom + inset)
    elif char in ('l', 'u'):
        canvas.circle(cx, cy, side * 0.25, stroke=0, fill=1)
    elif char == 'n':
        inset = side * 0.25
        canvas.rect(left + inset, bottom + inset, side - 2 * inset, side - 2 * inset, stroke=0, fill=1)
    else:
        path = canvas.beginPath()
        path.moveTo(left + side * 0.2, bottom + side * 0.52)
        path.lineTo(left + side * 0.42, bottom + side * 0.28)
        path.lineTo(left + side * 0.8, bottom + side * 0.78)
        canvas.drawPath(path, stroke=1, fill=0)
    canvas.restoreState()


def _draw_image(canvas, box, path):
    x1, y1, x2, y2 = box['rect']
    try:
        canvas.drawImage(path, x1, y1, width=x2 - x1, height=y2 - y1,
                         preserveAspectRatio=True, anchor='c', mask='auto')
    except Exception:
        return False
    return True


def _overlay(page, boxes, values):
    from reportlab.pdfgen import canvas as rl_canvas

    box_width = float(page.mediabox.right)
    box_height = float(page.mediabox.top)
    buffer = io.BytesIO()
    canvas = rl_canvas.Canvas(buffer, pagesize=(max(box_width, 1), max(box_height, 1)))
    too_long = []
    for box in boxes:
        value = values.get(box['name'])
        if value is None:
            continue
        if box['type'] in ('checkbox', 'radio'):
            if value is True or (isinstance(value, str) and value.strip()):
                _draw_tick(canvas, box)
        elif isinstance(value, dict) and value.get('image'):
            _draw_image(canvas, box, value['image'])
        else:
            if not _draw_text(canvas, box, '' if value is False else str(value)):
                too_long.append(box['name'])
    canvas.showPage()
    canvas.save()
    return PdfReader(io.BytesIO(buffer.getvalue())).pages[0], too_long


def fill(data, values, extra_boxes=None):
    """Fill a PDF form and flatten it. values: box name -> text, True/False, or {"image": path}.

    extra_boxes: boxes placed in the app (same shape as read_boxes), drawn like the PDF's own.
    Returns (pdf bytes, names of boxes whose value did not fit).
    """
    reader = _open(data)
    boxes = read_boxes(reader) + list(extra_boxes or [])
    writer = PdfWriter()
    too_long = []
    for page_index, page in enumerate(reader.pages):
        page_boxes = [b for b in boxes if b['page'] == page_index]
        if page_boxes:
            overlay, page_too_long = _overlay(page, page_boxes, values)
            too_long.extend(page_too_long)
            page.merge_page(overlay)
        annots = page.get('/Annots')
        if annots is not None:
            kept = ArrayObject([a for a in annots.get_object() if a.get_object().get('/Subtype') != '/Widget'])
            if kept:
                page[NameObject('/Annots')] = kept
            else:
                del page['/Annots']
        if '/AA' in page:
            del page['/AA']
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue(), sorted(set(too_long))


def join(pdfs):
    """Pages of several PDFs one after the other."""
    if len(pdfs) == 1:
        return pdfs[0]
    writer = PdfWriter()
    for data in pdfs:
        for page in PdfReader(io.BytesIO(data)).pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def stamp(pdf_bytes, text='MUSTER', note='Vorschau – kein gültiges Dokument'):
    """Puts a large mark across every page (preview). Same look as the e-invoice "ENTWURF"."""
    from reportlab.pdfgen import canvas as rl_canvas

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf_bytes)).pages:
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        left, bottom = float(page.mediabox.left), float(page.mediabox.bottom)
        mark = io.BytesIO()
        c = rl_canvas.Canvas(mark, pagesize=(left + width, bottom + height))
        c.saveState()
        c.setFillColorRGB(0.85, 0.1, 0.1, alpha=0.18)
        c.translate(left + width / 2, bottom + height / 2)
        c.rotate(45)
        c.setFont('Helvetica-Bold', min(width, height) / 6.5)
        c.drawCentredString(0, 0, text)
        c.setFont('Helvetica-Bold', 16)
        c.drawCentredString(0, -40, note)
        c.restoreState()
        c.save()
        page.merge_page(PdfReader(io.BytesIO(mark.getvalue())).pages[0])
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def with_title(pdf_bytes, title):
    """Sets the PDF's title (shown by viewers instead of a random file name). Not used for "code"
    documents, whose bytes must stay exactly as the private generators make them."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_bytes)))
    writer.add_metadata({'/Title': title or ''})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def page_count(pdf_bytes):
    return len(PdfReader(io.BytesIO(pdf_bytes)).pages)
