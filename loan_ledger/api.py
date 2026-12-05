"""Endpoints for LoanLedger's desk pages and form buttons. Each one checks the user's role."""

import json

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, getdate, nowdate

from loan_ledger.utils import borrowers, calculations, collections, origination, risk, servicing
from loan_ledger.utils.roles import ACCOUNTS, ANALYST, COLLECTOR, MANAGER, OFFICER, STAFF, require


def _dict(value) -> dict:
	return json.loads(value) if isinstance(value, str) else dict(value or {})


# ---------------------------------------------------------------- setup
@frappe.whitelist()
def setup_accounts(company: str) -> dict:
	require(MANAGER, ACCOUNTS)
	from loan_ledger.utils.accounting import setup_accounts as make

	return make(company)


@frappe.whitelist()
def schedule_preview(
	amount,
	instalments,
	annual_rate,
	interest_method: str,
	repayment_frequency: str,
	grace_instalments=0,
	start: str | None = None,
	fees=0,
) -> dict:
	"""A schedule and its cost, for the loan calculator and the forms."""
	return _preview(
		amount, instalments, annual_rate, interest_method, repayment_frequency, grace_instalments, start, fees
	)


def _preview(amount, instalments, annual_rate, method, frequency, grace=0, start=None, fees=0) -> dict:
	amount, n = flt(amount), cint(instalments)
	if amount <= 0 or not 0 < n <= 600:
		frappe.throw(_("Enter an amount and up to 600 instalments."))
	try:
		first = calculations.add_periods(getdate(start or nowdate()), frequency, 1)
		rows = calculations.build_schedule(
			amount, flt(annual_rate), n, method, frequency, first, grace=cint(grace)
		)
	except ValueError as e:
		frappe.throw(str(e))
	cost = calculations.cost_of_credit(amount, rows, frequency, flt(fees))
	for r in rows:
		r["due_date"] = str(r["due_date"])
	return {"rows": rows, **calculations.totals(rows), **cost}


# ---------------------------------------------------------------- borrowers and applications
@frappe.whitelist()
def invite_borrower(borrower: str) -> str:
	require(MANAGER, OFFICER)
	return borrowers.invite(borrower)


@frappe.whitelist()
def submit_application(application: str) -> str:
	require(MANAGER, OFFICER, ANALYST)
	return origination.submit(application)


@frappe.whitelist()
def appraise(application: str) -> dict:
	require(MANAGER, ANALYST)
	return origination.appraise(application)


@frappe.whitelist()
def decide_application(application: str, decision: str, terms=None) -> str:
	if decision == "Withdrawn":
		require(MANAGER, OFFICER)
	else:
		require(MANAGER, OFFICER, ANALYST)
	return origination.decide(application, decision, _dict(terms))


@frappe.whitelist()
def approval_limit() -> float:
	limit = origination.approval_limit()
	return -1 if limit == float("inf") else limit


@frappe.whitelist()
def make_loan(application: str) -> str:
	require(MANAGER, OFFICER)
	return origination.make_loan(application)


# ---------------------------------------------------------------- loans
@frappe.whitelist()
def loan_position(loan: str, on: str | None = None) -> dict:
	"""What is due, the settlement figure and the next instalment, for the loan form."""
	doc = frappe.get_doc("Lend Loan", loan)
	doc.check_permission("read")
	on = getdate(on or nowdate())
	rows = servicing.rows_of(doc)
	out = {"position": calculations.position(rows, on), "dpd": calculations.days_past_due(rows, on)}
	if doc.status == "Active":
		out["settlement"] = servicing.quote(doc, on)
	return out


@frappe.whitelist()
def repayment_preview(
	loan: str, amount, posting_date: str | None = None, repayment_type: str = "Instalment"
) -> dict:
	"""How a payment would be applied, without saving anything."""
	require(*STAFF, ACCOUNTS)
	doc = frappe.get_doc("Lend Loan", loan)
	repayment = frappe._dict(
		amount=flt(amount), posting_date=posting_date or nowdate(), repayment_type=repayment_type
	)
	plan = servicing.plan(doc, repayment)
	for a in plan["allocations"]:
		a["due_date"] = str(a["due_date"])
	return plan


@frappe.whitelist()
def refresh_loan(loan: str) -> dict:
	require(MANAGER, OFFICER, COLLECTOR)
	doc = servicing.get_loan(loan)
	from loan_ledger.utils.accruals import charge_penalties

	charge_penalties(doc)
	return servicing.refresh(doc)


@frappe.whitelist()
def run_daily_jobs() -> None:
	require(MANAGER)
	from loan_ledger import tasks

	frappe.enqueue(tasks.daily, queue="long", timeout=3000)


@frappe.whitelist()
def provision_entries(company: str) -> list[dict]:
	require(MANAGER, ACCOUNTS)
	return risk.provision_entries(company)


# ---------------------------------------------------------------- collections
@frappe.whitelist()
def collections_queue(
	branch: str | None = None, officer: str | None = None, bucket: str | None = None
) -> list[dict]:
	require(*STAFF)
	return collections.queue(branch, officer, bucket)


@frappe.whitelist()
def log_action(loan: str, values) -> str:
	require(MANAGER, OFFICER, COLLECTOR)
	doc = frappe.get_doc({"doctype": "Lend Collection Action", "loan": loan, **_dict(values)})
	doc.insert()
	return doc.name


# ---------------------------------------------------------------- cockpit
@frappe.whitelist()
def cockpit(company: str | None = None, branch: str | None = None) -> dict:
	require(*STAFF, ACCOUNTS)
	cond, values = "l.docstatus = 1", {}
	if company:
		cond += " and l.company = %(company)s"
		values["company"] = company
	if branch:
		cond += " and l.branch = %(branch)s"
		values["branch"] = branch
	active = f"{cond} and l.status = 'Active'"

	def one(sql):
		return frappe.db.sql(sql, values, as_dict=True)[0]

	k = one(
		f"""select count(*) as loans, coalesce(sum(principal_outstanding), 0) as outstanding,
			coalesce(sum(case when days_past_due > 0 then principal_outstanding end), 0) as par1,
			coalesce(sum(case when days_past_due > 30 then principal_outstanding end), 0) as par30,
			coalesce(sum(case when days_past_due > 90 then principal_outstanding end), 0) as par90,
			coalesce(sum(case when is_npa = 1 then principal_outstanding end), 0) as npa,
			coalesce(sum(provision_held), 0) as provision, coalesce(sum(overdue_amount), 0) as overdue,
			count(distinct borrower) as borrowers
		from `tabLend Loan` l where {active}"""
	)
	outstanding = flt(k.outstanding)

	def share(x):
		return round(flt(x) / outstanding * 100, 2) if outstanding else 0

	start = get_first_day(add_months(getdate(nowdate()), -11))
	values["start"] = start
	months = [str(add_months(start, i))[:7] for i in range(12)]

	def by_month(sql):
		got = {r.month: flt(r.total) for r in frappe.db.sql(sql, values, as_dict=True)}
		return [got.get(m, 0) for m in months]

	disbursed = by_month(
		f"""select date_format(d.posting_date, '%%Y-%%m') as month, sum(d.amount) as total from `tabLend Disbursement` d
		join `tabLend Loan` l on l.name = d.loan where d.docstatus = 1 and d.posting_date >= %(start)s and {cond} group by month"""
	)
	collected = by_month(
		f"""select date_format(r.posting_date, '%%Y-%%m') as month, sum(r.amount) as total from `tabLend Repayment` r
		join `tabLend Loan` l on l.name = r.loan where r.docstatus = 1 and r.posting_date >= %(start)s and {cond} group by month"""
	)
	due = by_month(
		f"""select date_format(i.due_date, '%%Y-%%m') as month, sum(i.principal + i.interest) as total from `tabLend Instalment` i
		join `tabLend Loan` l on l.name = i.parent where i.parenttype = 'Lend Loan' and i.due_date >= %(start)s
			and i.due_date <= curdate() and l.status in ('Active', 'Closed', 'Written Off') and {cond} group by month"""
	)
	classes = frappe.db.sql(
		f"""select coalesce(classification, 'Unclassified') as label, count(*) as loans, sum(principal_outstanding) as amount
		from `tabLend Loan` l where {active} group by label order by min(days_past_due)""",
		values,
		as_dict=True,
	)
	products = frappe.db.sql(
		f"select product as label, count(*) as loans, sum(principal_outstanding) as amount from `tabLend Loan` l where {active} group by product order by amount desc",
		values,
		as_dict=True,
	)
	return {
		"kpis": {
			"loans": k.loans,
			"borrowers": k.borrowers,
			"outstanding": outstanding,
			"overdue": flt(k.overdue),
			"par1": share(k.par1),
			"par30": share(k.par30),
			"par90": share(k.par90),
			"npa_ratio": share(k.npa),
			"provision": flt(k.provision),
			"provision_cover": round(flt(k.provision) / flt(k.npa) * 100, 2) if flt(k.npa) else None,
			"collection_rate_12m": calculations.collection_rate(sum(due), sum(collected)),
		},
		"months": months,
		"disbursed": disbursed,
		"collected": collected,
		"due": due,
		"classes": classes,
		"products": products,
		"to_decide": frappe.get_all(
			"Lend Application",
			filters={"status": ("in", ("Submitted", "Under Appraisal"))},
			fields=["name", "borrower_name", "amount", "product", "score", "recommendation", "status"],
			order_by="creation asc",
			limit=8,
		),
		"to_disburse": frappe.get_all(
			"Lend Loan",
			filters={"docstatus": 1, "status": "Sanctioned"},
			fields=["name", "borrower_name", "principal", "disbursement_date"],
			order_by="disbursement_date asc",
			limit=8,
		),
		"worst": frappe.db.sql(
			f"""select name, borrower_name, days_past_due, overdue_amount, classification from `tabLend Loan` l
			where {active} and days_past_due > 0 order by days_past_due desc limit 8""",
			values,
			as_dict=True,
		),
	}


@frappe.whitelist()
def load_sample_data() -> dict:
	require(MANAGER)
	from loan_ledger.utils import demo

	return demo.load()
