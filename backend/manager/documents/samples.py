"""
The built-in sample car for template previews (27 Nov 2026). Nothing here is saved.

Sample buyer "Max Mustermann" (or "Muster GmbH" as company), a VW Golf, sold for 12.345,67 €.
The dropdowns of the preview switch the buyer type, where the car goes and the tax case, so every
version of a document can be seen before it is activated.
"""
from datetime import date
from decimal import Decimal

from ..models import (
    BodyType, City, Color, Country, DamageType, FuelType, LegalEntity, Make, PaymentMethod,
    TaxPercentage, Vehicle, VehicleModel,
)


def _party(business, party, name_private, name_company, street, number, postal, city):
    country = Country(name='Deutschland', business=business)
    return LegalEntity(
        business=business, internal_id=0,
        name=name_company if party == 'company' else name_private,
        type=party,
        address_street=street, address_street_number=number, address_postal_code=postal,
        address_city=City(name=city, country=country, business=business), address_country=country,
        phone_number='030 1234567', email='muster@example.com',
        tax_identification_number='DE123456789' if party == 'company' else '',
    )


def sample_vehicle(business, party='individual', tax='normal'):
    """An unsaved car with every value filled in, for the given buyer type and tax case."""
    vat_19 = TaxPercentage(name='19 %', percentage=Decimal('19.00'), business=business)
    no_vat = TaxPercentage(name='0 %', percentage=Decimal('0'), is_no_tax=True, business=business)
    make = Make(name='Volkswagen', business=business)
    cash = PaymentMethod(name='Überweisung', business=business)

    if tax == 'margin':
        buy_tax, sale_tax = no_vat, vat_19      # bought without VAT: VAT only on the margin
    elif tax == 'none':
        buy_tax, sale_tax = no_vat, no_vat
    else:
        buy_tax, sale_tax = vat_19, vat_19

    vehicle = Vehicle(
        business=business, internal_id=42, status='sold',
        make=make, model=VehicleModel(name='Golf', make=make, business=business),
        body_type=BodyType(name='Limousine', business=business),
        color=Color(name='Schwarz', business=business),
        fuel_type=FuelType(name='Benzin', business=business),
        damage_type=DamageType(name='Unfallfrei', business=business),
        chassis_number='WVWZZZ1KZAW000001', motor_vehicle_registration_number='AB1234567',
        official_license_plate='B-MM 1234', first_registration_date=date(2019, 3, 15),
        year_of_construction=2019, kilometer=86500, power_kw=110, transmission='MANUAL_GEAR',
        condition='USED', hu_date='2027-05',
        buy_price=Decimal('9500.00'), buy_tax=buy_tax, buy_date=date(2026, 10, 1),
        buy_delivery_collection_date=date(2026, 10, 2), buy_payment_method=cash,
        sale_price=Decimal('12345.67'), sale_tax=sale_tax, sale_date=date(2026, 11, 20),
        sale_delivery_collection_date=date(2026, 11, 21), sale_payment_method=cash,
        sale_invoice_number='Rng-0042',
    )
    vehicle.buyer = _party(business, party, 'Max Mustermann', 'Muster GmbH',
                           'Musterstraße', 12, '10115', 'Berlin')
    vehicle.seller = _party(business, 'individual', 'Erika Musterfrau', 'Muster AG',
                            'Beispielweg', 3, '80331', 'München')
    return vehicle
