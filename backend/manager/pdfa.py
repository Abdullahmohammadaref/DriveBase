"""
Strict PDF/A-3 for e-invoices (27 Nov 2026, owner approved "Your yes needed" item 9).

PDF/A needs (1) every font built into the file and (2) a colour profile ("output intent").
The invoice is drawn with ReportLab's Helvetica, which is never built in. While an e-invoice is drawn,
`embedded_helvetica()` makes "Helvetica" and its bold/italic forms use Liberation Sans, which has exactly
the same letter widths, so nothing moves on the page; only the letter shapes differ very slightly.
`add_srgb_output_intent()` adds an sRGB colour profile. drafthorse then adds the XML and the PDF/A-3 marker.

Font files: the server image installs them (fonts-liberation in the Dockerfile); on Windows they are in
C:\\Windows\\Fonts when LibreOffice is installed. Without them the e-invoice is still made, only not strict,
and an error is logged.
"""
import contextlib
import io
import logging
import os
import threading

logger = logging.getLogger(__name__)

FONT_FILES = {
    'Helvetica': 'LiberationSans-Regular.ttf',
    'Helvetica-Bold': 'LiberationSans-Bold.ttf',
    'Helvetica-Oblique': 'LiberationSans-Italic.ttf',
    'Helvetica-BoldOblique': 'LiberationSans-BoldItalic.ttf',
}
FONT_DIRS = [
    '/usr/share/fonts/truetype/liberation',
    '/usr/share/fonts/truetype/liberation2',
    '/usr/share/fonts/liberation',
    r'C:\Windows\Fonts',
]

# ReportLab keeps fonts in one table per process; re-entrant guard lets nested calls reuse active Liberation fonts
_font_lock = threading.RLock()
_font_state = threading.local()


def _font_path(file_name):
    extra = os.environ.get('PDF_FONT_DIR')
    for folder in ([extra] if extra else []) + FONT_DIRS:
        path = os.path.join(folder, file_name)
        if os.path.isfile(path):
            return path
    return None


def fonts_available():
    return all(_font_path(name) for name in FONT_FILES.values())


@contextlib.contextmanager
def embedded_helvetica():
    """Inside this block, ReportLab draws Helvetica with Liberation Sans, built into the PDF."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    paths = {name: _font_path(file_name) for name, file_name in FONT_FILES.items()}
    if not all(paths.values()):
        logger.error("Liberation Sans fonts not found; the e-invoice PDF is made without built-in fonts (not strict PDF/A).")
        yield False
        return
    with _font_lock:
        depth = getattr(_font_state, 'depth', 0)
        if depth > 0:
            _font_state.depth = depth + 1
            try:
                yield True
            finally:
                _font_state.depth = depth
            return
        saved = {name: pdfmetrics._fonts.get(name) for name in paths}
        _font_state.depth = 1
        try:
            for name, path in paths.items():
                pdfmetrics._fonts.pop(name, None)
                pdfmetrics.registerFont(TTFont(name, path))
            yield True
        finally:
            _font_state.depth = 0
            for name, font in saved.items():
                if font is None:
                    pdfmetrics._fonts.pop(name, None)
                else:
                    pdfmetrics._fonts[name] = font


def add_srgb_output_intent(pdf_bytes):
    """Adds an sRGB colour profile as the PDF's output intent (needed for PDF/A)."""
    from PIL import ImageCms
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (
        ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, TextStringObject,
    )

    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_bytes)))
    profile = DecodedStreamObject()
    profile.set_data(icc)
    profile.update({NameObject('/N'): NumberObject(3)})
    intent = DictionaryObject({
        NameObject('/Type'): NameObject('/OutputIntent'),
        NameObject('/S'): NameObject('/GTS_PDFA1'),
        NameObject('/OutputConditionIdentifier'): TextStringObject('sRGB IEC61966-2.1'),
        NameObject('/Info'): TextStringObject('sRGB IEC61966-2.1'),
        NameObject('/DestOutputProfile'): writer._add_object(profile),
    })
    writer._root_object[NameObject('/OutputIntents')] = ArrayObject([writer._add_object(intent)])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def check(pdf_bytes):
    """What a quick look can tell: [] when every font is built in and the colour profile and PDF/A-3 marker
    are there. (A full check needs a PDF/A validator such as veraPDF.)"""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    problems = []
    root = reader.trailer['/Root']
    if '/OutputIntents' not in root:
        problems.append('no_output_intent')
    metadata = root.get('/Metadata')
    xmp = metadata.get_object().get_data().decode('utf-8', 'ignore') if metadata else ''
    if '<pdfaid:part>3</pdfaid:part>' not in xmp:
        problems.append('no_pdfa3_marker')
    for page_number, page in enumerate(reader.pages, start=1):
        fonts = (page.get('/Resources') or {}).get('/Font') or {}
        for key, ref in fonts.items():
            font = ref.get_object()
            descriptor = font.get('/FontDescriptor')
            if descriptor is None and '/DescendantFonts' in font:
                descriptor = font['/DescendantFonts'][0].get_object().get('/FontDescriptor')
            descriptor = descriptor.get_object() if descriptor is not None else {}
            if not any(k in descriptor for k in ('/FontFile', '/FontFile2', '/FontFile3')):
                problems.append(f"font_not_embedded:{font.get('/BaseFont')}:page{page_number}")
    return problems
