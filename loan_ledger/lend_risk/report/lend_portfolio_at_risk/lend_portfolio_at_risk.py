"""Outstanding principal by days past due, the ageing behind PAR 1, PAR 30 and PAR 90."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.reports import LOAN_FILTERS, conditions, group_column, pct

BUCKETS = [
	("current", "Current", 0, 0),
	("d1_30", "1-30 Days", 1, 30),
	("d31_60", "31-60 Days", 31, 60),
	("d61_90", "61-90 Days", 61, 90),
	("d91_180", "91-180 Days", 91, 180),
	("d181", "Over 180 Days", 181, 10**6),
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	label, column = group_column(filters)
	where, values = conditions(filters, LOAN_FILTERS)
	cases = ", ".join(
		f"sum(case when l.days_past_due between {low} and {high} then l.principal_outstanding else 0 end) as {key}"
		for key, _label, low, high in BUCKETS
	)
	rows = frappe.db.sql(
		f"""select coalesce({column}, '') as grp, count(*) as loans, sum(l.principal_outstanding) as outstanding, {cases},
			sum(case when l.days_past_due > 0 then 1 else 0 end) as loans_late
		from `tabLend Loan` l where l.docstatus = 1 and l.status = 'Active' {where}
		group by grp order by outstanding desc""",
		values,
		as_dict=True,
	)
	for r in rows:
		total = flt(r.outstanding)
		r.par1 = pct(total - flt(r.current), total)
		r.par30 = pct(sum(flt(r[k]) for k in ("d31_60", "d61_90", "d91_180", "d181")), total)
		r.par90 = pct(flt(r.d91_180) + flt(r.d181), total)
	columns = [
		{"fieldname": "grp", "label": _(label), "fieldtype": "Data", "width": 170},
		{"fieldname": "loans", "label": _("Loans"), "fieldtype": "Int", "width": 70},
		{"fieldname": "loans_late", "label": _("Late"), "fieldtype": "Int", "width": 60},
		{"fieldname": "outstanding", "label": _("Outstanding"), "fieldtype": "Currency", "width": 130},
	]
	columns += [
		{"fieldname": key, "label": _(text), "fieldtype": "Currency", "width": 115}
		for key, text, _low, _high in BUCKETS
	]
	columns += [
		{"fieldname": "par1", "label": _("PAR 1 (%)"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "par30", "label": _("PAR 30 (%)"), "fieldtype": "Percent", "width": 90},
		{"fieldname": "par90", "label": _("PAR 90 (%)"), "fieldtype": "Percent", "width": 90},
	]
	chart = {
		"data": {
			"labels": [_(text) for _key, text, _l, _h in BUCKETS],
			"datasets": [
				{
					"name": _("Outstanding"),
					"values": [sum(flt(r[key]) for r in rows) for key, _t, _l, _h in BUCKETS],
				}
			],
		},
		"type": "bar",
		"colors": ["#0b7285"],
	}
	return columns, rows, None, chart
