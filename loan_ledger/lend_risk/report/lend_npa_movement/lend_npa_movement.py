"""Loans that changed class in a period: new non-performing loans, upgrades and moves between classes."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.reports import period


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period(filters, 90)
	values = {"from_date": from_date, "to_date": to_date}
	where = ""
	if filters.get("company"):
		where += " and l.company = %(company)s"
		values["company"] = filters.company
	if filters.get("only") == "Became Non-Performing":
		where += " and c.became_npa = 1"
	elif filters.get("only") == "Upgraded":
		where += " and c.upgraded = 1"
	rows = frappe.db.sql(
		f"""select c.posting_date, c.loan, c.borrower_name, c.from_class, c.to_class, c.days_past_due, c.became_npa, c.upgraded,
			c.principal_outstanding, l.product, l.branch
		from `tabLend Classification Log` c join `tabLend Loan` l on l.name = c.loan
		where c.posting_date between %(from_date)s and %(to_date)s {where}
		order by c.posting_date, c.creation""",
		values,
		as_dict=True,
	)
	columns = [
		{"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "loan", "label": _("Loan"), "fieldtype": "Link", "options": "Lend Loan", "width": 140},
		{"fieldname": "borrower_name", "label": _("Borrower"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "product",
			"label": _("Product"),
			"fieldtype": "Link",
			"options": "Lend Product",
			"width": 130,
		},
		{"fieldname": "from_class", "label": _("From"), "fieldtype": "Data", "width": 110},
		{"fieldname": "to_class", "label": _("To"), "fieldtype": "Data", "width": 110},
		{"fieldname": "days_past_due", "label": _("Days Past Due"), "fieldtype": "Int", "width": 100},
		{
			"fieldname": "principal_outstanding",
			"label": _("Outstanding"),
			"fieldtype": "Currency",
			"width": 120,
		},
		{"fieldname": "became_npa", "label": _("Became NPA"), "fieldtype": "Check", "width": 90},
		{"fieldname": "upgraded", "label": _("Upgraded"), "fieldtype": "Check", "width": 80},
	]
	added = [r for r in rows if r.became_npa]
	upgraded = [r for r in rows if r.upgraded]
	summary = [
		{"label": _("New NPAs"), "value": len(added), "datatype": "Int", "indicator": "Red"},
		{
			"label": _("Their Outstanding"),
			"value": sum(flt(r.principal_outstanding) for r in added),
			"datatype": "Currency",
			"indicator": "Red",
		},
		{"label": _("Upgraded"), "value": len(upgraded), "datatype": "Int", "indicator": "Green"},
	]
	return columns, rows, None, None, summary
