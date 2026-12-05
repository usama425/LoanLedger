"""Sample data made through LoanLedger's real flows, with eight months of history: products, a scorecard and a
lending group; borrowers who apply, are scored and approved; loans disbursed, repaid on time, repaid late, prepaid,
settled early and left unpaid until they are non-performing; collection actions; then the daily job (penalties,
classes, interest accrual) and a provision run. Needs ERPNext's setup wizard (a company)."""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, add_years, flt, getdate, nowdate

from loan_ledger.utils import origination, servicing
from loan_ledger.utils.accounting import setup_accounts
from loan_ledger.utils.settings import clear_cache, setting

PRODUCTS = [
	# name, method, rate, frequency, min/max amount, min/max instalments, fees, extra
	(
		"Micro Business Loan",
		"Reducing Balance (EMI)",
		24,
		"Monthly",
		500,
		20000,
		3,
		24,
		[("Processing fee", "Percent of the Loan", 2, 20, 0)],
		{"penalty_rate": 24, "penalty_grace_days": 3, "prepayment_fee_percent": 0},
	),
	(
		"Group Weekly Loan",
		"Flat",
		12,
		"Weekly",
		200,
		3000,
		12,
		52,
		[("Group fund fee", "Fixed Amount", 10, 0, 0)],
		{"borrower_type": "Group Members", "penalty_rate": 12, "penalty_grace_days": 2},
	),
	(
		"Asset-Backed Loan",
		"Reducing Balance (Equal Principal)",
		18,
		"Monthly",
		1000,
		50000,
		6,
		36,
		[("Valuation fee", "Fixed Amount", 50, 0, 0)],
		{
			"min_collateral_cover": 100,
			"prepayment_fee_percent": 2,
			"prepayment_lock_in": 3,
			"penalty_rate": 18,
		},
	),
	(
		"Seasonal Harvest Loan",
		"Interest Only (Bullet)",
		20,
		"Monthly",
		1000,
		25000,
		3,
		9,
		[],
		{"penalty_rate": 20, "description": "Interest monthly, the principal after the harvest."},
	),
]
PEOPLE = [
	# name, type, income, other debt, years, birth year
	("Amina Yusuf", "Individual", 2400, 0, 6, 1986),
	("Bilal Rahman", "Individual", 1500, 200, 2, 1992),
	("Chen Wei Hardware", "Business", 6000, 500, 9, 2012),
	("Dina Haddad", "Individual", 1800, 0, 4, 1990),
	("Esi Mensah", "Individual", 700, 0, 3, 1988),
	("Farah Siddiqui", "Individual", 650, 0, 5, 1984),
	("Grace Achieng", "Individual", 800, 50, 2, 1995),
	("Hana Kebede", "Individual", 600, 0, 1, 1999),
	("Ivan Petrov Farms", "Business", 4000, 300, 12, 2009),
	("Jamal Okafor", "Individual", 1100, 350, 1, 2001),
	("Karim Nasser", "Individual", 400, 250, 0.5, 1998),
]
GROUP = "Sunrise Women's Group"


def load() -> dict:
	frappe.flags.in_lend_demo = True
	try:
		return _load()
	finally:
		frappe.flags.in_lend_demo = False
		clear_cache()


def _company() -> str:
	company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value(
		"Company", {}, "name"
	)
	if not company:
		frappe.throw(_("Run the ERPNext setup wizard first: the sample data needs a company."))
	return company


def _fiscal_year(company: str, date) -> None:
	"""The history goes back eight months: make sure a fiscal year covers it."""
	from erpnext.accounts.utils import get_fiscal_year

	try:
		get_fiscal_year(date, company=company)
		return
	except Exception:
		frappe.clear_messages()
	current = get_fiscal_year(nowdate(), company=company, as_dict=True)
	start = add_years(getdate(current.year_start_date), -1)
	end = add_days(getdate(current.year_start_date), -1)
	name = str(start.year) if start.year == end.year else f"{start.year}-{end.year}"
	if not frappe.db.exists("Fiscal Year", name):
		frappe.get_doc(
			{"doctype": "Fiscal Year", "year": name, "year_start_date": start, "year_end_date": end}
		).insert(ignore_permissions=True)


def _products(company: str) -> None:
	accounts = setup_accounts(company)
	for name, method, rate, freq, lo, hi, n_lo, n_hi, fees, extra in PRODUCTS:
		if frappe.db.exists("Lend Product", name):
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Lend Product",
				"product_name": name,
				"company": company,
				"interest_method": method,
				"annual_rate": rate,
				"min_rate": max(rate - 6, 0),
				"max_rate": rate + 6,
				"repayment_frequency": freq,
				"min_amount": lo,
				"max_amount": hi,
				"min_instalments": n_lo,
				"max_instalments": n_hi,
				"max_grace_instalments": 2,
				"max_debt_to_income": 50,
				"penalty_basis": "Overdue Instalment",
				"allocation_order": "Penalty, Interest, Principal",
				"allow_prepayment": 1,
				"fees": [
					{"fee": f, "charge_type": t, "value": v, "min_amount": mn, "max_amount": mx}
					for f, t, v, mn, mx in fees
				],
				**{
					k: accounts[k]
					for k in (
						"loan_account",
						"interest_receivable_account",
						"interest_income_account",
						"penalty_income_account",
						"fee_income_account",
					)
				},
				**extra,
			}
		)
		doc.insert(ignore_permissions=True)


def _borrower(name, kind, income, other, years, born, i) -> str:
	existing = frappe.db.get_value("Lend Borrower", {"borrower_name": name})
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Lend Borrower",
			"borrower_type": kind,
			"borrower_name": name,
			"kyc_status": "Verified",
			"date_of_birth": f"{born}-0{(i % 9) + 1}-15",
			"national_id": f"LL-DEMO-{1000 + i}",
			"mobile_no": f"+1555010{i:02d}",
			"email_id": f"{name.split()[0].lower()}@borrower.loanledger.example",
			"occupation": "Shop owner" if kind == "Business" else "Trader",
			"employment_years": years,
			"monthly_income": income,
			"monthly_expenses": round(income * 0.4),
			"other_debt_payments": other,
			"city": "Riverside",
			"documents": [
				{
					"document_type": "National ID" if kind == "Individual" else "Business Registration",
					"document_number": f"ID{1000 + i}",
					"verified": 1,
				}
			],
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _loan(borrower, product, amount, n, disbursed_on, collateral=None, approve=True) -> str | None:
	app = frappe.get_doc(
		{
			"doctype": "Lend Application",
			"borrower": borrower,
			"product": product,
			"amount": amount,
			"instalments": n,
			"application_date": add_days(disbursed_on, -5),
			"purpose": "Business",
			"purpose_details": "Stock for the shop",
			"collateral": [{"collateral": c} for c in (collateral or [])],
		}
	)
	app.insert(ignore_permissions=True)
	origination.submit(app.name)
	origination.appraise(app.name)
	if not approve:
		return None
	origination.decide(app.name, "Approved", {"amount": amount, "instalments": n})
	loan = frappe.get_doc("Lend Loan", origination.make_loan(app.name))
	loan.disbursement_date = disbursed_on
	loan.flags.ignore_permissions = True
	loan.save()
	loan.submit()
	d = frappe.get_doc(
		{
			"doctype": "Lend Disbursement",
			"loan": loan.name,
			"posting_date": disbursed_on,
			"paid_from_account": setting("disbursement_account"),
		}
	)
	d.flags.ignore_permissions = True
	d.insert()
	d.submit()
	return loan.name


def _pay(loan_name, date, amount, kind="Instalment", action=None) -> str:
	r = frappe.get_doc(
		{
			"doctype": "Lend Repayment",
			"loan": loan_name,
			"posting_date": date,
			"amount": flt(amount, 2),
			"repayment_type": kind,
			"prepayment_action": action or "Fewer Instalments",
			"paid_to_account": setting("collection_account"),
			"mode_of_payment": "Cash" if frappe.db.exists("Mode of Payment", "Cash") else None,
		}
	)
	r.flags.ignore_permissions = True
	r.insert()
	r.submit()
	return r.name


def _pay_due(loan_name, until, skip_after: int | None = None, late_days: int = 0) -> int:
	"""Pay each instalment on its due date (or `late_days` later) up to `until`, stopping after `skip_after`."""
	paid = 0
	while True:
		loan = frappe.get_doc("Lend Loan", loan_name)
		row = next(
			(
				r
				for r in loan.schedule
				if r.status != "Paid" and flt(r.total) > flt(r.paid_principal) + flt(r.paid_interest)
			),
			None,
		)
		if not row:
			return paid
		date = add_days(row.due_date, late_days)
		if getdate(date) > getdate(until) or (skip_after is not None and paid >= skip_after):
			return paid
		_pay(loan_name, date, flt(row.total) - flt(row.paid_principal) - flt(row.paid_interest))
		paid += 1


def _load() -> dict:
	company = _company()
	if frappe.db.exists("Lend Group", GROUP):
		frappe.throw(_("The sample data is already loaded."))
	today = getdate(nowdate())
	start = add_months(today, -8)
	_fiscal_year(company, start)
	_products(company)
	b = {p[0]: _borrower(*p, i) for i, p in enumerate(PEOPLE)}
	group = frappe.get_doc(
		{
			"doctype": "Lend Group",
			"group_name": GROUP,
			"meeting_day": "Tuesday",
			"meeting_place": "Community hall",
			"formed_on": add_months(today, -12),
			"members": [
				{"borrower": b[n], "role": "Leader" if i == 0 else "Member"}
				for i, n in enumerate(("Esi Mensah", "Farah Siddiqui", "Grace Achieng", "Hana Kebede"))
			],
		}
	)
	group.insert(ignore_permissions=True)
	for n in ("Esi Mensah", "Farah Siddiqui", "Grace Achieng", "Hana Kebede"):
		frappe.clear_document_cache("Lend Borrower", b[n])

	loans = {}
	# on time, every time
	loans["amina"] = _loan(b["Amina Yusuf"], "Micro Business Loan", 6000, 12, start)
	_pay_due(loans["amina"], today)
	# paid two instalments on time and one late, then stopped: about four months behind, non-performing
	loans["bilal"] = _loan(b["Bilal Rahman"], "Micro Business Loan", 4000, 12, start)
	_pay_due(loans["bilal"], today, skip_after=2)
	_pay_due(loans["bilal"], today, skip_after=1, late_days=20)
	# secured by the shop's equipment, prepays part of the loan after five instalments
	equipment = frappe.get_doc(
		{
			"doctype": "Lend Collateral",
			"borrower": b["Chen Wei Hardware"],
			"collateral_type": "Equipment",
			"description": "Two delivery tricycles and a generator",
			"market_value": 9000,
			"haircut_percent": 30,
			"valued_on": start,
		}
	)
	equipment.insert(ignore_permissions=True)
	loans["chen"] = _loan(
		b["Chen Wei Hardware"], "Asset-Backed Loan", 6000, 12, start, collateral=[equipment.name]
	)
	_pay_due(loans["chen"], add_months(start, 5))
	_pay(loans["chen"], add_days(add_months(start, 5), 3), 1020, "Part Prepayment", "Fewer Instalments")
	_pay_due(loans["chen"], today)
	# settles the whole loan early
	loans["dina"] = _loan(b["Dina Haddad"], "Micro Business Loan", 3000, 6, add_months(start, 2))
	_pay_due(loans["dina"], add_months(start, 5))
	settle_on = add_days(add_months(start, 5), 10)
	_pay(
		loans["dina"],
		settle_on,
		servicing.quote(frappe.get_doc("Lend Loan", loans["dina"]), settle_on)["total"],
		"Full Settlement",
	)
	# a weekly group loan each; Hana falls behind
	weeks_ago = add_days(today, -7 * 10)
	for n in ("Esi Mensah", "Farah Siddiqui", "Grace Achieng", "Hana Kebede"):
		key = n.split()[0].lower()
		loans[key] = _loan(b[n], "Group Weekly Loan", 1000, 24, weeks_ago)
		_pay_due(loans[key], today, skip_after=6 if key == "hana" else None)
	# interest monthly, principal after the harvest
	loans["ivan"] = _loan(b["Ivan Petrov Farms"], "Seasonal Harvest Loan", 8000, 6, add_months(today, -2))
	_pay_due(loans["ivan"], today)
	# one application waiting for a decision, one turned down
	_loan(b["Jamal Okafor"], "Micro Business Loan", 2500, 12, today, approve=False)
	karim = frappe.get_doc(
		{
			"doctype": "Lend Application",
			"borrower": b["Karim Nasser"],
			"product": "Micro Business Loan",
			"amount": 5000,
			"instalments": 6,
			"purpose": "Consumption",
		}
	)
	karim.insert(ignore_permissions=True)
	origination.submit(karim.name)
	origination.appraise(karim.name)
	origination.decide(
		karim.name, "Rejected", {"reason": "The instalment would take most of the monthly income."}
	)

	from loan_ledger import tasks

	tasks.daily(today)
	for loan, action, outcome, promise in (
		(loans["bilal"], "Call", "Not Reachable", None),
		(loans["bilal"], "Visit", "Promised to Pay", 500),
		(loans["hana"], "SMS", "Reached", None),
	):
		frappe.get_doc(
			{
				"doctype": "Lend Collection Action",
				"loan": loan,
				"action_type": action,
				"action_date": today,
				"outcome": outcome,
				"promise_date": add_days(today, 3) if promise else None,
				"promise_amount": promise,
				"next_action_on": add_days(today, 4),
				"notes": "Sample follow-up",
			}
		).insert(ignore_permissions=True)
	from loan_ledger.utils.risk import provision_run

	provision_run(company, today)
	return {"borrowers": len(b), "loans": len([x for x in loans.values() if x]), "group": GROUP}
