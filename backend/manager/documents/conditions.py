"""
Which documents show for a car (27 Nov 2026).

Three fixed questions, each "any" (empty) or one answer. A document shows only when all three match:
- other side: private person or company (from the buyer on a sale, the seller on a buy);
- where the car goes: Germany, another EU country, outside the EU (asked in the window);
- tax: normal VAT, margin scheme, no VAT (from the car, same rule as the screens).
"""


def matches(template, situation):
    if template.side != situation.side:
        return False
    if template.party_type and template.party_type != situation.party_type:
        return False
    if template.region and template.region != situation.region:
        return False
    if template.tax_case and template.tax_case != situation.tax_case:
        return False
    return True
