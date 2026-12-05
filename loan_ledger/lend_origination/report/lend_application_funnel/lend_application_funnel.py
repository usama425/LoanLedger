"""Applications received and what became of them: approval rate, scores and the time to a decision."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.reports import pct, period

GROUPS = {
	"Product": "a.product",
	"Source": "a.source",
	"Branch": "a.branch",
	"Loan Officer": "a.loan_officer",
	"Month": "date_format(a.application_date, '%%Y-%%m')",
	"Purpose": "a.purpose",
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period(filters, 180)
	label = filters.get("group_by") or "Product"
	column = GROUPS.get(label, GROUPS["Product"])
	values = {"from_date": from_date, "to_date": to_date}
	where = ""
	if filters.get("product"):
		where += " and a.product = %(product)s"
		values["product"] = filters.product
	rows = frappe.db.sql(
		f"""select coalesce({column}, '') as grp, count(*) as received,
			sum(a.status in ('Approved', 'Loan Created')) as approved, sum(a.status = 'Rejected') as rejected,
			sum(a.status = 'Withdrawn') as withdrawn, sum(a.status in ('Draft', 'Submitted', 'Under Appraisal')) as pending,
			sum(a.amount) as requested, sum(case when a.status in ('Approved', 'Loan Created') then a.approved_amount else 0 end) as approved_amount,
			avg(nullif(a.score, 0)) as score, avg(case when a.decided_on is not null then datediff(a.decided_on, a.application_date) end) as days
		from `tabLend Application` a where a.application_date between %(from_date)s and %(to_date)s {where}
		group by grp order by received desc""",
		values,
		as_dict=True,
	)
	for r in rows:
		decided = flt(r.approved) + flt(r.rejected)
		r.approval_rate = pct(flt(r.approved), decided)
		r.score = flt(r.score, 1)
		r.days = flt(r.days, 1)
	columns = [
		{"fieldname": "grp", "label": _(label), "fieldtype": "Data", "width": 160},
		{"fieldname": "received", "label": _("Received"), "fieldtype": "Int", "width": 90},
		{"fieldname": "approved", "label": _("Approved"), "fieldtype": "Int", "width": 90},
		{"fieldname": "rejected", "label": _("Rejected"), "fieldtype": "Int", "width": 90},
		{"fieldname": "withdrawn", "label": _("Withdrawn"), "fieldtype": "Int", "width": 90},
		{"fieldname": "pending", "label": _("In Progress"), "fieldtype": "Int", "width": 90},
		{"fieldname": "approval_rate", "label": _("Approval Rate (%)"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "requested", "label": _("Requested"), "fieldtype": "Currency", "width": 130},
		{
			"fieldname": "approved_amount",
			"label": _("Approved Amount"),
			"fieldtype": "Currency",
			"width": 130,
		},
		{"fieldname": "score", "label": _("Average Score"), "fieldtype": "Float", "width": 100},
		{"fieldname": "days", "label": _("Days to Decide"), "fieldtype": "Float", "width": 100},
	]
	return columns, rows
