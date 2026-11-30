"""
The fixed list of app values a document box can be linked to, and the builder that turns a car into
finished text (27 Nov 2026).

Rules:
- All maths in Decimal. Net, VAT and gross come from the car's own properties (buy_price_net,
  buy_price_taxes, sale_price_net, sale_price_taxes), the same numbers the screens show, so the
  margin rule is in the documents automatically. Nothing is recalculated here.
- Money looks like 12.345,67 (no € sign; the dealer's PDF prints "€" or "EUR" next to the box).
- Amount in words comes in two parts: words and cents (see words.py).
- Values are facts. Legal wording stays in the dealer's PDF and "text by case" entries.

The labels for the dropdown are translated in the frontend from the key (documents.sources.<key>).
"""
import hashlib
import json
import re
from dataclasses import dataclass, field as dc_field
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from .words import amount_in_words

GERMAN_MONTHS = [
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
]
ENGLISH_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
# Documents are German; these are printed values, not screen text
TRANSMISSION_DE = {'MANUAL_GEAR': 'Schaltgetriebe', 'AUTOMATIC_GEAR': 'Automatik'}
CONDITION_DE = {'USED': 'Gebraucht', 'NEW': 'Neu'}
KW_TO_PS = Decimal('1.35962')

DATE_FORMATS = ('short', 'long', 'month_year', 'en_long')
NUMBER_FORMATS = ('grouped', 'plain')
RATE_FORMATS = ('plain', 'decimal')
WORDS_FORMATS = ('lower', 'capitalized', 'dashed_lower', 'dashed_capitalized')

_TPL_VAR = re.compile(r'\{\{\s*([a-zA-Z0-9_.]+)(?::([a-zA-Z0-9_]+))?(?:\|([^}]*))?\s*\}\}')

# Groups whose empty values block making the document ("To unlock, fill in: ...")
BLOCKING_GROUPS = ('car', 'buyer', 'seller', 'buy', 'sale')

CASES = {
    'case.tax': ('normal', 'margin', 'none'),
    'case.region': ('germany', 'eu', 'outside_eu'),
    'case.party': ('individual', 'company'),
}


@dataclass(frozen=True)
class Source:
    key: str
    group: str
    kind: str = 'text'  # text, money, date, number, rate, bool, image, case, fixed, template, words, prompt_*
    formats: tuple = dc_field(default=())
    optional: bool = False

    @property
    def blocking(self):
        return (
            not self.optional
            and self.group in BLOCKING_GROUPS
            and self.kind not in ('bool', 'case', 'fixed', 'template', 'prompt_text', 'prompt_date', 'prompt_bool')
        )


def _party_sources(group):
    return [
        Source(f'{group}.name', group),
        Source(f'{group}.street_and_number', group),
        Source(f'{group}.postal_code', group),
        Source(f'{group}.city', group),
        Source(f'{group}.country', group),
        Source(f'{group}.phone', group, optional=True),
        Source(f'{group}.email', group, optional=True),
        Source(f'{group}.tax_number', group, optional=True),
    ]


def _deal_sources(group):
    return [
        Source(f'{group}.date', group, 'date', DATE_FORMATS),
        Source(f'{group}.delivery_date', group, 'date', DATE_FORMATS, optional=True),
        Source(f'{group}.payment_method', group),
        Source(f'{group}.price_gross', group, 'money'),
        Source(f'{group}.price_net', group, 'money'),
        Source(f'{group}.vat', group, 'money'),
        Source(f'{group}.vat_rate', group, 'rate', RATE_FORMATS),
        Source(f'{group}.price_in_words', group, 'words', WORDS_FORMATS),
        Source(f'{group}.cents', group),
    ]


SOURCES = [
    # Dealer (business settings)
    Source('dealer.name', 'dealer'),
    Source('dealer.street_and_number', 'dealer'),
    Source('dealer.postal_code', 'dealer'),
    Source('dealer.city', 'dealer'),
    Source('dealer.country', 'dealer'),
    Source('dealer.phone', 'dealer'),
    Source('dealer.fax', 'dealer'),
    Source('dealer.email', 'dealer'),
    Source('dealer.tax_number', 'dealer'),
    Source('dealer.vat_id', 'dealer'),
    Source('dealer.managing_director', 'dealer'),
    Source('dealer.court', 'dealer'),
    Source('dealer.register_number', 'dealer'),
    Source('dealer.bank_name', 'dealer'),
    Source('dealer.iban', 'dealer'),
    Source('dealer.bic', 'dealer'),
    Source('dealer.logo', 'dealer', 'image'),
    Source('dealer.headquarters_city', 'dealer'),
    Source('dealer.eori_number', 'dealer'),
    Source('dealer.short_name', 'dealer'),
    # Buyer (sale documents) and seller (buy documents)
    *_party_sources('buyer'),
    *_party_sources('seller'),
    # Car
    Source('car.make', 'car'),
    Source('car.model', 'car'),
    Source('car.body_type', 'car'),
    Source('car.full_name', 'car'),
    Source('car.vin', 'car'),
    Source('car.registration_document_number', 'car'),
    Source('car.license_plate', 'car'),
    Source('car.first_registration', 'car', 'date', ('short', 'month_year', 'long')),
    Source('car.year', 'car', 'number', ('plain',)),
    Source('car.km', 'car', 'number', NUMBER_FORMATS),
    Source('car.color', 'car'),
    Source('car.fuel', 'car'),
    Source('car.transmission', 'car'),
    Source('car.power_kw', 'car', 'number', ('plain',)),
    Source('car.power_ps', 'car', 'number', ('plain',)),
    Source('car.next_inspection', 'car'),
    Source('car.damage', 'car'),
    Source('car.condition', 'car'),
    Source('car.number', 'car', 'number', ('plain',)),
    # Purchase and sale
    *_deal_sources('buy'),
    *_deal_sources('sale'),
    Source('sale.delivery_or_sale_date', 'sale', 'date', DATE_FORMATS, optional=True),
    Source('sale.price_net_full', 'sale', 'money'),
    Source('sale.vat_full', 'sale', 'money'),
    Source('sale.invoice_number', 'sale'),
    # Print
    Source('print.today', 'print', 'date', DATE_FORMATS),
    Source('print.copy_number', 'print', 'number', ('plain',)),
    Source('print.copies', 'print', 'number', ('plain',)),
    Source('print.copy_label', 'print'),
    # Yes/no for tick boxes
    Source('flag.buyer_is_company', 'flag', 'bool'),
    Source('flag.buyer_has_vat_id_line', 'flag', 'bool'),
    Source('flag.seller_is_company', 'flag', 'bool'),
    Source('flag.buy_had_vat', 'flag', 'bool'),
    Source('flag.tax_normal', 'flag', 'bool'),
    Source('flag.tax_margin', 'flag', 'bool'),
    Source('flag.tax_none', 'flag', 'bool'),
    Source('flag.region_germany', 'flag', 'bool'),
    Source('flag.region_eu', 'flag', 'bool'),
    Source('flag.region_outside_eu', 'flag', 'bool'),
    # Text by case, fixed text, and user-defined prompt-at-print custom fields
    Source('case.tax', 'case', 'case'),
    Source('case.region', 'case', 'case'),
    Source('case.party', 'case', 'case'),
    Source('fixed.text', 'fixed', 'fixed'),
    Source('fixed.template', 'fixed', 'template'),
    Source('prompt.text', 'prompt', 'prompt_text'),
    Source('prompt.date', 'prompt', 'prompt_date', DATE_FORMATS),
    Source('prompt.bool', 'prompt', 'prompt_bool'),
]
SOURCES_BY_KEY = {s.key: s for s in SOURCES}


# =============================================================================
# Formatting
# =============================================================================

def fmt_money(value):
    """Decimal -> '12.345,67' (no € sign). None -> ''."""
    if value is None or value == '':
        return ''
    amount = Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    text = f"{amount:,.2f}"  # 12,345.67
    return text.replace(',', 'X').replace('.', ',').replace('X', '.')


def fmt_rate(value, fmt='plain'):
    """19.00 -> '19', 7.50 -> '7,5' (plain) or '19.00' (decimal). None -> ''."""
    if value is None or value == '':
        return ''
    dec = Decimal(str(value))
    if fmt == 'decimal':
        return f"{dec.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"
    text = f"{dec.normalize():f}"
    return text.replace('.', ',')


def fmt_date(value, fmt='short'):
    if not value:
        return ''
    if fmt == 'long':
        return f"{value.day}. {GERMAN_MONTHS[value.month - 1]} {value.year}"
    if fmt == 'en_long':
        return f"{ENGLISH_MONTHS[value.month - 1]} {value.day}, {value.year}"
    if fmt == 'month_year':
        return value.strftime('%m/%Y')
    return value.strftime('%d.%m.%Y')


def fmt_words(value, fmt='lower'):
    text = '' if value is None else str(value)
    if fmt == 'capitalized':
        return (text[:1].upper() + text[1:]) if text else ''
    if fmt == 'dashed_lower':
        return f"--- {text} ---" if text else "--- ---"
    if fmt == 'dashed_capitalized':
        cap = (text[:1].upper() + text[1:]) if text else ''
        return f"--- {cap} ---" if cap else "--- ---"
    return text


def fmt_number(value, fmt='grouped'):
    if value is None or value == '':
        return ''
    if fmt == 'plain':
        return str(value)
    return f"{int(value):,}".replace(',', '.')


def format_value(source, raw, fmt=''):
    """Finished text (or bool / image path) for one source."""
    if source.kind in ('bool', 'prompt_bool'):
        return bool(raw)
    if source.kind == 'image':
        return raw or ''
    if source.kind == 'money':
        return fmt_money(raw)
    if source.kind == 'rate':
        return fmt_rate(raw, fmt if fmt in source.formats else 'plain')
    if source.kind in ('date', 'prompt_date'):
        return fmt_date(raw, fmt if fmt in source.formats else (source.formats[0] if source.formats else 'short'))
    if source.kind == 'words':
        return fmt_words(raw, fmt if fmt in source.formats else 'lower')
    if source.kind == 'number':
        default = source.formats[0] if source.formats else 'plain'
        return fmt_number(raw, fmt if fmt in source.formats else default)
    return '' if raw is None else str(raw)


# =============================================================================
# The car's situation: other side, where the car goes, tax
# =============================================================================

def tax_case(vehicle, side):
    """'normal', 'margin' or 'none', with the same rule the screens use for net and VAT.

    Sale: no rate / a no-tax rate / 0 % -> 'none'. A rate and the car was bought without VAT ->
    'margin' (VAT only on the margin, like Vehicle.sale_price_net). Otherwise 'normal'.
    Buy: 'none' when the buy price holds no VAT (Vehicle.buy_has_no_vat), otherwise 'normal'.
    """
    if side == 'buy':
        return 'none' if vehicle.buy_has_no_vat else 'normal'
    tax = vehicle.sale_tax
    if not tax or tax.is_no_tax or not tax.percentage:
        return 'none'
    if vehicle.buy_price is not None and vehicle.buy_has_no_vat:
        return 'margin'
    return 'normal'


def other_side(vehicle, side):
    return vehicle.seller if side == 'buy' else vehicle.buyer


def party_type(vehicle, side):
    party = other_side(vehicle, side)
    return party.type if party else None


@dataclass
class Situation:
    side: str
    region: str = None       # 'germany', 'eu', 'outside_eu' or None (not asked)
    tax_case: str = None
    party_type: str = None


def situation_for(vehicle, side, region=None):
    return Situation(side=side, region=region, tax_case=tax_case(vehicle, side), party_type=party_type(vehicle, side))


# =============================================================================
# Builder
# =============================================================================

def _name(obj):
    return obj.name if obj else ''


def _party(entity, prefix):
    if not entity:
        return {f'{prefix}.{k}': '' for k in (
            'name', 'street_and_number', 'postal_code', 'city', 'country', 'phone', 'email', 'tax_number')}
    street = " ".join(str(p) for p in (entity.address_street, entity.address_street_number) if p not in (None, ''))
    return {
        f'{prefix}.name': entity.name or '',
        f'{prefix}.street_and_number': street,
        f'{prefix}.postal_code': entity.address_postal_code or '',
        f'{prefix}.city': _name(entity.address_city),
        f'{prefix}.country': _name(entity.address_country),
        f'{prefix}.phone': entity.phone_number or '',
        f'{prefix}.email': entity.email or '',
        f'{prefix}.tax_number': entity.tax_identification_number or '',
    }


def _deal(prefix, gross, net, vat, tax, deal_date, delivery, payment):
    words, cents = amount_in_words(gross) if gross is not None else ('', '')
    rate = None
    if tax is not None:
        rate = Decimal('0') if tax.is_no_tax else Decimal(str(tax.percentage or 0))
    return {
        f'{prefix}.date': deal_date,
        f'{prefix}.delivery_date': delivery,
        f'{prefix}.payment_method': _name(payment),
        f'{prefix}.price_gross': Decimal(str(gross)) if gross is not None else None,
        f'{prefix}.price_net': net,
        f'{prefix}.vat': vat if gross is not None else None,
        f'{prefix}.vat_rate': rate,
        f'{prefix}.price_in_words': words,
        f'{prefix}.cents': cents,
    }


def _hu(value):
    """'2027-05' -> '05/2027'."""
    if not value:
        return ''
    parts = str(value).split('-')
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return f"{parts[1]}/{parts[0]}"
    return str(value)


def _logo_path(business):
    logo = getattr(business, 'logo', None)
    if not logo:
        return ''
    try:
        return logo.path
    except (ValueError, NotImplementedError):
        return ''


def build_raw_values(vehicle, situation, *, copy_number=1, copies=1, copy_label='', invoice_number=None, today=None):
    """Every source key -> raw value (str, Decimal, date, int, bool). Formatting comes later."""
    from ..pdf_helpers import get_vehicle_display_name

    business = vehicle.business
    values = {
        'dealer.name': business.name or '',
        'dealer.street_and_number': " ".join(
            p for p in (business.address_street, business.address_street_number) if p),
        'dealer.postal_code': business.address_postal_code or '',
        'dealer.city': business.address_city or '',
        'dealer.country': business.address_country or '',
        'dealer.phone': business.telephone_number or '',
        'dealer.fax': business.fax_number or '',
        'dealer.email': business.email or '',
        'dealer.tax_number': business.tax_id or '',
        'dealer.vat_id': business.ust_id_nr or '',
        'dealer.managing_director': business.managing_director or '',
        'dealer.court': business.court_district or '',
        'dealer.register_number': business.court_registration_number or '',
        'dealer.bank_name': business.bank_name or '',
        'dealer.iban': business.bank_iban or '',
        'dealer.bic': business.bank_bic_swift or '',
        'dealer.logo': _logo_path(business),
        'dealer.headquarters_city': business.headquarters_city or '',
        'dealer.eori_number': business.eori_number or '',
        'dealer.short_name': (business.name or '').split(' ')[0] if business.name else '',
    }
    values.update(_party(vehicle.buyer, 'buyer'))
    values.update(_party(vehicle.seller, 'seller'))

    power_ps = None
    if vehicle.power_kw:
        power_ps = int((Decimal(vehicle.power_kw) * KW_TO_PS).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    values.update({
        'car.make': vehicle.make_name,
        'car.model': vehicle.model_name,
        'car.body_type': _name(vehicle.body_type),
        'car.full_name': get_vehicle_display_name(vehicle),
        'car.vin': vehicle.chassis_number or '',
        'car.registration_document_number': vehicle.motor_vehicle_registration_number or '',
        'car.license_plate': vehicle.official_license_plate or '',
        'car.first_registration': vehicle.first_registration_date,
        'car.year': vehicle.year_of_construction,
        'car.km': vehicle.kilometer,
        'car.color': _name(vehicle.color),
        'car.fuel': _name(vehicle.fuel_type),
        'car.transmission': TRANSMISSION_DE.get(vehicle.transmission or '', vehicle.transmission or ''),
        'car.power_kw': vehicle.power_kw,
        'car.power_ps': power_ps,
        'car.next_inspection': _hu(vehicle.hu_date),
        'car.damage': _name(vehicle.damage_type),
        'car.condition': CONDITION_DE.get(vehicle.condition or '', vehicle.condition or ''),
        'car.number': vehicle.internal_id,
    })
    values.update(_deal(
        'buy', vehicle.buy_price, vehicle.buy_price_net, vehicle.buy_price_taxes, vehicle.buy_tax,
        vehicle.buy_date, vehicle.buy_delivery_collection_date, vehicle.buy_payment_method,
    ))
    values.update(_deal(
        'sale', vehicle.sale_price, vehicle.sale_price_net, vehicle.sale_price_taxes, vehicle.sale_tax,
        vehicle.sale_date, vehicle.sale_delivery_collection_date, vehicle.sale_payment_method,
    ))
    sale_gross = Decimal(str(vehicle.sale_price)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if vehicle.sale_price is not None else None
    if sale_gross is not None and vehicle.sale_tax and not vehicle.sale_tax.is_no_tax and vehicle.sale_tax.percentage:
        sale_rate = Decimal(str(vehicle.sale_tax.percentage))
        net_full = (sale_gross / (1 + sale_rate / 100)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        vat_full = sale_gross - net_full
    else:
        net_full = sale_gross
        vat_full = Decimal('0.00') if sale_gross is not None else None
    values['sale.delivery_or_sale_date'] = vehicle.sale_delivery_collection_date or vehicle.sale_date
    values['sale.price_net_full'] = net_full
    values['sale.vat_full'] = vat_full
    values['sale.invoice_number'] = invoice_number or vehicle.sale_invoice_number or ''

    values.update({
        'print.today': today or timezone.localdate(),
        'print.copy_number': copy_number,
        'print.copies': copies,
        'print.copy_label': copy_label or '',
        'flag.buyer_is_company': bool(vehicle.buyer and vehicle.buyer.type == 'company'),
        'flag.buyer_has_vat_id_line': bool(
            vehicle.buyer and (vehicle.buyer.type == 'company' or vehicle.buyer.tax_identification_number)
        ),
        'flag.seller_is_company': bool(vehicle.seller and vehicle.seller.type == 'company'),
        'flag.buy_had_vat': not vehicle.buy_has_no_vat,
        'flag.tax_normal': situation.tax_case == 'normal',
        'flag.tax_margin': situation.tax_case == 'margin',
        'flag.tax_none': situation.tax_case == 'none',
        'flag.region_germany': situation.region == 'germany',
        'flag.region_eu': situation.region == 'eu',
        'flag.region_outside_eu': situation.region == 'outside_eu',
    })
    return values


def template_source_keys(text):
    """Return blocking-relevant source keys referenced without a |fallback inside {{...}}."""
    keys = []
    for match in _TPL_VAR.finditer(text or ''):
        key, fallback = match.group(1).strip(), match.group(3)
        if fallback is None and key in SOURCES_BY_KEY and key not in keys:
            keys.append(key)
    return keys


def render_template_text(text, raw_values):
    """Interpolate {{source.key}}, {{source.key:format}}, or {{source.key|fallback}} expressions."""
    def _sub(match):
        key = match.group(1).strip()
        fmt = (match.group(2) or '').strip()
        fallback = match.group(3)
        src = SOURCES_BY_KEY.get(key)
        if src is None:
            return '' if fallback is None else fallback
        val = format_value(src, raw_values.get(key), fmt)
        if val is None or val == '':
            return '' if fallback is None else fallback
        if isinstance(val, bool):
            return 'Ja' if val else 'Nein'
        return str(val)

    return _TPL_VAR.sub(_sub, text or '')


def _parse_prompt_date(raw):
    if hasattr(raw, 'strftime'):
        return raw
    text = str(raw or '').strip()
    if not text:
        return None
    from datetime import date as dt_date
    for fmt in ('%Y-%m-%d', '%d.%m.%Y'):
        try:
            from datetime import datetime
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_prompt_bool(raw):
    if isinstance(raw, bool):
        return raw
    return str(raw or '').strip().lower() in ('1', 'true', 'yes', 'ja', 'on')


def field_value(field, raw_values, situation, prompt_values=None):
    """What one dealer field prints: text, True/False for a tick box, or an image path."""
    source = SOURCES_BY_KEY.get(field.source)
    if source is None:
        return ''
    if source.kind == 'fixed':
        return field.fixed_text or ''
    if source.kind == 'template':
        return render_template_text(field.fixed_text or '', raw_values)
    if source.kind == 'prompt_text':
        val = (prompt_values or {}).get(field.name)
        return '' if val is None else str(val)
    if source.kind == 'prompt_date':
        val = _parse_prompt_date((prompt_values or {}).get(field.name))
        return fmt_date(val, field.format if field.format in DATE_FORMATS else 'short') if val else ''
    if source.kind == 'prompt_bool':
        return _parse_prompt_bool((prompt_values or {}).get(field.name))
    if source.kind == 'bool' and field.case_texts:
        key = 'true' if raw_values.get(source.key) else 'false'
        tpl = (field.case_texts or {}).get(key, '') or ''
        return render_template_text(tpl, raw_values)
    if source.kind == 'case':
        case = {
            'case.tax': situation.tax_case,
            'case.region': situation.region,
            'case.party': situation.party_type,
        }[source.key]
        tpl = (field.case_texts or {}).get(case or '', '') or ''
        return render_template_text(tpl, raw_values) if '{{' in tpl else tpl
    return format_value(source, raw_values.get(source.key), field.format)


def is_empty(source, raw):
    if source.kind in ('bool', 'case', 'fixed', 'template', 'prompt_text', 'prompt_date', 'prompt_bool'):
        return False
    return raw is None or raw == ''


def missing_sources(source_keys, raw_values):
    """(blocking, warnings): source keys with empty values, in the order given. Blocking ones stop the document."""
    blocking, warnings = [], []
    for key in source_keys:
        source = SOURCES_BY_KEY.get(key)
        if source is None or source.group in ('print', 'prompt'):
            continue
        if is_empty(source, raw_values.get(key)):
            target = blocking if source.blocking else warnings
            if key not in target:
                target.append(key)
    return blocking, warnings


def data_fingerprint(raw_values, situation, prompt_values=None):
    """Hash of the values that went in. Print values (today, copy) do not count."""
    parts = {k: ('' if v is None else str(v)) for k, v in raw_values.items() if not k.startswith('print.')}
    parts['_region'] = situation.region or ''
    if prompt_values:
        parts['_prompts'] = {str(k): ('' if v is None else str(v)) for k, v in prompt_values.items()}
    payload = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def sources_payload():
    """The fixed list for the API (labels are translated in the frontend)."""
    return [
        {
            'key': s.key,
            'group': s.group,
            'kind': s.kind,
            'formats': list(s.formats),
            'cases': list(CASES.get(s.key, ())),
        }
        for s in SOURCES
    ]
