"""The active portfolio by product, branch, officer, class, group or method: size, arrears and risk."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.reports import LOAN_FILTERS, conditions, group_column, pct


def execute(filters=None):
	filters = frappe._dict(filters or {})
	label, column = group_column(filters)
	where, values = conditions(filters, LOAN_FILTERS)
	rows = frappe.db.sql(
		f"""select coalesce({column}, '') as grp, count(*) as loans, count(distinct l.borrower) as borrowers,
			sum(l.disbursed_amount) as disbursed, sum(l.principal_outstanding) as outstanding, sum(l.overdue_amount) as overdue,
			sum(case when l.days_past_due > 30 then l.principal_outstanding else 0 end) as par30,
			sum(case when l.is_npa = 1 then l.principal_outstanding else 0 end) as npa,
			sum(l.provision_held) as provision, avg(l.annual_rate) as rate
		from `tabLend Loan` l where l.docstatus = 1 and l.status = 'Active' {where}
		group by grp order by outstanding desc""",
		values,
		as_dict=True,
	)
	for r in rows:
		r.par30_pct = pct(flt(r.par30), flt(r.outstanding))
		r.npa_pct = pct(flt(r.npa), flt(r.outstanding))
		r.rate = flt(r.rate, 2)
	columns = [
		{"fieldname": "grp", "label": _(label), "fieldtype": "Data", "width": 180},
		{"fieldname": "loans", "label": _("Loans"), "fieldtype": "Int", "width": 80},
		{"fieldname": "borrowers", "label": _("Borrowers"), "fieldtype": "Int", "width": 90},
		{"fieldname": "disbursed", "label": _("Disbursed"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "par30_pct", "label": _("PAR 30 (%)"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "npa_pct", "label": _("NPA (%)"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "provision", "label": _("Provision"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "rate", "label": _("Average Rate (%)"), "fieldtype": "Float", "width": 110},
	]
	chart = {
		"data": {
			"labels": [r.grp or _("Not Set") for r in rows],
			"datasets": [{"name": _("Outstanding"), "values": [flt(r.outstanding) for r in rows]}],
		},
		"type": "bar",
	}
	total = sum(flt(r.outstanding) for r in rows)
	summary = [
		{"label": _("Outstanding"), "value": total, "datatype": "Currency", "indicator": "Blue"},
		{
			"label": _("PAR 30"),
			"value": pct(sum(flt(r.par30) for r in rows), total) or 0,
			"datatype": "Percent",
			"indicator": "Orange",
		},
		{
			"label": _("NPA"),
			"value": pct(sum(flt(r.npa) for r in rows), total) or 0,
			"datatype": "Percent",
			"indicator": "Red",
		},
	]
	return columns, rows, None, chart, summary
