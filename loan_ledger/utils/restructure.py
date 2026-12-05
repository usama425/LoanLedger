"""Restructuring: new terms for a loan in difficulty. What is still owed (and, optionally, the overdue interest
already booked as income) becomes the principal of a new schedule; the penalty can be waived."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.accounting import cancel_journal_entry, make_journal_entry
from loan_ledger.utils.servicing import (
	LOAN,
	get_loan,
	new_rows,
	refresh,
	restore,
	save,
	snapshot,
	summarise_after_change,
)


def _split(loan, date):
	"""(rows to keep, rows to rebuild): instalments already due stay (their unpaid principal moves on), so do
	future instalments paid in advance."""
	keep, redo = [], []
	for r in loan.schedule:
		future = getdate(r.due_date) > date
		touched = flt(r.paid_principal) or flt(r.paid_interest)
		(redo if future and not touched else keep).append(r)
	return keep, redo


def work_out(doc, loan) -> dict:
	date = getdate(doc.posting_date)
	if getdate(doc.first_due_date) <= date:
		frappe.throw(
			_("The first new instalment must fall due after {0}.").format(frappe.format(date, "Date"))
		)
	if cint(doc.instalments) <= cint(doc.grace_instalments):
		frappe.throw(_("There must be more instalments than interest-only ones."))
	keep, redo = _split(loan, date)
	moved_principal = capitalised = waived_interest = waived_penalty = 0.0
	for r in keep:
		if getdate(r.due_date) > date:
			continue
		u = calc.unpaid(dict(r.as_dict(), due_date=getdate(r.due_date)))
		moved_principal += u["principal"]
		if cint(doc.capitalise_arrears):
			accrued = min(flt(r.interest_receivable), u["interest"])
			capitalised += accrued
			waived_interest += u["interest"] - accrued
		if cint(doc.waive_penalty):
			waived_penalty += u["penalty"]
	principal = flt(moved_principal + sum(flt(r.principal) for r in redo) + capitalised, 2)
	if principal <= 0:
		frappe.throw(_("Nothing is left to restructure."))
	start_no = (
		max([cint(r.instalment) for r in loan.schedule] + [0]) + 1 if not redo else cint(redo[0].instalment)
	)
	rows = new_rows(
		loan,
		principal,
		doc.instalments,
		doc.first_due_date,
		start_no=start_no,
		grace=doc.grace_instalments,
		rate=doc.annual_rate,
		frequency=doc.repayment_frequency,
	)
	return {
		"keep": keep,
		"rows": rows,
		"principal": principal,
		"capitalised": flt(capitalised, 2),
		"waived_interest": flt(waived_interest, 2),
		"waived_penalty": flt(waived_penalty, 2),
	}


def prepare(doc) -> None:
	loan = frappe.get_doc(LOAN, doc.loan)
	if loan.docstatus != 1 or loan.status != "Active":
		frappe.throw(_("Loan {0} is {1}.").format(loan.name, _(loan.status).lower()))
	if not doc.repayment_frequency:
		doc.repayment_frequency = loan.repayment_frequency
	plan = work_out(doc, loan)
	doc.principal_outstanding = loan.principal_outstanding
	doc.arrears_capitalised = plan["capitalised"]
	doc.interest_waived = plan["waived_interest"]
	doc.penalty_waived = plan["waived_penalty"]
	doc.old_instalment = loan.instalment_amount
	regular = [r for r in plan["rows"] if flt(r["principal"]) > 0]
	doc.new_instalment = (regular[0] if regular else plan["rows"][0])["total"]
	doc.set("new_schedule", [{k: v for k, v in r.items() if k != "status"} for r in plan["rows"]])


def on_submit(doc) -> None:
	loan = get_loan(doc.loan)
	doc.db_set("snapshot", snapshot(loan), update_modified=False)
	date = getdate(doc.posting_date)
	plan = work_out(doc, loan)
	for r in plan["keep"]:
		if getdate(r.due_date) > date:
			continue
		u = calc.unpaid(dict(r.as_dict(), due_date=getdate(r.due_date)))
		r.principal = flt(r.paid_principal)
		if doc.capitalise_arrears:
			r.interest = flt(r.paid_interest)
			r.interest_receivable = 0
		if doc.waive_penalty:
			r.waived_penalty = flt(flt(r.waived_penalty) + u["penalty"], 2)
		r.total = flt(flt(r.principal) + flt(r.interest), 2)
	loan.set("schedule", plan["keep"])
	for row in plan["rows"]:
		loan.append("schedule", row)
	loan.update(
		{
			"annual_rate": doc.annual_rate,
			"repayment_frequency": doc.repayment_frequency,
			"instalments": len(loan.schedule),
			"grace_instalments": doc.grace_instalments,
			"restructured": 1,
		}
	)
	summarise_after_change(loan)
	save(loan)
	if plan["capitalised"]:
		doc.db_set(
			"journal_entry",
			make_journal_entry(
				loan.company,
				doc.posting_date,
				[
					{"account": loan.loan_account, "debit": plan["capitalised"]},
					{"account": loan.interest_receivable_account, "credit": plan["capitalised"]},
				],
				_("Overdue interest of loan {0} added to the principal on restructuring").format(loan.name),
				(doc.doctype, doc.name),
				loan,
			),
		)
	refresh(frappe.get_doc(LOAN, loan.name))


def on_cancel(doc) -> None:
	loan = get_loan(doc.loan)
	for doctype in ("Lend Repayment", "Lend Restructure", "Lend Write Off"):
		if frappe.db.exists(
			doctype,
			{"loan": loan.name, "docstatus": 1, "creation": (">", doc.creation), "name": ("!=", doc.name)},
		):
			frappe.throw(_("Cancel the loan's later {0} records first.").format(_(doctype)))
	if frappe.db.sql(
		"""select e.name from `tabLend Accrual Entry` e join `tabLend Accrual Run` r on r.name = e.parent
		where e.loan = %s and r.docstatus = 1 and r.creation > %s limit 1""",
		(loan.name, doc.creation),
	):
		frappe.throw(_("Interest was accrued on the new schedule: cancel those accrual runs first."))
	cancel_journal_entry(doc.journal_entry)
	restore(loan, doc.snapshot)
	refresh(frappe.get_doc(LOAN, loan.name))
