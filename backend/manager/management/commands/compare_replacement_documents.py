"""
Compare the first dealer's built-in documents with the documents meant to replace them
(dealer documents, phase 4, 27 Nov 2026).

    python manage.py compare_replacement_documents --business "Name" [--cars 5] [--dpi 100]

For every document that "replaces" a built-in one (a PDF form or Word file made from the dealer's
own paper), each page is made both ways for a few real cars and put side by side in one picture
(old left, new right), with the share of dots that differ. The two will never be identical (they
are made differently); the pictures are for checking by eye that wording, lines and values match
before switching over. Nothing is written to the database.

Output: .agents/scratch/document_compare/<date-time>/ with report.md and the pictures.
Local use: needs the private generators and a page renderer (pypdfium2 or pdftoppm).
"""
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import RequestFactory
from django.utils import timezone

from manager import pdfa
from manager.documents import code_kind, service
from manager.documents.service import DocumentError
from manager.documents.values import situation_for
from manager.management.commands.check_code_documents import _pages, _renderer
from manager.models import Business, DocumentTemplate, User, Vehicle


def _side_by_side(old, new):
    from PIL import Image

    width = old.width + new.width + 20
    height = max(old.height, new.height)
    canvas = Image.new("RGB", (width, height), "white")
    canvas.paste(old, (0, 0))
    canvas.paste(new, (old.width + 20, 0))
    return canvas


def _difference_share(old, new):
    import numpy as np
    from PIL import ImageChops

    if old.size != new.size:
        new = new.resize(old.size)
    diff = np.asarray(ImageChops.difference(old, new))
    return float(np.any(diff > 40, axis=2).mean() * 100)


class Command(BaseCommand):
    help = "Side-by-side pictures of built-in documents and the documents meant to replace them."

    def add_arguments(self, parser):
        parser.add_argument('--business', required=True, help='Exact business name')
        parser.add_argument('--cars', type=int, default=5, help='Newest N sold cars (default 5)')
        parser.add_argument('--dpi', type=int, default=100)

    def handle(self, *args, **options):
        business = Business.objects.filter(name=options['business']).first()
        if business is None:
            raise CommandError(f"No business named {options['business']!r}.")
        pairs = list(DocumentTemplate.objects.filter(business=business, replaces__isnull=False)
                     .select_related('replaces').order_by('sort_order', 'internal_id'))
        if not pairs:
            raise CommandError("No document is marked as replacing a built-in one yet.")
        renderer = _renderer()
        user = (User.objects.filter(business=business, is_manager=True, is_active=True).first()
                or User.objects.filter(business=business, is_active=True).first())
        request = RequestFactory().get('/')
        request.user = user
        cars = list(Vehicle.objects.filter(business=business, status='sold').order_by('-internal_id')[:options['cars']])

        stamp = timezone.localtime().strftime('%Y-%m-%d_%H%M%S')
        out_dir = Path(settings.BASE_DIR).parent / '.agents' / 'scratch' / 'document_compare' / stamp
        out_dir.mkdir(parents=True, exist_ok=True)
        lines = [f"# Built-in vs replacement: {business.name}", "",
                 f"{len(pairs)} documents, {len(cars)} cars, {options['dpi']} dpi. Old on the left, new on the right.",
                 "", "| Document | Car | Pages old / new | Dots that differ per page | Pictures |", "|---|---|---|---|---|"]

        has_pdfa_fonts = pdfa.fonts_available()
        with tempfile.TemporaryDirectory() as workdir:
            for template in pairs:
                old = template.replaces
                doc = code_kind.REGISTRY.get(old.code_key or '')
                if template.kind == 'brand_kit_invoice':
                    regions = ('germany', 'eu', 'outside_eu')
                elif doc and doc.needs_region:
                    regions = ('eu', 'outside_eu')
                else:
                    regions = (None,)
                for car in cars:
                    for region in regions:
                        situation = situation_for(car, template.side, region)
                        label = f"{template.name} [{region}]" if region else template.name
                        try:
                            old_pdf, _ = service.render(request, car, old, situation)
                            new_pdf, _ = service.render(request, car, template, situation)
                            pdfa_note = ''
                            if template.kind == 'brand_kit_invoice' and has_pdfa_fonts:
                                strict_pdf, _ = service.render(
                                    request, car, template, situation, for_einvoice=True
                                )
                                issues = [
                                    item for item in pdfa.check(strict_pdf)
                                    if item not in ('no_output_intent', 'no_pdfa3_marker')
                                ]
                                pdfa_note = ' (PDF/A-3 fonts OK)' if not issues else f' (PDF/A issues: {issues})'
                        except DocumentError as exc:
                            lines.append(f"| {label} | {car.internal_id} | - | could not be made: {exc.code} | |")
                            continue
                        old_pages = _pages(old_pdf, options['dpi'], renderer, workdir, 'old')
                        new_pages = _pages(new_pdf, options['dpi'], renderer, workdir, 'new')
                        shares, files = [], []
                        reg_slug = f"_{region}" if region else ""
                        for number, (a, b) in enumerate(zip(old_pages, new_pages), start=1):
                            shares.append(f"p{number}: {_difference_share(a, b):.1f} %")
                            name = f"{template.internal_id}_car{car.internal_id}{reg_slug}_p{number}.png"
                            _side_by_side(a, b).save(out_dir / name)
                            files.append(name)
                        page_note = f"{len(old_pages)} / {len(new_pages)}"
                        if len(old_pages) != len(new_pages):
                            page_note += " (MISMATCH)"
                        desc = f"{label} (replaces {old.name})"
                        if template.kind == 'brand_kit_invoice':
                            desc = f"{label} Brand-Kit layout (replaces {old.name}){pdfa_note}"
                        lines.append(
                            f"| {desc} | {car.internal_id} | {page_note} | "
                            f"{', '.join(shares) or '-'} | {', '.join(files)} |"
                        )
                self.stdout.write(f"  {template.name}: compared on {len(cars)} cars ({len(regions)} region(s))")

        (out_dir / 'report.md').write_text("\n".join(lines) + "\n", encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(f"Report: {out_dir / 'report.md'}"))
