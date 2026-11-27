"""
Documents of kind "code": the first dealer's existing Python generators (27 Nov 2026).

The generators live in manager/pdf_generators/ (gitignored, deployed from a separate private repo).
They are called exactly as the old /vehicles/{id}/pdf/* endpoints called them, with the same inputs,
so the PDFs stay the same. Their code is not read or copied here: the module is imported, the named
function is called, and for saved copies the file's SHA-256 is taken as a layout fingerprint (a
deploy that changes the private code counts as a new layout).

If the private files are missing on a server, CodeUnavailable is raised and the caller answers
"not available on this server" instead of crashing.
"""
import hashlib
import importlib
from dataclasses import dataclass

PRIVATE_MODULE = 'manager.pdf_generators.vehicle_pdfs'

# Window region -> value the private invoice generator understands
REGION_TO_CODE = {'germany': 'de', 'eu': 'eu', 'outside_eu': 'outside_eu'}


class CodeUnavailable(Exception):
    """The private generator is not on this server (or the key is unknown)."""


class CodeFailed(Exception):
    """The private generator answered without a PDF."""


@dataclass(frozen=True)
class CodeDocument:
    key: str
    function: str
    side: str
    needs_region: bool = False
    takes_invoice_number: bool = False
    legacy_slug: str = ''       # old address /vehicles/{id}/pdf/<slug>
    zip_name: str = ''          # file name the old ZIP address used
    blocking: tuple = ()        # the old "fill in first" check (source keys)
    window_regions: tuple = ()  # region answers the old window offered for it


_BUY_NEEDS = ('buy.price_gross', 'buy.date', 'buy.payment_method', 'seller.name')
_SALE_NEEDS = ('sale.price_gross', 'sale.date', 'sale.payment_method', 'buyer.name')

REGISTRY = {
    doc.key: doc for doc in [
        CodeDocument('buy_contract', 'generate_vehicle_buy_contract_pdf', 'buy',
                     legacy_slug='buy-contract', zip_name='Kaufvertrag_Einkauf', blocking=_BUY_NEEDS),
        CodeDocument('sale_contract', 'generate_vehicle_sale_contract_pdf', 'sale',
                     legacy_slug='sale-contract', zip_name='Kaufvertrag_Verkauf', blocking=_SALE_NEEDS),
        CodeDocument('identity_check', 'generate_identity_check_pdf', 'sale',
                     legacy_slug='identity-check', zip_name='Identitaetspruefung', blocking=_SALE_NEEDS),
        CodeDocument('binding_order', 'generate_binding_order_pdf', 'sale',
                     legacy_slug='binding-order', zip_name='Verbindliche_Bestellung', blocking=_SALE_NEEDS),
        CodeDocument('sale_agreement', 'generate_sale_agreement_pdf', 'sale',
                     legacy_slug='sale-agreement', zip_name='Verkaufvertrag', blocking=_SALE_NEEDS),
        # The window offered "EU" and "outside EU" only; 'de' is used by the e-invoice
        CodeDocument('receipt', 'generate_receipt_verkaufvertrag_pdf', 'sale', needs_region=True,
                     takes_invoice_number=True, legacy_slug='receipt', zip_name='Quittung', blocking=_SALE_NEEDS,
                     window_regions=('eu', 'outside_eu')),
    ]
}
BY_LEGACY_SLUG = {doc.legacy_slug: doc for doc in REGISTRY.values()}
CODE_KEY_CHOICES = [(doc.key, doc.key) for doc in REGISTRY.values()]


def _module():
    try:
        return importlib.import_module(PRIVATE_MODULE)
    except ImportError as exc:
        raise CodeUnavailable(str(exc)) from exc


def is_available(key):
    if key not in REGISTRY:
        return False
    try:
        return hasattr(_module(), REGISTRY[key].function)
    except CodeUnavailable:
        return False


def fingerprint():
    """'code:' + SHA-256 of the private generator file, or 'code:missing'."""
    try:
        module = _module()
    except CodeUnavailable:
        return 'code:missing'
    with open(module.__file__, 'rb') as handle:
        return 'code:' + hashlib.sha256(handle.read()).hexdigest()


def call(key, request, vehicle, *, region=None, pass_region=False, invoice_number=None):
    """Call the private generator like the old endpoints did. Returns the PDF bytes.

    region is passed through unchanged (the old receipt address passed the raw query value);
    pass_region says whether to pass it at all (only the invoice takes it).
    """
    doc = REGISTRY.get(key)
    if doc is None:
        raise CodeUnavailable(f"unknown code document {key!r}")
    function = getattr(_module(), doc.function, None)
    if function is None:
        raise CodeUnavailable(f"{doc.function} missing")

    kwargs = {}
    if doc.needs_region and pass_region:
        kwargs['region'] = region
    if doc.takes_invoice_number and invoice_number is not None:
        kwargs['invoice_number'] = invoice_number
    response = function(request, vehicle.business.name, vehicle.internal_id, **kwargs)
    if getattr(response, 'status_code', 500) != 200 or response.get('Content-Type') != 'application/pdf':
        raise CodeFailed(f"{doc.function} returned {getattr(response, 'status_code', '?')}")
    return response.content
