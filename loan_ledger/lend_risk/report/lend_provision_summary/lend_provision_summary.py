"""Provisions by asset class: what the rules require against what is held."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.reports import LOAN_FILTERS, conditions
from loan_ledger.utils.risk import rules


def execute(filters=None):
	filters = frappe._dict(filters or {})
	where, values = conditions(filters, LOAN_FILTERS)
	by_class = {r["classification"]: r for r in rules()}
	order = {
		r["classification"]: i
		for i, r in enumerate(sorted(rules(), key=lambda x: int(x.get("from_days") or 0)))
	}
	rows = frappe.db.sql(
		f"""select coalesce(l.classification, '') as classification, count(*) as loans, sum(l.principal_outstanding) as outstanding,
			sum(l.provision_held) as held
		from `tabLend Loan` l where l.docstatus = 1 and l.status = 'Active' {where} group by classification""",
		values,
		as_dict=True,
	)
	for r in rows:
		rule = by_class.get(r.classification) or {}
		r.is_npa = rule.get("is_npa") or 0
		r.rate = flt(rule.get("provision_percent"))
		r.required = calc.provision(r.outstanding, r.rate)
		r.gap = flt(r.required - flt(r.held), 2)
	rows.sort(key=lambda r: order.get(r.classification, 99))
	columns = [
		{"fieldname": "classification", "label": _("Class"), "fieldtype": "Data", "width": 140},
		{"fieldname": "is_npa", "label": _("Non-Performing"), "fieldtype": "Check", "width": 110},
		{"fieldname": "loans", "label": _("Loans"), "fieldtype": "Int", "width": 80},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "rate", "label": _("Rate (%)"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "required", "label": _("Required"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "held", "label": _("Held"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "gap", "label": _("To Book"), "fieldtype": "Currency", "width": 130},
	]
	return columns, rows
