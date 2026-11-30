from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, models, transaction
from django.core.validators import RegexValidator
from django.utils import timezone
from datetime import datetime
from django.db.models import Sum, Q, Case, When, FloatField, Value
from django.db.models.functions import Coalesce
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


# from parler.models import TranslatableModel, TranslateFields   for translating fields with parler (not needed for now)
from django.utils.translation import gettext_lazy as _


def save_with_next_number(obj, save, *args, **kwargs):
    """Save a NEW row and give it the next per-business internal_id (27 Nov 2026, full app check B9).

    The highest number is read and the row is written inside one transaction. On SQLite that transaction
    takes the write lock when it starts (settings: transaction_mode IMMEDIATE), so two saves at the same
    moment wait for each other instead of picking the same number. If a clash still happens (for example
    on another database later), the save is tried again with the next free number.
    """
    from django.db.models import Max

    model = type(obj)
    attempts = 5
    for attempt in range(attempts):
        try:
            with transaction.atomic():
                highest = model.objects.filter(business_id=obj.business_id).aggregate(m=Max('internal_id'))['m']
                obj.internal_id = (highest or 0) + 1
                save(*args, **kwargs)
            return
        except IntegrityError:
            taken = model.objects.filter(business_id=obj.business_id, internal_id=obj.internal_id).exists()
            if attempt == attempts - 1 or not taken:
                raise


# Create your models here.
class Business(models.Model):
    name = models.CharField(_('name'), max_length=100, unique=True)
    logo = models.ImageField(
        _('logo'),
        upload_to='images/businesses/',
        blank=True, null=True
    )

    # Address fields (Category 1)
    address_country = models.CharField(_('country'), max_length=100, blank=True, null=True)
    address_city = models.CharField(_('city'), max_length=100, blank=True, null=True)
    address_street = models.CharField(_('street'), max_length=200, blank=True, null=True)
    address_street_number = models.CharField(_('street number'), max_length=20, blank=True, null=True)
    address_postal_code = models.CharField(_('postal code'), max_length=20, blank=True, null=True)

    # Contact fields (Category 2)
    telephone_number = models.CharField(_('telephone number'), max_length=30, blank=True, null=True)
    fax_number = models.CharField(_('fax number'), max_length=30, blank=True, null=True)
    email = models.EmailField(_('email'), blank=True, null=True)

    # Bank fields (Category 3)
    bank_name = models.CharField(_('bank name'), max_length=100, blank=True, null=True)
    bank_bic_swift = models.CharField(_('BIC/SWIFT'), max_length=20, blank=True, null=True)
    bank_iban = models.CharField(_('IBAN'), max_length=34, blank=True, null=True)

    # Company registration fields (Category 4)
    managing_director = models.CharField(_('managing director'), max_length=200, blank=True, null=True)
    tax_id = models.CharField(_('tax ID'), max_length=50, blank=True, null=True)
    eori_number = models.CharField(_('EORI number'), max_length=20, blank=True, null=True)
    ust_id_nr = models.CharField(_('USt-IdNr'), max_length=20, blank=True, null=True)
    headquarters_city = models.CharField(_('headquarters city'), max_length=100, blank=True, null=True)
    court_district = models.CharField(_('court district'), max_length=100, blank=True, null=True)
    court_registration_number = models.CharField(_('court registration number'), max_length=50, blank=True, null=True)

    # Preferences fields (Category 5)
    target_annual_return = models.DecimalField(_('target annual return (%)'), max_digits=5, decimal_places=2, default=Decimal('10.00'))
    target_days_on_stock = models.PositiveIntegerField(_('target days on stock'), default=45)

    def __str__(self):
        return f"{self.name}"

class SaleInvoiceCounter(models.Model):
    """Highest sale invoice number ever given out per business (the NNNN in "Rng-NNNN").

    Kept in its own table so a number is never given out twice, even after the car that had it
    is deleted (decision 3, 26 Nov 2026).
    """
    business = models.OneToOneField(
        Business,
        on_delete=models.CASCADE,
        related_name='sale_invoice_counter',
        verbose_name=_('business'),
    )
    last_number = models.PositiveIntegerField(_('last invoice number'), default=0)

    class Meta:
        verbose_name = _('sale invoice counter')
        verbose_name_plural = _('sale invoice counters')

    def __str__(self):
        return f"{self.business} Rng-{self.last_number:04d}"


class CashBookSettings(models.Model):
    """Cash book overview settings per business (27 Nov 2026).

    Which payment method means cash, and the cash in the till on a start date. The cash book page
    adds the cash rows from that date on to get each day's balance. Kept in its own table because a
    new Business column breaks migration 0081, which imports the real Business model.
    """
    business = models.OneToOneField(
        Business,
        on_delete=models.CASCADE,
        related_name='cash_book_settings',
        verbose_name=_('business'),
    )
    cash_payment_method = models.ForeignKey(
        'PaymentMethod',
        on_delete=models.SET_NULL,
        related_name='+',
        blank=True, null=True,
        verbose_name=_('cash payment method'),
    )
    opening_balance = models.DecimalField(
        _('opening balance'), max_digits=12, decimal_places=2, blank=True, null=True
    )
    opening_date = models.DateField(_('opening date'), blank=True, null=True)

    class Meta:
        verbose_name = _('cash book settings')
        verbose_name_plural = _('cash book settings')

    def __str__(self):
        return f"{self.business} cash book"


class MobileDeSettings(models.Model):
    business = models.OneToOneField(
        Business,
        on_delete=models.CASCADE,
        related_name='mobile_de_settings',
        verbose_name=_('business')
    )
    seller_id = models.CharField(_('mobile.de Seller ID'), max_length=50, blank=True, null=True)
    api_username = models.CharField(_('API Username'), max_length=100, blank=True, null=True)
    # 27 Nov 2026: stored encrypted ("enc1:..."); read and write it through api_password_plain (secret_box.py)
    api_password = models.CharField(_('API Password'), max_length=512, blank=True, null=True)

    last_connection_test = models.DateTimeField(blank=True, null=True)
    last_connection_status = models.CharField(max_length=20, blank=True, null=True)  # 'success' | 'failed'
    last_connection_error = models.TextField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_configured(self):
        return bool(self.seller_id and self.api_username and self.api_password)

    @property
    def api_password_plain(self):
        """The mobile.de password in plain text (decrypted when read; None if it cannot be read)."""
        from .secret_box import decrypt
        return decrypt(self.api_password)

    @api_password_plain.setter
    def api_password_plain(self, value):
        from .secret_box import encrypt
        self.api_password = encrypt(value) if value else value

    def __str__(self):
        return f"mobile.de settings for {self.business.name}"

class Branch(models.Model):
    business = models.ForeignKey(   
        Business,
        on_delete=models.CASCADE,
        related_name='business_branches',
        verbose_name=_('business')
    )
    name = models.CharField(_('name'), max_length=100)
    address = models.TextField(_('address'))
    is_active = models.BooleanField(_('is active'), default=True)

    def __str__(self):
        return f"{self.name}"

class User(AbstractUser):
    is_manager = models.BooleanField(_('is manager'), default=False)
    business = models.ForeignKey(
        Business,
        on_delete=models.SET_NULL,
        related_name='business_users',
        null=True,
        verbose_name=_('business')
    )
    transactions_access = models.BooleanField(_('transactions access'), default=False)
    legal_entities_access = models.BooleanField(_('legal entities access'), default=False)
    # 27 Nov 2026: accounting pages, cash book, and issuing/cancelling e-invoices (manager always may)
    accounting_access = models.BooleanField(_('accounting access'), default=False)

    backup_email = models.EmailField(_('backup email address'), blank=True, null=True)
    last_activity_viewed_at = models.DateTimeField(
        _('last activity viewed at'),
        default=timezone.now,
        help_text=_('Tracks when the user last opened the notifications dropdown.')
    )

    def __str__(self):
        return f"{self.username}"

class Country(models.Model):
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='countries',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Country')
        verbose_name_plural = _('Countries')

    def __str__(self):
        return self.name


class City(models.Model):
    name = models.CharField(_('name'), max_length=100)
    country = models.ForeignKey(
        'Country',
        on_delete=models.CASCADE,
        related_name='cities',
        verbose_name=_('country')
    )
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='cities',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'country', 'business']
        verbose_name = _('City')
        verbose_name_plural = _('Cities')

    def __str__(self):
        return self.name


class LegalEntity(models.Model):
    TYPE_CHOICES = [
        ('individual', _('Individual')),
        ('company', _('Company')),
    ]
    internal_id = models.PositiveIntegerField(_('internal id'))

    name = models.CharField(_('name'), max_length=200)
    address_street = models.CharField(_('street'), max_length=200)
    address_street_number = models.PositiveIntegerField(_('street number'))
    address_postal_code = models.CharField(_('postal code'), max_length=20)
    address_country = models.ForeignKey(
        'Country',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='legal_entities',
        verbose_name=_('country')
    )
    address_city = models.ForeignKey(
        'City',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='legal_entities',
        verbose_name=_('city')
    )


    STATE_CHOICES = [
        ('active', _('Active')),
        ('inactive', _('Inactive')),
    ]
    status = models.CharField(_('status'), max_length=100, choices=STATE_CHOICES, default='active')

    email = models.EmailField(_('email'), blank=True, null=True)
    phone_number = models.CharField(_('phone number'), max_length=20, blank=True, null=True)
    type = models.CharField(
        _('type'),
        max_length=20,
        choices=TYPE_CHOICES,
        default='individual'
    )
    # Tax Identification Number - only required for companies
    tax_identification_number = models.CharField(
        _('tax identification number'),
        max_length=50,
        blank=True,
        null=True
    )
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='business_legal_entities',
        null=True,
        blank=True,
        verbose_name=_('business')
    )
    date_created = models.DateTimeField(_('date created'), auto_now_add=True)
    
    class Meta:
        ordering = ['name']
        unique_together = ['business', 'internal_id']
        verbose_name = _('Legal Entity')
        verbose_name_plural = _('Legal Entities')

    def save(self, *args, **kwargs):
        # Auto-generate internal_id if not provided (read and written together, see save_with_next_number)
        if not self.internal_id and self.business_id:
            save_with_next_number(self, super().save, *args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


################################################################
# Dynamic Choice Models
# These replace hardcoded CHOICE tuples for user-customizable options
################################################################

class PaymentMethod(models.Model):
    """User-defined payment methods for buy/sale transactions"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='payment_methods',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    applies_to_buy = models.BooleanField(_('applies to buy'), default=True)
    applies_to_sale = models.BooleanField(_('applies to sale'), default=True)
    applies_to_transactions = models.BooleanField(_('applies to transactions'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Payment Method')
        verbose_name_plural = _('Payment Methods')

    def __str__(self):
        return self.name


class VehicleType(models.Model):
    """User-defined vehicle types (PKW, Motorrad, etc.)"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='vehicle_types',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=50, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Vehicle Type')
        verbose_name_plural = _('Vehicle Types')

    def __str__(self):
        return self.name


class BodyType(models.Model):
    """User-defined body types (Compact, Luxury, Sports, etc.)"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='body_types',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=50, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)
    vehicle_classes = models.JSONField(_('vehicle classes'), default=list, blank=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Body Type')
        verbose_name_plural = _('Body Types')

    def __str__(self):
        return self.name


class Make(models.Model):
    """User-defined vehicle makes (BMW, Toyota, etc.)"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='makes',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=50, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)
    vehicle_classes = models.JSONField(_('vehicle classes'), default=list, blank=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Make')
        verbose_name_plural = _('Makes')
        db_table = 'manager_manufacturer'  # Keep old table name for migration

    def __str__(self):
        return self.name


class VehicleModel(models.Model):
    """User-defined vehicle models linked to a specific make"""
    name = models.CharField(_('name'), max_length=100)
    make = models.ForeignKey(
        'Make',
        on_delete=models.CASCADE,
        related_name='models',
        verbose_name=_('make'),
        db_column='manufacturer_id'  # Keep old column name for migration
    )
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='vehicle_models',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=100, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)
    vehicle_classes = models.JSONField(_('vehicle classes'), default=list, blank=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'make', 'business']
        verbose_name = _('Vehicle Model')
        verbose_name_plural = _('Vehicle Models')
        db_table = 'manager_manufacturermodel'  # Keep old table name for migration

    def __str__(self):
        return f"{self.make.name} {self.name}"


class Color(models.Model):
    """User-defined vehicle colors"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='colors',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=50, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Color')
        verbose_name_plural = _('Colors')

    def __str__(self):
        return self.name


class FuelType(models.Model):
    """User-defined fuel types (Gasoline, Diesel, Electric, etc.)"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='fuel_types',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=50, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)
    vehicle_classes = models.JSONField(_('supported vehicle classes'), default=list, blank=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Fuel Type')
        verbose_name_plural = _('Fuel Types')

    def __str__(self):
        return self.name


class DamageType(models.Model):
    """User-defined damage types (Accident, Undamaged, etc.)"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='damage_types',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Damage Type')
        verbose_name_plural = _('Damage Types')

    def __str__(self):
        return self.name


class DoorsChoice(models.Model):
    """User-defined door count options"""
    name = models.CharField(_('name'), max_length=50)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='doors_choices',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    mobile_de_mapping = models.CharField(_('mobile.de mapping'), max_length=50, blank=True, null=True)
    is_protected = models.BooleanField(_('is protected'), default=False)
    vehicle_classes = models.JSONField(_('supported vehicle classes'), default=list, blank=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Door Option')
        verbose_name_plural = _('Door Options')

    def __str__(self):
        return self.name


class TaxPercentage(models.Model):
    """User-defined tax percentage options (e.g., No Tax, 16%, 19%)"""
    name = models.CharField(_('name'), max_length=100)  # e.g., "No Tax", "16% VAT", "19% VAT"
    percentage = models.DecimalField(
        _('percentage'),
        max_digits=5,
        decimal_places=2,
        default=0,
        help_text=_('Tax percentage value (e.g., 16.00 for 16%)')
    )
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='tax_percentages',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)
    is_no_tax = models.BooleanField(
        _('is no tax'),
        default=False,
        help_text=_('Check this for the "No Tax" option to enable special handling')
    )

    class Meta:
        ordering = ['percentage', 'name']
        unique_together = ['name', 'business']
        verbose_name = _('Tax Percentage')
        verbose_name_plural = _('Tax Percentages')

    def __str__(self):
        if self.is_no_tax:
            return self.name
        return f"{self.name} ({self.percentage}%)"


class Category(models.Model):
    """User-defined transaction categories"""
    name = models.CharField(_('name'), max_length=100)
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='categories',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'business']
        verbose_name = _('Category')
        verbose_name_plural = _('Categories')

    def __str__(self):
        return self.name


class Subcategory(models.Model):
    """User-defined subcategories linked to a specific category"""
    name = models.CharField(_('name'), max_length=100)
    category = models.ForeignKey(
        'Category',
        on_delete=models.CASCADE,
        related_name='subcategories',
        verbose_name=_('category')
    )
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='subcategories',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['name', 'category', 'business']
        verbose_name = _('Subcategory')
        verbose_name_plural = _('Subcategories')

    def __str__(self):
        return self.name


class Currency(models.Model):
    """User-defined currencies for transactions"""
    name = models.CharField(_('name'), max_length=100)  # e.g., "US Dollar"
    code = models.CharField(_('code'), max_length=10)   # e.g., "USD"
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='currencies',
        verbose_name=_('business')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['name']
        unique_together = ['code', 'business']
        verbose_name = _('Currency')
        verbose_name_plural = _('Currencies')

    def __str__(self):
        return f"{self.name} ({self.code})"


class KeyNumber(models.Model):
    """Tracks physical key numbers that can be assigned to vehicles."""
    number = models.PositiveIntegerField(_('key number'))
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='key_numbers',
        verbose_name=_('business')
    )
    vehicle = models.OneToOneField(
        'Vehicle',
        on_delete=models.SET_NULL,
        related_name='key_number',
        null=True,
        blank=True,
        verbose_name=_('vehicle')
    )
    is_active = models.BooleanField(_('is active'), default=True)

    class Meta:
        ordering = ['number']
        unique_together = ['number', 'business']
        verbose_name = _('Key Number')
        verbose_name_plural = _('Key Numbers')

    def __str__(self):
        return str(self.number)


class Vehicle(models.Model):
    ### weel drice of car
    ### benzin liters, voltagem,
    ###  hose power
    ### torque (neuton)
    ### transmission (automatic or manual)

    # @ business related @#

    STATUS_CHOICES = [
        ('purchased', _('Purchased')),
        ('ready_for_sale', _('Ready for Sale')),
        ('reserved', _('Reserved')),
        ('sold', _('Sold')),
        ('inactive', _('Inactive')),
    ]

    # ('processing', 'Processing'),
    # ('paused', 'Paused'),
    # ('auction', 'Auction'),
    # ('24h', '24h'),


    # Store when vehicle was created
    date_created = models.DateTimeField(auto_now_add=True, blank=True, null=True)

    #_
    @property
    def active_for(self):
        """Calculate days since vehicle was bought (stops counting when sold)"""
        if self.buy_date:
            # If vehicle has been sold, calculate days from buy to sale date
            if self.sale_date:
                return (self.sale_date - self.buy_date).days
            # If not sold yet, calculate days from buy date to today
            else:
                return (timezone.localdate() - self.buy_date).days
        return 0

    @property
    def sale_price_after_tax(self):
        """Calculate days since vehicle was bought (stops counting when sold)"""
        # 26 Nov 2026 (user agreed): prices are typed WITH VAT, so the price after tax is the typed price.
        # Before, VAT was added on top (14.280 became 16.993,20).
        return self.sale_price if self.sale_price else None

    @property
    def buy_price_after_tax(self):
        """Calculate buy price including tax from the buy_tax FK"""
        # 26 Nov 2026: the typed buy price already includes VAT (see sale_price_after_tax)
        return self.buy_price if self.buy_price else None

    @staticmethod
    def _vat_inside_gross(gross, tax):
        """VAT contained in a gross price: gross - gross / (1 + rate), rounded to cents. 0 without a rate."""
        if not gross or not tax or getattr(tax, 'is_no_tax', False) or not tax.percentage:
            return Decimal('0.00')
        gross = Decimal(str(gross))
        net = (gross / (1 + Decimal(str(tax.percentage)) / 100)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return gross - net



    #__
    status = models.CharField(
        _('status'),
        max_length=20,
        choices=STATUS_CHOICES,
        blank=True, null=True
    )

    description = models.TextField(_('description'), blank=True, null=True)

    # Internal comments field for business use
    internal_comments = models.TextField(_('internal comments'), blank=True, null=True)


    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='business_vehicles',
        blank=True, null=True,
        verbose_name=_('business')
    )

    #__
    # 27 Nov 2026: PROTECT, so deleting a branch (e.g. in the Django admin) can no longer delete its cars
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name='branch_vehicles',
        blank=True, null=True,
        verbose_name=_('branch')
    )

    ###### Custom internal ID - unique per business
    #__
    internal_id = models.PositiveIntegerField(_('internal id'), blank=True, null=True)

    #@ official details @#

    # Chassis Number (VIN) - 17 characters, excludes I, O, Q
    #__
    chassis_number = models.CharField(
        _('chassis number (VIN)'),
        max_length=17,
        #todo
        # unique=True,   maybe should only beu nique to internal id because what if tihs car landed inthe future on a buisnes tah also have m applicaton? then it will keep saying already exist for that busienss
        blank=True,
        null=True,
        validators=[
            RegexValidator(
                regex=r'^[A-HJ-NPR-Z0-9]{17}$',
                message=_('Enter a valid 17-character VIN (excluding I, O, and Q).')
            )
        ]
    )

    # Motor Vehicle Registration Number (Kraftfahrzeugbriefnummer)
    #__
    motor_vehicle_registration_number = models.CharField(
        _('motor vehicle registration number'),
        max_length=15,
        # unique=True,
        blank=True,
        null=True,
        # validators=[
        #     RegexValidator(
        #         regex=r'^[A-Z0-9\-\s]{5,15}$',
        #         message='Enter a valid German vehicle registration number (5-15 characters, letters, numbers, hyphens, spaces).'
        #     )
        # ]
    )

    # # Official License Plate Type (Amtliches Kennzeichen Categories)
    # LICENSE_PLATE_TYPE_CHOICES = [
    #     # Standard German License Plates
    #     ('standard', 'Standard License Plate'),
    #     ('personalized', 'Personalized License Plate (Wunschkennzeichen)'),
    #     ('seasonal', 'Seasonal License Plate (Saisonkennzeichen)'),
    #     ('red', 'Red License Plate (Rote Kennzeichen) - Trade/Test'),
    #     ('green', 'Green License Plate (Grüne Kennzeichen) - Agricultural'),
    #     ('yellow', 'Yellow License Plate (Gelbe Kennzeichen) - Military'),
    #     ('diplomatic', 'Diplomatic License Plate'),
    #     ('export', 'Export License Plate'),
    #     ('temporary', 'Temporary License Plate (Kurzzeitkennzeichen)'),
    #     ('classic', 'Classic Car License Plate (H-Kennzeichen)'),
    #     ('electric', 'Electric Vehicle License Plate (E-Kennzeichen)'),
    #     ('disabled', 'Disabled Person License Plate'),
    #     ('taxi', 'Taxi License Plate'),
    #     ('police', 'Police License Plate'),
    #     ('ambulance', 'Emergency Vehicle License Plate'),
    #     ('fire_department', 'Fire Department License Plate'),
    #     ('government', 'Government Vehicle License Plate'),
    #     ('municipal', 'Municipal Vehicle License Plate'),
    #
    #     # EU/International License Plates
    #     ('eu_standard', 'EU Standard License Plate'),
    #     ('international', 'International License Plate'),
    #     ('transit', 'Transit License Plate'),
    #     ('foreign', 'Foreign License Plate'),
    #     ('other', 'Other License Plate Type'),
    # ]
    #
    #
    # # License Plate Type
    # license_plate_type = models.CharField(
    #     max_length=20,
    #     choices=LICENSE_PLATE_TYPE_CHOICES,
    #     blank=True,
    #     null=True,
    #     help_text="Type of official license plate (Amtliches Kennzeichen)"
    # )

    #__
    # Official License Plate Number (Amtliches Kennzeichen)
    official_license_plate = models.CharField(
        _('official license plate'),
        max_length=15,
        # unique=True,
        blank=True,
        null=True,
        # validators=[
        #     RegexValidator(
        #         regex=r'^[A-Z]{1,3}-[A-Z]{1,2}\d{1,4}$',
        #         message='Enter a valid German license plate (e.g., B-AB 1234).'
        #     )
        # ],
        # help_text="Official License Plate Number (Amtliches Kennzeichen) - Format: District-Letters Numbers (e.g., B-AB 1234)"
    )




    #@ usage details @#
    # accident_vehicle = models.BooleanField(_('accident vehicle'), blank=True, null=True)

    # damage_type - now uses ForeignKey to DamageType model
    damage_type = models.ForeignKey(
        'DamageType',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('damage type')
    )

    first_registration_date = models.DateField(_('first registration date'), blank=True, null=True)

    @classmethod
    def get_year_choices(cls):
        """Get year choices for forms"""
        current_year = datetime.now().year
        return reversed([(str(year), str(year)) for year in range(1900, current_year + 3)])

    year_of_construction = models.PositiveIntegerField(_('year of construction'), blank=True, null=True)

    #__
    kilometer = models.PositiveIntegerField(_('kilometer'), blank=True, null=True)
    # @ car official details numbers @ #

    # @ buy details @#
    #__
    buy_price = models.DecimalField(_('buy price'), blank=True, null=True, max_digits=12, decimal_places=2)
    #__
    # buy_price_taxes - now uses ForeignKey to TaxPercentage model
    buy_tax = models.ForeignKey(
        'TaxPercentage',
        on_delete=models.SET_NULL,
        related_name='buy_vehicles',
        null=True,
        blank=True,
        verbose_name=_('buy tax')
    )
    buy_date = models.DateField(_('buy date'), blank=True, null=True)
    buy_delivery_collection_date = models.DateField(_('buy delivery/collection date'), blank=True, null=True)

    # buy_payment_method - now uses ForeignKey to PaymentMethod model
    buy_payment_method = models.ForeignKey(
        'PaymentMethod',
        on_delete=models.SET_NULL,
        related_name='buy_vehicles',
        null=True,
        blank=True,
        verbose_name=_('buy payment method')
    )
    seller = models.ForeignKey(
        LegalEntity,
        on_delete=models.SET_NULL,
        related_name='seller_vehicles',
        null=True,
        blank=True,
        verbose_name=_('seller')
    )
    buyer = models.ForeignKey(
        LegalEntity,
        on_delete=models.SET_NULL,
        related_name='buyer_vehicles',
        null=True,
        blank=True,
        verbose_name=_('buyer')
    )

    # @ sale details @#
    #__
    sale_price = models.DecimalField(_('sale price'), blank=True, null=True, max_digits=12, decimal_places=2)
    #__
    # sale_price_taxes - now uses ForeignKey to TaxPercentage model
    sale_tax = models.ForeignKey(
        'TaxPercentage',
        on_delete=models.SET_NULL,
        related_name='sale_vehicles',
        null=True,
        blank=True,
        verbose_name=_('sale tax')
    )


    sale_date = models.DateField(_('sale date'), blank=True, null=True)
    sale_delivery_collection_date = models.DateField(_('sale delivery/collection date'), blank=True, null=True)


    # sale_payment_method - now uses ForeignKey to PaymentMethod model
    sale_payment_method = models.ForeignKey(
        'PaymentMethod',
        on_delete=models.SET_NULL,
        related_name='sale_vehicles',
        null=True,
        blank=True,
        verbose_name=_('sale payment method')
    )
    sale_invoice_number = models.CharField(_('sale invoice number'), max_length=50, blank=True, null=True)


    # Sale Invoice Number (Rechnungsnummer) - Auto-generated
    sale_invoice_number = models.CharField(
        _('sale invoice number'),
        max_length=30,
        # unique=True,   ## maybe this shoudl be unique to internal id not id idk becaue what if two businesses ahd the same rechnung? i need to remember hwo rechnungs are made to decide
        blank=True,
        null=True,
    )


    # @ general details @#

    # vehicle_type - now uses ForeignKey to VehicleType model
    vehicle_type = models.ForeignKey(
        'VehicleType',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('vehicle type')
    )


    # body_type - now uses ForeignKey to BodyType model
    body_type = models.ForeignKey(
        'BodyType',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('body type')
    )



    # make - ForeignKey to Make model (renamed from manufacturer)
    make = models.ForeignKey(
        'Make',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('make'),
        db_column='manufacturer_id'  # Keep old column name for migration
    )

    # model - ForeignKey to VehicleModel (new FK, replaces manufacturer_model CharField)
    model = models.ForeignKey(
        'VehicleModel',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('model')
    )

    # Legacy field - kept for data migration, will be removed later
    manufacturer_model = models.CharField(
        _('manufacturer model (legacy)'),
        max_length=100,
        blank=True, null=True
    )

    # color - now uses ForeignKey to Color model
    color = models.ForeignKey(
        'Color',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('color')
    )

    # doors - now uses ForeignKey to DoorsChoice model
    doors = models.ForeignKey(
        'DoorsChoice',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('doors')
    )

    # fuel_type - now uses ForeignKey to FuelType model
    fuel_type = models.ForeignKey(
        'FuelType',
        on_delete=models.SET_NULL,
        related_name='vehicles',
        null=True,
        blank=True,
        verbose_name=_('fuel type')
    )
    #__
    power_kw = models.PositiveIntegerField(_('power (kW)'), blank=True, null=True)

    image = models.ImageField(
        _('image'),
        upload_to='images/vehicles/',
        blank=True, null=True
    )

    # =========================================================================
    # mobile.de Marketplace Attributes & Status
    # =========================================================================
    transmission = models.CharField(
        _('transmission'),
        max_length=30,
        choices=[('MANUAL_GEAR', _('Manual')), ('AUTOMATIC_GEAR', _('Automatic'))],
        blank=True, null=True
    )
    condition = models.CharField(
        _('condition'),
        max_length=20,
        choices=[('USED', _('Used')), ('NEW', _('New'))],
        default='USED'
    )
    hu_date = models.CharField(_('HU / TÜV (YYYY-MM)'), max_length=7, blank=True, null=True)
    features = models.JSONField(_('equipment features'), default=list, blank=True)

    # EnVKV / Emissions
    emission_class = models.CharField(_('emission class'), max_length=20, default='EURO6', blank=True, null=True)
    emission_badge = models.CharField(_('emission badge'), max_length=20, default='GREEN', blank=True, null=True)
    fuel_consumption_combined = models.DecimalField(
        _('fuel consumption combined (l/100km)'),
        max_digits=5, decimal_places=2, blank=True, null=True
    )
    co2_emission_combined = models.PositiveIntegerField(_('CO2 emissions combined (g/km)'), blank=True, null=True)
    efficiency_class = models.CharField(_('efficiency class'), max_length=5, blank=True, null=True)

    # Listing Metadata & Remote State
    mobile_de_ad_id = models.CharField(_('mobile.de Ad ID'), max_length=50, blank=True, null=True, db_index=True)
    mobile_de_status = models.CharField(
        _('mobile.de status'),
        max_length=20,
        choices=[
            ('not_listed', _('Not Listed')),
            ('syncing', _('Syncing')),
            ('active', _('Active (Live)')),
            ('paused', _('Paused')),
            ('error', _('Sync Error')),
        ],
        default='not_listed',
        db_index=True
    )
    mobile_de_url = models.URLField(_('mobile.de public URL'), max_length=500, blank=True, null=True)
    mobile_de_last_synced_at = models.DateTimeField(_('last synced at'), blank=True, null=True)
    mobile_de_last_error = models.TextField(_('last error message'), blank=True, null=True)
    mobile_de_description = models.TextField(_('mobile.de public description'), blank=True, null=True)

    # Live Analytics Cache
    mobile_de_detail_views = models.PositiveIntegerField(_('detail views'), default=0)
    mobile_de_search_hits = models.PositiveIntegerField(_('search hits'), default=0)
    mobile_de_parkings = models.PositiveIntegerField(_('parkings / bookmarks'), default=0)
    mobile_de_leads_count = models.PositiveIntegerField(_('leads / inquiries'), default=0)
    mobile_de_price_rating = models.CharField(_('price rating'), max_length=50, blank=True, null=True)
    mobile_de_stats_updated_at = models.DateTimeField(blank=True, null=True)

    @property
    def total_revenue(self):
        result = self.vehicle_transactions.filter(
            amount__gt=0
        ).aggregate(
            total=Sum('amount')
        )['total']
        return result or 0

    @property
    def total_expenses(self):
        result = self.vehicle_transactions.filter(
            amount__lt=0
        ).aggregate(
            total=Sum('amount')
        )['total']
        return abs(result or 0)  # Return as positive number

    @property
    def net_profit(self):
        result = self.vehicle_transactions.aggregate(
            total=Sum('amount')
        )['total']
        return result or 0

        # New: compute net price (price before tax) when gross is stored and taxes are a percentage

    @property
    def buy_price_net(self):
        if self.buy_price is None:
            return None
        try:
            gross = Decimal(self.buy_price)
            # Get tax percentage from the buy_tax FK, default to 0 if not set or is_no_tax
            tax_percent = Decimal('0')
            if self.buy_tax and not self.buy_tax.is_no_tax:
                tax_percent = Decimal(self.buy_tax.percentage or 0)
            if tax_percent == Decimal('0'):
                return gross.quantize(Decimal('0.01'))
            tax_rate = tax_percent / Decimal('100')
            net = gross / (Decimal('1') + tax_rate)
            return net.quantize(Decimal('0.01'))
        except (InvalidOperation, ZeroDivisionError):
            return None

    @property
    def buy_has_no_vat(self):
        """True when the buy price holds no VAT the dealer gets back (no rate, a no-tax rate, or 0 %)."""
        return not self.buy_tax or self.buy_tax.is_no_tax or not self.buy_tax.percentage

    @property
    def sale_price_net(self):
        if self.sale_price is None:
            return None
        try:
            gross = Decimal(self.sale_price)
            # Get tax percentage from the sale_tax FK, default to 0 if not set or is_no_tax
            tax_percent = Decimal('0')
            if self.sale_tax and not self.sale_tax.is_no_tax:
                tax_percent = Decimal(self.sale_tax.percentage or 0)
            if tax_percent == Decimal('0'):
                return gross.quantize(Decimal('0.01'))
            tax_rate = tax_percent / Decimal('100')
            # 26 Nov 2026 (user agreed): bought without VAT, sold with VAT -> VAT only on the margin.
            # Example: buy 3.000, sell 4.000 at 19 % -> VAT 1.000 - 1.000/1,19 = 159,66, net sale 3.840,34,
            # profit 840,34 (before, VAT came off the whole 4.000: net sale 3.361,34, profit 361,34).
            # No VAT on a loss. A car bought with VAT keeps the full split (it gets the buy VAT back).
            if self.buy_price is not None and self.buy_has_no_vat:
                margin = gross - Decimal(self.buy_price)
                vat = Decimal('0')
                if margin > 0:
                    vat = margin - (margin / (Decimal('1') + tax_rate)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                return (gross - vat).quantize(Decimal('0.01'))
            net = gross / (Decimal('1') + tax_rate)
            return net.quantize(Decimal('0.01'))
        except (InvalidOperation, ZeroDivisionError):
            return None

    def get_financial_summary(self):
        """Get all financial data in one query for efficiency"""
        from django.db.models import Sum, Case, When, FloatField

        summary = self.vehicle_transactions.aggregate(
            revenue=Sum(
                Case(
                    When(amount__gt=0, then='amount'),
                    default=0,
                    output_field=FloatField()
                )
            ),
            expenses=Sum(
                Case(
                    When(amount__lt=0, then='amount'),
                    default=0,
                    output_field=FloatField()
                )
            )
        )

        revenue = summary['revenue'] or 0
        expenses = abs(summary['expenses'] or 0)  # Convert to positive
        net = revenue - expenses

        return {
            'revenue': revenue,
            'expenses': expenses,
            'net_profit': net
        }


    # =========================================================================
    # Legacy compatibility methods for PDF generation
    # These methods replicate the old get_*_display() behavior for FK fields
    # that were previously CharField choices. Legacy PDF views call these.
    # =========================================================================

    def get_manufacturer_display(self):
        """Legacy compat: was choices CharField, now FK to Make."""
        return self.make.name if self.make else ""

    def get_vehicle_type_display(self):
        """Legacy compat: was choices CharField, now FK to VehicleType."""
        return self.vehicle_type.name if self.vehicle_type else ""

    def get_body_type_display(self):
        """Legacy compat: was choices CharField, now FK to BodyType."""
        return self.body_type.name if self.body_type else ""

    def get_color_display(self):
        """Legacy compat: was choices CharField, now FK to Color."""
        return self.color.name if self.color else ""

    def get_fuel_type_display(self):
        """Legacy compat: was choices CharField, now FK to FuelType."""
        return self.fuel_type.name if self.fuel_type else ""

    def get_buy_payment_method_display(self):
        """Legacy compat: was choices CharField, now FK to PaymentMethod."""
        return self.buy_payment_method.name if self.buy_payment_method else ""

    def get_sale_payment_method_display(self):
        """Legacy compat: was choices CharField, now FK to PaymentMethod."""
        return self.sale_payment_method.name if self.sale_payment_method else ""

    def get_damage_type_display(self):
        """Legacy compat: was choices CharField, now FK to DamageType."""
        return self.damage_type.name if self.damage_type else ""

    @property
    def buy_price_taxes(self):
        """Legacy compat: computed buy tax amount from FK relationship."""
        # 26 Nov 2026: the VAT inside the typed (gross) buy price, not added on top
        return self._vat_inside_gross(self.buy_price, self.buy_tax)

    @property
    def sale_price_taxes(self):
        """Legacy compat: computed sale tax amount from FK relationship."""
        # 26 Nov 2026: the VAT inside the typed (gross) sale price, not added on top. Same rule as
        # sale_price_net, so a car bought without VAT only owes VAT on the margin
        net = self.sale_price_net
        if not self.sale_price or net is None:
            return Decimal('0.00')
        return Decimal(str(self.sale_price)) - net

    # Also provide 'manufacturer' as an alias for legacy code that accesses vehicle.manufacturer directly
    @property
    def manufacturer(self):
        """Legacy compat: old code uses vehicle.manufacturer, now it's vehicle.make."""
        return self.make.name if self.make else ""

    @property
    def make_name(self):
        """Returns the vehicle make name from FK."""
        return self.make.name if self.make else ""

    @property
    def model_name(self):
        """Returns the vehicle model name from FK or fallback to legacy manufacturer_model."""
        return self.model.name if self.model else (self.manufacturer_model or "")

    def get_model_display(self):
        """Legacy compat: was choices CharField, now FK to VehicleModel."""
        return self.model.name if self.model else (self.manufacturer_model or "")

    class Meta:
        ###### Ensure internal_id is unique per business
        unique_together = ['business', 'internal_id']
        ordering = ['business', 'internal_id']

    @staticmethod
    def next_sale_invoice_number(business) -> str:
        """Reserve the next invoice number "Rng-NNNN" for this business.

        Takes the higher of the stored counter and the highest "Rng-" number on any car, adds 1 and
        stores it, so numbers stay unique even after a car is deleted or a number was typed by hand.
        """
        import re
        from django.db import transaction as db_transaction

        with db_transaction.atomic():
            counter, _ = SaleInvoiceCounter.objects.select_for_update().get_or_create(business=business)
            highest = counter.last_number
            for number in Vehicle.objects.filter(
                business=business, sale_invoice_number__istartswith='Rng-'
            ).values_list('sale_invoice_number', flat=True):
                match = re.fullmatch(r'Rng-(\d+)', (number or '').strip(), flags=re.IGNORECASE)
                if match:
                    highest = max(highest, int(match.group(1)))
            next_number = highest + 1
            counter.last_number = next_number
            counter.save(update_fields=['last_number'])
        return f"Rng-{next_number:04d}"

    def save(self, *args, **kwargs):
        # Auto-generate internal_id if not provided
        # The number itself is given at the end, in save_with_next_number (ALL vehicles count, also inactive)
        new_number_needed = not self.internal_id and bool(self.business_id)

        # Auto-generate invoice number if not provided
        # 27 Nov 2026 (user decided): a car gets its number as soon as it is created (was: on its
        # second save). Older cars without a number get one on their next save.
        if not self.sale_invoice_number and self.business_id:
            # Next = highest number ever given out + 1, so a number is never repeated
            # (was "count + 1", which repeated a number after a car was deleted)
            self.sale_invoice_number = Vehicle.next_sale_invoice_number(self.business)

        # Keep legacy manufacturer_model in sync with model FK
        if self.model and not self.manufacturer_model:
            self.manufacturer_model = self.model.name

        # Auto-release key if vehicle is sold or inactive
        if self.pk and self.status in ['sold', 'inactive']:
            from manager.models import KeyNumber
            KeyNumber.objects.filter(vehicle=self).update(vehicle=None)

        # Auto-delist from mobile.de if vehicle is sold or inactive
        if self.pk and self.status in ['sold', 'inactive'] and self.mobile_de_ad_id:
            try:
                from manager.services.mobile_de_service import get_mobile_de_service
                service = get_mobile_de_service(self.business)
                if service:
                    service.delist_vehicle(self)
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning(f"Failed to auto-delist vehicle {self.id} on mobile.de: {e}")

        if new_number_needed:
            save_with_next_number(self, super().save, *args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        make_name = self.make.name if self.make else ""
        model_name = self.model.name if self.model else (self.manufacturer_model or "")
        body_name = self.body_type.name if self.body_type else ""
        parts = [p for p in (make_name, model_name, body_name) if p]
        return " ".join(parts) or f"Vehicle #{self.internal_id}"

class VehicleListingImage(models.Model):
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name='listing_images',
        verbose_name=_('vehicle')
    )
    image = models.ImageField(_('image'), upload_to='images/vehicles/listing_gallery/')
    order = models.PositiveIntegerField(_('order'), default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = _('vehicle listing image')
        verbose_name_plural = _('vehicle listing images')

    def __str__(self):
        return f"Image #{self.order} for vehicle #{self.vehicle.internal_id or self.vehicle.id}"

class Transaction(models.Model):

    #################

    STATUS_CHOICES = [
        ('confirmed', _('Confirmed')),
        ('review_required', _('Review required')),
        ('inactive', _('Inactive')),
    ]

    status = models.CharField(
        _('status'),
        max_length=20,
        choices=STATUS_CHOICES,
        blank=True, null=True
    )

    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name='vehicle_transactions',
        blank=True, null=True,
        verbose_name=_('Vehicle')

    )

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='business_transactions',
        blank=True, null=True,
        verbose_name=_('business')
    )

    #################

    internal_id = models.PositiveIntegerField(_('internal id'), blank=True, null=True)

    #####################
    METHOD_CHOICES = [
        ('cash', _('Cash')),
        ('volksbank', _('Volksbank')),
        ('sparkasse', _('Sparkasse')),
        ('other', _('Other')),
    ]

    method = models.CharField(_('method'), max_length=20, choices=METHOD_CHOICES, blank=True, null=True)
    
    # FK replacement for method (using PaymentMethod model)
    payment_method = models.ForeignKey(
        'PaymentMethod',
        on_delete=models.SET_NULL,
        related_name='transactions',
        null=True,
        blank=True,
        verbose_name=_('payment method')
    )

    #####################

    # Buchungsdatum   /   Wertstellungsdatum
    date = models.DateField(_('date'), blank=True, null=True)
    # Buchungstext
    description = models.TextField(_('information'), blank=True, null=True)
    # Betrag
    amount = models.DecimalField(_('amount'), blank=True, null=True, max_digits=12, decimal_places=2)

    CURRENCY_CHOICES = [
        ('Afghani', 'AFN'),
        ('Euro', 'EUR'),
        ('Lek', 'ALL'),
        ('Algerian Dinar', 'DZD'),
        ('US Dollar', 'USD'),
        ('Kwanza', 'AOA'),
        ('East Caribbean Dollar', 'XCD'),
        ('Arab Accounting Dinar', 'XAD'),
        ('Argentine Peso', 'ARS'),
        ('Armenian Dram', 'AMD'),
        ('Aruban Florin', 'AWG'),
        ('Australian Dollar', 'AUD'),
        ('Azerbaijan Manat', 'AZN'),
        ('Bahamian Dollar', 'BSD'),
        ('Bahraini Dinar', 'BHD'),
        ('Taka', 'BDT'),
        ('Barbados Dollar', 'BBD'),
        ('Belarusian Ruble', 'BYN'),
        ('Belize Dollar', 'BZD'),
        ('CFA Franc BCEAO', 'XOF'),
        ('Bermudian Dollar', 'BMD'),
        ('Indian Rupee', 'INR'),
        ('Ngultrum', 'BTN'),
        ('Boliviano', 'BOB'),
        ('Mvdol', 'BOV'),
        ('Convertible Mark', 'BAM'),
        ('Pula', 'BWP'),
        ('Norwegian Krone', 'NOK'),
        ('Brazilian Real', 'BRL'),
        ('Brunei Dollar', 'BND'),
        ('Bulgarian Lev', 'BGN'),
        ('Burundi Franc', 'BIF'),
        ('Cabo Verde Escudo', 'CVE'),
        ('Riel', 'KHR'),
        ('CFA Franc BEAC', 'XAF'),
        ('Canadian Dollar', 'CAD'),
        ('Cayman Islands Dollar', 'KYD'),
        ('Chilean Peso', 'CLP'),
        ('Unidad de Fomento', 'CLF'),
        ('Yuan Renminbi', 'CNY'),
        ('Colombian Peso', 'COP'),
        ('Unidad de Valor Real', 'COU'),
        ('Comorian Franc', 'KMF'),
        ('Congolese Franc', 'CDF'),
        ('New Zealand Dollar', 'NZD'),
        ('Costa Rican Colon', 'CRC'),
        ('Cuban Peso', 'CUP'),
        ('Caribbean Guilder', 'XCG'),
        ('Czech Koruna', 'CZK'),
        ('Danish Krone', 'DKK'),
        ('Djibouti Franc', 'DJF'),
        ('Dominican Peso', 'DOP'),
        ('Egyptian Pound', 'EGP'),
        ('El Salvador Colon', 'SVC'),
        ('Nakfa', 'ERN'),
        ('Lilangeni', 'SZL'),
        ('Ethiopian Birr', 'ETB'),
        ('Falkland Islands Pound', 'FKP'),
        ('Fiji Dollar', 'FJD'),
        ('CFP Franc', 'XPF'),
        ('Dalasi', 'GMD'),
        ('Lari', 'GEL'),
        ('Ghana Cedi', 'GHS'),
        ('Gibraltar Pound', 'GIP'),
        ('Quetzal', 'GTQ'),
        ('Pound Sterling', 'GBP'),
        ('Guinean Franc', 'GNF'),
        ('Guyana Dollar', 'GYD'),
        ('Gourde', 'HTG'),
        ('Lempira', 'HNL'),
        ('Hong Kong Dollar', 'HKD'),
        ('Forint', 'HUF'),
        ('Iceland Krona', 'ISK'),
        ('Rupiah', 'IDR'),
        ('SDR (Special Drawing Right)', 'XDR'),
        ('Iranian Rial', 'IRR'),
        ('Iraqi Dinar', 'IQD'),
        ('New Israeli Sheqel', 'ILS'),
        ('Jamaican Dollar', 'JMD'),
        ('Yen', 'JPY'),
        ('Jordanian Dinar', 'JOD'),
        ('Tenge', 'KZT'),
        ('Kenyan Shilling', 'KES'),
        ('North Korean Won', 'KPW'),
        ('Won', 'KRW'),
        ('Kuwaiti Dinar', 'KWD'),
        ('Som', 'KGS'),
        ('Lao Kip', 'LAK'),
        ('Lebanese Pound', 'LBP'),
        ('Loti', 'LSL'),
        ('Rand', 'ZAR'),
        ('Liberian Dollar', 'LRD'),
        ('Libyan Dinar', 'LYD'),
        ('Swiss Franc', 'CHF'),
        ('Pataca', 'MOP'),
        ('Malagasy Ariary', 'MGA'),
        ('Malawi Kwacha', 'MWK'),
        ('Malaysian Ringgit', 'MYR'),
        ('Rufiyaa', 'MVR'),
        ('Ouguiya', 'MRU'),
        ('Mauritius Rupee', 'MUR'),
        ('ADB Unit of Account', 'XUA'),
        ('Mexican Peso', 'MXN'),
        ('Mexican Unidad de Inversion (UDI)', 'MXV'),
        ('Moldovan Leu', 'MDL'),
        ('Tugrik', 'MNT'),
        ('Moroccan Dirham', 'MAD'),
        ('Mozambique Metical', 'MZN'),
        ('Kyat', 'MMK'),
        ('Namibia Dollar', 'NAD'),
        ('Nepalese Rupee', 'NPR'),
        ('Cordoba Oro', 'NIO'),
        ('Naira', 'NGN'),
        ('Denar', 'MKD'),
        ('Rial Omani', 'OMR'),
        ('Pakistan Rupee', 'PKR'),
        ('Balboa', 'PAB'),
        ('Kina', 'PGK'),
        ('Guarani', 'PYG'),
        ('Sol', 'PEN'),
        ('Philippine Peso', 'PHP'),
        ('Zloty', 'PLN'),
        ('Qatari Rial', 'QAR'),
        ('Romanian Leu', 'RON'),
        ('Russian Ruble', 'RUB'),
        ('Rwanda Franc', 'RWF'),
        ('Saint Helena Pound', 'SHP'),
        ('Tala', 'WST'),
        ('Dobra', 'STN'),
        ('Saudi Riyal', 'SAR'),
        ('Serbian Dinar', 'RSD'),
        ('Seychelles Rupee', 'SCR'),
        ('Leone', 'SLE'),
        ('Singapore Dollar', 'SGD'),
        ('Sucre', 'XSU'),
        ('Solomon Islands Dollar', 'SBD'),
        ('Somali Shilling', 'SOS'),
        ('South Sudanese Pound', 'SSP'),
        ('Sri Lanka Rupee', 'LKR'),
        ('Sudanese Pound', 'SDG'),
        ('Surinam Dollar', 'SRD'),
        ('Swedish Krona', 'SEK'),
        ('WIR Euro', 'CHE'),
        ('WIR Franc', 'CHW'),
        ('Syrian Pound', 'SYP'),
        ('New Taiwan Dollar', 'TWD'),
        ('Somoni', 'TJS'),
        ('Tanzanian Shilling', 'TZS'),
        ('Baht', 'THB'),
        ('Pa\'anga', 'TOP'),
        ('Trinidad and Tobago Dollar', 'TTD'),
        ('Tunisian Dinar', 'TND'),
        ('Turkish Lira', 'TRY'),
        ('Turkmenistan New Manat', 'TMT'),
        ('Uganda Shilling', 'UGX'),
        ('Hryvnia', 'UAH'),
        ('UAE Dirham', 'AED'),
        ('US Dollar (Next day)', 'USN'),
        ('Peso Uruguayo', 'UYU'),
        ('Uruguay Peso en Unidades Indexadas (UI)', 'UYI'),
        ('Unidad Previsional', 'UYW'),
        ('Uzbekistan Sum', 'UZS'),
        ('Vatu', 'VUV'),
        ('Bolívar Soberano', 'VES'),
        ('Dong', 'VND'),
        ('Yemeni Rial', 'YER'),
        ('Zambian Kwacha', 'ZMW'),
        ('Zimbabwe Gold', 'ZWG'),
        ('Bond Markets Unit European Composite Unit (EURCO)', 'XBA'),
        ('Bond Markets Unit European Monetary Unit (E.M.U.-6)', 'XBB'),
        ('Bond Markets Unit European Unit of Account 9 (E.U.A.-9)', 'XBC'),
        ('Bond Markets Unit European Unit of Account 17 (E.U.A.-17)', 'XBD'),
        ('Codes specifically reserved for testing purposes', 'XTS'),
        ('The codes assigned for transactions where no currency is involved', 'XXX'),
        ('Gold', 'XAU'),
        ('Palladium', 'XPD'),
        ('Platinum', 'XPT'),
        ('Silver', 'XAG'),
    ]

    # currency
    currency = models.CharField(
        _('currency'),
        choices=CURRENCY_CHOICES,
        blank=True, null=True
    )
    
    # FK replacement for currency (using Currency model)
    currency_fk = models.ForeignKey(
        'Currency',
        on_delete=models.SET_NULL,
        related_name='transactions',
        null=True,
        blank=True,
        verbose_name=_('currency')
    )
    
    # Name / (Remitter & Payee)
    from_or_to = models.CharField(_('from/to'), blank=True, null=True)

    #//////////

    #camtTxId
    datetime = models.CharField(_('date time'), blank=True, null=True)

    ################3

    tax = models.DecimalField(_('tax'), blank=True, null=True, max_digits=10, decimal_places=2)

    CATEGORY_CHOICES = [
        ('car_purchase', _('Car Purchase')),
        ('advance_payment', _('Advance Payment')),
        ('legal_costs', _('Legal Costs')),
        ('car_sale', _('Car Sale')),
        ('bank', _('Bank')),
        ('contributions', _('Contributions')),
        ('entertainment', _('Entertainment')),
        ('office', _('Office')),
        ('loan', _('Loan')),
        ('deposit', _('Deposit')),
        ('withdrawal', _('Withdrawal')),
        ('vehicles', _('Vehicles')),
        ('financing', _('Financing')),
        ('court_costs', _('Court Costs')),
        ('price_reduction', _('Price Reduction')),
        ('deposit_bond', _('Deposit Bond')),
        ('wages_salaries', _('Wages Salaries')),
        ('rent_utilities', _('Rent Utilities')),
        ('private_transfer', _('Private Transfer')),
        ('commission', _('Commission')),
        ('invoice', _('Invoice')),
        ('donation', _('Donation')),
        ('tax_consultant', _('Tax Consultant')),
        ('taxes', _('Taxes')),
        ('phone_communication', _('Phone Communication')),
        ('insurance', _('Insurance')),
        ('advertising', _('Advertising')),
        ('other_fees', _('Other Fees')),
        ('unknown', _('Unknown')),
    ]

    category = models.CharField(_('category'), max_length=20, choices=CATEGORY_CHOICES, blank=True, null=True)

    # FK replacement for category (using Category model)
    category_fk = models.ForeignKey(
        'Category',
        on_delete=models.SET_NULL,
        related_name='transactions',
        null=True,
        blank=True,
        verbose_name=_('category')
    )

    subcategory = models.CharField(_('subcategory'), max_length=20, blank=True, null=True)
    
    # FK replacement for subcategory (using Subcategory model)
    subcategory_fk = models.ForeignKey(
        'Subcategory',
        on_delete=models.SET_NULL,
        related_name='transactions',
        null=True,
        blank=True,
        verbose_name=_('subcategory')
    )

    # Internal comments field for business use
    internal_comments = models.TextField(_('internal comments'), blank=True, null=True)

    #################

    @classmethod
    def get_total_revenue(cls, business=None):
        """Get total revenue (positive amounts) for all transactions"""
        queryset = cls.objects.all()
        if business:
            queryset = queryset.filter(business=business)

        result = queryset.filter(
            amount__gt=0
        ).aggregate(
            total=Sum('amount')
        )['total']
        return result or 0

    @classmethod
    def get_total_expenses(cls, business=None):
        """Get total expenses (negative amounts as positive number) for all transactions"""
        queryset = cls.objects.all()
        if business:
            queryset = queryset.filter(business=business)

        result = queryset.filter(
            amount__lt=0
        ).aggregate(
            total=Sum('amount')
        )['total']
        return abs(result) or 0  # Return as positive number

    @classmethod
    def get_net_profit(cls, business=None):
        """Get net profit (sum of all amounts) for all transactions"""
        queryset = cls.objects.all()
        if business:
            queryset = queryset.filter(business=business)

        result = queryset.aggregate(
            total=Sum('amount')
        )['total']
        return result or 0



###################################################333

    @classmethod
    def get_net_total_revenue_from_queryset(cls, queryset):
        """Sum nets for transactions with amount > 0 (returns positive Decimal)."""
        total_net = Decimal('0')
        for t in queryset.filter(amount__gt=0):
            try:
                gross = Decimal(t.amount)
                tax_pct = Decimal(t.tax or 0)
                denom = Decimal('1') + (tax_pct / Decimal('100'))
                net = (gross / denom).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            except (InvalidOperation, ZeroDivisionError):
                net = Decimal('0')
            total_net += net
        return total_net

    @classmethod
    def get_net_total_expenses_from_queryset(cls, queryset):
        """Sum nets for transactions with amount < 0 (returns negative Decimal)."""
        total_net = Decimal('0')
        for t in queryset.filter(amount__lt=0):
            try:
                gross = Decimal(t.amount)
                tax_pct = Decimal(t.tax or 0)
                denom = Decimal('1') + (tax_pct / Decimal('100'))
                net = (gross / denom).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            except (InvalidOperation, ZeroDivisionError):
                net = Decimal('0')
            total_net += net
        return abs(total_net)

    @classmethod
    def get_net_difference_from_queryset(cls, queryset):
        """Net difference = total net revenue (positive) + total net expenses (negative)."""
        revenue_net = cls.get_net_total_revenue_from_queryset(queryset)
        expenses_net = cls.get_net_total_expenses_from_queryset(queryset)
        return revenue_net - expenses_net

    @classmethod
    def get_tax_total_revenue_from_queryset(cls, queryset):
        """Sum tax portions for transactions with amount > 0 (returns positive Decimal)."""
        total_tax = Decimal('0')
        for t in queryset.filter(amount__gt=0):
            try:
                gross = Decimal(t.amount)
                tax_pct = Decimal(t.tax or 0)
                denom = Decimal('1') + (tax_pct / Decimal('100'))
                net = (gross / denom)
                tax_amount = (net * (tax_pct / Decimal('100'))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            except (InvalidOperation, ZeroDivisionError):
                tax_amount = Decimal('0')
            total_tax += abs(tax_amount)
        return total_tax

    @classmethod
    def get_tax_total_expenses_from_queryset(cls, queryset):
        """Sum tax portions for transactions with amount < 0 (returns positive Decimal)."""
        total_tax = Decimal('0')
        for t in queryset.filter(amount__lt=0):
            try:
                gross = Decimal(t.amount)
                tax_pct = Decimal(t.tax or 0)
                denom = Decimal('1') + (tax_pct / Decimal('100'))
                net = (gross / denom)
                # tax portion magnitude = abs(gross - net)
                tax_amount = (gross - net).copy_abs().quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            except (InvalidOperation, ZeroDivisionError):
                tax_amount = Decimal('0')
            total_tax += tax_amount
        return abs(total_tax)

    @classmethod
    def get_tax_difference_from_queryset(cls, queryset):
        """Total tax = revenue tax (positive) + expenses tax (positive)."""
        revenue_tax = cls.get_tax_total_revenue_from_queryset(queryset)
        expenses_tax = cls.get_tax_total_expenses_from_queryset(queryset)
        return revenue_tax + expenses_tax

    @classmethod
    def get_gross_total_revenue_from_queryset(cls, queryset):
        queryset = queryset.exclude(status='inactive')
        result = queryset.filter(amount__gt=0).aggregate(total=Sum('amount'))['total']
        return result if result is not None else 0

    @classmethod
    def get_gross_total_expenses_from_queryset(cls, queryset):
        queryset = queryset.exclude(status='inactive')
        result = queryset.filter(amount__lt=0).aggregate(total=Sum('amount'))['total']
        # Check if result is None before using abs()
        if result is None:
            return 0
        return abs(result)

    @classmethod
    def get_gross_difference_from_queryset(cls, queryset):
        queryset = queryset.exclude(status='inactive')
        result = queryset.aggregate(total=Sum('amount'))['total']
        return result if result is not None else 0



######################################3333



    @classmethod
    def get_net_total_revenue_for_vehicle_queryset(cls, vehicle_queryset):
        """Get total revenue for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_net_total_revenue_from_queryset(queryset)

    @classmethod
    def get_net_total_expenses_for_vehicle_queryset(cls, vehicle_queryset):
        """Get total expenses for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_net_total_expenses_from_queryset(queryset)

    @classmethod
    def get_net_difference_for_vehicle_queryset(cls, vehicle_queryset):
        """Get net profit for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_net_difference_from_queryset(queryset)

    @classmethod
    def get_tax_total_revenue_for_vehicle_queryset(cls, vehicle_queryset):
        """Get total revenue for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_tax_total_revenue_from_queryset(queryset)

    @classmethod
    def get_tax_total_expenses_for_vehicle_queryset(cls, vehicle_queryset):
        """Get total expenses for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_tax_total_expenses_from_queryset(queryset)

    @classmethod
    def get_tax_difference_for_vehicle_queryset(cls, vehicle_queryset):
        """Get net profit for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_tax_difference_from_queryset(queryset)

    @classmethod
    def get_total_revenue_for_vehicle_queryset(cls, vehicle_queryset):
        """Get total revenue for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_gross_total_revenue_from_queryset(queryset)

    @classmethod
    def get_total_expenses_for_vehicle_queryset(cls, vehicle_queryset):
        """Get total expenses for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_gross_total_expenses_from_queryset(queryset)

    @classmethod
    def get_net_profit_for_vehicle_queryset(cls, vehicle_queryset):
        """Get net profit for transactions linked to specific vehicles"""
        vehicle_ids = vehicle_queryset.values_list('id', flat=True)
        queryset = cls.objects.filter(vehicle_id__in=vehicle_ids)
        return cls.get_gross_difference_from_queryset(queryset)


    class Meta:
        ###### Ensure internal_id is unique per business
        unique_together = ['business', 'internal_id']
        ordering = ['business', 'internal_id']

    def save(self, *args, **kwargs):
        # Auto-generate internal_id if not provided
        # The number itself is given at the end, in save_with_next_number
        new_number_needed = not self.internal_id and bool(self.business_id)

        # =====================================================================
        # Auto-compute status based on mandatory fields
        # Rule:
        # - If any mandatory field is missing/empty/null → 'review_required' (unless 'inactive')
        # - If all mandatory fields are filled:
        #     - If status is None/empty → 'confirmed'
        #     - Otherwise preserve status (e.g. 'confirmed', 'review_required', 'inactive')
        # - 'inactive' status is NEVER overridden
        # =====================================================================
        if self.status != 'inactive':
            has_category = bool((self.category and str(self.category).strip()) or self.category_fk_id)
            has_subcategory = bool((self.subcategory and str(self.subcategory).strip()) or self.subcategory_fk_id)
            has_tax = self.tax is not None
            has_date = bool(self.date)
            has_method = bool((self.method and str(self.method).strip()) or self.payment_method_id)
            has_from_or_to = bool(self.from_or_to and str(self.from_or_to).strip())
            has_amount = self.amount is not None
            has_currency = bool((self.currency and str(self.currency).strip()) or self.currency_fk_id)

            all_mandatory = (has_category and has_subcategory and has_tax and
                             has_date and has_method and has_from_or_to and
                             has_amount and has_currency)

            if not all_mandatory:
                self.status = 'review_required'
            elif not self.status:
                self.status = 'confirmed'

        if self.category_fk_id:
            cat_name = self.category_fk.name
            if self.category != cat_name:
                self.category = cat_name
        if self.subcategory_fk_id:
            sub_name = self.subcategory_fk.name
            if self.subcategory != sub_name:
                self.subcategory = sub_name

        if new_number_needed:
            save_with_next_number(self, super().save, *args, **kwargs)
        else:
            super().save(*args, **kwargs)

    @property
    def method_display(self):
        """Human-readable label for the method choice (e.g. 'Sparkasse')."""
        if self.payment_method:
            return self.payment_method.name
        return self.get_method_display() if self.method else ''

    @property
    def category_display(self):
        """Human-readable label for the category choice (prefers authoritative FK)."""
        if self.category_fk_id:
            return self.category_fk.name
        return self.get_category_display() if self.category else ''

    def __str__(self):
        # Prefer authoritative category_fk / subcategory_fk labels, falling back to legacy text copies
        category_label = self.category_display or None
        sub_label = self.subcategory_fk.name if self.subcategory_fk_id else self.subcategory
        if category_label and sub_label:
            return f"{category_label} ({sub_label})"
        elif category_label:
            return f"{category_label}"
        # fallback to method label if category missing
        elif self.method:
            return self.get_method_display()
        else:
            return _("Transaction #{}").format(self.internal_id)


class VehicleExpenseEarning(models.Model):
    """
    Lightweight, vehicle-scoped expense/earning entry (MVP).
    Distinct from Transaction — NOT linked to bank transactions yet.
    Reuses the same Category/Subcategory models as Transaction.
    """
    TYPE_CHOICES = [
        ('expense', _('Expense')),
        ('earning', _('Earning')),
    ]

    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='vehicle_expenses_earnings',
        verbose_name=_('business'),
    )
    vehicle = models.ForeignKey(
        'Vehicle',
        on_delete=models.CASCADE,
        related_name='expenses_earnings',
        verbose_name=_('vehicle'),
    )
    category = models.ForeignKey(
        'Category',
        on_delete=models.PROTECT,
        related_name='vehicle_expenses_earnings',
        verbose_name=_('category'),
    )
    subcategory = models.ForeignKey(
        'Subcategory',
        on_delete=models.PROTECT,
        related_name='vehicle_expenses_earnings',
        verbose_name=_('subcategory'),
    )
    type = models.CharField(_('type'), max_length=10, choices=TYPE_CHOICES)
    amount = models.DecimalField(_('amount'), max_digits=12, decimal_places=2)
    # 27 Nov 2026 (user approved "repairs in"): the amount is typed with VAT; this rate says how much
    # VAT is inside, so profit counts the entry without VAT. No rate = the amount counts as typed.
    tax = models.ForeignKey(
        'TaxPercentage',
        on_delete=models.SET_NULL,
        related_name='vehicle_expenses_earnings',
        blank=True, null=True,
        verbose_name=_('tax'),
    )
    is_active = models.BooleanField(_('is active'), default=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def signed_amount(self):
        return self.amount if self.type == 'earning' else -self.amount

    @property
    def net_amount(self):
        """Amount without VAT: amount / (1 + rate). A part for 119 € at 19 % counts as 100 €."""
        amount = Decimal(self.amount or 0)
        tax = self.tax
        if not tax or tax.is_no_tax or not tax.percentage:
            return amount.quantize(Decimal('0.01'))
        return (amount / (1 + Decimal(tax.percentage) / 100)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    @property
    def signed_net_amount(self):
        """Without VAT, plus for an earning and minus for an expense (what it adds to profit)."""
        return self.net_amount if self.type == 'earning' else -self.net_amount

    def __str__(self):
        return f"{self.get_type_display()}: {self.amount} ({self.vehicle_id})"


class EInvoice(models.Model):
    """An issued e-invoice (ZUGFeRD PDF with the invoice data inside) or its cancellation (27 Nov 2026).

    Issued documents must be kept unchanged for 8 years, so a row can never be changed or deleted:
    a mistake is fixed with a cancellation (kind 'cancellation', a credit note pointing to the invoice)
    and a new invoice with a new number. The file is kept in the database so it is part of every
    backup and never reachable through a public media URL.
    """
    KIND_CHOICES = [
        ('invoice', _('Invoice')),
        ('cancellation', _('Cancellation')),
    ]

    business = models.ForeignKey(
        Business, on_delete=models.PROTECT, related_name='e_invoices', verbose_name=_('business'),
    )
    vehicle = models.ForeignKey(
        'Vehicle', on_delete=models.PROTECT, related_name='e_invoices', verbose_name=_('vehicle'),
    )
    kind = models.CharField(_('kind'), max_length=20, choices=KIND_CHOICES)
    number = models.CharField(_('number'), max_length=50)
    issue_date = models.DateField(_('issue date'))
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    created_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('created by'),
    )
    buyer_name = models.CharField(_('buyer name'), max_length=200)
    tax_category = models.CharField(_('tax category'), max_length=2)  # 'S' with VAT, 'E' margin scheme
    vat_rate = models.DecimalField(_('VAT rate'), max_digits=5, decimal_places=2, null=True, blank=True)
    net_amount = models.DecimalField(_('net amount'), max_digits=12, decimal_places=2)
    vat_amount = models.DecimalField(_('VAT amount'), max_digits=12, decimal_places=2)
    gross_amount = models.DecimalField(_('gross amount'), max_digits=12, decimal_places=2)
    cancels = models.OneToOneField(
        'self', on_delete=models.PROTECT, null=True, blank=True, related_name='cancelled_by',
        verbose_name=_('cancels'),
    )
    reason = models.TextField(_('reason'), blank=True, default='')
    pdf = models.BinaryField(_('PDF file'))
    sha256 = models.CharField(_('SHA-256'), max_length=64)

    class Meta:
        ordering = ['created_at']
        unique_together = ['business', 'number']
        verbose_name = _('e-invoice')
        verbose_name_plural = _('e-invoices')

    def save(self, *args, **kwargs):
        if self.pk and EInvoice.objects.filter(pk=self.pk).exists():
            raise ValueError("An issued e-invoice cannot be changed. Cancel it and issue a new one.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("An issued e-invoice cannot be deleted. Cancel it instead.")

    @property
    def is_cancelled(self):
        return self.kind == 'invoice' and hasattr(self, 'cancelled_by')

    def __str__(self):
        return f"{self.get_kind_display()} {self.number}"


class AuthActionRequest(models.Model):
    """
    Universal model for cross-device authentication actions.
    
    Supports all email-based auth flows with a single polling system:
    - Manager Login: Manager enters credentials, clicks email link on any device
    - Employee Login: Employee enters credentials, manager approves via email
    - Password Reset: User requests reset, clicks email link to proceed
    - Email Verification: User verifies email ownership via link
    
    Flow:
    1. User submits form → AuthActionRequest created with PENDING status
    2. Email sent with approval/verification link
    3. User's frontend polls /api/auth/poll-status/{request_id}
    4. Recipient clicks link → status changes to APPROVED
    5. Frontend receives 200 OK → takes appropriate action
    """
    ACTION_TYPES = [
        ('employee_login', _('Employee Login')),
        ('manager_login', _('Manager Login')),
        ('password_reset', _('Password Reset')),
        ('verify_email', _('Verify Email')),  # Stage 1: Verify backup email (login forgot-email flow)
        ('confirm_email', _('Confirm Email')),  # Stage 2: Confirm new email (login forgot-email flow)
        # User Settings flows
        ('password_change', _('Password Change')),  # Verify before changing password
        ('email_change_verify_old', _('Email Change - Verify Old')),  # Stage 1: verify old email
        ('email_change_verify_new', _('Email Change - Verify New')),  # Stage 2: verify new email
        ('backup_email_verify_official', _('Backup Email - Verify Official')),  # Stage 1: verify via official email
        ('backup_email_verify_new', _('Backup Email - Verify New')),  # Stage 2: verify new backup email
        # Registration flows
        ('register_verify_email', _('Register - Verify Email')),
        ('register_verify_backup', _('Register - Verify Backup')),
        ('admin_activate', _('Admin Activate Account')),
    ]
    
    STATUS_CHOICES = [
        ('pending', _('Pending')),
        ('approved', _('Approved')),
        ('rejected', _('Rejected')),
        ('expired', _('Expired')),
        ('used', _('Used')),
        ('waiting_for_new_email', _('Waiting for New Email')),  # Two-stage email change
        ('waiting_for_backup_email', _('Waiting for Backup Email')),  # Registration: waiting for backup verification
        ('waiting_for_admin', _('Waiting for Admin')),  # Registration: waiting for admin activation
    ]
    
    # Unique identifier for polling (UUID)
    request_id = models.CharField(_('request ID'), max_length=64, unique=True, db_index=True)
    
    # Token for approval link (separate from request_id for security)
    approval_token = models.CharField(_('approval token'), max_length=64, unique=True)
    
    # Type of action this request is for
    action_type = models.CharField(
        _('action type'),
        max_length=40,
        choices=ACTION_TYPES,
        default='manager_login'
    )
    
    # The user who initiated the request
    user = models.ForeignKey(
        'User',
        on_delete=models.CASCADE,
        related_name='auth_requests',
        verbose_name=_('user')
    )
    
    # Status of the request
    status = models.CharField(
        _('status'),
        max_length=25,
        choices=STATUS_CHOICES,
        default='pending'
    )
    
    # JSON payload for storing action-specific context
    # Examples:
    #   - password_reset: {"reset_token": "..."}
    #   - verify_email: {"new_email": "new@example.com"}
    #   - login: {} (no extra data needed)
    payload = models.JSONField(_('payload'), default=dict, blank=True)
    
    # Timestamps
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    expires_at = models.DateTimeField(_('expires at'))
    approved_at = models.DateTimeField(_('approved at'), null=True, blank=True)
    
    # IP address for security logging
    ip_address = models.GenericIPAddressField(_('IP address'), null=True, blank=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Auth Action Request')
        verbose_name_plural = _('Auth Action Requests')
    
    def is_expired(self):
        """Check if the request has expired."""
        return timezone.now() > self.expires_at
    
    def approve(self):
        """Approve the request. Returns True if successful."""
        if self.is_expired():
            self.status = 'expired'
            self.save()
            return False
        
        if self.status != 'pending':
            return False
        
        self.status = 'approved'
        self.approved_at = timezone.now()
        self.save()
        return True
    
    def mark_used(self):
        """Mark the request as used (after successful action)."""
        self.status = 'used'
        self.save()
    
    def __str__(self):
        return f"AuthActionRequest({self.user.username}, {self.action_type}, {self.status})"


class ActivityLog(models.Model):
    """
    Tracks user activity across the system.
    Logs actions like create, update, delete, status_change on various entities.
    """
    ACTION_CHOICES = [
        ('create', _('Create')),
        ('update', _('Update')),
        ('delete', _('Delete')),
        ('status_change', _('Status Change')),
    ]
    
    ENTITY_CHOICES = [
        ('vehicle', _('Vehicle')),
        ('transaction', _('Transaction')),
        ('legal_entity', _('Legal Entity')),
        ('user', _('User')),
        ('business_settings', _('Business Settings')),
        ('choice', _('Choice')),
    ]
    
    business = models.ForeignKey(
        Business,
        on_delete=models.CASCADE,
        related_name='activity_logs',
        verbose_name=_('business')
    )
    
    user = models.ForeignKey(
        'User',
        on_delete=models.SET_NULL,
        related_name='activity_logs',
        null=True,
        blank=True,
        verbose_name=_('user')
    )
    
    action = models.CharField(
        _('action'),
        max_length=20,
        choices=ACTION_CHOICES
    )
    
    entity_type = models.CharField(
        _('entity type'),
        max_length=30,
        choices=ENTITY_CHOICES
    )
    
    entity_id = models.PositiveIntegerField(
        _('entity ID'),
        null=True,
        blank=True,
        help_text=_('Internal ID of the affected entity')
    )
    
    entity_name = models.CharField(
        _('entity name'),
        max_length=200,
        blank=True,
        help_text=_('Display name for the entity (e.g., "BMW X5", "Transaction #123")')
    )
    
    details = models.TextField(
        _('details'),
        blank=True,
        help_text=_('Additional details about the action')
    )
    
    timestamp = models.DateTimeField(
        _('timestamp'),
        auto_now_add=True
    )
    
    class Meta:
        ordering = ['-timestamp']
        verbose_name = _('Activity Log')
        verbose_name_plural = _('Activity Logs')
    
    def __str__(self):
        return f"{self.user.username if self.user else 'System'} {self.action} {self.entity_type} [{self.entity_name}]"


################################################################
# Dealer documents (27 Nov 2026, .agents/artifacts/document-templates/plan.md)
#
# Each business has its own list of documents, stored as data. A document is either a fillable
# PDF form (kind 'pdf_form') whose named boxes are linked to app values through the business's
# fields, or one of the first dealer's existing Python generators (kind 'code'). All new data lives
# in new tables; Business gets no new columns (migration 0081 imports the real Business model).
# Template files and saved copies are kept in the database (BinaryField), never in media/.
################################################################

def _next_internal_id(model, business):
    last = model.objects.filter(business=business).order_by('-internal_id').first()
    return (last.internal_id + 1) if last and last.internal_id else 1


class DocumentTemplate(models.Model):
    """One document of a business: when it shows, how many copies, and what makes the PDF."""
    SIDE_CHOICES = [
        ('buy', _('Buy')),
        ('sale', _('Sale')),
    ]
    KIND_CHOICES = [
        ('pdf_form', _('PDF form')),
        ('code', _('Code (built-in generator)')),
        # Phase 4: a Word file with {{placeholders}} and {{wenn ...}} paragraphs, turned into a PDF
        ('docx', _('Word file')),
        # Shared ReportLab Brand-Kit + PDF/A-3 invoice engine
        ('brand_kit_invoice', _('Brand-Kit invoice')),
    ]
    PARTY_CHOICES = [
        ('individual', _('Private person')),
        ('company', _('Company')),
    ]
    REGION_CHOICES = [
        ('germany', _('Germany')),
        ('eu', _('Other EU country')),
        ('outside_eu', _('Outside the EU')),
    ]
    TAX_CASE_CHOICES = [
        ('normal', _('Normal VAT')),
        ('margin', _('Margin scheme (§ 25a)')),
        ('none', _('No VAT')),
    ]
    STATUS_CHOICES = [
        ('draft', _('Draft')),
        ('active', _('Active')),
        ('inactive', _('Inactive')),
    ]

    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='document_templates', verbose_name=_('business'),
    )
    internal_id = models.PositiveIntegerField(_('internal id'), blank=True, null=True)
    name = models.CharField(_('name'), max_length=200)
    side = models.CharField(_('used on'), max_length=10, choices=SIDE_CHOICES, default='sale')
    kind = models.CharField(_('kind'), max_length=20, choices=KIND_CHOICES, default='pdf_form')
    code_key = models.CharField(_('code generator'), max_length=50, blank=True, null=True)
    # Conditions: empty = any
    party_type = models.CharField(_('other side'), max_length=20, choices=PARTY_CHOICES, blank=True, null=True)
    region = models.CharField(_('where the car goes'), max_length=20, choices=REGION_CHOICES, blank=True, null=True)
    tax_case = models.CharField(_('tax'), max_length=20, choices=TAX_CASE_CHOICES, blank=True, null=True)
    copies = models.PositiveSmallIntegerField(_('copies'), default=1)
    copy_labels = models.TextField(_('copy labels (one per line)'), blank=True, default='')
    sort_order = models.IntegerField(_('order'), default=0)
    is_invoice = models.BooleanField(_('is the invoice'), default=False)
    keep_saved_copy = models.BooleanField(_('keep a saved copy'), default=False)
    status = models.CharField(_('status'), max_length=20, choices=STATUS_CHOICES, default='draft')
    # Phase 4: the built-in ("code") document this one is meant to replace (first dealer switch-over)
    replaces = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='replaced_by',
        verbose_name=_('replaces'),
    )
    legal_attestation_accepted_at = models.DateTimeField(
        _('legal attestation accepted at'), null=True, blank=True,
    )
    legal_attestation_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name=_('legal attestation accepted by'),
    )
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)
    created_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('created by'),
    )
    updated_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('updated by'),
    )

    class Meta:
        ordering = ['business', 'side', 'sort_order', 'internal_id']
        unique_together = ['business', 'internal_id']
        constraints = [
            # At most one invoice per business (the e-invoice uses it)
            models.UniqueConstraint(
                fields=['business'], condition=Q(is_invoice=True), name='one_invoice_document_per_business',
            ),
        ]
        verbose_name = _('document')
        verbose_name_plural = _('documents')

    def save(self, *args, **kwargs):
        if not self.internal_id and self.business_id:
            save_with_next_number(self, super().save, *args, **kwargs)
            return
        super().save(*args, **kwargs)

    @property
    def labels(self):
        """Copy labels as a list, one per copy ('' where none was typed)."""
        lines = [line.strip() for line in (self.copy_labels or '').splitlines()]
        return [lines[i] if i < len(lines) else '' for i in range(max(self.copies or 1, 1))]

    @property
    def current_file(self):
        return self.files.filter(is_current=True).first()

    def __str__(self):
        return f"{self.name} ({self.business})"


class DocumentTemplateFile(models.Model):
    """An uploaded PDF form of a document. Older uploads are kept, so a bad one can be rolled back."""
    template = models.ForeignKey(
        DocumentTemplate, on_delete=models.CASCADE, related_name='files', verbose_name=_('document'),
    )
    version = models.PositiveIntegerField(_('version'), default=1)
    file = models.BinaryField(_('file'))
    file_name = models.CharField(_('file name'), max_length=255, blank=True, default='')
    size = models.PositiveIntegerField(_('size (bytes)'), default=0)
    sha256 = models.CharField(_('SHA-256'), max_length=64, blank=True, default='')
    # Boxes read on upload: [{"name", "type", "page", "rect", "font", "font_size", "multiline", "align"}]
    box_names = models.JSONField(_('boxes'), default=list, blank=True)
    # Phase 4: boxes placed in the app on top of the PDF (same shape), for PDFs without form boxes
    placed_boxes = models.JSONField(_('boxes placed in the app'), default=list, blank=True)
    uploaded_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('uploaded by'),
    )
    uploaded_at = models.DateTimeField(_('uploaded at'), auto_now_add=True)
    is_current = models.BooleanField(_('is current'), default=False)

    class Meta:
        ordering = ['template', '-version']
        unique_together = ['template', 'version']
        constraints = [
            models.UniqueConstraint(
                fields=['template'], condition=Q(is_current=True), name='one_current_file_per_document',
            ),
        ]
        verbose_name = _('document file')
        verbose_name_plural = _('document files')

    def __str__(self):
        return f"{self.template.name} v{self.version}"


class DocumentField(models.Model):
    """A box name in the dealer's own words, linked to a value from the app's fixed list."""
    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='document_fields', verbose_name=_('business'),
    )
    internal_id = models.PositiveIntegerField(_('internal id'), blank=True, null=True)
    name = models.CharField(_('name'), max_length=200)
    source = models.CharField(_('linked to'), max_length=60)
    format = models.CharField(_('format'), max_length=30, blank=True, default='')
    # For "text by case": {"normal": "...", "margin": "...", "none": "..."} and the like
    case_texts = models.JSONField(_('text by case'), default=dict, blank=True)
    fixed_text = models.TextField(_('fixed text'), blank=True, default='')
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        ordering = ['business', 'name']
        unique_together = [['business', 'internal_id'], ['business', 'name']]
        verbose_name = _('document field')
        verbose_name_plural = _('document fields')

    def save(self, *args, **kwargs):
        self.name = (self.name or '').strip()
        if not self.internal_id and self.business_id:
            save_with_next_number(self, super().save, *args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} → {self.source}"


class DocumentButton(models.Model):
    """A named group of documents that come out in one click."""
    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='document_buttons', verbose_name=_('business'),
    )
    internal_id = models.PositiveIntegerField(_('internal id'), blank=True, null=True)
    name = models.CharField(_('name'), max_length=200)
    side = models.CharField(_('used on'), max_length=10, choices=DocumentTemplate.SIDE_CHOICES, default='sale')
    sort_order = models.IntegerField(_('order'), default=0)
    templates = models.ManyToManyField(
        DocumentTemplate, through='DocumentButtonItem', related_name='buttons', blank=True,
        verbose_name=_('documents'),
    )

    class Meta:
        ordering = ['business', 'side', 'sort_order', 'internal_id']
        unique_together = ['business', 'internal_id']
        verbose_name = _('document button')
        verbose_name_plural = _('document buttons')

    def save(self, *args, **kwargs):
        if not self.internal_id and self.business_id:
            save_with_next_number(self, super().save, *args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.business})"


class DocumentButtonItem(models.Model):
    """One document in a button, in order. One document can be in several buttons."""
    button = models.ForeignKey(
        DocumentButton, on_delete=models.CASCADE, related_name='items', verbose_name=_('button'),
    )
    template = models.ForeignKey(
        DocumentTemplate, on_delete=models.CASCADE, related_name='button_items', verbose_name=_('document'),
    )
    sort_order = models.IntegerField(_('order'), default=0)

    class Meta:
        ordering = ['button', 'sort_order', 'id']
        unique_together = ['button', 'template']
        verbose_name = _('document in button')
        verbose_name_plural = _('documents in buttons')

    def __str__(self):
        return f"{self.button.name}: {self.template.name}"


class DocumentCountryRegion(models.Model):
    """Where a car goes when sold to someone from this country: Germany, another EU country or
    outside the EU (dealer documents, phase 4). The documents window pre-selects it from the buyer.

    Kept in its own table: migration 0081 seeds countries with the real Country model, so a new
    Country column would break it (the same reason Business gets no new columns).
    """
    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='document_country_regions', verbose_name=_('business'),
    )
    country = models.OneToOneField(
        'Country', on_delete=models.CASCADE, related_name='document_region', verbose_name=_('country'),
    )
    region = models.CharField(_('region'), max_length=20, choices=DocumentTemplate.REGION_CHOICES)

    class Meta:
        verbose_name = _('country region for documents')
        verbose_name_plural = _('country regions for documents')

    def __str__(self):
        return f"{self.country} → {self.region}"


class SavedDocument(models.Model):
    """The first printed PDF of a document for a car, kept unchanged (one per car and document)."""
    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='saved_documents', verbose_name=_('business'),
    )
    vehicle = models.ForeignKey(
        'Vehicle', on_delete=models.CASCADE, related_name='saved_documents', verbose_name=_('vehicle'),
    )
    template = models.ForeignKey(
        DocumentTemplate, on_delete=models.PROTECT, related_name='saved_copies', verbose_name=_('document'),
    )
    pdf = models.BinaryField(_('PDF file'))
    sha256 = models.CharField(_('SHA-256'), max_length=64, blank=True, default='')
    # Template file + field links for PDF forms, or the private code file for 'code' documents
    layout_fingerprint = models.CharField(_('layout fingerprint'), max_length=80, blank=True, default='')
    # Hash of the values that went in (car, people, prices, region)
    data_fingerprint = models.CharField(_('data fingerprint'), max_length=64, blank=True, default='')
    region = models.CharField(_('where the car goes'), max_length=20, blank=True, default='')
    first_printed_at = models.DateTimeField(_('first printed at'), auto_now_add=True)
    printed_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('printed by'),
    )

    class Meta:
        ordering = ['-first_printed_at']
        unique_together = ['vehicle', 'template']
        verbose_name = _('saved document')
        verbose_name_plural = _('saved documents')

    def __str__(self):
        return f"{self.template.name} – {self.vehicle}"


class DocumentBrandKit(models.Model):
    """Per-business branding and stationery configuration for the shared Brand-Kit invoice engine."""
    business = models.OneToOneField(
        Business, on_delete=models.CASCADE, related_name='document_brand_kit', verbose_name=_('business'),
    )
    accent_color = models.CharField(_('accent color'), max_length=7, default='#1E293B')
    footer_text = models.TextField(_('footer text'), blank=True, default='')
    letterhead_file = models.BinaryField(_('letterhead file'), null=True, blank=True)
    letterhead_file_name = models.CharField(_('letterhead file name'), max_length=255, blank=True, default='')
    letterhead_mime = models.CharField(_('letterhead MIME type'), max_length=50, blank=True, default='')
    letterhead_sha256 = models.CharField(_('letterhead SHA-256'), max_length=64, blank=True, default='')
    use_physical_stationery = models.BooleanField(_('printing on physical stationery'), default=False)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)
    updated_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('updated by'),
    )

    class Meta:
        verbose_name = _('document brand kit')
        verbose_name_plural = _('document brand kits')

    def __str__(self):
        return f"{self.business} Brand Kit"


# =============================================================================
# Bank files (plan: .agents/artifacts/bank-file-import/BANK_FILE_IMPORT_PLAN.md, Part D). New tables only:
# migration 0081 imports the real Business model, so Business gets no new columns.
# =============================================================================

class BankAccountRule(models.Model):
    """How the bank files of one bank account (a PaymentMethod, e.g. "Sparkasse") are recognised."""
    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='bank_account_rules', verbose_name=_('business'),
    )
    payment_method = models.ForeignKey(
        PaymentMethod, on_delete=models.CASCADE, related_name='bank_account_rules', verbose_name=_('bank account'),
    )
    # IBANs / account numbers, comma separated, normalised (no spaces, upper case)
    account_ids = models.TextField(_('account numbers'), blank=True, default='')
    # Words that identify the account in a file name, comma separated
    name_words = models.TextField(_('name words'), blank=True, default='')
    # Desktop folder: new files of this account are imported automatically
    is_active = models.BooleanField(_('active'), default=False)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['business', 'payment_method'], name='bank_account_rule_one_per_method'),
        ]
        verbose_name = _('bank account rule')
        verbose_name_plural = _('bank account rules')

    def __str__(self):
        return f"{self.payment_method} ({self.account_ids or self.name_words})"


class BankFileFormat(models.Model):
    """A CSV bank file format the user taught once; recognised again by its header row."""
    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='bank_file_formats', verbose_name=_('business'),
    )
    name = models.CharField(_('name'), max_length=100)
    # Hash of the normalised header row
    header_fingerprint = models.CharField(_('header fingerprint'), max_length=64)
    headers = models.JSONField(_('headers'), default=list, blank=True)
    # Encoding, separator, header row, date format, decimal mark, column roles
    settings = models.JSONField(_('settings'), default=dict, blank=True)
    # For formats without account information: the bank account its files belong to
    payment_method = models.ForeignKey(
        PaymentMethod, on_delete=models.SET_NULL, null=True, blank=True, related_name='bank_file_formats',
        verbose_name=_('bank account'),
    )
    created_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('created by'),
    )
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['business', 'header_fingerprint'], name='bank_file_format_one_per_header'),
        ]
        verbose_name = _('bank file format')
        verbose_name_plural = _('bank file formats')

    def __str__(self):
        return self.name


class BankFileImport(models.Model):
    """One bank file that was imported or skipped (history, and "already handled" for the desktop folder)."""
    STATUS_CHOICES = [
        ('imported', _('Imported')),
        ('skipped', _('Skipped')),
    ]
    SOURCE_CHOICES = [
        ('upload', _('Upload')),
        ('folder', _('Bank files folder')),
    ]

    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name='bank_file_imports', verbose_name=_('business'),
    )
    file_name = models.CharField(_('file name'), max_length=255, blank=True, default='')
    sha256 = models.CharField(_('SHA-256'), max_length=64)
    # camt, mt940, starmoney_csv, csv:<format id>
    format_key = models.CharField(_('format'), max_length=50, blank=True, default='')
    payment_method = models.ForeignKey(
        PaymentMethod, on_delete=models.SET_NULL, null=True, blank=True, related_name='bank_file_imports',
        verbose_name=_('bank account'),
    )
    source = models.CharField(_('source'), max_length=10, choices=SOURCE_CHOICES, default='upload')
    status = models.CharField(_('status'), max_length=10, choices=STATUS_CHOICES, default='imported')
    created_count = models.PositiveIntegerField(_('created'), default=0)
    updated_count = models.PositiveIntegerField(_('updated'), default=0)
    skipped_count = models.PositiveIntegerField(_('unchanged'), default=0)
    error_count = models.PositiveIntegerField(_('errors'), default=0)
    imported_by = models.ForeignKey(
        'User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name=_('imported by'),
    )
    imported_at = models.DateTimeField(_('imported at'), default=timezone.now)

    class Meta:
        ordering = ['-imported_at']
        indexes = [models.Index(fields=['business', 'sha256'], name='bank_file_import_sha256')]
        verbose_name = _('bank file import')
        verbose_name_plural = _('bank file imports')

    def __str__(self):
        return f"{self.file_name} ({self.status})"
