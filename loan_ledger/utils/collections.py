"""Collections: the queue of loans in arrears, the actions taken and promises to pay."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from loan_ledger.utils.notify import notify

ACTION = "Lend Collection Action"


def queue(
	branch: str | None = None, officer: str | None = None, bucket: str | None = None, limit: int = 300
) -> list[dict]:
	"""Loans in arrears (and those due today), worst first, with the last action and any open promise."""
	conditions, values = (
		["l.docstatus = 1", "l.status = 'Active'", "(l.days_past_due > 0 or l.next_due_date = %(today)s)"],
		{"today": nowdate()},
	)
	if branch:
		conditions.append("l.branch = %(branch)s")
		values["branch"] = branch
	if officer:
		conditions.append("l.loan_officer = %(officer)s")
		values["officer"] = officer
	buckets = {
		"1-30": (1, 30),
		"31-60": (31, 60),
		"61-90": (61, 90),
		"90+": (91, 100000),
		"Due Today": (0, 0),
	}
	if bucket in buckets:
		low, high = buckets[bucket]
		conditions.append("l.days_past_due between %(low)s and %(high)s")
		values.update(low=low, high=high)
	loans = frappe.db.sql(
		f"""select l.name, l.borrower, l.borrower_name, l.product, l.branch, l.loan_officer, l.lending_group,
			l.days_past_due, l.overdue_amount, l.total_due, l.penalty_due, l.principal_outstanding,
			l.classification, l.is_npa, l.next_due_date, l.next_due_amount, b.mobile_no
		from `tabLend Loan` l left join `tabLend Borrower` b on b.name = l.borrower
		where {" and ".join(conditions)}
		order by l.days_past_due desc, l.overdue_amount desc
		limit {cint(limit)}""",
		values,
		as_dict=True,
	)
	names = [x.name for x in loans] or [""]
	last = {}
	for a in frappe.get_all(
		ACTION,
		filters={"loan": ("in", names)},
		fields=[
			"loan",
			"action_type",
			"action_date",
			"outcome",
			"next_action_on",
			"promise_date",
			"promise_amount",
			"promise_status",
		],
		order_by="action_date desc, creation desc",
	):
		last.setdefault(a.loan, a)
	for x in loans:
		x["last_action"] = last.get(x.name)
	return loans


def prepare(doc) -> None:
	loan = frappe.db.get_value(
		"Lend Loan", doc.loan, ["days_past_due", "overdue_amount", "loan_officer"], as_dict=True
	)
	if doc.is_new():
		doc.days_past_due, doc.overdue_amount = loan.days_past_due, loan.overdue_amount
	doc.officer = doc.officer or frappe.session.user
	promised = doc.action_type == "Promise to Pay" or doc.outcome == "Promised to Pay"
	if promised:
		if not (doc.promise_date and flt(doc.promise_amount) > 0):
			frappe.throw(_("Enter when and how much the borrower promised to pay."))
		if getdate(doc.promise_date) < getdate(doc.action_date):
			frappe.throw(_("The promised date is before the action."))
		doc.promise_status = doc.promise_status or "Open"
	else:
		doc.promise_status = None


def paid_between(loan: str, start, end) -> float:
	return flt(
		frappe.db.sql(
			"""select sum(amount) from `tabLend Repayment`
			where loan = %s and docstatus = 1 and posting_date between %s and %s""",
			(loan, start, end),
		)[0][0]
	)


def check_promises(loan: str | None = None, today=None) -> None:
	"""A promise is kept when the borrower paid the amount by the date; broken once the date has passed."""
	today = getdate(today or nowdate())
	filters = {"promise_status": "Open"}
	if loan:
		filters["loan"] = loan
	for p in frappe.get_all(
		ACTION,
		filters=filters,
		fields=["name", "loan", "borrower_name", "action_date", "promise_date", "promise_amount", "officer"],
	):
		paid = paid_between(p.loan, p.action_date, p.promise_date)
		if paid + 0.005 >= flt(p.promise_amount):
			frappe.db.set_value(ACTION, p.name, "promise_status", "Kept", update_modified=False)
		elif getdate(p.promise_date) < today:
			frappe.db.set_value(ACTION, p.name, "promise_status", "Broken", update_modified=False)
			notify(
				[p.officer],
				_("{0} broke the promise to pay on {1}").format(
					p.borrower_name, frappe.format(p.promise_date, "Date")
				),
				doctype="Lend Loan",
				name=p.loan,
			)


def follow_ups(user: str, today=None) -> list[dict]:
	return frappe.get_all(
		ACTION,
		filters={"officer": user, "next_action_on": ("<=", getdate(today or nowdate()))},
		fields=["name", "loan", "borrower_name", "action_type", "next_action_on"],
		order_by="next_action_on asc",
		limit=50,
	)
