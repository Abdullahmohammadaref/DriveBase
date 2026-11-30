"""
Django Ninja API for Transaction Management.

This module provides REST API endpoints for:
- Transaction CRUD operations
- Dynamic choice management
- Financial summaries
- PDF generation triggers
"""

import logging
from ninja import Router, Query, Form, File
from ninja.files import UploadedFile
from ninja.security import django_auth
from django.shortcuts import get_object_or_404
from django.http import FileResponse
from django.db.models import Sum, Case, When, FloatField, Q, Count
from django.core.paginator import Paginator
from typing import Optional
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import date
import re

from .models import Transaction, Vehicle, Business, Currency, ActivityLog, Category, Subcategory, PaymentMethod
from .transaction_schemas import (
    TransactionListItem, TransactionDetail, TransactionCreate, TransactionUpdate,
    TransactionStatusUpdate, TransactionFilters, PaginatedTransactions, TransactionFinancialSummary,
    TransactionsResponse, TransactionChoices, SubcategoriesResponse, ImportTransactionsResponse
)
from .schemas import ErrorResponse, SuccessResponse
from .delete_helpers import check_entity_dependencies, execute_cascade_delete, execute_unlink_and_delete
from .permissions import require_transactions_access

# Create router with session authentication
router = Router(auth=django_auth, tags=["Transactions"])
logger = logging.getLogger(__name__)


# =============================================================================
# Helper Functions
# =============================================================================

def get_user_business(request):
    """Get the authenticated user's business"""
    return request.user.business


TX_STATUS_MAP_DE = {
    'confirmed': 'Bestätigt',
    'review_required': 'Prüfung erforderlich',
    'inactive': 'Inaktiv',
}


def log_activity(
    request,
    action: str,
    entity_type: str,
    entity_id: int = None,
    entity_name: str = "",
    details = ""
):
    """
    Log a user activity.
    """
    import json
    if isinstance(details, dict):
        details_str = json.dumps(details, ensure_ascii=False)
    else:
        details_str = str(details or "")

    
    try:
        user = getattr(request, 'user', None)
        business = getattr(user, 'business', None) if user else None
        
        if not user or not user.is_authenticated or not business:
            logger.warning("Activity log not saved: no logged-in user or business")
            return
        
        ActivityLog.objects.create(
            business=business,
            user=user,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            entity_name=entity_name,
            details=details_str
        )
    except Exception:
        logger.exception("Activity log could not be saved")


def serialize_transaction_list(tx: Transaction):
    """Serialize a Transaction for list display"""
    pm_id = tx.payment_method_id
    pm_name = tx.payment_method.name if tx.payment_method else None
    
    # Fallback to string matching if payment_method wasn't linked yet
    if not pm_id and tx.method and tx.business_id:
        matched_pm = PaymentMethod.objects.filter(business_id=tx.business_id, name__icontains=tx.method.strip()).first()
        if matched_pm:
            pm_id = matched_pm.id
            pm_name = matched_pm.name

    method_val = pm_name or tx.get_method_display() or tx.method
    method_display_val = pm_name or tx.get_method_display() or tx.method

    cat_name = tx.category_fk.name if tx.category_fk_id else tx.category
    cat_display = tx.category_fk.name if tx.category_fk_id else (tx.get_category_display() if tx.category else None)
    sub_name = tx.subcategory_fk.name if tx.subcategory_fk_id else tx.subcategory
    has_category = bool((tx.category and str(tx.category).strip()) or tx.category_fk_id)
    has_subcategory = bool((tx.subcategory and str(tx.subcategory).strip()) or tx.subcategory_fk_id)

    return {
        "id": tx.id,
        "internal_id": tx.internal_id,
        "status": tx.status,
        "status_display": tx.get_status_display() if tx.status else None,
        
        # Transaction info
        "category": cat_name,
        "category_display": cat_display,
        "category_id": tx.category_fk_id,
        "subcategory": sub_name,
        "subcategory_id": tx.subcategory_fk_id,
        
        # Amount & currency
        "amount": tx.amount,
        "currency": tx.currency,
        "tax": tx.tax,
        
        # Date & method
        "date": tx.date,
        "method": method_val,
        "method_display": method_display_val,
        "payment_method_id": pm_id,
        "from_or_to": tx.from_or_to,
        
        # Vehicle info
        "vehicle_id": tx.vehicle.id if tx.vehicle else None,
        "vehicle_internal_id": tx.vehicle.internal_id if tx.vehicle else None,
        "vehicle_display": str(tx.vehicle) if tx.vehicle else None,
        
        # Contract availability
        "can_generate_pdf": (
            tx.status == "confirmed" and 
            tx.amount is not None and 
            tx.date is not None and 
            has_category and 
            has_subcategory and 
            (tx.tax is not None and tx.tax >= 0)
        ),
    }


def serialize_transaction_detail(tx: Transaction, business):
    """Serialize a Transaction for detail/edit view"""
    detail = serialize_transaction_list(tx)
    
    # Add extra fields for edit
    detail["description"] = tx.description
    detail["internal_comments"] = tx.internal_comments
    detail["datetime"] = tx.datetime
    
    # Computed price breakdown
    if tx.amount and tx.tax:
        try:
            gross = Decimal(tx.amount)
            tax_pct = Decimal(tx.tax or 0)
            denom = Decimal('1') + (tax_pct / Decimal('100'))
            net = (gross / denom).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            tax_amount = gross - net
            detail["net_amount"] = net
            detail["tax_amount"] = tax_amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ZeroDivisionError):
            detail["net_amount"] = tx.amount
            detail["tax_amount"] = Decimal('0')
    else:
        detail["net_amount"] = tx.amount
        detail["tax_amount"] = Decimal('0')
    
    # Navigation - get prev/next transaction
    all_txs = Transaction.objects.filter(business=business).exclude(status='inactive').order_by('internal_id')
    
    prev_tx = all_txs.filter(internal_id__lt=tx.internal_id).order_by('-internal_id').first()
    next_tx = all_txs.filter(internal_id__gt=tx.internal_id).order_by('internal_id').first()
    
    detail["prev_transaction_internal_id"] = prev_tx.internal_id if prev_tx else None
    detail["next_transaction_internal_id"] = next_tx.internal_id if next_tx else None
    
    # Navigation for review_required transactions
    review_txs = Transaction.objects.filter(business=business, status='review_required').order_by('internal_id')
    
    prev_review = review_txs.filter(internal_id__lt=tx.internal_id).order_by('-internal_id').first()
    next_review = review_txs.filter(internal_id__gt=tx.internal_id).order_by('internal_id').first()
    
    detail["prev_review_required_internal_id"] = prev_review.internal_id if prev_review else None
    detail["next_review_required_internal_id"] = next_review.internal_id if next_review else None
    
    return detail


def apply_transaction_filters(qs, filters: TransactionFilters):
    """Apply filters to transaction queryset"""

    # General search across transaction and linked vehicle fields
    if filters.search:
        search_term = filters.search
        query = (
            Q(status__icontains=search_term) |
            Q(category__icontains=search_term) |
            Q(subcategory__icontains=search_term) |
            Q(currency__icontains=search_term) |
            Q(method__icontains=search_term) |
            Q(from_or_to__icontains=search_term) |
            Q(description__icontains=search_term) |
            Q(internal_comments__icontains=search_term) |
            Q(vehicle__make__name__icontains=search_term) |
            Q(vehicle__model__name__icontains=search_term) |
            Q(vehicle__chassis_number__icontains=search_term) |
            Q(vehicle__official_license_plate__icontains=search_term) |
            Q(vehicle__motor_vehicle_registration_number__icontains=search_term) |
            Q(category_fk__name__icontains=search_term) |
            Q(subcategory_fk__name__icontains=search_term)
        )

        try:
            num = int(search_term)
            query |= Q(internal_id=num)
            query |= Q(vehicle__internal_id=num)
        except ValueError:
            pass

        try:
            dec = Decimal(search_term)
            query |= Q(amount=dec)
            query |= Q(tax=dec)
        except Exception:
            pass

        qs = qs.filter(query)
    
    # Quick search by internal_id
    if filters.internal_id:
        qs = qs.filter(internal_id=filters.internal_id)
    
    # Status filter (default: exclude inactive unless explicitly requested)
    if filters.status:
        qs = qs.filter(status=filters.status)
    else:
        qs = qs.exclude(status='inactive')
    
    # Category/subcategory filters
    # Decision 10 (26 Nov 2026): match the choice itself (its link) as well as the text copy,
    # so rows whose text is spelled differently are still found
    if filters.category:
        qs = qs.filter(Q(category=filters.category) | Q(category_fk__name=filters.category))
    if filters.subcategory:
        qs = qs.filter(Q(subcategory=filters.subcategory) | Q(subcategory_fk__name=filters.subcategory))
    
    # Currency & method filters
    if filters.currency:
        currency_match = Q(currency=filters.currency)
        label = re.fullmatch(r'\s*(.*?)\s*\(([^()]*)\)\s*', filters.currency)
        if label:
            currency_match |= Q(currency_fk__name=label.group(1), currency_fk__code=label.group(2))
        qs = qs.filter(currency_match)
    if filters.method:
        qs = qs.filter(Q(method=filters.method) | Q(payment_method__name=filters.method))
    
    # Vehicle filter (Frontend sends internal_id)
    if filters.vehicle:
        qs = qs.filter(vehicle__internal_id=filters.vehicle)
    
    # Amount range
    if filters.min_amount is not None:
        qs = qs.filter(amount__gte=filters.min_amount)
    if filters.max_amount is not None:
        qs = qs.filter(amount__lte=filters.max_amount)
    
    # Date range
    if filters.min_date:
        qs = qs.filter(date__gte=filters.min_date)
    if filters.max_date:
        qs = qs.filter(date__lte=filters.max_date)
    
    return qs


def apply_transaction_sorting(qs, filters: TransactionFilters):
    """Apply sorting to transaction queryset"""
    sort_field = filters.sort or 'internal_id'
    order = filters.order or 'desc'
    
    # Map sort field names
    sort_mapping = {
        'internal_id': 'internal_id',
        'status': 'status',
        'category': 'category',
        'subcategory': 'subcategory',
        'amount': 'amount',
        'date': 'date',
        'method': 'method',
        'vehicle': 'vehicle__make__name',
    }
    
    field = sort_mapping.get(sort_field, 'internal_id')
    if order == 'desc':
        field = f'-{field}'
    
    return qs.order_by(field)


def euro_rows_only(qs):
    """Keep only euro rows (also used by the accounting exports)."""
    # The totals are euro totals: rows in another currency are left out instead of being added as if
    # they were euros. Euro rows carry "EUR", "Euro", "Euro (EUR)", "Euro (€)" or no currency at all.
    euro_text = (
        Q(currency__isnull=True) | Q(currency='') | Q(currency__iexact='EUR') | Q(currency__iexact='Euro')
        | Q(currency__istartswith='Euro (') | Q(currency__contains='€')
    )
    other_currency_fk = Q(currency_fk__isnull=False) & ~Q(currency_fk__code__in=['EUR', '€'])
    return qs.filter(euro_text).exclude(other_currency_fk)


def calculate_financial_summary(qs):
    """Calculate financial summary for a transaction queryset"""
    # Filter out inactive transactions
    active_qs = euro_rows_only(qs.exclude(status='inactive'))

    # Calculate using Transaction classmethod
    net_revenue = Transaction.get_net_total_revenue_from_queryset(active_qs)
    net_expenses = Transaction.get_net_total_expenses_from_queryset(active_qs)
    net_difference = net_revenue - net_expenses
    
    tax_revenue = Transaction.get_tax_total_revenue_from_queryset(active_qs)
    tax_expenses = Transaction.get_tax_total_expenses_from_queryset(active_qs)
    # VAT received minus VAT paid (both are positive amounts), so net + tax = gross in every column
    tax_difference = tax_revenue - tax_expenses
    
    gross_revenue = Transaction.get_gross_total_revenue_from_queryset(active_qs)
    gross_expenses = Transaction.get_gross_total_expenses_from_queryset(active_qs)
    gross_difference = gross_revenue - gross_expenses
    
    return TransactionFinancialSummary(
        net_total_revenue=net_revenue,
        net_total_expenses=net_expenses,
        net_difference=net_difference,
        tax_total_revenue=tax_revenue,
        tax_total_expenses=tax_expenses,
        tax_difference=tax_difference,
        gross_total_revenue=gross_revenue,
        gross_total_expenses=gross_expenses,
        gross_difference=gross_difference,
    )


# =============================================================================
# Transaction CRUD Endpoints
# =============================================================================

# IMPORTANT: Static routes must be defined BEFORE parameterized routes
# to prevent /{internal_id} from capturing "choices" or "subcategories"

@router.get("/next-id", response={200: dict})
def get_next_transaction_id(request):
    """
    Get the projected next internal ID for a new transaction.
    This is a projection based on MAX(internal_id) + 1.
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Get the highest internal_id for this business
    last_transaction = Transaction.objects.filter(business=business).order_by('-internal_id').first()
    next_id = (last_transaction.internal_id + 1) if last_transaction and last_transaction.internal_id else 1
    
    return {"next_id": next_id}


@router.get("/choices", response=TransactionChoices)
def get_transaction_choices(
    request,
    current_method_id: Optional[int] = None,
    current_category_id: Optional[int] = None,
    current_currency_id: Optional[int] = None,
):
    """
    Get all form dropdown options.
    Called once when the transaction form loads.
    """
    require_transactions_access(request)
    business = get_user_business(request)
    t_filter = Q(transactions__business=business)
    
    # Get category choices from Category model (include current inactive choice if editing an older row)
    category_query = Q(business=business, is_active=True)
    if current_category_id:
        category_query |= Q(business=business, id=current_category_id)
    categories = Category.objects.filter(category_query).annotate(
        usage_count=Count('transactions', filter=t_filter)
    ).order_by('-usage_count', 'name')
    category_choices = [
        {"value": str(c.id), "label": c.name}
        for c in categories
    ]
    
    # Get method choices from PaymentMethod model (dynamic, user-created, scoped to transactions)
    method_query = Q(business=business, is_active=True, applies_to_transactions=True)
    if current_method_id:
        method_query |= Q(business=business, id=current_method_id)
    methods = PaymentMethod.objects.filter(method_query).annotate(
        usage_count=Count('transactions', filter=t_filter)
    ).order_by('-usage_count', 'name')
    method_choices = [
        {
            "value": str(m.id), 
            "label": m.name
        }
        for m in methods
    ]
    
    # Get currency choices from Currency model (include current inactive choice if editing)
    currency_query = Q(business=business, is_active=True)
    if current_currency_id:
        currency_query |= Q(business=business, id=current_currency_id)
    currencies = Currency.objects.filter(currency_query).annotate(
        usage_count=Count('transactions', filter=t_filter)
    ).order_by('-usage_count', 'name')
    currency_choices = [
        {"value": str(c.id), "label": f"{c.name} ({c.code})"}
        for c in currencies
    ]
    
    # Get vehicles for this business
    vehicles = Vehicle.objects.filter(business=business).exclude(status='inactive').order_by('-internal_id')
    vehicle_choices = [
        {"value": v.internal_id, "label": str(v)}  # Use internal_id for vehicle routes
        for v in vehicles
    ]
    
    return TransactionChoices(
        category_choices=category_choices,
        method_choices=method_choices,
        currency_choices=currency_choices,
        vehicle_choices=vehicle_choices,
    )


@router.get("/subcategories/{category_id}", response=SubcategoriesResponse)
def get_subcategories(request, category_id: int, current_subcategory_id: Optional[int] = None):
    """
    Get subcategories for a specific category by ID.
    Returns subcategories from the Subcategory model (plus current inactive one if editing).
    """
    require_transactions_access(request)
    business = get_user_business(request)
    t_filter = Q(transactions__business=business)
    
    sub_query = Q(business=business, category_id=category_id, is_active=True)
    if current_subcategory_id:
        sub_query |= Q(business=business, category_id=category_id, id=current_subcategory_id)
    subcategories = Subcategory.objects.filter(sub_query).annotate(
        usage_count=Count('transactions', filter=t_filter)
    ).order_by('-usage_count', 'name')
    
    # Return list of subcategory objects with id and name
    subcategory_list = [
        {"id": s.id, "name": s.name}
        for s in subcategories
    ]
    
    return SubcategoriesResponse(subcategories=subcategory_list)


@router.post("/choices/category", response={201: dict, 400: ErrorResponse})
def create_category(request, name: str = Form(...)):
    """
    Create a new transaction category.
    Validates uniqueness within the business (active records only).
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Check if category already exists (active only)
    if Category.objects.filter(business=business, name__iexact=name.strip(), is_active=True).exists():
        return 400, ErrorResponse(message=f"Category '{name}' already exists")
    
    # Create new category
    category = Category.objects.create(
        business=business,
        name=name.strip(),
        is_active=True
    )
    
    return 201, {"id": category.id, "name": category.name}


@router.post("/choices/subcategory", response={201: dict, 400: ErrorResponse})
def create_subcategory(request, name: str = Form(...), category_id: int = Form(...)):
    """
    Create a new subcategory under a specific category.
    Validates uniqueness within the category (active records only).
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Get the parent category
    category = get_object_or_404(Category, id=category_id, business=business)
    
    # Check if subcategory already exists within this category (active only)
    if Subcategory.objects.filter(
        business=business,
        category=category,
        name__iexact=name.strip(),
        is_active=True
    ).exists():
        return 400, ErrorResponse(message=f"Subcategory '{name}' already exists in this category")
    
    # Create new subcategory
    subcategory = Subcategory.objects.create(
        business=business,
        category=category,
        name=name.strip(),
        is_active=True
    )
    
    return 201, {"id": subcategory.id, "name": subcategory.name}


@router.post("/choices/method", response={201: dict, 400: ErrorResponse})
def create_method(request, name: str = Form(...)):
    """
    Create a new payment method scoped to transactions.
    Validates uniqueness within the business (active records only).
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Check if method already exists (active only)
    if PaymentMethod.objects.filter(business=business, name__iexact=name.strip(), is_active=True).exists():
        return 400, ErrorResponse(message=f"Payment method '{name}' already exists")
    
    # Create new method scoped strictly to transactions
    method = PaymentMethod.objects.create(
        business=business,
        name=name.strip(),
        is_active=True,
        applies_to_buy=False,
        applies_to_sale=False,
        applies_to_transactions=True,
    )
    
    return 201, {
        "id": method.id, 
        "name": method.name,
        "applies_to_buy": method.applies_to_buy,
        "applies_to_sale": method.applies_to_sale,
        "applies_to_transactions": method.applies_to_transactions,
    }


@router.post("/choices/currency", response={201: dict, 400: ErrorResponse})
def create_currency(request, name: str = Form(...), code: str = Form(...)):
    """
    Create a new currency.
    Validates uniqueness by code within the business (active records only).
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Check if currency already exists by code (active only)
    if Currency.objects.filter(business=business, code__iexact=code.strip(), is_active=True).exists():
        return 400, ErrorResponse(message=f"Currency with code '{code}' already exists")
    
    # Create new currency
    currency = Currency.objects.create(
        business=business,
        name=name.strip(),
        code=code.strip().upper(),
        is_active=True
    )
    
    return 201, {"id": currency.id, "name": f"{currency.name} ({currency.code})"}


@router.get("/", response=TransactionsResponse)
def list_transactions(request, filters: TransactionFilters = Query(...)):
    """
    List transactions with filtering, sorting, and pagination.
    Returns both paginated transactions and financial summary.
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # DEBUG: Log what we're querying
    
    # Base queryset
    qs = Transaction.objects.filter(business=business).select_related(
        'vehicle',
        'vehicle__make',
        'vehicle__model',
        'category_fk',
        'subcategory_fk',
    )
    
    # DEBUG: Log count before filters
    
    # Apply filters
    qs = apply_transaction_filters(qs, filters)
    
    # DEBUG: Log count after filters
    
    # Calculate financial summary BEFORE pagination (on filtered results)
    financial_summary = calculate_financial_summary(qs)
    
    # Apply sorting
    qs = apply_transaction_sorting(qs, filters)
    
    # Paginate
    paginator = Paginator(qs, filters.per_page)
    page_obj = paginator.get_page(filters.page)
    
    # Serialize
    items = [serialize_transaction_list(tx) for tx in page_obj.object_list]
    
    # DEBUG: Log items count
    
    return TransactionsResponse(
        transactions=PaginatedTransactions(
            total=paginator.count,
            page=filters.page,
            per_page=filters.per_page,
            pages=paginator.num_pages,
            items=items,
        ),
        financial_summary=financial_summary,
    )


@router.get("/export-pdf")
def export_transactions_pdf(request, filters: TransactionFilters = Query(...)):
    """
    Export filtered transactions as a PDF summary report.
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Base queryset
    qs = Transaction.objects.filter(business=business).select_related(
        'vehicle', 'vehicle__make', 'vehicle__model', 'category_fk', 'subcategory_fk'
    )
    
    # Apply same filters and sorting as the list view
    qs = apply_transaction_filters(qs, filters)
    qs = apply_transaction_sorting(qs, filters)
    
    # Describe the filters (besides the date range) so the PDF says which rows its totals cover
    status_labels = {"confirmed": "Bestätigt", "review_required": "Prüfung erforderlich", "inactive": "Inaktiv"}
    filter_summary = []
    if filters.search:
        filter_summary.append(f"Suche: {filters.search}")
    if filters.internal_id:
        filter_summary.append(f"Transaktion: #{filters.internal_id}")
    if filters.status:
        filter_summary.append(f"Status: {status_labels.get(filters.status, filters.status)}")
    if filters.category:
        filter_summary.append(f"Kategorie: {filters.category}")
    if filters.subcategory:
        filter_summary.append(f"Unterkategorie: {filters.subcategory}")
    if filters.method:
        filter_summary.append(f"Zahlungsmethode: {filters.method}")
    if filters.currency:
        filter_summary.append(f"Währung: {filters.currency}")
    if filters.vehicle:
        filter_summary.append(f"Fahrzeug: #{filters.vehicle}")
    if filters.min_amount is not None:
        filter_summary.append(f"Betrag ab: {filters.min_amount}")
    if filters.max_amount is not None:
        filter_summary.append(f"Betrag bis: {filters.max_amount}")

    # Generate the PDF
    from .pdf_generators.transaction_pdfs import generate_transactions_summary_pdf
    # The PDF module is deployed separately (private repo); pass the filters only if that version accepts them
    import inspect
    extra = {}
    if 'filter_summary' in inspect.signature(generate_transactions_summary_pdf).parameters:
        extra['filter_summary'] = filter_summary
    pdf_buffer = generate_transactions_summary_pdf(
        business=business,
        transactions_queryset=qs,
        start_date=filters.min_date,
        end_date=filters.max_date,
        **extra,
    )
    
    # Filename
    filename = f"Kontoauszug_{business.name.replace(' ', '_')}"
    if filters.min_date: filename += f"_{filters.min_date}"
    if filters.max_date: filename += f"_{filters.max_date}"
    filename += ".pdf"
    
    response = FileResponse(pdf_buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


@router.get("/{internal_id}", response={200: TransactionDetail, 404: ErrorResponse})
def get_transaction(request, internal_id: int):
    """Get single transaction details by internal ID"""
    require_transactions_access(request)
    business = get_user_business(request)
    
    tx = get_object_or_404(
        Transaction.objects.select_related('vehicle', 'category_fk', 'subcategory_fk', 'payment_method', 'currency_fk'),
        business=business,
        internal_id=internal_id,
    )
    
    return 200, serialize_transaction_detail(tx, business)


def _apply_category_and_subcategory(business, tx: Transaction, data: dict) -> Optional[str]:
    """Keep category_fk/category and subcategory_fk/subcategory synchronized on writes.

    Returns an error message string if an explicit subcategory_id does not match the category, else None.
    """
    prev_cat_id = tx.category_fk_id
    category_updated = False

    if 'category_id' in data:
        cat_id = data.pop('category_id')
        category_updated = True
        data.pop('category', None)
        if cat_id:
            cat = get_object_or_404(Category, business=business, id=cat_id)
            tx.category_fk = cat
            tx.category = cat.name
        else:
            tx.category_fk = None
            tx.category = None
            tx.subcategory_fk = None
            tx.subcategory = None
            data.pop('subcategory', None)
            data.pop('subcategory_id', None)
    elif 'category' in data:
        raw_cat = data.pop('category')
        category_updated = True
        clean_cat = raw_cat.strip() if isinstance(raw_cat, str) else ''
        if clean_cat:
            cat = Category.objects.filter(
                business=business, name__iexact=clean_cat
            ).order_by('-is_active', 'id').first()
            if cat:
                tx.category_fk = cat
                tx.category = cat.name
            else:
                tx.category_fk = None
                tx.category = clean_cat
        else:
            tx.category_fk = None
            tx.category = None
            tx.subcategory_fk = None
            tx.subcategory = None
            data.pop('subcategory', None)
            data.pop('subcategory_id', None)

    if category_updated and tx.subcategory_fk_id and tx.category_fk_id != prev_cat_id:
        if tx.subcategory_fk.category_id != tx.category_fk_id:
            tx.subcategory_fk = None
            tx.subcategory = None

    if 'subcategory_id' in data:
        sub_id = data.pop('subcategory_id')
        data.pop('subcategory', None)
        if sub_id:
            sub = get_object_or_404(Subcategory, business=business, id=sub_id)
            if tx.category_fk_id and sub.category_id != tx.category_fk_id:
                return "Subcategory does not belong to selected category"
            if not tx.category_fk_id:
                tx.category_fk = sub.category
                tx.category = sub.category.name
            tx.subcategory_fk = sub
            tx.subcategory = sub.name
        else:
            tx.subcategory_fk = None
            tx.subcategory = None
    elif 'subcategory' in data:
        raw_sub = data.pop('subcategory')
        clean_sub = raw_sub.strip() if isinstance(raw_sub, str) else ''
        if clean_sub:
            sub_qs = Subcategory.objects.filter(business=business, name__iexact=clean_sub)
            if tx.category_fk_id:
                sub_qs = sub_qs.filter(category_id=tx.category_fk_id)
            sub = sub_qs.order_by('-is_active', 'id').first()
            if sub:
                tx.subcategory_fk = sub
                tx.subcategory = sub.name
                if not tx.category_fk_id:
                    tx.category_fk = sub.category
                    tx.category = sub.category.name
            else:
                tx.subcategory_fk = None
                tx.subcategory = clean_sub
        else:
            tx.subcategory_fk = None
            tx.subcategory = None
    return None


@router.post("/", response={201: TransactionDetail, 400: ErrorResponse})
def create_transaction(request, payload: TransactionCreate):
    """Create a new transaction"""
    require_transactions_access(request)
    business = get_user_business(request)
    
    # Resolve payment_method if payment_method_id or method is provided
    payment_method = None
    if payload.payment_method_id:
        payment_method = PaymentMethod.objects.filter(business=business, id=payload.payment_method_id).first()
    elif payload.method:
        payment_method = PaymentMethod.objects.filter(business=business, name__iexact=payload.method.strip()).first()
        if not payment_method:
            payment_method = PaymentMethod.objects.filter(business=business, name__icontains=payload.method.strip()).first()

    method_val = payload.method
    if payment_method and not method_val:
        method_val = payment_method.name

    vehicle = None
    if payload.vehicle_id:
        vehicle = get_object_or_404(Vehicle, business=business, internal_id=payload.vehicle_id)

    tx = Transaction(
        business=business,
        amount=payload.amount,
        currency=payload.currency,
        tax=payload.tax,
        date=payload.date,
        method=method_val,
        payment_method=payment_method,
        from_or_to=payload.from_or_to,
        description=payload.description,
        internal_comments=payload.internal_comments,
        vehicle=vehicle,
    )
    cat_data = {}
    if payload.category_id is not None:
        cat_data['category_id'] = payload.category_id
    elif payload.category is not None:
        cat_data['category'] = payload.category
    if payload.subcategory_id is not None:
        cat_data['subcategory_id'] = payload.subcategory_id
    elif payload.subcategory is not None:
        cat_data['subcategory'] = payload.subcategory
    err = _apply_category_and_subcategory(business, tx, cat_data)
    if err:
        return 400, ErrorResponse(detail=err)

    tx.save()
    
    # Log the create action
    log_activity(
        request,
        action='create',
        entity_type='transaction',
        entity_id=tx.internal_id,
        entity_name=f"Transaction #{tx.internal_id}"
    )
    
    return 201, serialize_transaction_detail(tx, business)


@router.put("/{internal_id}", response={200: TransactionDetail, 400: ErrorResponse, 404: ErrorResponse})
def update_transaction(request, internal_id: int, payload: TransactionUpdate):
    """Update transaction details. Only provided fields will be updated."""
    require_transactions_access(request)
    business = get_user_business(request)
    
    tx = get_object_or_404(Transaction, business=business, internal_id=internal_id)
    
    # Update only provided fields
    update_data = payload.dict(exclude_unset=True)

    err = _apply_category_and_subcategory(business, tx, update_data)
    if err:
        return 400, ErrorResponse(detail=err)
    
    # Handle vehicle FK specially - NOTE: frontend sends internal_id as vehicle_id
    if 'vehicle_id' in update_data:
        vehicle_internal_id = update_data.pop('vehicle_id')
        if vehicle_internal_id:
            tx.vehicle = get_object_or_404(Vehicle, business=business, internal_id=vehicle_internal_id)
        else:
            tx.vehicle = None

    # Handle payment_method FK
    if 'payment_method_id' in update_data:
        pm_id = update_data.pop('payment_method_id')
        if pm_id:
            pm = PaymentMethod.objects.filter(business=business, id=pm_id).first()
            tx.payment_method = pm
            if pm:
                tx.method = pm.name
        else:
            tx.payment_method = None
    elif 'method' in update_data:
        method_val = update_data.get('method')
        if method_val:
            pm = PaymentMethod.objects.filter(business=business, name__iexact=method_val.strip()).first()
            if not pm:
                pm = PaymentMethod.objects.filter(business=business, name__icontains=method_val.strip()).first()
            if pm:
                tx.payment_method = pm
    
    # Apply other updates
    for field, value in update_data.items():
        setattr(tx, field, value)
    
    # Auto-compute status on field edit if not explicitly set
    if 'status' not in update_data and tx.status != 'inactive':
        has_category = bool((tx.category and str(tx.category).strip()) or tx.category_fk_id)
        has_subcategory = bool((tx.subcategory and str(tx.subcategory).strip()) or tx.subcategory_fk_id)
        has_tax = tx.tax is not None
        has_date = bool(tx.date)
        has_method = bool((tx.method and str(tx.method).strip()) or tx.payment_method_id)
        has_from_or_to = bool(tx.from_or_to and str(tx.from_or_to).strip())
        has_amount = tx.amount is not None
        has_currency = bool((tx.currency and str(tx.currency).strip()) or tx.currency_fk_id)

        all_mandatory = (has_category and has_subcategory and has_tax and
                         has_date and has_method and has_from_or_to and
                         has_amount and has_currency)
        if all_mandatory:
            tx.status = 'confirmed'
        else:
            tx.status = 'review_required'

    tx.save()
    
    # Log the update action
    log_activity(
        request,
        action='update',
        entity_type='transaction',
        entity_id=tx.internal_id,
        entity_name=f"Transaction #{tx.internal_id}"
    )
    
    return 200, serialize_transaction_detail(tx, business)


@router.post("/{internal_id}/status", response={200: TransactionDetail, 400: ErrorResponse, 404: ErrorResponse})
def update_transaction_status(request, internal_id: int, payload: TransactionStatusUpdate):
    """Explicitly change the status of a transaction (e.g. from footer buttons)"""
    require_transactions_access(request)
    business = get_user_business(request)
    tx = get_object_or_404(Transaction, business=business, internal_id=internal_id)
    
    new_status = payload.status
    if new_status not in ['confirmed', 'review_required', 'inactive']:
        return 400, ErrorResponse(message=f"Invalid status '{new_status}'")
    
    # Check mandatory fields if setting to confirmed
    if new_status == 'confirmed':
        has_category = bool((tx.category and str(tx.category).strip()) or tx.category_fk_id)
        has_subcategory = bool((tx.subcategory and str(tx.subcategory).strip()) or tx.subcategory_fk_id)
        has_tax = tx.tax is not None
        has_date = bool(tx.date)
        has_method = bool((tx.method and str(tx.method).strip()) or tx.payment_method_id)
        has_from_or_to = bool(tx.from_or_to and str(tx.from_or_to).strip())
        has_amount = tx.amount is not None
        has_currency = bool((tx.currency and str(tx.currency).strip()) or tx.currency_fk_id)
        
        all_mandatory = (has_category and has_subcategory and has_tax and
                         has_date and has_method and has_from_or_to and
                         has_amount and has_currency)
        if not all_mandatory:
            return 400, ErrorResponse(message="All mandatory fields must be filled to set status to confirmed")
    
    old_status = tx.status
    tx.status = new_status
    tx.save()
    
    # Log the status change
    old_status_de = TX_STATUS_MAP_DE.get(old_status, old_status)
    new_status_de = TX_STATUS_MAP_DE.get(new_status, new_status)
    log_activity(
        request,
        action='status_change',
        entity_type='transaction',
        entity_id=tx.internal_id,
        entity_name=f"Transaction #{tx.internal_id}",
        details={
            "en": f"Status changed from {old_status} to {new_status}",
            "de": f"Status geändert von {old_status_de} auf {new_status_de}"
        }
    )
    
    return 200, serialize_transaction_detail(tx, business)


@router.delete("/{internal_id}", response={200: SuccessResponse, 403: ErrorResponse, 404: ErrorResponse})
def delete_transaction(request, internal_id: int, force_cascade: bool = False, unlink_delete: bool = False, delete_mode: Optional[str] = None):
    """Conditionally delete a transaction:
    - cascade: permanently deletes transaction
    - unlink_delete: detaches from vehicle and permanently deletes transaction (vehicle preserved intact)
    - deactivate / default: soft deactivation to inactive (or hard delete if zero history)
    """
    require_transactions_access(request)
    business = get_user_business(request)
    
    tx = get_object_or_404(Transaction, business=business, internal_id=internal_id)
    dep_check = check_entity_dependencies(business, "transaction", internal_id)
    
    is_cascade = (delete_mode == 'cascade') or force_cascade
    is_unlink_delete = (delete_mode == 'unlink_delete') or unlink_delete
    
    if is_cascade:
        if not getattr(request.user, 'is_manager', False):
            return 403, {"detail": "Only managers can execute a cascade permanent deletion."}
        tx.delete()
        log_activity(
            request,
            action='permanent_delete_cascade',
            entity_type='transaction',
            entity_id=internal_id,
            entity_name=f"Transaction #{internal_id}",
            details={
                "en": f"Transaction #{internal_id} permanently deleted (cascade override)",
                "de": f"Transaktion #{internal_id} endgültig gelöscht (Kaskaden-Überschreibung)"
            }
        )
        return 200, SuccessResponse(message="Transaction permanently deleted", action="deleted")

    if is_unlink_delete:
        execute_unlink_and_delete(business, "transaction", internal_id)
        log_activity(
            request,
            action='permanent_delete_transaction',
            entity_type='transaction',
            entity_id=internal_id,
            entity_name=f"Transaction #{internal_id}",
            details={
                "en": f"Transaction #{internal_id} unlinked from vehicle and permanently deleted",
                "de": f"Transaktion #{internal_id} vom Fahrzeug getrennt und endgültig gelöscht"
            }
        )
        return 200, SuccessResponse(message="Transaction permanently deleted (vehicle preserved)", action="deleted")

    if dep_check["can_hard_delete"]:
        tx.delete()
        log_activity(
            request,
            action='delete',
            entity_type='transaction',
            entity_id=internal_id,
            entity_name=f"Transaction #{internal_id}",
            details={
                "en": f"Transaction #{internal_id} permanently deleted",
                "de": f"Transaktion #{internal_id} endgültig gelöscht"
            }
        )
        return 200, SuccessResponse(message="Transaction permanently deleted", action="deleted")
    else:
        tx.status = 'inactive'
        tx.save()
        log_activity(
            request,
            action='delete',
            entity_type='transaction',
            entity_id=tx.internal_id,
            entity_name=f"Transaction #{tx.internal_id}",
            details={"en": "Status changed to inactive", "de": "Status auf Inaktiv geändert"}
        )
        return 200, SuccessResponse(message="Transaction deactivated successfully", action="deactivated")



@router.post("/{internal_id}/activate", response={200: SuccessResponse, 404: ErrorResponse})
def activate_transaction(request, internal_id: int):
    """Reactivate an inactive transaction"""
    require_transactions_access(request)
    business = get_user_business(request)
    
    tx = get_object_or_404(Transaction, business=business, internal_id=internal_id)
    tx.status = 'review_required'
    tx.save()
    
    # Log the status change
    log_activity(
        request,
        action='status_change',
        entity_type='transaction',
        entity_id=tx.internal_id,
        entity_name=f"Transaction #{tx.internal_id}",
        details={
            "en": "Reactivated (inactive → review_required)",
            "de": "Reaktiviert (Inaktiv → Prüfung erforderlich)"
        }
    )
    
    return 200, SuccessResponse(message="Transaction activated successfully")

@router.get("/{internal_id}/pdf")
def download_transaction_pdf(request, internal_id: int):
    """Download a single transaction as PDF"""
    require_transactions_access(request)
    business = get_user_business(request)
    tx = get_object_or_404(Transaction, business=business, internal_id=internal_id)

    from .pdf_generators.transaction_pdfs import generate_transaction_pdf_with_data
    pdf_buffer = generate_transaction_pdf_with_data(tx, business)

    filename = f"Transaction_{tx.internal_id}.pdf"
    response = FileResponse(pdf_buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


# =============================================================================
# CSV Import Endpoint
# =============================================================================

@router.post("/import/csv/", response={200: ImportTransactionsResponse, 400: ErrorResponse})
def import_transactions_csv(
    request,
    transactions_file: UploadedFile = File(...),
    method: str = Form(...),
    is_auto_sync: bool = Form(False),
):
    """
    Import transactions from a bank file (kept for the upload window and the desktop folder sync).

    Since 28 Nov 2026 this is a thin wrapper over manager.bank_import.service.import_file: the format is found from
    the file's content, the import itself (keys, matching, saving, activity log) lives in manager/bank_import/.
    The notes below describe the behaviour, which is unchanged except that identical rows without a bank ID are now
    counted ("#2", "#3") instead of dropped, and a row with a new bank ID can match a stored row with the same date,
    amount and name.

    Import transactions from a StarMoney CSV export file.

    OPTIMIZED for large files (5000+ rows):
    - Pre-loads currencies into memory (avoids N queries)
    - Pre-loads existing transactions as dict for O(1) lookup
    - Uses bulk_create for new transactions + bulk_update for duplicates
    - Wrapped in atomic transaction

    UPSERT BEHAVIOR:
    - Hash key = date|amount|counterparty|description (method NOT included)
    - When the file has the bank's booking ID column (camtTxId), that ID is the key instead,
      with the amount as a safety check; rows stored earlier under the hash key are still recognised
    - New rows: bulk_create with assigned internal_id
    - Duplicate rows: bulk_update the method field to the user's current selection
    - This allows users to re-import the same file with a different bank/method

    StarMoney Export Format:
    - Encoding: UTF-8
    - Delimiter: Semicolon (;)
    - Decimal: Comma (,) e.g., 1.000,00 or -50,50
    - Thousand separator: Dot (.)

    Required Columns (German headers):
    - Buchungstag: Date in DD.MM.YYYY format (e.g., 17.1.2023)
    - Begünstigter/Absender - Name: Counterparty name
    - Betrag: Amount (includes sign: positive=incoming, negative=outgoing)
    - Betrag - Währung: Currency code (e.g., EUR, USD)
    - Verwendungszweckzeile 1: Description/purpose
    """
    require_transactions_access(request)
    from .bank_import import service as bank_import_service
    from .bank_import.rows import BankFileError

    business = get_user_business(request)

    # =========================================================================
    # Resolve PaymentMethod ID to name
    # The frontend sends the PaymentMethod.id, but we need to store the name
    # =========================================================================
    method_name = None
    payment_method = None
    if method:
        try:
            payment_method = PaymentMethod.objects.filter(
                business=business,
                id=int(method),
                is_active=True
            ).first()
            if payment_method:
                method_name = payment_method.name
            else:
                # Fallback: Maybe it's the actual method key (e.g., 'sparkasse')
                method_name = method
        except (ValueError, TypeError):
            # If method is not a valid ID, use it directly as the name
            method_name = method

    try:
        file_content = transactions_file.read()
    except Exception:
        return 400, ErrorResponse(detail="Please upload a valid CSV file (UTF-8 or ANSI/CP1252 encoded).")

    try:
        outcome = bank_import_service.import_file(
            business=business,
            user=getattr(request, 'user', None),
            data=file_content,
            filename=getattr(transactions_file, 'name', '') or '',
            payment_method=payment_method,
            method_name=method_name,
            source="folder" if is_auto_sync else "upload",
            is_auto_sync=is_auto_sync,
        )
    except BankFileError as e:
        return 400, ErrorResponse(detail=e.detail)

    return 200, ImportTransactionsResponse(
        success=True,
        message=outcome.message,
        created_count=outcome.created_count,
        updated_count=outcome.updated_count,
        error_count=outcome.error_count
    )


