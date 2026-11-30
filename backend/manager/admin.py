from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from manager.models import (
    Business, Branch, User, Country, City, LegalEntity,
    PaymentMethod, VehicleType, BodyType, Make, VehicleModel,
    Color, FuelType, DamageType, DoorsChoice, TaxPercentage,
    Category, Subcategory, Currency, KeyNumber,
    Vehicle, Transaction, VehicleExpenseEarning,
    AuthActionRequest, ActivityLog,
    DocumentTemplate, DocumentTemplateFile, DocumentField, DocumentButton, DocumentButtonItem, SavedDocument,
    DocumentBrandKit,
    DocumentCountryRegion,
)
from manager.documents.code_kind import CODE_KEY_CHOICES
from manager.documents.pdf_forms import MAX_BYTES
from manager.documents.service import (
    DocumentError, activation_problems, add_file, fields_map, unlinked_boxes as service_unlinked,
)


# =============================================================================
# Core Business & Auth Models
# =============================================================================

@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ('name', 'telephone_number', 'email', 'managing_director', 'tax_id')
    search_fields = ('name', 'email', 'tax_id', 'managing_director')


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name', 'address')


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'business', 'is_manager', 'is_staff', 'is_active')
    list_filter = ('is_manager', 'is_staff', 'is_active', 'business')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Business & Permissions', {
            'fields': ('business', 'is_manager', 'transactions_access', 'legal_entities_access', 'accounting_access', 'backup_email', 'last_activity_viewed_at'),
        }),
    )


# =============================================================================
# Geographic Models
# =============================================================================

@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ('name', 'country', 'business', 'is_active')
    list_filter = ('country', 'business', 'is_active')
    search_fields = ('name', 'country__name')


# =============================================================================
# Legal Entity Model
# =============================================================================

@admin.register(LegalEntity)
class LegalEntityAdmin(admin.ModelAdmin):
    list_display = ('name', 'internal_id', 'type', 'business', 'status')
    list_filter = ('type', 'status', 'business')
    search_fields = ('name', 'email', 'phone_number', 'internal_id')


# =============================================================================
# Vehicle Choice Models
# =============================================================================

@admin.register(PaymentMethod)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(VehicleType)
class VehicleTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(BodyType)
class BodyTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(Make)
class MakeAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(VehicleModel)
class VehicleModelAdmin(admin.ModelAdmin):
    list_display = ('name', 'make', 'business', 'is_active')
    list_filter = ('make', 'business', 'is_active')
    search_fields = ('name', 'make__name')


@admin.register(Color)
class ColorAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(FuelType)
class FuelTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(DamageType)
class DamageTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(DoorsChoice)
class DoorsChoiceAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(TaxPercentage)
class TaxPercentageAdmin(admin.ModelAdmin):
    list_display = ('name', 'percentage', 'is_no_tax', 'business', 'is_active')
    list_filter = ('business', 'is_active', 'is_no_tax')
    search_fields = ('name',)


# =============================================================================
# Financial Category, Subcategory, Currency & Key Number Models
# =============================================================================

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name',)


@admin.register(Subcategory)
class SubcategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'business', 'is_active')
    list_filter = ('category', 'business', 'is_active')
    search_fields = ('name', 'category__name')


@admin.register(Currency)
class CurrencyAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('name', 'code')


@admin.register(KeyNumber)
class KeyNumberAdmin(admin.ModelAdmin):
    list_display = ('number', 'vehicle', 'business', 'is_active')
    list_filter = ('business', 'is_active')
    search_fields = ('number', 'vehicle__internal_id')


# =============================================================================
# Vehicle & Transaction Models
# =============================================================================

@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('internal_id', 'make', 'model', 'status', 'buy_price', 'sale_price', 'business', 'branch')
    list_filter = ('status', 'business', 'branch', 'make', 'fuel_type', 'damage_type')
    search_fields = ('internal_id', 'chassis_number', 'official_license_plate', 'make__name', 'model__name')


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('internal_id', 'amount', 'from_or_to', 'date', 'status', 'business', 'vehicle')
    list_filter = ('status', 'business', 'date')
    search_fields = ('description', 'from_or_to', 'internal_id')


@admin.register(VehicleExpenseEarning)
class VehicleExpenseEarningAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'type', 'amount', 'category', 'subcategory', 'business', 'created_at', 'is_active')
    list_filter = ('type', 'business', 'is_active', 'category')
    search_fields = ('vehicle__internal_id', 'category__name', 'subcategory__name')


# =============================================================================
# System, Security & Activity Logs
# =============================================================================

@admin.register(AuthActionRequest)
class AuthActionRequestAdmin(admin.ModelAdmin):
    list_display = ('request_id', 'action_type', 'user', 'status', 'created_at', 'expires_at', 'approved_at')
    list_filter = ('action_type', 'status')
    search_fields = ('request_id', 'user__username', 'user__email')
    readonly_fields = ('request_id', 'approval_token', 'created_at')


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'user', 'action', 'entity_type', 'entity_id', 'entity_name', 'business')
    list_filter = ('action', 'entity_type', 'business', 'timestamp')
    search_fields = ('entity_name', 'details', 'user__username')
    readonly_fields = ('timestamp',)


# =============================================================================
# Dealer documents (27 Nov 2026): onboarding a dealer's documents
# =============================================================================

class DocumentTemplateForm(forms.ModelForm):
    upload = forms.FileField(
        required=False,
        help_text="PDF form with named boxes (max 10 MB). Becomes the current file; scripts are removed.",
    )
    code_key = forms.ChoiceField(
        required=False, choices=[('', '---')] + CODE_KEY_CHOICES,
        help_text="Only for kind 'code': which of the first dealer's generators to call.",
    )

    class Meta:
        model = DocumentTemplate
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('kind') == 'code' and not cleaned.get('code_key'):
            self.add_error('code_key', "Choose a generator for a 'code' document.")
        if cleaned.get('kind') != 'code':
            cleaned['code_key'] = None
        if cleaned.get('is_invoice') and cleaned.get('side') != 'sale':
            self.add_error('is_invoice', "Only a sale document can be the invoice.")
        if cleaned.get('status') == 'active' and self.instance.pk and not cleaned.get('upload'):
            problems = activation_problems(self.instance)
            if problems and cleaned.get('kind') == 'pdf_form':
                self.add_error('status', f"Cannot activate yet: {', '.join(problems)}")
        return cleaned


class DocumentTemplateFileInline(admin.TabularInline):
    model = DocumentTemplateFile
    extra = 0
    can_delete = False
    fields = ('version', 'file_name', 'size', 'is_current', 'uploaded_by', 'uploaded_at', 'boxes')
    readonly_fields = fields

    def boxes(self, obj):
        return ", ".join(sorted({b['name'] for b in (obj.box_names or [])}))

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(DocumentTemplate)
class DocumentTemplateAdmin(admin.ModelAdmin):
    form = DocumentTemplateForm
    list_display = ('name', 'business', 'side', 'kind', 'code_key', 'status', 'is_invoice', 'sort_order')
    list_filter = ('business', 'side', 'kind', 'status')
    search_fields = ('name',)
    readonly_fields = ('internal_id', 'unlinked_boxes', 'created_at', 'updated_at', 'created_by', 'updated_by')
    inlines = [DocumentTemplateFileInline]

    def unlinked_boxes(self, obj):
        if not obj.pk:
            return ""
        return ", ".join(service_unlinked(obj, fields_map(obj.business))) or "none"

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        upload = form.cleaned_data.get('upload')
        if upload and obj.status == 'active':
            obj.status = 'draft'  # a new file is previewed and activated again
        super().save_model(request, obj, form, change)
        if upload:
            try:
                add_file(obj, upload.read(MAX_BYTES + 1), upload.name, request.user)
            except DocumentError as exc:
                self.message_user(request, f"File not stored: {', '.join(exc.problems)}", level=messages.ERROR)


@admin.register(DocumentField)
class DocumentFieldAdmin(admin.ModelAdmin):
    list_display = ('name', 'source', 'format', 'business')
    list_filter = ('business', 'source')
    search_fields = ('name',)
    readonly_fields = ('internal_id',)


class DocumentButtonItemInline(admin.TabularInline):
    model = DocumentButtonItem
    extra = 1

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Only documents of the button's own business
        if db_field.name == 'template':
            button_id = request.resolver_match.kwargs.get('object_id')
            button = DocumentButton.objects.filter(pk=button_id).first() if button_id else None
            if button is not None:
                kwargs['queryset'] = DocumentTemplate.objects.filter(business=button.business)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(DocumentButton)
class DocumentButtonAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'side', 'sort_order')
    list_filter = ('business', 'side')
    readonly_fields = ('internal_id',)
    inlines = [DocumentButtonItemInline]


@admin.register(SavedDocument)
class SavedDocumentAdmin(admin.ModelAdmin):
    list_display = ('template', 'vehicle', 'business', 'first_printed_at', 'printed_by', 'region')
    list_filter = ('business',)
    readonly_fields = ('business', 'vehicle', 'template', 'sha256', 'layout_fingerprint', 'data_fingerprint',
                       'region', 'first_printed_at', 'printed_by')
    exclude = ('pdf',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(DocumentCountryRegion)
class DocumentCountryRegionAdmin(admin.ModelAdmin):
    list_display = ('country', 'region', 'business')
    list_filter = ('business', 'region')


@admin.register(DocumentBrandKit)
class DocumentBrandKitAdmin(admin.ModelAdmin):
    list_display = ('business', 'accent_color', 'use_physical_stationery', 'letterhead_file_name', 'updated_at')
    readonly_fields = ('letterhead_sha256', 'updated_at', 'updated_by')
