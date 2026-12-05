"""What fell due against what came in, week by week or month by month: the collection rate."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.calculations import collection_rate
from loan_ledger.utils.reports import LOAN_FILTERS, conditions, period


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date, to_date = period(filters, 180)
	where, values = conditions(filters, LOAN_FILTERS)
	values.update(from_date=from_date, to_date=to_date)
	fmt = "%%x-W%%v" if filters.get("periodicity") == "Weekly" else "%%Y-%%m"
	due = frappe.db.sql(
		f"""select date_format(i.due_date, '{fmt}') as p, sum(i.principal + i.interest) as due,
			sum(case when i.status = 'Paid' and i.days_late <= 0 then i.principal + i.interest else 0 end) as on_time
		from `tabLend Instalment` i join `tabLend Loan` l on l.name = i.parent and i.parenttype = 'Lend Loan'
		where l.docstatus = 1 and l.status in ('Active', 'Closed', 'Written Off') and i.due_date between %(from_date)s and %(to_date)s {where}
		group by p""",
		values,
		as_dict=True,
	)
	got = frappe.db.sql(
		f"""select date_format(r.posting_date, '{fmt}') as p, sum(r.amount) as collected,
			sum(r.principal_paid) as principal, sum(r.interest_paid + r.broken_period_interest) as interest,
			sum(r.penalty_paid) as penalty, sum(case when r.repayment_type != 'Instalment' then r.amount else 0 end) as prepaid
		from `tabLend Repayment` r join `tabLend Loan` l on l.name = r.loan
		where r.docstatus = 1 and r.posting_date between %(from_date)s and %(to_date)s {where}
		group by p""",
		values,
		as_dict=True,
	)
	by = {}
	for r in due:
		by.setdefault(r.p, frappe._dict(period=r.p))
		by[r.p].update(due=flt(r.due), on_time=flt(r.on_time))
	for r in got:
		by.setdefault(r.p, frappe._dict(period=r.p))
		by[r.p].update(
			collected=flt(r.collected),
			principal=flt(r.principal),
			interest=flt(r.interest),
			penalty=flt(r.penalty),
			prepaid=flt(r.prepaid),
		)
	rows = [by[k] for k in sorted(by)]
	for r in rows:
		r.rate = collection_rate(r.get("due"), r.get("collected"))
		r.on_time_rate = collection_rate(r.get("due"), r.get("on_time"))
	columns = [
		{"fieldname": "period", "label": _("Period"), "fieldtype": "Data", "width": 100},
		{"fieldname": "due", "label": _("Fell Due"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "collected", "label": _("Collected"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "rate", "label": _("Collected of Due (%)"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "on_time_rate", "label": _("Paid on Time (%)"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "principal", "label": _("Principal"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "interest", "label": _("Interest"), "fieldtype": "Currency", "width": 110},
		{"fieldname": "penalty", "label": _("Penalty"), "fieldtype": "Currency", "width": 100},
		{
			"fieldname": "prepaid",
			"label": _("Prepayments and Settlements"),
			"fieldtype": "Currency",
			"width": 150,
		},
	]
	chart = {
		"data": {
			"labels": [r.period for r in rows],
			"datasets": [
				{"name": _("Fell Due"), "values": [flt(r.get("due")) for r in rows]},
				{"name": _("Collected"), "values": [flt(r.get("collected")) for r in rows]},
			],
		},
		"type": "bar",
	}
	return columns, rows, None, chart
