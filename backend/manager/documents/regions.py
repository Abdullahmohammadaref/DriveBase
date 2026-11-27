"""
Where the car goes, from the buyer's country (dealer documents, phase 4, 27 Nov 2026).

Each business can mark its countries as Germany, another EU country or outside the EU
(DocumentCountryRegion). Without a mark, the app guesses from the country name (German and English
names of the EU members; every other country counts as outside the EU). The documents window then pre-selects that answer; the dealer confirms.
"""
from ..models import Country, DocumentCountryRegion

GERMANY = {"germany", "deutschland", "de", "bundesrepublik deutschland", "allemagne", "almanya", "brd"}

# The other 26 EU members (2026), German and English names and common short forms
EU_MEMBERS = {
    "belgien", "belgium", "bulgarien", "bulgaria", "dänemark", "daenemark", "denmark", "estland", "estonia",
    "finnland", "finland", "frankreich", "france", "griechenland", "greece", "irland", "ireland",
    "italien", "italy", "kroatien", "croatia", "lettland", "latvia", "litauen", "lithuania",
    "luxemburg", "luxembourg", "malta", "niederlande", "netherlands", "holland", "the netherlands",
    "österreich", "oesterreich", "austria", "polen", "poland", "portugal", "rumänien", "rumaenien", "romania",
    "schweden", "sweden", "slowakei", "slovakia", "slowenien", "slovenia", "spanien", "spain",
    "tschechien", "tschechische republik", "czech republic", "czechia", "ungarn", "hungary",
    "zypern", "cyprus",
}

def guess_region(name):
    """'germany', 'eu' or 'outside_eu' from a country name (None for an empty name).

    Every country that is not Germany or one of the 26 other EU members counts as outside the EU.
    All 27 are recognised in the app's own country list (German names), and the dealer always
    confirms the suggestion, so a misspelled name only costs one click.
    """
    key = (name or "").strip().lower()
    if not key:
        return None
    if key in GERMANY:
        return "germany"
    if key in EU_MEMBERS:
        return "eu"
    return "outside_eu"


def region_for_country(country):
    """The business's own mark for the country, or the guess from its name."""
    if country is None:
        return None
    mark = DocumentCountryRegion.objects.filter(country=country, business_id=country.business_id).first()
    if mark is not None:
        return mark.region
    return guess_region(country.name)


def suggested_region(party, options):
    """The answer to pre-select in the window for this buyer or seller, within the offered options.

    A German buyer counts as an EU sale when the window only offers EU / outside EU (as for the
    first dealer). Returns (region or None, country name or None).
    """
    country = getattr(party, "address_country", None) if party else None
    region = region_for_country(country)
    if region is None or not options:
        return None, None
    if region in options:
        return region, country.name
    if region == "germany" and "eu" in options:
        return "eu", country.name
    return None, None


def countries_with_regions(business):
    """The business's active countries with their mark and the guess, for the settings page."""
    marks = {m.country_id: m.region for m in DocumentCountryRegion.objects.filter(business=business)}
    return [
        {"name": c.name, "region": marks.get(c.pk), "guess": guess_region(c.name)}
        for c in Country.objects.filter(business=business, is_active=True).order_by("name")
    ]


def set_country_region(business, name, region):
    """Set (or clear with None) the business's mark for one of its countries. Returns False if unknown."""
    country = Country.objects.filter(business=business, name=name).first()
    if country is None:
        return False
    if region is None:
        DocumentCountryRegion.objects.filter(business=business, country=country).delete()
    else:
        DocumentCountryRegion.objects.update_or_create(
            country=country, defaults={"business": business, "region": region})
    return True
