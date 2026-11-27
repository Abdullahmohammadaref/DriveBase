"""
Side-by-side check of the first dealer's documents (27 Nov 2026, dealer documents phase 1).

    python manage.py check_code_documents --business "Name of the business" [--cars 20] [--dpi 100]

For each car, every document is made twice: once the old way (calling the private generator
directly, exactly as the old /vehicles/{id}/pdf/* endpoints did) and once through the new documents
system (the business's "code" documents). Each page of both PDFs is turned into a picture and
compared dot by dot. The raw files differ by their hidden creation time, so pictures are compared,
not files.

Compared per car:
- the six documents through the old addresses' path (the invoice without region, as the old
  receipt address without ?region=),
- the invoice for "EU" and "outside EU" through the new addresses' path (the window's answer),
- the e-invoice's Germany version with the car's invoice number.

Nothing is written to the database. Pages are rendered with pypdfium2 if installed, otherwise with
pdftoppm (Poppler) from PATH. The report and pictures of differing pages go to
.agents/scratch/document_check/<date-time>/. Local use only: needs the private generators.
"""
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import RequestFactory
from django.utils import timezone

from manager.documents import code_kind, service
from manager.documents.values import situation_for
from manager.models import Business, User, Vehicle


def _renderer():
    try:
        import pypdfium2  # noqa: F401
        return 'pypdfium2'
    except ImportError:
        pass
    if shutil.which('pdftoppm'):
        return 'pdftoppm'
    raise CommandError("No page renderer found: install pypdfium2 locally or put Poppler's pdftoppm on PATH.")


def _pages(pdf_bytes, dpi, renderer, workdir, tag):
    """List of PIL images, one per page."""
    from PIL import Image

    if renderer == 'pypdfium2':
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf_bytes)
        return [doc[i].render(scale=dpi / 72).to_pil().convert('RGB') for i in range(len(doc))]
    src = Path(workdir) / f"{tag}.pdf"
    src.write_bytes(pdf_bytes)
    prefix = Path(workdir) / tag
    subprocess.run(['pdftoppm', '-r', str(dpi), '-png', str(src), str(prefix)],
                   check=True, capture_output=True)
    files = sorted(Path(workdir).glob(f"{tag}-*.png"), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
    images = [Image.open(p).convert('RGB') for p in files]
    for p in files:
        p.unlink()
    src.unlink()
    return images


def _compare(old, new, dpi, renderer, workdir, out_dir, label):
    """(result text, identical?, page count)."""
    import numpy as np
    from PIL import ImageChops

    old_pages = _pages(old, dpi, renderer, workdir, 'old')
    new_pages = _pages(new, dpi, renderer, workdir, 'new')
    if len(old_pages) != len(new_pages):
        return f"page count differs: old {len(old_pages)}, new {len(new_pages)}", False, len(old_pages)
    problems = []
    for number, (a, b) in enumerate(zip(old_pages, new_pages), start=1):
        if a.size != b.size:
            problems.append(f"page {number}: size differs {a.size} vs {b.size}")
            continue
        diff = ImageChops.difference(a, b)
        if diff.getbbox() is None:
            continue
        count = int(np.any(np.asarray(diff) != 0, axis=2).sum())
        problems.append(f"page {number}: {count} dots differ")
        safe = label.replace(' ', '_').replace('/', '-')
        a.save(out_dir / f"{safe}_p{number}_old.png")
        b.save(out_dir / f"{safe}_p{number}_new.png")
        diff.save(out_dir / f"{safe}_p{number}_diff.png")
    if problems:
        return "; ".join(problems), False, len(old_pages)
    return "identical", True, len(old_pages)


class Command(BaseCommand):
    help = "Compare the first dealer's PDFs old way vs new documents system, page by page as pictures."

    def add_arguments(self, parser):
        parser.add_argument('--business', required=True, help='Exact business name')
        parser.add_argument('--cars', type=int, default=0, help='Newest N cars only (0 = all cars)')
        parser.add_argument('--dpi', type=int, default=100)

    def handle(self, *args, **options):
        business = Business.objects.filter(name=options['business']).first()
        if business is None:
            raise CommandError(f"No business named {options['business']!r}.")
        if not all(code_kind.is_available(key) for key in code_kind.REGISTRY):
            raise CommandError("The private generators are not on this machine.")
        renderer = _renderer()
        module = code_kind._module()

        user = (User.objects.filter(business=business, is_manager=True, is_active=True).first()
                or User.objects.filter(business=business, is_active=True).first())
        if user is None:
            raise CommandError("The business has no user to make the documents as.")
        request = RequestFactory().get('/')
        request.user = user

        templates = {t.code_key: t for t in service.templates_for(business).filter(kind='code')}
        missing = [key for key in code_kind.REGISTRY if key not in templates]
        if missing:
            raise CommandError(f"Run setup_code_documents first; missing documents: {', '.join(missing)}")
        invoice = service.invoice_template(business)

        cars = Vehicle.objects.filter(business=business).order_by('-internal_id')
        if options['cars']:
            cars = cars[:options['cars']]
        cars = list(cars)

        stamp = timezone.localtime().strftime('%Y-%m-%d_%H%M%S')
        out_dir = Path(settings.BASE_DIR).parent / '.agents' / 'scratch' / 'document_check' / stamp
        out_dir.mkdir(parents=True, exist_ok=True)

        rows, compared, identical, pages_total, both_failed = [], 0, 0, 0, 0
        started = time.time()
        with tempfile.TemporaryDirectory() as workdir:
            # Self-test: two different documents must be reported as different, or the check is blind
            self_test = "not run (no car)"
            if cars:
                probe = cars[0]
                first = module.generate_vehicle_buy_contract_pdf(request, business.name, probe.internal_id).content
                second = module.generate_sale_agreement_pdf(request, business.name, probe.internal_id).content
                result, same, _ = _compare(first, second, options['dpi'], renderer, workdir, out_dir,
                                           f"selftest car {probe.internal_id}")
                if same:
                    raise CommandError("Self-test failed: two different documents looked identical.")
                self_test = f"passed (purchase contract vs sales agreement of car {probe.internal_id}: {result})"
                for leftover in out_dir.glob("selftest_*"):
                    leftover.unlink()
            self.stdout.write(f"Self-test {self_test}")

            for vehicle in cars:
                jobs = []
                for key, doc in code_kind.REGISTRY.items():
                    template = templates[key]
                    # Old address path: the old endpoint called it with region=None for the receipt
                    old_kwargs = {'region': None} if doc.needs_region else {}
                    situation = situation_for(vehicle, template.side, None)
                    legacy = None if doc.needs_region else service._UNSET
                    jobs.append((doc.legacy_slug, doc.function, old_kwargs,
                                 lambda t=template, s=situation, lr=legacy: service.render(
                                     request, vehicle, t, s, legacy_region=lr)[0]))
                for region, code in (('eu', 'eu'), ('outside_eu', 'outside_eu')):
                    template = templates['receipt']
                    situation = situation_for(vehicle, 'sale', region)
                    jobs.append((f"receipt region={code} (new address)", 'generate_receipt_verkaufvertrag_pdf',
                                 {'region': code},
                                 lambda t=template, s=situation: service.render(request, vehicle, t, s)[0]))
                if invoice is not None:
                    number = vehicle.sale_invoice_number or 'Rng-PRUEFUNG'
                    jobs.append(("e-invoice Germany version", 'generate_receipt_verkaufvertrag_pdf',
                                 {'region': 'de', 'invoice_number': number},
                                 lambda n=number: service.invoice_pdf(request, vehicle, n)))

                for label, function, old_kwargs, make_new in jobs:
                    name = f"car {vehicle.internal_id} {label}"
                    old_error = new_error = None
                    old = new = None
                    try:
                        response = getattr(module, function)(request, business.name, vehicle.internal_id, **old_kwargs)
                        if response.status_code != 200 or response.get('Content-Type') != 'application/pdf':
                            old_error = f"status {response.status_code}"
                        else:
                            old = response.content
                    except Exception as exc:  # the old code may fail on incomplete cars
                        old_error = f"{type(exc).__name__}: {exc}"[:160]
                    try:
                        new = make_new()
                    except Exception as exc:
                        cause = exc.__cause__ or exc
                        new_error = f"{type(cause).__name__}: {cause}"[:160]

                    compared += 1
                    if old_error or new_error:
                        same = bool(old_error and new_error)
                        both_failed += same
                        identical += same
                        result = (f"both failed the same way ({old_error})" if same
                                  else f"DIFFERENT: old {'failed: ' + old_error if old_error else 'ok'}, "
                                       f"new {'failed: ' + new_error if new_error else 'ok'}")
                        rows.append((name, '-', result, same))
                        continue
                    result, same, pages = _compare(old, new, options['dpi'], renderer, workdir, out_dir, name)
                    pages_total += pages
                    identical += same
                    rows.append((name, pages, result, same))
                self.stdout.write(f"  car {vehicle.internal_id}: {len(jobs)} documents compared")

        elapsed = time.time() - started
        differing = [r for r in rows if not r[3]]
        lines = [
            f"# Side-by-side check: {business.name}",
            "",
            f"Run {timezone.localtime().strftime('%d.%m.%Y %H:%M')}, {len(cars)} cars, renderer {renderer}, "
            f"{options['dpi']} dpi, {elapsed:.0f} s.",
            "",
            f"Self-test (the check must notice two different documents): {self_test}.",
            "",
            f"**{compared} documents compared, {pages_total} pages: "
            + ("all pages identical.**" if not differing else f"{len(differing)} differ.**"),
            "",
        ]
        if both_failed:
            lines += [f"{both_failed} documents could not be made, the old way and the new way alike "
                      "(the same error both times, listed below).", ""]
        lines += ["| Car and document | Pages | Result |", "|---|---|---|"]
        lines += [f"| {name} | {pages} | {result} |" for name, pages, result, _ in rows]
        report = "\n".join(lines) + "\n"
        (out_dir / 'report.md').write_text(report, encoding='utf-8')

        summary = lines[6]
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(summary) if not differing else self.style.ERROR(summary))
        for name, pages, result, _ in differing:
            self.stdout.write(f"  {name}: {result}")
        self.stdout.write(f"Report: {out_dir / 'report.md'}")
