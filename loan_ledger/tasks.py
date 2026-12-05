"""Scheduled jobs. Each loan or company is handled on its own (with a savepoint), so one bad record never stops
the rest."""

import frappe
from frappe.utils import add_days, cint, flt, get_first_day, getdate, nowdate

from loan_ledger.utils import accruals, collections, emails, risk, servicing
from loan_ledger.utils.settings import clear_cache, setting_int

LOAN = "Lend Loan"


def _each(items, fn, title: str) -> int:
	done = 0
	for item in items:
		try:
			frappe.db.savepoint("lend_job")
			fn(item)
			done += 1
			if not frappe.flags.in_test:
				frappe.db.commit()
		except Exception:
			frappe.db.rollback(save_point="lend_job")
			frappe.log_error(title=f"LoanLedger: {title} failed for {item}")
	return done


def daily(today=None) -> None:
	"""Penalties, positions and classes for every active loan, then the interest accrual of each company."""
	today = getdate(today or nowdate())
	clear_cache()
	frappe.flags.in_lend_batch = True
	try:
		loans = frappe.get_all(LOAN, filters={"docstatus": 1, "status": "Active"}, pluck="name")

		def one(name):
			loan = servicing.get_loan(name)
			accruals.charge_penalties(loan, today)
			servicing.refresh(loan, today)

		_each(loans, one, "the daily update")
		companies = frappe.get_all(
			LOAN, filters={"docstatus": 1, "status": "Active"}, pluck="company", distinct=True
		)
		_each(companies, lambda c: accruals.accrue(c, today), "the interest accrual")
		collections.check_promises(today=today)
	finally:
		frappe.flags.in_lend_batch = False


def reminders(today=None) -> None:
	"""Due-date reminders and overdue notices to borrowers."""
	today = getdate(today or nowdate())
	ahead = setting_int("reminder_days", 3)
	every = max(setting_int("overdue_notice_every", 7), 1)
	if ahead:
		day = add_days(today, ahead)
		for row in frappe.db.sql(
			"""select i.parent, i.name from `tabLend Instalment` i join `tabLend Loan` l on l.name = i.parent
			where i.parenttype = 'Lend Loan' and l.docstatus = 1 and l.status = 'Active' and i.due_date = %s
				and i.status in ('Upcoming', 'Partly Paid')""",
			day,
			as_dict=True,
		):
			loan = frappe.get_doc(LOAN, row.parent)
			emails.due_reminder(loan, next(r for r in loan.schedule if r.name == row.name))
	for name in frappe.get_all(
		LOAN, filters={"docstatus": 1, "status": "Active", "days_past_due": (">", 0)}, pluck="name"
	):
		loan = frappe.get_doc(LOAN, name)
		if cint(loan.days_past_due) % every == 1 or every == 1:
			emails.overdue_notice(loan)


def monthly(today=None) -> None:
	"""Provisions for every company with active loans, as on the first of the month."""
	if not setting_int("monthly_provisioning", 1):
		return
	as_on = get_first_day(getdate(today or nowdate()))
	companies = frappe.get_all(
		LOAN, filters={"docstatus": 1, "status": "Active"}, pluck="company", distinct=True
	)
	_each(companies, lambda c: risk.provision_run(c, as_on), "the provision run")


def digest_figures(today=None) -> dict:
	today = getdate(today or nowdate())
	yesterday = add_days(today, -1)

	def total(sql, *values):
		return flt(frappe.db.sql(sql, values)[0][0])

	active = {"docstatus": 1, "status": "Active"}
	return {
		"active": frappe.db.count(LOAN, active),
		"outstanding": total(
			"select sum(principal_outstanding) from `tabLend Loan` where docstatus = 1 and status = 'Active'"
		),
		"par30": total(
			"select sum(principal_outstanding) from `tabLend Loan` where docstatus = 1 and status = 'Active' and days_past_due > 30"
		),
		"npa": frappe.db.count(LOAN, {**active, "is_npa": 1}),
		"due_today": total(
			"""select sum(i.principal + i.interest - i.paid_principal - i.paid_interest) from `tabLend Instalment` i
			join `tabLend Loan` l on l.name = i.parent where i.parenttype = 'Lend Loan' and l.docstatus = 1 and l.status = 'Active' and i.due_date = %s""",
			today,
		),
		"collected": total(
			"select sum(amount) from `tabLend Repayment` where docstatus = 1 and posting_date = %s", yesterday
		),
		"disbursed": total(
			"select sum(amount) from `tabLend Disbursement` where docstatus = 1 and posting_date = %s",
			yesterday,
		),
		"applications": frappe.db.count(
			"Lend Application", {"status": ("in", ("Submitted", "Under Appraisal"))}
		),
		"to_disburse": frappe.db.count(LOAN, {"docstatus": 1, "status": "Sanctioned"}),
		"broken_promises": frappe.db.count(
			"Lend Collection Action", {"promise_status": "Broken", "promise_date": yesterday}
		),
		"new_npa": frappe.db.count("Lend Classification Log", {"posting_date": today, "became_npa": 1}),
	}


def send_daily_digest() -> None:
	if setting_int("daily_digest", 1):
		emails.daily_digest(digest_figures())
