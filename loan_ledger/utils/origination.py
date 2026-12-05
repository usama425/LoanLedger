"""Loan applications: affordability, credit scoring, approval within limits, and the loan that follows."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from loan_ledger.utils import calculations as calc
from loan_ledger.utils import scoring
from loan_ledger.utils.notify import notify, publish, users_with_roles
from loan_ledger.utils.roles import ANALYST, MANAGER, roles
from loan_ledger.utils.settings import get_settings, setting, setting_int

APP = "Lend Application"
FACTOR_KEYS = {label: key for key, label in scoring.FACTORS.items()}
OPEN = ("Draft", "Submitted", "Under Appraisal")


def instalment_for(product, amount, n, frequency, rate=None) -> float:
	"""The largest instalment of the proposed loan (the first one, for equal-principal loans)."""
	if not (flt(amount) > 0 and cint(n) > 0):
		return 0.0
	rows = calc.build_schedule(
		amount,
		flt(rate if rate is not None else product.annual_rate),
		cint(n),
		product.interest_method,
		frequency or product.repayment_frequency,
		calc.add_periods(getdate(nowdate()), frequency or product.repayment_frequency, 1),
	)
	return max(r["total"] for r in rows)


def assess(doc) -> None:
	"""Affordability and collateral cover, shown on the application and used by the scorecard."""
	product = frappe.get_cached_doc("Lend Product", doc.product)
	borrower = frappe.get_cached_doc("Lend Borrower", doc.borrower)
	frequency = doc.repayment_frequency or product.repayment_frequency
	instalment = instalment_for(product, doc.amount, doc.instalments, frequency)
	doc.monthly_instalment = calc.monthly_equivalent(instalment, frequency)
	doc.debt_to_income = (
		calc.debt_to_income(doc.monthly_instalment, borrower.other_debt_payments, borrower.monthly_income)
		or 0
	)
	capacity_monthly = flt(borrower.monthly_income) * flt(product.max_debt_to_income or 50) / 100 - flt(
		borrower.other_debt_payments
	)
	capacity = capacity_monthly * 12 / calc.periods_per_year(frequency)
	doc.max_affordable = (
		calc.max_affordable(
			capacity, product.annual_rate, cint(doc.instalments), frequency, product.interest_method
		)
		if cint(doc.instalments)
		else 0
	)
	cover = sum(flt(c.lendable_value) for c in doc.collateral)
	doc.collateral_cover = round(cover / flt(doc.amount) * 100, 2) if flt(doc.amount) else 0


def check(doc) -> None:
	product = frappe.get_cached_doc("Lend Product", doc.product)
	if not product.is_active:
		frappe.throw(_("Product {0} isn't offered any more.").format(product.name))
	borrower = frappe.get_cached_doc("Lend Borrower", doc.borrower)
	if borrower.status != "Active":
		frappe.throw(_("{0} is {1}.").format(borrower.borrower_name, _(borrower.status).lower()))
	wanted = {"Individual": "Individual", "Business": "Business"}.get(product.borrower_type)
	if wanted and borrower.borrower_type != wanted:
		frappe.throw(_("{0} is for {1} borrowers.").format(product.name, _(wanted).lower()))
	if product.borrower_type == "Group Members" and not borrower.lending_group:
		frappe.throw(_("{0} is for members of a lending group.").format(product.name))
	doc.repayment_frequency = doc.repayment_frequency or product.repayment_frequency
	amount, n = flt(doc.amount), cint(doc.instalments)
	if amount <= 0 or n <= 0:
		frappe.throw(_("Enter the amount and the number of instalments."))
	if flt(product.max_amount) and amount > flt(product.max_amount):
		frappe.throw(
			_("{0} lends up to {1}.").format(product.name, frappe.format(product.max_amount, "Currency"))
		)
	if flt(product.min_amount) and amount < flt(product.min_amount):
		frappe.throw(
			_("{0} lends from {1}.").format(product.name, frappe.format(product.min_amount, "Currency"))
		)
	if cint(product.max_instalments) and n > cint(product.max_instalments):
		frappe.throw(
			_("{0} loans have at most {1} instalments.").format(product.name, product.max_instalments)
		)
	if cint(product.min_instalments) and n < cint(product.min_instalments):
		frappe.throw(
			_("{0} loans need at least {1} instalments.").format(product.name, product.min_instalments)
		)
	seen = set()
	for c in doc.collateral:
		if c.collateral in seen:
			frappe.throw(_("Collateral {0} is listed twice.").format(c.collateral))
		seen.add(c.collateral)
		owner, status = frappe.db.get_value("Lend Collateral", c.collateral, ["borrower", "status"])
		if owner != doc.borrower and not any(g.borrower == owner for g in doc.guarantors):
			frappe.throw(
				_("Collateral {0} belongs to someone who isn't the borrower or a guarantor.").format(
					c.collateral
				)
			)
		if status != "Available":
			frappe.throw(_("Collateral {0} is {1}.").format(c.collateral, _(status).lower()))
	if doc.status in OPEN and frappe.db.exists(
		APP, {"borrower": doc.borrower, "status": ("in", OPEN), "name": ("!=", doc.name)}
	):
		frappe.throw(_("{0} already has an application in progress.").format(borrower.borrower_name))


def missing_documents(doc) -> list[str]:
	product = frappe.get_cached_doc("Lend Product", doc.product)
	wanted = [d.strip() for d in (product.required_documents or "").splitlines() if d.strip()]
	have = {(d.document_type or "").strip().lower() for d in doc.documents if d.attachment}
	have |= {
		(d.document_type or "").strip().lower()
		for d in frappe.get_cached_doc("Lend Borrower", doc.borrower).documents
		if d.attachment
	}
	return [w for w in wanted if w.lower() not in have]


def submit(name: str) -> str:
	doc = frappe.get_doc(APP, name)
	doc.check_permission("write")
	if doc.status != "Draft":
		frappe.throw(_("This application is {0}.").format(_(doc.status).lower()))
	missing = missing_documents(doc)
	if missing:
		frappe.throw(_("Attach these documents first: {0}.").format(", ".join(missing)))
	doc.status = "Submitted"
	doc.flags.ignore_permissions = True
	doc.save()
	notify(
		users_with_roles((ANALYST, MANAGER)),
		_("New loan application from {0}").format(doc.borrower_name),
		doctype=APP,
		name=doc.name,
	)
	from loan_ledger.utils import emails

	emails.application_received(doc)
	publish("application")
	return doc.status


# ---------------------------------------------------------------- scoring
def factor_values(doc) -> dict:
	borrower = frappe.get_doc("Lend Borrower", doc.borrower)
	from loan_ledger.utils.borrowers import refresh_stats

	refresh_stats(borrower.name)
	borrower.reload()
	has_history = frappe.db.exists(
		"Lend Loan",
		{"borrower": borrower.name, "docstatus": 1, "status": ("in", ("Active", "Closed", "Written Off"))},
	)
	return {
		"age": calc.age(
			getdate(borrower.date_of_birth) if borrower.date_of_birth else None, getdate(nowdate())
		)
		if borrower.borrower_type == "Individual"
		else None,
		"monthly_income": flt(borrower.monthly_income) or None,
		"debt_to_income": flt(doc.debt_to_income) if flt(borrower.monthly_income) else None,
		"employment_years": flt(borrower.employment_years),
		"active_loans": cint(borrower.active_loans),
		"on_time_share": flt(borrower.on_time_share) if has_history else None,
		"worst_dpd": cint(borrower.worst_dpd) if has_history else None,
		"collateral_cover": flt(doc.collateral_cover),
		"guarantors": len(doc.guarantors),
		"bureau_score": cint(doc.bureau_score) or None,
		"group_member": 1 if borrower.lending_group else 0,
		"kyc_verified": 1 if borrower.kyc_status == "Verified" else 0,
	}


def appraise(name: str) -> dict:
	"""Score the application with the product's scorecard and record the recommendation."""
	doc = frappe.get_doc(APP, name)
	doc.check_permission("write")
	if doc.status not in ("Submitted", "Under Appraisal"):
		frappe.throw(_("Only submitted applications are appraised."))
	assess(doc)
	product = frappe.get_cached_doc("Lend Product", doc.product)
	card_name = product.scorecard or setting("default_scorecard")
	if not card_name:
		frappe.throw(_("Choose a credit scorecard for {0} or in LoanLedger Settings.").format(product.name))
	card = frappe.get_cached_doc("Lend Credit Scorecard", card_name)
	rules = [
		{
			"factor": FACTOR_KEYS.get(r.factor, r.factor),
			"from_value": r.from_value,
			"to_value": r.to_value,
			"points": r.points,
			"knockout": r.knockout,
			"when_missing": r.when_missing,
			"label": r.label,
		}
		for r in card.rules
	]
	result = scoring.score(factor_values(doc), rules, card.approve_at, card.refer_at)
	affordable = not flt(product.max_debt_to_income) or flt(doc.debt_to_income) <= flt(
		product.max_debt_to_income
	)
	recommendation = result["decision"]
	if recommendation == "Approve" and not affordable:
		recommendation = "Refer"
	doc.update(
		{
			"status": "Under Appraisal",
			"score": result["percent"],
			"risk_grade": result["grade"],
			"recommendation": recommendation,
			"scorecard": card.name,
			"scored_on": now_datetime(),
			"appraised_by": frappe.session.user,
		}
	)
	doc.set(
		"score_lines",
		[
			{
				"factor": line["label"],
				"value": "" if line["value"] is None else f"{line['value']:g}",
				"band": line["band"],
				"points": line["points"],
				"knockout": line["knockout"],
			}
			for line in result["lines"]
		],
	)
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.set_value(
		"Lend Borrower",
		doc.borrower,
		{"last_score": result["percent"], "risk_grade": result["grade"]},
		update_modified=False,
	)
	publish("application")
	return {**result, "recommendation": recommendation, "affordable": affordable}


# ---------------------------------------------------------------- decisions
def approval_limit(user: str | None = None) -> float:
	mine = roles(user)
	if "System Manager" in mine:
		return float("inf")
	rows = get_settings().approval_limits
	if MANAGER in mine and MANAGER not in {r.role for r in rows}:
		return float("inf")  # managers approve any amount unless the settings give them a limit
	return max([flt(r.max_amount) for r in rows if r.role in mine] or [0.0])


def decide(name: str, decision: str, terms: dict | None = None) -> str:
	doc = frappe.get_doc(APP, name)
	doc.check_permission("write")
	terms = frappe._dict(terms or {})
	if doc.status not in ("Submitted", "Under Appraisal"):
		frappe.throw(_("This application is {0}.").format(_(doc.status).lower()))
	user = frappe.session.user
	if decision == "Rejected":
		if not (terms.reason or "").strip():
			frappe.throw(_("Give the reason for the rejection."))
		doc.update({"status": "Rejected", "rejection_reason": terms.reason})
	elif decision == "Approved":
		if not doc.scored_on:
			frappe.throw(_("Appraise the application first."))
		if setting_int("four_eyes", 1) and doc.appraised_by == user and "System Manager" not in roles():
			frappe.throw(_("Someone other than the appraiser must approve it."))
		product = frappe.get_cached_doc("Lend Product", doc.product)
		amount = flt(terms.amount or doc.amount)
		rate = flt(terms.rate if terms.rate not in (None, "") else product.annual_rate)
		n = cint(terms.instalments or doc.instalments)
		if amount > flt(doc.amount):
			frappe.throw(_("The approved amount can't be more than the amount requested."))
		if amount > approval_limit(user):
			frappe.throw(
				_("Your approval limit is {0}.").format(frappe.format(approval_limit(user), "Currency"))
			)
		low, high = flt(product.min_rate), flt(product.max_rate)
		if (low and rate < low) or (high and rate > high):
			frappe.throw(_("The rate must be between {0}% and {1}%.").format(low or 0, high or rate))
		doc.update(
			{
				"status": "Approved",
				"approved_amount": amount,
				"approved_rate": rate,
				"approved_instalments": n,
				"grace_instalments": cint(terms.grace_instalments),
				"conditions": terms.conditions,
			}
		)
	elif decision == "Withdrawn":
		doc.status = "Withdrawn"
	else:
		frappe.throw(_("Unknown decision {0}.").format(decision))
	doc.update({"decided_by": user, "decided_on": now_datetime()})
	doc.flags.ignore_permissions = True
	doc.save()
	if decision in ("Approved", "Rejected"):
		from loan_ledger.utils import emails

		emails.application_decision(doc)
	publish("application")
	return doc.status


def make_loan(name: str) -> str:
	"""A draft loan on the approved terms, for the officer to check and send for sanction."""
	app = frappe.get_doc(APP, name)
	if app.status != "Approved":
		frappe.throw(_("Only approved applications become loans."))
	existing = frappe.db.get_value("Lend Loan", {"application": app.name, "docstatus": ("<", 2)})
	if existing:
		return existing
	borrower = frappe.get_cached_doc("Lend Borrower", app.borrower)
	loan = frappe.new_doc("Lend Loan")
	loan.update(
		{
			"borrower": app.borrower,
			"application": app.name,
			"product": app.product,
			"principal": app.approved_amount,
			"instalments": app.approved_instalments,
			"grace_instalments": app.grace_instalments,
			"disbursement_date": add_days(nowdate(), 1),
			"branch": app.branch or borrower.branch,
			"loan_officer": app.loan_officer or borrower.loan_officer,
		}
	)
	from loan_ledger.utils.servicing import apply_product

	apply_product(loan)
	loan.annual_rate = app.approved_rate
	loan.repayment_frequency = app.repayment_frequency or loan.repayment_frequency
	for c in app.collateral:
		loan.append("collateral", {"collateral": c.collateral, "lendable_value": c.lendable_value})
	for g in app.guarantors:
		loan.append(
			"guarantors",
			{
				f: g.get(f)
				for f in (
					"guarantor_name",
					"borrower",
					"relationship",
					"mobile_no",
					"national_id",
					"monthly_income",
				)
			},
		)
	loan.flags.ignore_permissions = True
	loan.insert()
	publish("application")
	return loan.name
