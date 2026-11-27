"""
Fill in the first dealer's documents and buttons as data (27 Nov 2026, dealer documents phase 1).

    python manage.py setup_code_documents --business "Name of the business"

Creates the six existing documents as kind "code" (calling the same private generators as before)
and the same buttons as today. Safe to run again: only what is missing or different is changed.
Without --business it lists the businesses.
"""
from django.core.management.base import BaseCommand, CommandError

from manager.documents.code_kind import REGISTRY, is_available
from manager.documents.setup import setup_code_documents
from manager.models import Business


class Command(BaseCommand):
    help = "Set up the first dealer's existing documents (kind 'code') and buttons for one business."

    def add_arguments(self, parser):
        parser.add_argument('--business', help='Exact business name')

    def handle(self, *args, **options):
        name = options.get('business')
        if not name:
            self.stdout.write("Businesses:")
            for business in Business.objects.order_by('name'):
                self.stdout.write(f"  - {business.name}")
            self.stdout.write('Run again with --business "<name>".')
            return
        business = Business.objects.filter(name=name).first()
        if business is None:
            raise CommandError(f"No business named {name!r}.")

        missing = [key for key in REGISTRY if not is_available(key)]
        if missing:
            self.stdout.write(self.style.WARNING(
                "The private generators are not on this server; these documents will say "
                f"'not available' until they are: {', '.join(missing)}"))

        changes = setup_code_documents(business)
        if changes:
            for change in changes:
                self.stdout.write(f"  {change}")
            self.stdout.write(self.style.SUCCESS(f"{business.name}: {len(changes)} change(s)."))
        else:
            self.stdout.write(self.style.SUCCESS(f"{business.name}: already set up, nothing changed."))
