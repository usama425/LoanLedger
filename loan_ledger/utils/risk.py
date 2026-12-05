"""Credit risk: asset classification (NPA), provisioning, penalty waivers and write-offs."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.accounting import cancel_journal_entry, make_journal_entry
from loan_ledger.utils.notify import notify, users_with_roles
from loan_ledger.utils.roles import MANAGER
from loan_ledger.utils.settings import get_settings, request_cache, setting, setting_int

LOAN = "Lend Loan"


def rules() -> list[dict]:
	cache = request_cache("classification_rules")
	if "rules" not in cache:
		cache["rules"] = [
			{
				"classification": r.classification,
				"from_days": r.from_days,
				"is_npa": r.is_npa,
				"provision_percent": r.provision_percent,
			}
			for r in get_settings().classification_rules
		]
	return cache["rules"]


def classify_loan(loan, dpd: int, today=None) -> None:
	"""Move the loan to the class its arrears call for (in memory: the caller saves the loan). Becoming
	non-performing stops interest accrual and, by default, reverses the accrued interest still unpaid."""
	today = getdate(today or nowdate())
	result = calc.classify(dpd, rules(), loan.classification)
	new, old = result["classification"], loan.classification
	if not new or new == old:
		return
	became_npa = result["is_npa"] and not loan.is_npa
	upgraded = loan.is_npa and not result["is_npa"]
	loan.classification = new
	loan.is_npa = result["is_npa"]
	if became_npa:
		loan.npa_since = today
		if setting_int("reverse_interest_on_npa", 1) and reverse_accrued_interest(loan, today):
			loan.interest_receivable = flt(sum(flt(r.interest_receivable) for r in loan.schedule), 2)
	if upgraded:
		loan.npa_since = None
	log = frappe.get_doc(
		{
			"doctype": "Lend Classification Log",
			"loan": loan.name,
			"posting_date": today,
			"from_class": old,
			"to_class": new,
			"days_past_due": dpd,
			"became_npa": 1 if became_npa else 0,
			"upgraded": 1 if upgraded else 0,
			"principal_outstanding": loan.principal_outstanding,
		}
	)
	log.flags.ignore_permissions = True
	log.insert()
	if became_npa:
		notify(
			[loan.loan_officer, *users_with_roles((MANAGER,))],
			_("Loan {0} of {1} is now non-performing ({2})").format(loan.name, loan.borrower_name, new),
			doctype=LOAN,
			name=loan.name,
		)


def reverse_accrued_interest(loan, today) -> str | None:
	"""Income recognition: interest accrued but not received on a non-performing loan leaves income."""
	entries = [
		{
			"loan": loan.name,
			"borrower_name": loan.borrower_name,
			"instalment": r.instalment,
			"due_date": r.due_date,
			"amount": flt(r.interest_receivable),
			"row_name": r.name,
		}
		for r in loan.schedule
		if flt(r.interest_receivable) > 0
	]
	if not entries:
		return None
	run = frappe.get_doc(
		{
			"doctype": "Lend Accrual Run",
			"company": loan.company,
			"posting_date": today,
			"run_type": "NPA Reversal",
			"entries": entries,
			"total_amount": flt(sum(e["amount"] for e in entries), 2),
		}
	)
	run.flags.ignore_permissions = True
	run.flags.loan_doc = loan
	run.insert()
	run.submit()
	return run.name


# ---------------------------------------------------------------- provisioning
def provision_entries(company: str) -> list[dict]:
	"""The provision every active loan of the company needs for its class, where it differs from what is held."""
	by_class = {r["classification"]: r for r in rules()}
	net = setting_int("provision_net_of_collateral", 0)
	entries = []
	for loan in frappe.get_all(
		LOAN,
		filters={"company": company, "docstatus": 1, "status": "Active"},
		fields=["name", "classification", "principal_outstanding", "provision_held"],
	):
		rule = by_class.get(loan.classification) or {}
		security = 0.0
		if net:
			security = flt(
				frappe.db.sql(
					"select sum(lendable_value) from `tabLend Loan Collateral` where parent = %s and parenttype = %s",
					(loan.name, LOAN),
				)[0][0]
			)
		required = calc.provision(
			loan.principal_outstanding, rule.get("provision_percent"), security, bool(net)
		)
		change = flt(required - flt(loan.provision_held), 2)
		if change:
			entries.append(
				{
					"loan": loan.name,
					"classification": loan.classification,
					"outstanding": loan.principal_outstanding,
					"security": security,
					"provision_percent": rule.get("provision_percent"),
					"required": required,
					"held_before": loan.provision_held,
					"change": change,
				}
			)
	return entries


def provision_run(company: str, posting_date=None) -> str | None:
	"""Book the change in the provisions (monthly, or from the Provision Run form)."""
	entries = provision_entries(company)
	if not entries:
		return None
	run = frappe.get_doc(
		{
			"doctype": "Lend Provision Run",
			"company": company,
			"posting_date": getdate(posting_date or nowdate()),
			"entries": entries,
		}
	)
	run.flags.ignore_permissions = True
	run.insert()
	run.submit()
	return run.name


def prepare_provision_run(doc) -> None:
	if doc.docstatus == 0 and not doc.entries:
		doc.set("entries", provision_entries(doc.company))
	if not doc.entries:
		frappe.throw(_("No loan needs a change in its provision."))
	doc.total_required = flt(sum(flt(e.required) for e in doc.entries), 2)
	doc.total_held_before = flt(sum(flt(e.held_before) for e in doc.entries), 2)
	doc.total_change = flt(sum(flt(e.change) for e in doc.entries), 2)


def on_provision_run(doc) -> None:
	expense, reserve = setting("provision_expense_account"), setting("loan_loss_provision_account")
	if not (expense and reserve):
		frappe.throw(_("Set the provision accounts in LoanLedger Settings."))
	lines = []
	for e in doc.entries:
		loan = frappe.get_doc(LOAN, e.loan)
		change = flt(e.change)
		lines += [
			{"account": expense, "debit": max(change, 0), "credit": max(-change, 0), "loan": loan},
			{"account": reserve, "debit": max(-change, 0), "credit": max(change, 0), "loan": loan},
		]
		frappe.db.set_value(LOAN, e.loan, "provision_held", e.required, update_modified=False)
	doc.db_set(
		"journal_entry",
		make_journal_entry(
			doc.company,
			doc.posting_date,
			lines,
			_("Loan loss provisions as on {0}").format(doc.posting_date),
			(doc.doctype, doc.name),
		),
	)


def on_provision_run_cancel(doc) -> None:
	later = frappe.db.get_value(
		"Lend Provision Run", {"company": doc.company, "docstatus": 1, "creation": (">", doc.creation)}
	)
	if later:
		frappe.throw(_("Cancel the later provision run {0} first.").format(later))
	for e in doc.entries:
		frappe.db.set_value(LOAN, e.loan, "provision_held", e.held_before, update_modified=False)
	cancel_journal_entry(doc.journal_entry)


# ---------------------------------------------------------------- penalty waivers
def prepare_waiver(doc) -> None:
	loan = frappe.get_doc(LOAN, doc.loan)
	if loan.docstatus != 1 or loan.status != "Active":
		frappe.throw(_("Loan {0} is {1}.").format(loan.name, _(loan.status).lower()))
	dues = []
	for r in loan.schedule:
		owed = flt(flt(r.penalty) - flt(r.paid_penalty) - flt(r.waived_penalty), 2)
		if owed > 0:
			dues.append({"key": r.name, "penalty": owed, "interest": 0, "principal": 0, "row": r})
	doc.penalty_due = flt(sum(d["penalty"] for d in dues), 2)
	if flt(doc.amount) <= 0 or flt(doc.amount) > doc.penalty_due + 0.005:
		frappe.throw(_("The penalty due is {0}.").format(frappe.format(doc.penalty_due, "Currency")))
	got, _left = calc.allocate(doc.amount, dues)
	rows = {d["key"]: d["row"] for d in dues}
	doc.set("allocations", [])
	for g in got:
		r = rows[g["key"]]
		doc.append(
			"allocations",
			{"instalment": r.instalment, "due_date": r.due_date, "penalty": g["penalty"], "row_name": r.name},
		)


def apply_waiver(doc, sign: int) -> None:
	from loan_ledger.utils.servicing import get_loan, refresh

	loan = get_loan(doc.loan)
	rows = {int(r.instalment): r for r in loan.schedule}
	for a in doc.allocations:
		r = rows.get(int(a.instalment))
		if r:
			r.waived_penalty = max(flt(flt(r.waived_penalty) + sign * flt(a.penalty), 2), 0)
	refresh(loan)


# ---------------------------------------------------------------- write-off
def prepare_write_off(doc) -> None:
	loan = frappe.get_doc(LOAN, doc.loan)
	if loan.docstatus != 1 or loan.status != "Active":
		frappe.throw(_("Loan {0} is {1}.").format(loan.name, _(loan.status).lower()))
	doc.principal = flt(loan.principal_outstanding, 2)
	doc.interest_receivable = flt(sum(flt(r.interest_receivable) for r in loan.schedule), 2)
	total = doc.principal + doc.interest_receivable
	doc.provision_used = flt(min(flt(loan.provision_held), total), 2)
	doc.expense = flt(total - doc.provision_used, 2)


def on_write_off(doc) -> None:
	from loan_ledger.utils.servicing import get_loan, release_collateral, save, snapshot

	loan = get_loan(doc.loan)
	prepare_write_off(doc)
	doc.db_set("snapshot", snapshot(loan), update_modified=False)
	for field in ("principal", "interest_receivable", "provision_used", "expense"):
		doc.db_set(field, doc.get(field), update_modified=False)
	if not (
		setting("write_off_account") and (setting("loan_loss_provision_account") or not doc.provision_used)
	):
		frappe.throw(_("Set the write-off and provision accounts in LoanLedger Settings."))
	lines = [
		{"account": setting("loan_loss_provision_account"), "debit": doc.provision_used},
		{"account": setting("write_off_account"), "debit": doc.expense},
		{"account": loan.loan_account, "credit": doc.principal},
		{"account": loan.interest_receivable_account, "credit": doc.interest_receivable},
	]
	doc.db_set(
		"journal_entry",
		make_journal_entry(
			loan.company,
			doc.posting_date,
			lines,
			_("Write-off of loan {0}: {1}").format(loan.name, doc.reason),
			(doc.doctype, doc.name),
			loan,
		),
	)
	for r in loan.schedule:
		r.interest_receivable = 0
	loan.update(
		{
			"status": "Written Off",
			"written_off_amount": doc.principal + doc.interest_receivable,
			"provision_held": 0,
		}
	)
	save(loan)
	release_collateral(loan)
	notify(
		users_with_roles((MANAGER,)),
		_("Loan {0} of {1} was written off").format(loan.name, loan.borrower_name),
		doctype=LOAN,
		name=loan.name,
	)


def on_write_off_cancel(doc) -> None:
	from loan_ledger.utils.servicing import get_loan, refresh, restore

	loan = get_loan(doc.loan)
	if frappe.db.exists(
		"Lend Repayment", {"loan": loan.name, "docstatus": 1, "creation": (">", doc.creation)}
	):
		frappe.throw(_("Cancel the recoveries made after the write-off first."))
	cancel_journal_entry(doc.journal_entry)
	restore(loan, doc.snapshot)
	for c in loan.collateral:
		frappe.db.set_value("Lend Collateral", c.collateral, {"status": "Pledged", "pledged_to": loan.name})
	refresh(frappe.get_doc(LOAN, loan.name))
