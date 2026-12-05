"""Every disbursement in a period, with the fees kept and what reached the borrower."""

import frappe
from frappe import _

from loan_ledger.utils.reports import LOAN_FILTERS, conditions, period


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period(filters, 30)
	where, values = conditions(filters, LOAN_FILTERS)
	values.update(from_date=from_date, to_date=to_date)
	rows = frappe.db.sql(
		f"""select d.posting_date, d.name, d.loan, l.borrower_name, l.product, l.branch, l.interest_method, l.annual_rate,
			l.instalments, l.repayment_frequency, d.amount, d.fees, d.net_amount, d.paid_from_account, d.journal_entry
		from `tabLend Disbursement` d join `tabLend Loan` l on l.name = d.loan
		where d.docstatus = 1 and d.posting_date between %(from_date)s and %(to_date)s {where}
		order by d.posting_date, d.name""",
		values,
		as_dict=True,
	)
	columns = [
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "name",
			"label": _("Disbursement"),
			"fieldtype": "Link",
			"options": "Lend Disbursement",
			"width": 150,
		},
		{"fieldname": "loan", "label": _("Loan"), "fieldtype": "Link", "options": "Lend Loan", "width": 140},
		{"fieldname": "borrower_name", "label": _("Borrower"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "product",
			"label": _("Product"),
			"fieldtype": "Link",
			"options": "Lend Product",
			"width": 140,
		},
		{"fieldname": "annual_rate", "label": _("Rate (%)"), "fieldtype": "Float", "width": 80},
		{"fieldname": "instalments", "label": _("Instalments"), "fieldtype": "Int", "width": 90},
		{"fieldname": "amount", "label": _("Loan"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "fees", "label": _("Fees"), "fieldtype": "Currency", "width": 100},
		{"fieldname": "net_amount", "label": _("Paid Out"), "fieldtype": "Currency", "width": 120},
		{
			"fieldname": "paid_from_account",
			"label": _("From"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 160,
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
