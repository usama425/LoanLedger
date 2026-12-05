"""One loan's account: what was charged, what was paid and the balance after each line."""

import frappe
from frappe import _

from loan_ledger.utils.jinja import lend_statement


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("loan"):
		return [], []
	frappe.get_doc("Lend Loan", filters.loan).check_permission("read")
	rows = lend_statement(filters.loan)
	columns = [
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "text", "label": _("Details"), "fieldtype": "Data", "width": 280},
		{"fieldname": "ref", "label": _("Reference"), "fieldtype": "Data", "width": 160},
		{"fieldname": "debit", "label": _("Charged"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "credit", "label": _("Paid"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "balance", "label": _("Balance"), "fieldtype": "Currency", "width": 130},
	]
	return columns, rows
