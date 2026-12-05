"""Every payment received in a period and how it was applied."""

import frappe
from frappe import _

from loan_ledger.utils.reports import LOAN_FILTERS, conditions, period


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period(filters, 30)
	where, values = conditions(
		filters, {**LOAN_FILTERS, "repayment_type": "r.repayment_type", "collected_by": "r.collected_by"}
	)
	values.update(from_date=from_date, to_date=to_date)
	rows = frappe.db.sql(
		f"""select r.posting_date, r.name, r.loan, l.borrower_name, l.product, r.repayment_type, r.amount, r.principal_paid,
			r.interest_paid, r.broken_period_interest, r.penalty_paid, r.prepayment_fee, r.recovery, r.mode_of_payment,
			r.collected_by, r.journal_entry
		from `tabLend Repayment` r join `tabLend Loan` l on l.name = r.loan
		where r.docstatus = 1 and r.posting_date between %(from_date)s and %(to_date)s {where}
		order by r.posting_date, r.name""",
		values,
		as_dict=True,
	)
	columns = [
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "name",
			"label": _("Repayment"),
			"fieldtype": "Link",
			"options": "Lend Repayment",
			"width": 150,
		},
		{"fieldname": "loan", "label": _("Loan"), "fieldtype": "Link", "options": "Lend Loan", "width": 140},
		{"fieldname": "borrower_name", "label": _("Borrower"), "fieldtype": "Data", "width": 170},
		{"fieldname": "repayment_type", "label": _("Type"), "fieldtype": "Data", "width": 120},
		{"fieldname": "amount", "label": _("Received"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "principal_paid", "label": _("Principal"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "interest_paid", "label": _("Interest"), "fieldtype": "Currency", "width": 100},
		{
			"fieldname": "broken_period_interest",
			"label": _("Settlement Interest"),
			"fieldtype": "Currency",
			"width": 110,
		},
		{"fieldname": "penalty_paid", "label": _("Penalty"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "prepayment_fee", "label": _("Prepayment Fee"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "recovery", "label": _("Recovery"), "fieldtype": "Currency", "width": 100},
		{
			"fieldname": "mode_of_payment",
			"label": _("Mode"),
			"fieldtype": "Link",
			"options": "Mode of Payment",
			"width": 110,
		},
		{
			"fieldname": "collected_by",
			"label": _("Collected By"),
			"fieldtype": "Link",
			"options": "User",
			"width": 140,
		},
		{
			"fieldname": "journal_entry",
			"label": _("Journal Entry"),
			"fieldtype": "Link",
			"options": "Journal Entry",
			"width": 140,
		},
	]
	return columns, rows
