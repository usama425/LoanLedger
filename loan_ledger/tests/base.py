"""Shared base for LoanLedger's integration tests: they need ERPNext set up (a company, as the setup wizard
leaves it) and run in a transaction rolled back after every test."""

import unittest

import frappe
from frappe.utils import add_months, flt, getdate, nowdate

try:
	from frappe.tests import IntegrationTestCase
except ImportError:  # Frappe 14 and 15
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

from loan_ledger import install
from loan_ledger.utils import origination
from loan_ledger.utils.accounting import setup_accounts
from loan_ledger.utils.settings import clear_cache, setting

PRODUCT = "_LL Test Monthly"


class LendTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.flags.in_lend_demo = True  # no emails, no welcome mails
		self.company = frappe.db.get_single_value(
			"Global Defaults", "default_company"
		) or frappe.db.get_value("Company", {}, "name")
		if not self.company:
			raise unittest.SkipTest(
				"LoanLedger's integration tests need a company: run ERPNext's setup wizard first"
			)
		from erpnext.accounts.utils import get_fiscal_year

		try:
			get_fiscal_year(add_months(nowdate(), -6), company=self.company)
		except Exception:
			raise unittest.SkipTest(
				"LoanLedger's integration tests need a fiscal year covering the last six months"
			) from None
		install.create_roles()
		install.create_masters()
		install.setup_settings()
		self.accounts = setup_accounts(self.company)
		frappe.db.set_single_value("LoanLedger Settings", "move_off_holidays", 0)
		self.reset()
		self.product = self.make_product()

	def tearDown(self):
		frappe.flags.in_lend_demo = False
		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.reset()

	def reset(self):
		clear_cache()
		frappe.clear_document_cache("LoanLedger Settings", "LoanLedger Settings")

	def make_product(self, name=PRODUCT, **extra):
		if frappe.db.exists("Lend Product", name):
			frappe.delete_doc("Lend Product", name, force=True)
		doc = frappe.get_doc(
			{
				"doctype": "Lend Product",
				"product_name": name,
				"company": self.company,
				"interest_method": "Reducing Balance (EMI)",
				"annual_rate": 12,
				"repayment_frequency": "Monthly",
				"min_amount": 100,
				"max_amount": 100000,
				"min_instalments": 1,
				"max_instalments": 36,
				"max_grace_instalments": 2,
				"penalty_rate": 36.5,
				"penalty_basis": "Overdue Instalment",
				"penalty_grace_days": 0,
				"allocation_order": "Penalty, Interest, Principal",
				"allow_prepayment": 1,
				"prepayment_fee_percent": 2,
				"scorecard": "Microfinance Standard",
				"fees": [{"fee": "Processing fee", "charge_type": "Percent of the Loan", "value": 1}],
				**{
					k: self.accounts[k]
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
		doc.insert()
		return doc.name

	def make_borrower(self, name="_LL Test Borrower", income=3000, **extra):
		existing = frappe.db.get_value("Lend Borrower", {"borrower_name": name})
		if existing:
			return existing
		doc = frappe.get_doc(
			{
				"doctype": "Lend Borrower",
				"borrower_name": name,
				"borrower_type": "Individual",
				"date_of_birth": "1985-05-20",
				"monthly_income": income,
				"employment_years": 5,
				"kyc_status": "Verified",
				"documents": [{"document_type": "National ID", "verified": 1}],
				**extra,
			}
		)
		doc.insert()
		return doc.name

	def make_loan(self, amount=12000, n=12, disbursed_on=None, product=None, borrower=None) -> str:
		"""Apply, appraise, approve, sanction and disburse."""
		app = frappe.get_doc(
			{
				"doctype": "Lend Application",
				"borrower": borrower or self.make_borrower(),
				"product": product or self.product,
				"amount": amount,
				"instalments": n,
			}
		)
		app.insert()
		origination.submit(app.name)
		origination.appraise(app.name)
		origination.decide(app.name, "Approved", {"amount": amount, "instalments": n})
		loan = frappe.get_doc("Lend Loan", origination.make_loan(app.name))
		loan.disbursement_date = getdate(disbursed_on or nowdate())
		loan.save()
		loan.submit()
		d = frappe.get_doc(
			{
				"doctype": "Lend Disbursement",
				"loan": loan.name,
				"posting_date": loan.disbursement_date,
				"paid_from_account": setting("disbursement_account"),
			}
		)
		d.insert()
		d.submit()
		return loan.name

	def pay(self, loan, amount, date=None, kind="Instalment", action="Fewer Instalments"):
		r = frappe.get_doc(
			{
				"doctype": "Lend Repayment",
				"loan": loan,
				"posting_date": date or nowdate(),
				"amount": flt(amount, 2),
				"repayment_type": kind,
				"prepayment_action": action,
				"paid_to_account": setting("collection_account"),
			}
		)
		r.insert()
		r.submit()
		return r

	def gl(self, voucher: str) -> dict:
		"""{account: debit - credit} of a submitted Journal Entry."""
		out = {}
		for row in frappe.get_all(
			"GL Entry",
			filters={"voucher_no": voucher, "is_cancelled": 0},
			fields=["account", "debit", "credit"],
		):
			out[row.account] = flt(out.get(row.account, 0) + flt(row.debit) - flt(row.credit), 2)
		return out
