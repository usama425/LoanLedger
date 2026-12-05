"""Interest accrual and daily penalties.

Interest is income when an instalment falls due: a daily accrual run books the unpaid interest of the
instalments due that day (debit Interest Receivable, credit Interest Income) for every performing loan. Interest
paid before its due date went straight to income, so only the unpaid part is accrued. Non-performing loans accrue
nothing; their interest is income only when it is received.

Penalties are charged on the instalments every day they are overdue (after the grace days) and are income when
they are received.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.accounting import cancel_journal_entry, make_journal_entry

LOAN = "Lend Loan"


def charge_penalties(loan, today=None) -> float:
	"""Add the penalty for the days since it was last charged (in memory: the caller saves the loan)."""
	today = getdate(today or nowdate())
	rate = flt(loan.penalty_rate)
	if not rate or loan.status != "Active":
		return 0.0
	added = 0.0
	for r in loan.schedule:
		due = getdate(r.due_date)
		row = dict(r.as_dict(), due_date=due)
		if due >= today or calc.row_status(row, today) not in ("Overdue",):
			continue
		days = calc.penalty_days(
			due, getdate(r.penalty_upto) if r.penalty_upto else None, today, loan.penalty_grace_days
		)
		amount = calc.penalty_for(calc.penalty_base(row, loan.penalty_basis), rate, days)
		if days:
			r.penalty_upto = today
		if amount:
			r.penalty = flt(flt(r.penalty) + amount, 2)
			added += amount
	return flt(added, 2)


def accrue(company: str, today=None) -> str | None:
	"""One accrual run for the company: every instalment of a performing loan that has fallen due and wasn't
	accrued yet."""
	today = getdate(today or nowdate())
	rows = frappe.db.sql(
		"""select i.name as row_name, i.parent as loan, l.borrower_name, i.instalment, i.due_date,
			i.interest - i.paid_interest as amount
		from `tabLend Instalment` i join `tabLend Loan` l on l.name = i.parent
		where i.parenttype = 'Lend Loan' and l.company = %s and l.docstatus = 1 and l.status = 'Active'
			and l.is_npa = 0 and i.due_date <= %s and i.accrued_on is null
		order by i.parent, i.due_date""",
		(company, today),
		as_dict=True,
	)
	entries = [r for r in rows if flt(r.amount) > 0]
	for r in rows:
		if flt(r.amount) <= 0:  # paid in advance: nothing left to accrue
			frappe.db.set_value("Lend Instalment", r.row_name, "accrued_on", today, update_modified=False)
	if not entries:
		return None
	run = frappe.get_doc(
		{
			"doctype": "Lend Accrual Run",
			"company": company,
			"posting_date": today,
			"run_type": "Interest Accrual",
			"entries": [
				{k: r[k] for k in ("loan", "borrower_name", "instalment", "due_date", "amount", "row_name")}
				for r in entries
			],
		}
	)
	run.flags.ignore_permissions = True
	run.insert()
	run.submit()
	return run.name


def prepare_run(doc) -> None:
	if not doc.entries:
		frappe.throw(_("Nothing to accrue."))
	doc.total_amount = flt(sum(flt(e.amount) for e in doc.entries), 2)


def _loans(doc) -> dict:
	given = doc.flags.loan_doc
	out = {}
	for e in doc.entries:
		if e.loan not in out:
			out[e.loan] = given if given and given.name == e.loan else frappe.get_doc(LOAN, e.loan)
	return out


def on_run(doc) -> None:
	"""Post the run and mark the instalments. An NPA reversal takes the interest back out of income."""
	loans = _loans(doc)
	reversal = doc.run_type == "NPA Reversal"
	lines = []
	for e in doc.entries:
		loan, amount = loans[e.loan], flt(e.amount)
		receivable = {"account": loan.interest_receivable_account, "loan": loan}
		income = {"account": loan.interest_income_account, "loan": loan}
		if reversal:
			lines += [{**income, "debit": amount}, {**receivable, "credit": amount}]
		else:
			lines += [{**receivable, "debit": amount}, {**income, "credit": amount}]
		_mark(loan, e, -amount if reversal else amount, doc.posting_date)
	title = (
		_("Interest accrued on loans")
		if not reversal
		else _("Unpaid interest of a non-performing loan taken out of income")
	)
	doc.db_set(
		"journal_entry",
		make_journal_entry(doc.company, doc.posting_date, lines, title, (doc.doctype, doc.name)),
	)
	if not doc.flags.loan_doc:
		for loan in loans.values():
			loan.db_set(
				"interest_receivable",
				flt(sum(flt(r.interest_receivable) for r in loan.schedule), 2),
				update_modified=False,
			)


def _mark(loan, entry, change: float, posting_date) -> None:
	row = next((r for r in loan.schedule if r.name == entry.row_name), None) or next(
		(r for r in loan.schedule if int(r.instalment) == int(entry.instalment)), None
	)
	if not row:
		frappe.throw(_("Instalment {0} of loan {1} no longer exists.").format(entry.instalment, loan.name))
	row.interest_receivable = flt(flt(row.interest_receivable) + change, 2)
	if change > 0:
		row.accrued_on = posting_date
	row.db_update()


def on_run_cancel(doc) -> None:
	loans = _loans(doc)
	reversal = doc.run_type == "NPA Reversal"
	for e in doc.entries:
		loan = loans[e.loan]
		row = next((r for r in loan.schedule if int(r.instalment) == int(e.instalment)), None)
		if not row:
			continue
		if not reversal and flt(row.interest_receivable) + 0.005 < flt(e.amount):
			frappe.throw(
				_("Interest accrued on loan {0} has been received since: cancel the repayment first.").format(
					loan.name
				)
			)
		row.interest_receivable = flt(
			flt(row.interest_receivable) + (flt(e.amount) if reversal else -flt(e.amount)), 2
		)
		if not reversal:
			row.accrued_on = None
		row.db_update()
	cancel_journal_entry(doc.journal_entry)
	for loan in loans.values():
		loan.db_set(
			"interest_receivable",
			flt(sum(flt(r.interest_receivable) for r in loan.schedule), 2),
			update_modified=False,
		)
