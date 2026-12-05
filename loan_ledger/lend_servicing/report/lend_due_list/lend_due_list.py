"""Instalments falling due in a period (and, optionally, everything overdue), for the collection round."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.reports import LOAN_FILTERS, conditions, period


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period(filters, 7)
	where, values = conditions(filters, {**LOAN_FILTERS, "lending_group": "l.lending_group"})
	values.update(from_date=from_date, to_date=to_date)
	window = "i.due_date between %(from_date)s and %(to_date)s"
	if filters.get("include_overdue"):
		window = f"({window} or (i.due_date < %(from_date)s and i.status in ('Overdue', 'Penalty Due')))"
	rows = frappe.db.sql(
		f"""select i.due_date, l.name as loan, l.borrower, l.borrower_name, b.mobile_no, l.lending_group, l.loan_officer,
			i.instalment, i.principal, i.interest, i.total,
			(i.principal + i.interest - i.paid_principal - i.paid_interest) as unpaid,
			(i.penalty - i.paid_penalty - i.waived_penalty) as penalty, i.status, l.days_past_due
		from `tabLend Instalment` i join `tabLend Loan` l on l.name = i.parent and i.parenttype = 'Lend Loan'
		left join `tabLend Borrower` b on b.name = l.borrower
		where l.docstatus = 1 and l.status = 'Active' and {window} {where}
		order by i.due_date, l.borrower_name""",
		values,
		as_dict=True,
	)
	if not filters.get("show_paid"):
		rows = [r for r in rows if flt(r.unpaid) > 0.005 or flt(r.penalty) > 0.005]
	for r in rows:
		r.to_collect = flt(flt(r.unpaid) + flt(r.penalty), 2)
	columns = [
		{"fieldname": "due_date", "label": _("Due"), "fieldtype": "Date", "width": 100},
		{"fieldname": "loan", "label": _("Loan"), "fieldtype": "Link", "options": "Lend Loan", "width": 140},
		{"fieldname": "borrower_name", "label": _("Borrower"), "fieldtype": "Data", "width": 170},
		{"fieldname": "mobile_no", "label": _("Mobile"), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "lending_group",
			"label": _("Group"),
			"fieldtype": "Link",
			"options": "Lend Group",
			"width": 120,
		},
		{"fieldname": "instalment", "label": _("No"), "fieldtype": "Int", "width": 50},
		{"fieldname": "total", "label": _("Instalment"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "unpaid", "label": _("Unpaid"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "penalty", "label": _("Penalty"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "to_collect", "label": _("To Collect"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "days_past_due", "label": _("Loan Days Past Due"), "fieldtype": "Int", "width": 90},
		{
			"fieldname": "loan_officer",
			"label": _("Officer"),
			"fieldtype": "Link",
			"options": "User",
			"width": 140,
		},
	]
	return columns, rows
