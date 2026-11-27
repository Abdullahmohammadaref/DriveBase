"""
Who may see what (27 Nov 2026, full app check item A2).

- Managers and superusers see everything.
- Employees see bank transactions only with "transactions access" switched on,
  and the people & companies list only with "people & companies access" switched on.
- Accounting exports, the cash book and issuing/cancelling e-invoices: managers, and employees with
  "accounting access" switched on (added 27 Nov 2026 so the manager can allow it for some employees).

Handlers call the require_* helpers first; they raise a 403 with the usual {"detail": ...} body.
"""
from ninja.errors import HttpError


def is_manager(user) -> bool:
    return bool(getattr(user, 'is_manager', False) or getattr(user, 'is_superuser', False))


def can_see_transactions(user) -> bool:
    return is_manager(user) or bool(getattr(user, 'transactions_access', False))


def can_see_legal_entities(user) -> bool:
    return is_manager(user) or bool(getattr(user, 'legal_entities_access', False))


def can_use_accounting(user) -> bool:
    return is_manager(user) or bool(getattr(user, 'accounting_access', False))


def require_accounting_access(request) -> None:
    if not can_use_accounting(request.user):
        raise HttpError(403, "You have no access to accounting and e-invoices. Ask your manager.")


def require_manager(request, detail: str = "Only managers can do this.") -> None:
    if not is_manager(request.user):
        raise HttpError(403, detail)


def require_transactions_access(request) -> None:
    if not can_see_transactions(request.user):
        raise HttpError(403, "You have no access to transactions. Ask your manager.")


def require_legal_entities_access(request) -> None:
    if not can_see_legal_entities(request.user):
        raise HttpError(403, "You have no access to people and companies. Ask your manager.")


def visible_activity_logs(qs, user):
    """Hide log entries about areas the user has no access to."""
    if not can_see_transactions(user):
        qs = qs.exclude(entity_type='transaction')
    if not can_see_legal_entities(user):
        qs = qs.exclude(entity_type='legal_entity')
    return qs
