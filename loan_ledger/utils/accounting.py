"""Journal Entries for LoanLedger's transactions, and the accounts they post to."""

import frappe
from frappe import _
from frappe.utils import flt

from loan_ledger.utils.settings import setting

# account name, root type, purpose (where it goes in settings and products)
ACCOUNTS = [
	("Loan Portfolio", "Asset", "loan_account"),
	("Interest Receivable on Loans", "Asset", "interest_receivable_account"),
	("Provision for Loan Losses", "Asset", "loan_loss_provision_account"),
	("Interest Income on Loans", "Income", "interest_income_account"),
	("Penalty Income on Loans", "Income", "penalty_income_account"),
	("Loan Fee Income", "Income", "fee_income_account"),
	("Recoveries of Written-Off Loans", "Income", "recovery_income_account"),
	("Loan Loss Provision Expense", "Expense", "provision_expense_account"),
	("Loans Written Off", "Expense", "write_off_account"),
]
PRODUCT_ACCOUNTS = (
	"loan_account",
	"interest_receivable_account",
	"interest_income_account",
	"penalty_income_account",
	"fee_income_account",
)
PARENT_HINTS = {
	"Asset": ("Loans and Advances (Assets)", "Current Assets"),
	"Income": ("Direct Income", "Indirect Income", "Income"),
	"Expense": ("Indirect Expenses", "Expenses"),
}


def default_cost_center(company: str) -> str | None:
	return setting("cost_center") or frappe.get_cached_value("Company", company, "cost_center")


def _needs_party(account: str) -> bool:
	return frappe.get_cached_value("Account", account, "account_type") in ("Receivable", "Payable")


def make_journal_entry(
	company: str,
	posting_date,
	lines: list[dict],
	remark: str,
	reference: tuple[str, str],
	loan=None,
	reference_no: str | None = None,
	reference_date=None,
) -> str | None:
	"""Post a submitted Journal Entry. lines: [{"account", "debit", "credit", "loan" (optional)}]; zero lines are
	dropped. The line's loan (or `loan`) supplies the cost center and, for receivable accounts, the party."""
	precision = 2
	rows = []
	for line in lines:
		debit, credit = flt(line.get("debit"), precision), flt(line.get("credit"), precision)
		if not line.get("account") or (not debit and not credit):
			continue
		owner = line.get("loan") or loan  # runs over many loans name the loan on each line
		row = {
			"account": line["account"],
			"debit_in_account_currency": debit,
			"credit_in_account_currency": credit,
			"cost_center": (owner.get("cost_center") if owner else None) or default_cost_center(company),
			"user_remark": line.get("remark"),
		}
		if _needs_party(line["account"]):
			customer = owner.get("customer") if owner else None
			if not customer:
				frappe.throw(
					_("Account {0} needs a party: the borrower has no customer.").format(line["account"])
				)
			row.update({"party_type": "Customer", "party": customer})
		rows.append(row)
	if not rows:
		return None
	debit = flt(sum(r["debit_in_account_currency"] for r in rows), precision)
	credit = flt(sum(r["credit_in_account_currency"] for r in rows), precision)
	if abs(debit - credit) > 0.005:
		frappe.throw(_("The entry doesn't balance: debit {0}, credit {1}.").format(debit, credit))
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Journal Entry",
			"company": company,
			"posting_date": posting_date,
			"user_remark": remark,
			"cheque_no": reference_no,
			"cheque_date": reference_date or (posting_date if reference_no else None),
			"lend_loan": loan.name if loan else None,
			"lend_reference_type": reference[0],
			"lend_reference": reference[1],
			"accounts": rows,
		}
	)
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	return je.name


def cancel_journal_entry(name: str | None) -> None:
	if not name:
		return
	je = frappe.get_doc("Journal Entry", name)
	if je.docstatus != 1:
		return
	je.flags.ignore_permissions = True
	je.flags.from_loan_ledger = True
	je.cancel()


def guard_journal_entry(doc, method=None) -> None:
	"""A Journal Entry made by LoanLedger is cancelled through the document that made it, so the loan stays in
	step with the books (doc_events: Journal Entry before_cancel)."""
	if doc.get("lend_reference") and not doc.flags.from_loan_ledger:
		frappe.throw(
			_("This entry was made by {0} {1}: cancel that instead.").format(
				_(doc.lend_reference_type), doc.lend_reference
			)
		)


# ---------------------------------------------------------------- setting up the accounts
def _parent(company: str, root_type: str) -> str:
	for hint in PARENT_HINTS[root_type]:
		name = frappe.db.get_value(
			"Account", {"company": company, "account_name": hint, "is_group": 1, "root_type": root_type}
		)
		if name:
			return name
	name = frappe.db.get_value(
		"Account",
		{"company": company, "is_group": 1, "root_type": root_type},
		"name",
		order_by="lft desc",
	)
	if not name:
		frappe.throw(
			_("Company {0} has no {1} account group. Set up its chart of accounts first.").format(
				company, _(root_type)
			)
		)
	return name


def setup_accounts(company: str) -> dict:
	"""Create the ledgers LoanLedger posts to (where missing) and fill the empty account fields of the settings
	and of the company's products. Returns {purpose: account}."""
	currency = frappe.get_cached_value("Company", company, "default_currency")
	made = {}
	for account_name, root_type, purpose in ACCOUNTS:
		name = frappe.db.get_value(
			"Account", {"company": company, "account_name": account_name, "is_group": 0}
		)
		if not name:
			doc = frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": account_name,
					"parent_account": _parent(company, root_type),
					"company": company,
					"is_group": 0,
					"account_currency": currency,
				}
			)
			doc.flags.ignore_permissions = True
			doc.insert()
			name = doc.name
		made[purpose] = name
	settings = frappe.get_single("LoanLedger Settings")
	defaults = {
		"company": company,
		"disbursement_account": frappe.get_cached_value("Company", company, "default_cash_account")
		or frappe.get_cached_value("Company", company, "default_bank_account"),
		"collection_account": frappe.get_cached_value("Company", company, "default_cash_account")
		or frappe.get_cached_value("Company", company, "default_bank_account"),
		"cost_center": frappe.get_cached_value("Company", company, "cost_center"),
		**{
			p: made[p]
			for p in (
				"provision_expense_account",
				"loan_loss_provision_account",
				"write_off_account",
				"recovery_income_account",
			)
		},
	}
	for field, value in defaults.items():
		if value and not settings.get(field):
			settings.set(field, value)
	settings.flags.ignore_permissions = True
	settings.save()
	for product in frappe.get_all("Lend Product", filters={"company": company}, pluck="name"):
		doc = frappe.get_doc("Lend Product", product)
		changed = False
		for field in PRODUCT_ACCOUNTS:
			if not doc.get(field):
				doc.set(field, made[field])
				changed = True
		if changed:
			doc.flags.ignore_permissions = True
			doc.save()
	frappe.clear_document_cache("LoanLedger Settings", "LoanLedger Settings")
	return made


def product_accounts(company: str) -> dict:
	"""The default accounts for a new product of this company (empty where not set up yet)."""
	out = {}
	for account_name, _root, purpose in ACCOUNTS:
		if purpose in PRODUCT_ACCOUNTS:
			out[purpose] = frappe.db.get_value(
				"Account", {"company": company, "account_name": account_name, "is_group": 0}
			)
	return out
