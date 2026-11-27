"""
The first dealer's setup as data (27 Nov 2026): the six existing documents as kind "code", and the
same buttons the "Generate Documents" window shows today.

    Buy:  Kaufvertrag (Ankauf)                       -> purchase contract
    Sale: Kaufvertrag (Verkauf)                      -> sales agreement + identity check
          Quittung / Rechnung                        -> receipt (the invoice) + identity check
          Verbindliche Bestellung                    -> binding order
    The sale contract is a document without a button (the link in the vehicles table uses it).

Names are the German labels the dealer sees today; they are the dealer's own data from now on.
The invoice is marked "is the invoice" (the e-invoice uses it) and "keep a saved copy". It still
takes the EU / outside EU answer, so the window keeps asking for this dealer.

Running it again changes nothing that is already right (documents are found by their code key,
buttons by side and name).
"""
from django.db import transaction as db_transaction

from ..models import DocumentButton, DocumentButtonItem, DocumentTemplate

DOCUMENTS = [
    # code key, name, side, order, is the invoice / keep a saved copy
    ('buy_contract', 'Kaufvertrag (Ankauf)', 'buy', 10, False),
    ('sale_agreement', 'Kaufvertrag (Verkauf)', 'sale', 20, False),
    ('identity_check', 'Identitätsprüfung', 'sale', 30, False),
    ('receipt', 'Quittung / Rechnung', 'sale', 40, True),
    ('binding_order', 'Verbindliche Bestellung', 'sale', 50, False),
    ('sale_contract', 'Kaufvertrag Verkauf (Tabelle)', 'sale', 60, False),
]

BUTTONS = [
    ('buy', 'Kaufvertrag (Ankauf)', 10, ['buy_contract']),
    ('sale', 'Kaufvertrag (Verkauf)', 20, ['sale_agreement', 'identity_check']),
    ('sale', 'Quittung / Rechnung', 30, ['receipt', 'identity_check']),
    ('sale', 'Verbindliche Bestellung', 40, ['binding_order']),
]


def setup_code_documents(business, user=None):
    """Create or correct the first dealer's documents and buttons. Returns a list of what changed."""
    changes = []
    with db_transaction.atomic():
        templates = {}
        for code_key, name, side, order, is_invoice in DOCUMENTS:
            template = DocumentTemplate.objects.filter(business=business, kind='code', code_key=code_key).first()
            wanted = {
                'name': name, 'side': side, 'sort_order': order, 'copies': 1, 'copy_labels': '',
                'party_type': None, 'region': None, 'tax_case': None,
                'is_invoice': is_invoice, 'keep_saved_copy': is_invoice, 'status': 'active',
            }
            if is_invoice:
                # Only one invoice per business: a different document marked as invoice loses the mark
                others = DocumentTemplate.objects.filter(business=business, is_invoice=True)
                if template is not None:
                    others = others.exclude(pk=template.pk)
                for other in others:
                    other.is_invoice = False
                    other.save(update_fields=['is_invoice', 'updated_at'])
                    changes.append(f"'{other.name}' is no longer the invoice")
            if template is None:
                template = DocumentTemplate.objects.create(
                    business=business, kind='code', code_key=code_key, created_by=user, updated_by=user, **wanted)
                changes.append(f"document '{name}' created")
            else:
                diff = [k for k, v in wanted.items() if getattr(template, k) != v]
                if diff:
                    for key in diff:
                        setattr(template, key, wanted[key])
                    template.updated_by = user
                    template.save()
                    changes.append(f"document '{name}' corrected ({', '.join(diff)})")
            templates[code_key] = template

        for side, name, order, keys in BUTTONS:
            button = DocumentButton.objects.filter(business=business, side=side, name=name).first()
            if button is None:
                button = DocumentButton.objects.create(business=business, side=side, name=name, sort_order=order)
                changes.append(f"button '{name}' created")
            elif button.sort_order != order:
                button.sort_order = order
                button.save(update_fields=['sort_order'])
                changes.append(f"button '{name}' order corrected")
            current = [item.template.code_key for item in button.items.select_related('template').order_by('sort_order', 'id')]
            if current != keys:
                button.items.all().delete()
                for position, key in enumerate(keys):
                    DocumentButtonItem.objects.create(button=button, template=templates[key], sort_order=position)
                changes.append(f"button '{name}' documents set")
    return changes
