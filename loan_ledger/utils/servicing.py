"""Loans from sanction to closure: schedules, disbursement, repayments, prepayments, settlement and the
loan's position. The arithmetic is in calculations.py; this module applies it to documents and the books."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.accounting import cancel_journal_entry, make_journal_entry
from loan_ledger.utils.notify import publish
from loan_ledger.utils.settings import setting, setting_float, setting_int

LOAN = "Lend Loan"
TERMS = (
	"interest_method",
	"annual_rate",
	"repayment_frequency",
	"penalty_rate",
	"penalty_basis",
	"penalty_grace_days",
	"allocation_order",
	"allow_prepayment",
	"prepayment_fee_percent",
	"prepayment_lock_in",
	"loan_account",
	"interest_receivable_account",
	"interest_income_account",
	"penalty_income_account",
	"fee_income_account",
)
ROW_FIELDS = (
	"instalment",
	"due_date",
	"opening_balance",
	"principal",
	"interest",
	"total",
	"closing_balance",
	"paid_principal",
	"paid_interest",
	"penalty",
	"paid_penalty",
	"waived_penalty",
	"penalty_upto",
	"interest_receivable",
	"accrued_on",
	"status",
	"paid_on",
	"days_late",
)


# ---------------------------------------------------------------- schedule helpers
def rows_of(loan) -> list[dict]:
	"""The loan's instalments as plain dicts for calculations.py (dates as dates, amounts as floats)."""
	out = []
	for r in loan.schedule:
		d = {f: r.get(f) for f in ROW_FIELDS}
		d["name"] = r.name
		d["due_date"] = getdate(r.due_date)
		out.append(d)
	return out


def snapshot(loan) -> str:
	"""The schedule and the terms that a repayment, restructuring or write-off changes, to put back on cancel."""
	terms = (
		"annual_rate",
		"instalments",
		"repayment_frequency",
		"grace_instalments",
		"instalment_amount",
		"provision_held",
		"status",
		"restructured",
		"written_off_amount",
		"closed_on",
	)
	return json.dumps(
		{
			"rows": [{f: r.get(f) for f in ROW_FIELDS} for r in loan.schedule],
			"terms": {f: loan.get(f) for f in terms},
		},
		default=str,
	)


def restore(loan, saved: str) -> None:
	data = json.loads(saved)
	loan.set("schedule", [])
	for row in data["rows"]:
		loan.append("schedule", row)
	for field, value in data["terms"].items():
		loan.set(field, value)
	save(loan)


def holidays(company: str, start, end) -> set:
	if not setting_int("move_off_holidays", 1):
		return set()
	holiday_list = frappe.get_cached_value("Company", company, "default_holiday_list")
	if not holiday_list:
		return set()
	return {
		getdate(d)
		for d in frappe.get_all(
			"Holiday",
			filters={"parent": holiday_list, "holiday_date": ("between", (start, end))},
			pluck="holiday_date",
		)
	}


def first_due(loan, start=None):
	start = getdate(start or loan.disbursement_date)
	if loan.first_due_date and getdate(loan.first_due_date) > start:
		return getdate(loan.first_due_date)
	return calc.add_periods(start, loan.repayment_frequency, 1)


def new_rows(loan, principal, n, first, start_no=1, grace=0, rate=None, frequency=None) -> list[dict]:
	frequency = frequency or loan.repayment_frequency
	days = 400 * max(int(n), 1) // calc.periods_per_year(frequency) + 400
	rows = calc.build_schedule(
		principal,
		flt(loan.annual_rate if rate is None else rate),
		int(n),
		loan.interest_method,
		frequency,
		getdate(first),
		grace=cint(grace),
		holidays=holidays(loan.company, first, add_days(first, days)),
	)
	for r in rows:
		r["instalment"] = r["instalment"] + start_no - 1
		r["status"] = "Upcoming"
	return rows


def build(loan) -> None:
	"""The whole schedule of a draft loan, with its cost to the borrower."""
	rows = new_rows(loan, loan.principal, loan.instalments, first_due(loan), grace=loan.grace_instalments)
	loan.set("schedule", rows)
	summarise(loan)


def summarise(loan) -> None:
	rows = [{"principal": r.principal, "interest": r.interest, "total": r.total} for r in loan.schedule]
	t = calc.totals(rows)
	loan.total_interest = t["interest"]
	loan.total_payable = t["total"]
	loan.total_fees = flt(sum(flt(f.amount) for f in loan.fees), 2)
	regular = [r for r in loan.schedule if flt(r.principal) > 0]
	loan.instalment_amount = flt((regular[0] if regular else loan.schedule[0]).total) if loan.schedule else 0
	loan.maturity_date = loan.schedule[-1].due_date if loan.schedule else None
	if loan.schedule:
		cost = calc.cost_of_credit(loan.principal, rows, loan.repayment_frequency, loan.total_fees)
		loan.apr, loan.effective_rate = cost["apr"], cost["effective_rate"]


def fee_lines(product, principal: float) -> list[dict]:
	out = []
	for f in product.fees:
		value = (
			flt(principal) * flt(f.value) / 100 if f.charge_type == "Percent of the Loan" else flt(f.value)
		)
		if flt(f.min_amount):
			value = max(value, flt(f.min_amount))
		if flt(f.max_amount):
			value = min(value, flt(f.max_amount))
		value = flt(value, 2)
		if value > 0:
			out.append(
				{
					"fee": f.fee,
					"amount": value,
					"income_account": f.income_account or product.fee_income_account,
				}
			)
	return out


def apply_product(loan, keep_rate: bool = False) -> None:
	product = frappe.get_cached_doc("Lend Product", loan.product)
	rate = loan.annual_rate
	for field in TERMS:
		loan.set(field, product.get(field))
	if keep_rate and rate:
		loan.annual_rate = rate
	loan.company = product.company
	loan.set("fees", fee_lines(product, loan.principal or 0))


def check_terms(loan) -> None:
	"""A loan within its product's limits."""
	product = frappe.get_cached_doc("Lend Product", loan.product)
	if loan.company != product.company:
		frappe.throw(_("Product {0} belongs to {1}.").format(product.name, product.company))
	amount, n = flt(loan.principal), cint(loan.instalments)
	if flt(product.min_amount) and amount < flt(product.min_amount):
		frappe.throw(
			_("The smallest {0} loan is {1}.").format(
				product.name, frappe.format(product.min_amount, "Currency")
			)
		)
	if flt(product.max_amount) and amount > flt(product.max_amount):
		frappe.throw(
			_("The largest {0} loan is {1}.").format(
				product.name, frappe.format(product.max_amount, "Currency")
			)
		)
	if cint(product.min_instalments) and n < cint(product.min_instalments):
		frappe.throw(
			_("{0} loans need at least {1} instalments.").format(product.name, product.min_instalments)
		)
	if cint(product.max_instalments) and n > cint(product.max_instalments):
		frappe.throw(
			_("{0} loans have at most {1} instalments.").format(product.name, product.max_instalments)
		)
	if cint(loan.grace_instalments) > cint(product.max_grace_instalments):
		frappe.throw(
			_("{0} allows {1} interest-only instalments.").format(
				product.name, cint(product.max_grace_instalments)
			)
		)
	rate = flt(loan.annual_rate)
	low, high = flt(product.min_rate), flt(product.max_rate)
	if (low and rate < low) or (high and rate > high):
		frappe.throw(_("The rate must be between {0}% and {1}%.").format(low or 0, high or rate))


# ---------------------------------------------------------------- sanction
def on_sanction(loan) -> None:
	borrower = frappe.db.get_value("Lend Borrower", loan.borrower, ["status", "kyc_status"], as_dict=True)
	if borrower.status != "Active":
		frappe.throw(_("{0} is {1}.").format(loan.borrower_name, _(borrower.status).lower()))
	if borrower.kyc_status != "Verified":
		frappe.throw(_("Verify {0}'s identity before sanctioning a loan.").format(loan.borrower_name))
	if loan.application:
		app = frappe.db.get_value("Lend Application", loan.application, ["status", "loan"], as_dict=True)
		if app.status != "Approved" or (app.loan and app.loan != loan.name):
			frappe.throw(_("Application {0} is {1}.").format(loan.application, _(app.status).lower()))
	product = frappe.get_cached_doc("Lend Product", loan.product)
	cover = sum(flt(c.lendable_value) for c in loan.collateral) / flt(loan.principal) * 100
	if flt(product.min_collateral_cover) and cover + 1e-6 < flt(product.min_collateral_cover):
		frappe.throw(
			_("{0} loans need collateral worth {1}% of the loan; this one has {2}%.").format(
				product.name, product.min_collateral_cover, round(cover, 1)
			)
		)
	if len(loan.guarantors) < cint(product.guarantors_needed):
		frappe.throw(_("{0} loans need {1} guarantors.").format(product.name, product.guarantors_needed))
	for c in loan.collateral:
		status, pledged = frappe.db.get_value("Lend Collateral", c.collateral, ["status", "pledged_to"])
		if status != "Available" and pledged != loan.name:
			frappe.throw(_("Collateral {0} is {1}.").format(c.collateral, _(status).lower()))
		frappe.db.set_value("Lend Collateral", c.collateral, {"status": "Pledged", "pledged_to": loan.name})
	loan.db_set("status", "Sanctioned")
	if loan.application:
		frappe.db.set_value(
			"Lend Application", loan.application, {"status": "Loan Created", "loan": loan.name}
		)
	publish("loan", loan=loan.name)


def on_loan_cancel(loan) -> None:
	if frappe.db.exists("Lend Disbursement", {"loan": loan.name, "docstatus": 1}):
		frappe.throw(_("Cancel the disbursement first."))
	release_collateral(loan)
	loan.db_set("status", "Cancelled")
	if loan.application:
		frappe.db.set_value("Lend Application", loan.application, {"status": "Approved", "loan": None})


def release_collateral(loan) -> None:
	for c in loan.collateral:
		if frappe.db.get_value("Lend Collateral", c.collateral, "pledged_to") == loan.name:
			frappe.db.set_value("Lend Collateral", c.collateral, {"status": "Released", "pledged_to": None})


def save(loan) -> None:
	loan.flags.ignore_validate_update_after_submit = True
	loan.flags.ignore_permissions = True
	loan.flags.from_loan_ledger = True
	loan.save()


def get_loan(name: str):
	return frappe.get_doc(LOAN, name, for_update=True)


# ---------------------------------------------------------------- disbursement
def prepare_disbursement(doc) -> None:
	loan = frappe.get_doc(LOAN, doc.loan)
	if loan.docstatus != 1 or loan.status != "Sanctioned":
		frappe.throw(
			_("Loan {0} is {1}: only a sanctioned loan can be disbursed.").format(
				loan.name, _(loan.status).lower()
			)
		)
	other = frappe.db.get_value(
		"Lend Disbursement", {"loan": loan.name, "docstatus": 1, "name": ("!=", doc.name)}
	)
	if other:
		frappe.throw(_("Loan {0} was disbursed by {1}.").format(loan.name, other))
	doc.amount = flt(loan.principal)
	doc.fees = flt(sum(flt(f.amount) for f in loan.fees), 2)
	doc.net_amount = flt(doc.amount - doc.fees, 2)
	if doc.net_amount <= 0:
		frappe.throw(_("The fees take up the whole loan."))
	doc.paid_from_account = doc.paid_from_account or setting("disbursement_account")


def on_disburse(doc) -> None:
	loan = get_loan(doc.loan)
	date = getdate(doc.posting_date)
	if date != getdate(loan.disbursement_date) or not loan.schedule:
		loan.disbursement_date = date
		loan.set(
			"schedule",
			new_rows(
				loan, loan.principal, loan.instalments, first_due(loan, date), grace=loan.grace_instalments
			),
		)
		summarise(loan)
	lines = [
		{"account": loan.loan_account, "debit": doc.amount},
		{"account": doc.paid_from_account, "credit": doc.net_amount},
	]
	for f in loan.fees:
		account = f.income_account or loan.fee_income_account
		if flt(f.amount) and not account:
			frappe.throw(_("Set the fee income account of loan {0}.").format(loan.name))
		lines.append({"account": account, "credit": f.amount, "remark": f.fee})
	doc.db_set(
		"journal_entry",
		make_journal_entry(
			loan.company,
			doc.posting_date,
			lines,
			_("Disbursement of loan {0} to {1}").format(loan.name, loan.borrower_name),
			(doc.doctype, doc.name),
			loan,
			doc.reference_no,
			doc.reference_date,
		),
	)
	loan.update({"status": "Active", "disbursed_amount": doc.amount, "disbursed_on": date})
	save(loan)
	refresh(loan)
	from loan_ledger.utils import borrowers, emails

	borrowers.refresh_stats(loan.borrower)
	emails.disbursed(loan, doc)


def on_disbursement_cancel(doc) -> None:
	loan = get_loan(doc.loan)
	for doctype in ("Lend Repayment", "Lend Restructure", "Lend Write Off", "Lend Penalty Waiver"):
		if frappe.db.exists(doctype, {"loan": loan.name, "docstatus": 1}):
			frappe.throw(_("Cancel the loan's {0} records first.").format(_(doctype)))
	if frappe.db.exists("Lend Accrual Entry", {"loan": loan.name, "docstatus": 1}):
		frappe.throw(_("Interest was accrued on this loan: cancel those accrual runs first."))
	cancel_journal_entry(doc.journal_entry)
	for r in loan.schedule:
		r.update({"penalty": 0, "penalty_upto": None, "status": "Upcoming"})
	loan.update({"status": "Sanctioned", "disbursed_amount": 0, "disbursed_on": None})
	save(loan)
	refresh(loan)


# ---------------------------------------------------------------- repayments
def period_start(loan, date):
	"""The last due date on or before `date` (or the disbursement), from which broken-period interest runs."""
	past = [getdate(r.due_date) for r in loan.schedule if getdate(r.due_date) <= getdate(date)]
	return max(past) if past else getdate(loan.disbursed_on or loan.disbursement_date)


def quote(loan, date) -> dict:
	return calc.foreclosure_quote(
		rows_of(loan),
		getdate(date),
		flt(loan.annual_rate),
		period_start(loan, date),
		flt(loan.prepayment_fee_percent),
	)


def _due_rows(loan, date, upcoming: bool = False) -> list[dict]:
	date = getdate(date)
	rows = [r for r in rows_of(loan) if (r["due_date"] > date) == upcoming]
	return [r for r in rows if any(calc.unpaid(r).values())]


def plan(loan, doc) -> dict:
	"""How a payment is applied. Returns {"allocations", "broken_period_interest", "prepayment_fee",
	"prepaid_principal", "recovery", "settle"}."""
	amount, date, kind = flt(doc.amount, 2), getdate(doc.posting_date), doc.repayment_type
	out = {
		"allocations": [],
		"broken_period_interest": 0.0,
		"prepayment_fee": 0.0,
		"prepaid_principal": 0.0,
		"recovery": 0.0,
		"settle": False,
	}
	if loan.status == "Written Off":
		out["recovery"] = amount
		return out
	if loan.status != "Active":
		frappe.throw(_("Loan {0} is {1}.").format(loan.name, _(loan.status).lower()))
	order = loan.allocation_order or calc.ORDERS[0]
	due = _due_rows(loan, date)
	by_name = {r["name"]: r for r in rows_of(loan)}
	if kind == "Full Settlement":
		q = quote(loan, date)
		if abs(amount - q["total"]) > 0.005:
			frappe.throw(
				_("The loan settles today with exactly {0}.").format(frappe.format(q["total"], "Currency"))
			)
		allocations, _left = calc.allocate(
			q["arrears_principal"] + q["arrears_interest"] + q["penalty"],
			[{"key": r["name"], **calc.unpaid(r)} for r in due],
			order,
		)
		for r in _due_rows(loan, date, upcoming=True):
			u = calc.unpaid(r)
			allocations.append(
				{
					"key": r["name"],
					"penalty": 0.0,
					"interest": 0.0,
					"principal": u["principal"],
					"interest_waived": u["interest"],
				}
			)
		out.update(
			allocations=allocations,
			broken_period_interest=q["broken_period_interest"],
			prepayment_fee=q["prepayment_fee"],
			settle=True,
		)
	else:
		allocations, left = calc.allocate(amount, [{"key": r["name"], **calc.unpaid(r)} for r in due], order)
		if left > 0 and kind == "Part Prepayment":
			check_prepayment(loan, date)  # the dues were paid first
			fee = flt(loan.prepayment_fee_percent) / 100
			prepaid = flt(left / (1 + fee), 2)
			future = sum(calc.unpaid(r)["principal"] for r in _due_rows(loan, date, upcoming=True))
			if prepaid >= future:
				frappe.throw(_("That pays off the whole loan: use Full Settlement."))
			out.update(prepaid_principal=prepaid, prepayment_fee=flt(left - prepaid, 2))
		elif left > 0:
			# paid ahead: the next instalments, in order
			ahead = [
				{"key": r["name"], **calc.unpaid(r), "penalty": 0}
				for r in _due_rows(loan, date, upcoming=True)
			]
			more, left = calc.allocate(left, ahead, "Instalment by Instalment")
			allocations += more
			if left > 0.005:
				frappe.throw(
					_("That is {0} more than the loan owes: use Full Settlement.").format(
						frappe.format(left, "Currency")
					)
				)
		elif kind == "Part Prepayment":
			frappe.throw(
				_("Nothing is left for a prepayment after the dues of {0}.").format(
					frappe.format(amount, "Currency")
				)
			)
		out["allocations"] = allocations
	for a in out["allocations"]:
		row = by_name[a["key"]]
		a.setdefault("interest_waived", 0.0)
		a["interest_from_receivable"] = min(flt(a["interest"]), flt(row["interest_receivable"]))
		a["instalment"], a["due_date"] = row["instalment"], row["due_date"]
	return out


def check_prepayment(loan, date) -> None:
	if not cint(loan.allow_prepayment):
		frappe.throw(_("Loan {0} can't be prepaid.").format(loan.name))
	lock_in = cint(loan.prepayment_lock_in)
	fallen_due = sum(1 for r in loan.schedule if getdate(r.due_date) <= getdate(date))
	if lock_in and fallen_due < lock_in:
		frappe.throw(_("Loan {0} can be prepaid from instalment {1}.").format(loan.name, lock_in))


def prepare_repayment(doc) -> None:
	loan = frappe.get_doc(LOAN, doc.loan)
	if loan.docstatus != 1 or loan.status not in ("Active", "Written Off"):
		frappe.throw(_("Loan {0} is {1}.").format(loan.name, _(loan.status).lower()))
	if flt(doc.amount) <= 0:
		frappe.throw(_("Enter the amount received."))
	if loan.disbursed_on and getdate(doc.posting_date) < getdate(loan.disbursed_on):
		frappe.throw(_("The loan was disbursed on {0}.").format(frappe.format(loan.disbursed_on, "Date")))
	later = frappe.db.get_value(
		"Lend Repayment",
		{
			"loan": loan.name,
			"docstatus": 1,
			"posting_date": (">", doc.posting_date),
			"name": ("!=", doc.name),
		},
	)
	if later:
		frappe.throw(_("Repayment {0} is dated later: payments are applied in date order.").format(later))
	if loan.status == "Written Off" and doc.repayment_type != "Instalment":
		doc.repayment_type = "Instalment"
	doc.paid_to_account = doc.paid_to_account or setting("collection_account")
	p = plan(loan, doc)
	_fill(doc, p)


def _fill(doc, p) -> None:
	doc.set("allocations", [])
	for a in p["allocations"]:
		doc.append(
			"allocations",
			{
				"instalment": a["instalment"],
				"due_date": a["due_date"],
				"penalty": a["penalty"],
				"interest": a["interest"],
				"interest_from_receivable": a["interest_from_receivable"],
				"interest_waived": a["interest_waived"],
				"principal": a["principal"],
				"row_name": a["key"],
			},
		)
	doc.penalty_paid = flt(sum(a["penalty"] for a in p["allocations"]), 2)
	doc.interest_paid = flt(sum(a["interest"] for a in p["allocations"]), 2)
	doc.principal_paid = flt(sum(a["principal"] for a in p["allocations"]) + p["prepaid_principal"], 2)
	doc.broken_period_interest = p["broken_period_interest"]
	doc.prepayment_fee = p["prepayment_fee"]
	doc.recovery = p["recovery"]


def on_repayment(doc) -> None:
	loan = get_loan(doc.loan)
	doc.db_set("snapshot", snapshot(loan), update_modified=False)
	p = plan(loan, doc)  # the same plan validate stored on the repayment a moment ago
	date = getdate(doc.posting_date)
	rows = {r.name: r for r in loan.schedule}
	for a in p["allocations"]:
		r = rows[a["key"]]
		r.paid_penalty = flt(flt(r.paid_penalty) + a["penalty"], 2)
		r.paid_interest = flt(flt(r.paid_interest) + a["interest"], 2)
		r.paid_principal = flt(flt(r.paid_principal) + a["principal"], 2)
		r.interest_receivable = flt(flt(r.interest_receivable) - a["interest_from_receivable"], 2)
		if a["interest_waived"]:
			r.interest = flt(flt(r.interest) - a["interest_waived"], 2)
			r.total = flt(flt(r.principal) + flt(r.interest), 2)
		if calc.row_status(dict(r.as_dict(), due_date=getdate(r.due_date)), date) == "Paid":
			r.paid_on = date
			r.days_late = max((date - getdate(r.due_date)).days, 0)
	if p["prepaid_principal"]:
		reschedule_after_prepayment(loan, date, p["prepaid_principal"], doc.prepayment_action)
	save(loan)
	from_receivable = sum(a["interest_from_receivable"] for a in p["allocations"])
	interest = sum(a["interest"] for a in p["allocations"])
	principal = sum(a["principal"] for a in p["allocations"]) + p["prepaid_principal"]
	lines = [
		{"account": doc.paid_to_account, "debit": doc.amount},
		{"account": loan.penalty_income_account, "credit": sum(a["penalty"] for a in p["allocations"])},
		{"account": loan.interest_receivable_account, "credit": from_receivable},
		{
			"account": loan.interest_income_account,
			"credit": interest - from_receivable + p["broken_period_interest"],
		},
		{"account": loan.loan_account, "credit": principal},
		{"account": loan.fee_income_account, "credit": p["prepayment_fee"], "remark": _("Prepayment fee")},
		{"account": setting("recovery_income_account"), "credit": p["recovery"]},
	]
	if p["prepayment_fee"] and not loan.fee_income_account:
		frappe.throw(_("Set the fee income account of loan {0}.").format(loan.name))
	if p["recovery"] and not setting("recovery_income_account"):
		frappe.throw(_("Set the recoveries account in LoanLedger Settings."))
	doc.db_set(
		"journal_entry",
		make_journal_entry(
			loan.company,
			doc.posting_date,
			lines,
			_("Repayment {0} of loan {1} by {2}").format(doc.name, loan.name, loan.borrower_name),
			(doc.doctype, doc.name),
			loan,
			doc.reference_no,
			doc.reference_date,
		),
	)
	refresh(loan, today=max(date, getdate(nowdate())))
	from loan_ledger.utils import borrowers, collections, emails

	collections.check_promises(loan.name)
	borrowers.refresh_stats(loan.borrower)
	emails.receipt(loan, doc)


def on_repayment_cancel(doc) -> None:
	loan = get_loan(doc.loan)
	was_closed = loan.status == "Closed"
	for doctype in ("Lend Repayment", "Lend Restructure", "Lend Write Off"):
		later = frappe.get_all(
			doctype,
			filters={
				"loan": loan.name,
				"docstatus": 1,
				"name": ("!=", doc.name),
				"creation": (">", doc.creation),
			},
			pluck="name",
			limit=1,
		)
		if later:
			frappe.throw(
				_("Cancel {0} {1} first: it came after this repayment.").format(_(doctype), later[0])
			)
	if doc.repayment_type in ("Part Prepayment", "Full Settlement") and doc.snapshot:
		# the schedule was rebuilt (or its future interest waived): put back the schedule as it was
		accrued_since = frappe.db.sql(
			"""select e.name from `tabLend Accrual Entry` e join `tabLend Accrual Run` r on r.name = e.parent
			where e.loan = %s and r.docstatus = 1 and r.creation > %s limit 1""",
			(loan.name, doc.creation),
		)
		if accrued_since:
			frappe.throw(
				_("Interest was accrued on the new schedule since: cancel those accrual runs first.")
			)
		restore(loan, doc.snapshot)
	else:
		# instalment numbers stay unique when a schedule is rebuilt, row names don't
		rows = {cint(r.instalment): r for r in loan.schedule}
		for a in doc.allocations:
			r = rows.get(cint(a.instalment))
			if not r:
				continue
			r.paid_penalty = flt(flt(r.paid_penalty) - flt(a.penalty), 2)
			r.paid_interest = flt(flt(r.paid_interest) - flt(a.interest), 2)
			r.paid_principal = flt(flt(r.paid_principal) - flt(a.principal), 2)
			r.interest_receivable = flt(flt(r.interest_receivable) + flt(a.interest_from_receivable), 2)
			r.paid_on, r.days_late = None, 0
		save(loan)
	cancel_journal_entry(doc.journal_entry)
	if was_closed:
		loan.db_set({"status": "Active", "closed_on": None})
		for c in loan.collateral:
			if frappe.db.get_value("Lend Collateral", c.collateral, "status") == "Released":
				frappe.db.set_value(
					"Lend Collateral", c.collateral, {"status": "Pledged", "pledged_to": loan.name}
				)
	refresh(frappe.get_doc(LOAN, loan.name))
	from loan_ledger.utils import borrowers

	borrowers.refresh_stats(loan.borrower)


def reschedule_after_prepayment(loan, date, prepaid: float, action: str) -> None:
	"""Spread what is left over new instalments: as many as before with a smaller instalment, or fewer
	instalments of about the same size. Instalments already paid or partly paid stay as they are."""
	date = getdate(date)
	keep, redo = [], []
	for r in loan.schedule:
		touched = (
			getdate(r.due_date) <= date or flt(r.paid_principal) or flt(r.paid_interest) or flt(r.penalty)
		)
		(keep if touched else redo).append(r)
	if not redo:
		frappe.throw(_("No future instalment is left to prepay."))
	principal = flt(sum(flt(r.principal) for r in redo) - prepaid, 2)
	first = getdate(redo[0].due_date)
	regular = flt(loan.instalment_amount) if loan.interest_method == calc.EMI else flt(redo[0].principal)
	if action == "Smaller Instalments":
		n = len(redo)
	else:
		try:
			n = calc.tenure_for_instalment(
				principal, flt(loan.annual_rate), loan.interest_method, loan.repayment_frequency, regular
			)
		except ValueError:
			n = len(redo)
		n = max(1, min(n, len(redo)))
	start_no = cint(redo[0].instalment)
	loan.set("schedule", keep)  # the same rows (and names) for the instalments kept
	if principal > 0:
		for row in new_rows(loan, principal, n, first, start_no=start_no):
			loan.append("schedule", row)
	summarise_after_change(loan)


def summarise_after_change(loan) -> None:
	future = [r for r in loan.schedule if flt(r.principal) > 0 and not flt(r.paid_principal)]
	if future:
		loan.instalment_amount = flt(future[0].total)
	loan.maturity_date = loan.schedule[-1].due_date if loan.schedule else loan.maturity_date


# ---------------------------------------------------------------- the loan's position
def refresh(loan, today=None, save_doc: bool = True) -> dict:
	"""Statuses of the instalments, what is due and overdue, days past due, the asset class and closure."""
	today = getdate(today or nowdate())
	if loan.docstatus != 1 or loan.status not in ("Active", "Closed"):
		return {}
	tolerance = setting_float("dpd_tolerance", 1)
	rows = rows_of(loan)
	for r, doc_row in zip(rows, loan.schedule, strict=True):
		status = calc.row_status(r, today, tolerance)
		if status != doc_row.status:
			doc_row.status = status
		if status == "Overdue":
			doc_row.days_late = (today - r["due_date"]).days
	pos = calc.position(rows, today)
	dpd = calc.days_past_due(rows, today, tolerance)
	upcoming = next((r for r in rows if r["due_date"] >= today and any(calc.unpaid(r).values())), None)
	paid = frappe.db.sql(
		"select coalesce(sum(amount), 0) from `tabLend Repayment` where loan = %s and docstatus = 1",
		loan.name,
	)[0][0]
	loan.update(
		{
			"principal_outstanding": pos["principal_outstanding"],
			"interest_due": pos["interest_due"],
			"penalty_due": pos["penalty_due"],
			"total_due": pos["total_due"],
			"overdue_amount": pos["overdue_amount"],
			"days_past_due": dpd,
			"next_due_date": upcoming["due_date"] if upcoming else None,
			"next_due_amount": flt(sum(calc.unpaid(upcoming).values()), 2) if upcoming else 0,
			"maturity_date": rows[-1]["due_date"] if rows else None,
			"interest_receivable": flt(sum(flt(r.interest_receivable) for r in loan.schedule), 2),
			"total_paid": flt(paid, 2),
			"refreshed_on": now_datetime(),
		}
	)
	closed_now = False
	if loan.status == "Active" and rows and all(calc.row_status(r, today, 0.005) == "Paid" for r in rows):
		loan.status, loan.closed_on, closed_now = "Closed", today, True
	from loan_ledger.utils import risk

	if loan.status == "Active":
		risk.classify_loan(loan, dpd, today)
	if save_doc:
		for r in loan.schedule:
			r.db_update()
		loan.db_update()
	if closed_now:
		release_collateral(loan)
		from loan_ledger.utils import emails

		emails.closed(loan)
	if not frappe.flags.in_lend_batch:
		publish("loan", loan=loan.name)
	return pos
