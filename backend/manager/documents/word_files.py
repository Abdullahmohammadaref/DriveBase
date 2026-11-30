"""
Word files as document templates (dealer documents, phase 4, 27 Nov 2026).

The dealer writes their contract in Word and marks the places to fill with their own field names:

    Käufer: {{Käufer Name}}, {{Käufer Straße}}

Paragraphs that only show in some cases sit between two marker lines, each on its own line:

    {{wenn Käufer ist Firma}}
    Der Käufer erwirbt das Fahrzeug als Unternehmer ...
    {{sonst}}
    Der Käufer erwirbt das Fahrzeug als Privatperson ...
    {{ende}}

("if", "else", "end" work too.) The name after "wenn" is a field linked to a yes/no value, or any
value (shown when it is not empty). Markers may be split across Word's text pieces; the app joins
them. Placeholders work in the body, tables, headers and footers.

The filled Word file is turned into a PDF with LibreOffice (soffice --headless), so the dealer
still gets a PDF and clicks Print. LibreOffice is installed on the server by the Dockerfile; set
LIBREOFFICE_PATH if it is somewhere unusual. Without it, Word documents say "not available".
"""
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

MAX_BYTES = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 200
MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024
CONVERT_TIMEOUT = 45
_SOFFICE_LOCK = threading.Semaphore(1)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{%s}" % W_NS
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

_TAG = re.compile(r"\{\{\s*(.+?)\s*\}\}")
_IF = re.compile(r"^(?:wenn|if)\s+(.+)$", re.IGNORECASE)
_ELSE = re.compile(r"^(?:sonst|else)$", re.IGNORECASE)
_END = re.compile(r"^(?:ende|end|endif)$", re.IGNORECASE)
TICK_YES, TICK_NO = "☒", "☐"


class WordFileError(Exception):
    """Upload problems, as codes the screen translates."""

    def __init__(self, problems):
        super().__init__(", ".join(problems))
        self.problems = problems


class WordUnavailable(Exception):
    """LibreOffice is not installed on this server."""


class WordFailed(Exception):
    """LibreOffice did not produce a PDF."""


# =============================================================================
# Reading
# =============================================================================

def _open(data):
    from docx import Document

    try:
        return Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several kinds of errors on broken files
        raise WordFileError(['unreadable']) from exc


def _containers(document):
    """Every XML element whose children are paragraphs and tables: body, headers, footers."""
    yield document.element.body
    seen = set()
    for section in document.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer,
                     section.even_page_header, section.even_page_footer):
            try:
                element = part._element
            except Exception:
                continue
            if element is not None and id(element) not in seen:
                seen.add(id(element))
                yield element


def _paragraph_text(p_element):
    return "".join(t.text or "" for t in p_element.iter(W + "t"))


def _classify(tag_text):
    """('if', name) / ('else', None) / ('end', None) / ('value', name)."""
    match = _IF.match(tag_text)
    if match:
        return "if", match.group(1).strip()
    if _ELSE.match(tag_text):
        return "else", None
    if _END.match(tag_text):
        return "end", None
    return "value", tag_text.strip()


def read_markers(document):
    """Placeholders and condition names, in order of appearance: [{"name", "type"}]."""
    found = []
    seen = set()
    for container in _containers(document):
        for p_element in container.iter(W + "p"):
            for match in _TAG.finditer(_paragraph_text(p_element)):
                kind, name = _classify(match.group(1))
                if name and (name, kind) not in seen:
                    seen.add((name, kind))
                    found.append({"name": name, "type": "condition" if kind == "if" else "text"})
    return found


def check_upload(data, file_name=""):
    """Validate an uploaded Word file. Returns (bytes, markers). Raises WordFileError."""
    if not data:
        raise WordFileError(['empty'])
    if len(data) > MAX_BYTES:
        raise WordFileError(['too_big'])
    if data[:2] != b"PK":
        raise WordFileError(['not_docx'])
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise WordFileError(['too_big'])
            total_uncompressed = sum(max(info.file_size, 0) for info in infos)
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise WordFileError(['too_big'])
            names = {info.filename for info in infos}
            if "word/document.xml" not in names:
                raise WordFileError(['not_docx'])
            if any(name.lower().endswith("vbaproject.bin") for name in names):
                raise WordFileError(['macros'])
            if any(name.lower().startswith("word/embeddings/") for name in names):
                raise WordFileError(['external_links'])
            for name in names:
                if name.lower().endswith(".rels"):
                    raw_rels = archive.read(name)
                    try:
                        root = ET.fromstring(raw_rels)
                    except ET.ParseError as exc:
                        raise WordFileError(['unreadable']) from exc
                    for rel in root:
                        if (rel.attrib.get("TargetMode") or "").strip().lower() == "external":
                            raise WordFileError(['external_links'])
    except WordFileError:
        raise
    except zipfile.BadZipFile as exc:
        raise WordFileError(['not_docx']) from exc
    document = _open(data)
    return data, read_markers(document)


# =============================================================================
# Filling
# =============================================================================

def _text_of(value):
    if value is True:
        return TICK_YES
    if value is False:
        return TICK_NO
    if value is None or isinstance(value, dict):
        return ""  # pictures (the logo) are not placed in Word files
    return str(value).replace("\r", " ").replace("\n", " ")


def _truthy(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return bool(value.strip()) and value not in (TICK_NO,)
    return bool(value)


def _replace_in_paragraph(p_element, values):
    """Replace {{name}} in one paragraph, keeping the formatting of the text around it."""
    nodes = list(p_element.iter(W + "t"))
    if not nodes:
        return
    texts = [n.text or "" for n in nodes]
    full = "".join(texts)
    if "{{" not in full:
        return
    starts = []
    position = 0
    for text in texts:
        starts.append(position)
        position += len(text)

    def locate(index):
        for i in range(len(nodes) - 1, -1, -1):
            if starts[i] <= index and (index < starts[i] + len(texts[i]) or i == len(nodes) - 1):
                return i, index - starts[i]
        return 0, index

    for match in reversed(list(_TAG.finditer(full))):
        kind, name = _classify(match.group(1))
        replacement = _text_of(values.get(name)) if kind == "value" else ""
        first, first_offset = locate(match.start())
        last, last_offset = locate(match.end() - 1)
        if first == last:
            text = texts[first]
            texts[first] = text[:first_offset] + replacement + text[last_offset + 1:]
        else:
            texts[first] = texts[first][:first_offset] + replacement
            for i in range(first + 1, last):
                texts[i] = ""
            texts[last] = texts[last][last_offset + 1:]
    for node, text in zip(nodes, texts):
        if node.text != text:
            node.text = text
            node.set(XML_SPACE, "preserve")


def _process_container(container, values):
    """Show or hide the paragraphs between condition markers and fill placeholders."""
    stack = []  # one bool per open {{wenn}}: is its current branch shown
    to_remove = []
    for child in list(container):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag in ("sectPr", "tcPr"):
            continue  # page and cell settings stay, even after a {{wenn}} without {{ende}}
        if tag == "p":
            text = _paragraph_text(child).strip()
            only_tag = _TAG.fullmatch(text)
            if only_tag:
                kind, name = _classify(only_tag.group(1))
                if kind == "if":
                    stack.append(_truthy(values.get(name)))
                    to_remove.append(child)
                    continue
                if kind == "else" and stack:
                    stack[-1] = not stack[-1]
                    to_remove.append(child)
                    continue
                if kind == "end" and stack:
                    stack.pop()
                    to_remove.append(child)
                    continue
        if not all(stack):
            to_remove.append(child)
            continue
        if tag == "p":
            _replace_in_paragraph(child, values)
        elif tag == "tbl":
            for row in child.findall(W + "tr"):
                for cell in row.findall(W + "tc"):
                    _process_container(cell, values)  # nested tables are handled inside the cell
        elif tag == "sdt":  # content controls hold paragraphs too
            for content in child.findall(W + "sdtContent"):
                _process_container(content, values)
    for child in to_remove:
        container.remove(child)


def fill(data, values):
    """Fill a Word template. values: field name -> text or True/False. Returns .docx bytes."""
    document = _open(data)
    for container in _containers(document):
        _process_container(container, values)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# =============================================================================
# Turning Word into PDF
# =============================================================================

def soffice_path():
    from django.conf import settings

    candidates = [
        getattr(settings, "LIBREOFFICE_PATH", "") or os.environ.get("LIBREOFFICE_PATH", ""),
        shutil.which("soffice"),
        shutil.which("libreoffice"),
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/usr/bin/soffice",
        "/usr/lib/libreoffice/program/soffice",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def is_available():
    return soffice_path() is not None


def to_pdf(docx_bytes):
    """Convert with LibreOffice. One profile folder per server process, reused (much faster)."""
    exe = soffice_path()
    if exe is None:
        raise WordUnavailable("LibreOffice not found")
    profile = Path(tempfile.gettempdir()) / f"drivebase_libreoffice_{os.getpid()}"
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "document.docx"
        source.write_bytes(docx_bytes)
        command = [
            exe, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore", "--nologo",
            "--convert-to", "pdf", "--outdir", work, str(source),
        ]
        try:
            with _SOFFICE_LOCK:
                subprocess.run(command, capture_output=True, timeout=CONVERT_TIMEOUT, check=False)
        except subprocess.TimeoutExpired as exc:
            raise WordFailed("LibreOffice timed out") from exc
        result = Path(work) / "document.pdf"
        if not result.exists():
            raise WordFailed("LibreOffice made no PDF")
        return result.read_bytes()
