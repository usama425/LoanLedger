"""LoanLedger Settings, cached for the request."""

import frappe
from frappe.utils import cint, flt

SETTINGS = "LoanLedger Settings"


def get_settings():
	return frappe.get_cached_doc(SETTINGS)


def setting(fieldname: str, default=None):
	value = get_settings().get(fieldname)
	return default if value in (None, "") else value


def setting_int(fieldname: str, default: int = 0) -> int:
	value = get_settings().get(fieldname)
	return default if value in (None, "") else cint(value)


def setting_float(fieldname: str, default: float = 0.0) -> float:
	value = get_settings().get(fieldname)
	return default if value in (None, "") else flt(value)


def _cache() -> dict:
	if not hasattr(frappe.local, "loan_ledger_cache"):
		frappe.local.loan_ledger_cache = {}
	return frappe.local.loan_ledger_cache


def request_cache(key: str) -> dict:
	"""A dict that lives for the current request (or test), for lookups done many times."""
	return _cache().setdefault(key, {})


def clear_cache():
	if hasattr(frappe.local, "loan_ledger_cache"):
		del frappe.local.loan_ledger_cache


def default_company() -> str | None:
	return (
		setting("company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
		or frappe.db.get_value("Company", {}, "name", order_by="creation asc")
	)
