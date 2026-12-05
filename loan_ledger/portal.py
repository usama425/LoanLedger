"""The borrower portal: products, the loan calculator, applying online, and the borrower's own loans.
Every endpoint finds the borrower from the login and touches only that borrower's records."""

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, flt, getdate, nowdate

from loan_ledger.utils import borrowers, files, origination
from loan_ledger.utils.settings import setting_int

PROFILE_FIELDS = (
	"borrower_type",
	"borrower_name",
	"date_of_birth",
	"national_id",
	"mobile_no",
	"address_line",
	"city",
	"occupation",
	"employer",
	"employment_years",
	"monthly_income",
	"monthly_expenses",
	"other_debt_payments",
)


def _dict(value) -> dict:
	return json.loads(value) if isinstance(value, str) else dict(value or {})


@frappe.whitelist(allow_guest=True)
def products() -> list[dict]:
	return frappe.get_all(
		"Lend Product",
		filters={"is_active": 1},
		fields=[
			"name",
			"description",
			"interest_method",
			"annual_rate",
			"repayment_frequency",
			"min_amount",
			"max_amount",
			"min_instalments",
			"max_instalments",
			"currency",
		],
		order_by="product_name asc",
	)


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60)
def calculator(product: str, amount, instalments) -> dict:
	"""The schedule and true cost of a product's loan, fees included (public)."""
	p = frappe.get_doc("Lend Product", product)
	if not p.is_active:
		frappe.throw(_("This product isn't offered any more."))
	from loan_ledger.api import _preview
	from loan_ledger.utils.servicing import fee_lines

	fees = sum(f["amount"] for f in fee_lines(p, flt(amount)))
	out = _preview(
		amount, instalments, p.annual_rate, p.interest_method, p.repayment_frequency, 0, None, fees
	)
	out["fees"] = fees
	out["received"] = flt(flt(amount) - fees, 2)
	return out


# ---------------------------------------------------------------- applying
@frappe.whitelist()
def my_profile() -> dict:
	name = borrowers.borrower_of()
	if not name:
		user = frappe.get_doc("User", frappe.session.user)
		return {
			**dict.fromkeys(PROFILE_FIELDS),
			"exists": False,
			"borrower_name": user.full_name,
			"email_id": user.email,
		}
	b = frappe.get_doc("Lend Borrower", name)
	return {
		"exists": True,
		**{f: b.get(f) for f in PROFILE_FIELDS},
		"kyc_status": b.kyc_status,
		"status": b.status,
	}


@frappe.whitelist()
@rate_limit(limit=10, seconds=3600)
def apply(profile, application, documents=None) -> dict:
	"""Create (or update) the borrower's profile and submit an application."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in first."), frappe.PermissionError)
	if not setting_int("portal_applications", 1):
		frappe.throw(_("Online applications are closed at the moment."))
	profile, application = frappe._dict(_dict(profile)), frappe._dict(_dict(application))
	name = borrowers.borrower_of()
	if name:
		b = frappe.get_doc("Lend Borrower", name)
		if b.status != "Active":
			frappe.throw(_("Please contact us about your account."))
		# a verified identity is not changed from the portal
		editable = [
			f
			for f in PROFILE_FIELDS
			if not (b.kyc_status == "Verified" and f in ("borrower_name", "national_id", "date_of_birth"))
		]
	else:
		b = frappe.new_doc("Lend Borrower")
		b.update(
			{
				"user": frappe.session.user,
				"email_id": frappe.db.get_value("User", frappe.session.user, "email"),
			}
		)
		editable = PROFILE_FIELDS
	for f in editable:
		if f in profile:
			b.set(f, profile.get(f))
	if not (b.borrower_name or "").strip():
		frappe.throw(_("Enter your name."))
	b.flags.ignore_permissions = True
	b.save()
	if not frappe.db.exists("Lend Product", {"name": application.product, "is_active": 1}):
		frappe.throw(_("Choose a loan product."))
	app = frappe.get_doc(
		{
			"doctype": "Lend Application",
			"borrower": b.name,
			"product": application.product,
			"amount": flt(application.amount),
			"instalments": cint(application.instalments),
			"purpose": application.purpose or "Business",
			"purpose_details": (application.purpose_details or "")[:2000],
			"source": "Portal",
			"branch": b.branch,
			"loan_officer": b.loan_officer,
		}
	)
	app.flags.ignore_permissions = True
	app.insert()
	uploads = documents if isinstance(documents, list) else json.loads(documents or "[]")
	for d in uploads[:10]:
		url = files.attach(
			app.doctype, app.name, d.get("file_name"), files.decode(d.get("file_name"), d.get("data"))
		)
		app.append(
			"documents", {"document_type": (d.get("document_type") or _("Document"))[:140], "attachment": url}
		)
	app.save()
	missing = origination.missing_documents(app)
	if missing:
		return {"application": app.name, "status": app.status, "missing": missing}
	app.status = "Submitted"
	app.save()
	from loan_ledger.utils import emails
	from loan_ledger.utils.notify import notify, users_with_roles
	from loan_ledger.utils.roles import ANALYST, MANAGER

	notify(
		users_with_roles((ANALYST, MANAGER)),
		_("New online loan application from {0}").format(b.borrower_name),
		doctype=app.doctype,
		name=app.name,
	)
	emails.application_received(app)
	return {"application": app.name, "status": app.status, "missing": []}


# ---------------------------------------------------------------- my loans
def _own_loan(loan: str):
	borrower = borrowers.require_borrower()
	doc = frappe.get_doc("Lend Loan", loan)
	if doc.borrower != borrower or doc.docstatus != 1:
		frappe.throw(_("This isn't your loan."), frappe.PermissionError)
	return doc


def my_loans() -> dict:
	borrower = borrowers.borrower_of()
	if not borrower:
		return {"borrower": None, "loans": [], "applications": []}
	return {
		"borrower": frappe.db.get_value(
			"Lend Borrower", borrower, ["name", "borrower_name", "kyc_status"], as_dict=True
		),
		"loans": frappe.get_all(
			"Lend Loan",
			filters={"borrower": borrower, "docstatus": 1},
			fields=[
				"name",
				"product",
				"principal",
				"status",
				"currency",
				"principal_outstanding",
				"total_due",
				"overdue_amount",
				"next_due_date",
				"next_due_amount",
				"maturity_date",
				"disbursed_on",
				"closed_on",
			],
			order_by="creation desc",
		),
		"applications": frappe.get_all(
			"Lend Application",
			filters={"borrower": borrower, "status": ("not in", ("Loan Created",))},
			fields=[
				"name",
				"product",
				"amount",
				"instalments",
				"status",
				"application_date",
				"approved_amount",
				"rejection_reason",
			],
			order_by="creation desc",
			limit=10,
		),
	}


def loan_detail(loan: str) -> dict:
	doc = _own_loan(loan)
	from loan_ledger.utils.jinja import lend_statement

	return {
		"loan": doc,
		"schedule": doc.schedule,
		"statement": lend_statement(doc.name),
	}


@frappe.whitelist()
def settlement_quote(loan: str) -> dict:
	doc = _own_loan(loan)
	if doc.status != "Active":
		return {}
	from loan_ledger.utils.servicing import quote

	return quote(doc, getdate(nowdate()))


@frappe.whitelist()
def download(loan: str, what: str = "statement"):
	"""The borrower's own schedule or statement as a PDF."""
	doc = _own_loan(loan)
	formats = {
		"statement": "Lend Loan Statement",
		"schedule": "Lend Repayment Schedule",
		"no-dues": "Lend No Dues Certificate",
	}
	if what not in formats or (what == "no-dues" and doc.status != "Closed"):
		frappe.throw(_("Not available."))
	frappe.local.flags.ignore_print_permissions = True
	try:
		pdf = frappe.get_print("Lend Loan", doc.name, print_format=formats[what], as_pdf=True)
	finally:
		frappe.local.flags.ignore_print_permissions = False
	frappe.local.response.filename = f"{doc.name}-{what}.pdf"
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "download"
