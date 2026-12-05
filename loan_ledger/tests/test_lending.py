"""Loans end to end on a real ERPNext site: application and scoring, sanction, disbursement and repayment
entries, prepayment and settlement, cancellation, daily penalties, NPA classification, accrual and write-off."""

import frappe
from frappe.utils import add_days, add_months, flt, nowdate

from loan_ledger import tasks
from loan_ledger.tests.base import LendTestCase
from loan_ledger.utils import origination, servicing


class TestOrigination(LendTestCase):
	def test_scoring_and_approval_limits(self):
		app = frappe.get_doc(
			{
				"doctype": "Lend Application",
				"borrower": self.make_borrower(),
				"product": self.product,
				"amount": 6000,
				"instalments": 12,
			}
		)
		app.insert()
		self.assertGreater(app.debt_to_income, 0)
		origination.submit(app.name)
		result = origination.appraise(app.name)
		self.assertIn(result["recommendation"], ("Approve", "Refer"))
		self.assertTrue(frappe.get_doc("Lend Application", app.name).score_lines)
		# a loan officer can approve up to the limit in the settings
		user = "_ll_officer@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Officer",
					"send_welcome_email": 0,
					"roles": [{"role": "Loan Officer"}],
				}
			).insert()
		frappe.set_user(user)
		with self.assertRaises(frappe.ValidationError):
			origination.decide(app.name, "Approved", {"amount": 6000})
		frappe.set_user("Administrator")

	def test_young_applicant_is_declined_by_a_knockout(self):
		young = self.make_borrower("_LL Test Teen", date_of_birth=add_days(nowdate(), -365 * 16))
		app = frappe.get_doc(
			{
				"doctype": "Lend Application",
				"borrower": young,
				"product": self.product,
				"amount": 1000,
				"instalments": 6,
			}
		)
		app.insert()
		origination.submit(app.name)
		self.assertEqual(origination.appraise(app.name)["recommendation"], "Decline")

	def test_limits_of_the_product(self):
		app = frappe.get_doc(
			{
				"doctype": "Lend Application",
				"borrower": self.make_borrower(),
				"product": self.product,
				"amount": 500000,
				"instalments": 12,
			}
		)
		with self.assertRaises(frappe.ValidationError):
			app.insert()


class TestServicing(LendTestCase):
	def test_disbursement_entry_and_schedule(self):
		loan = frappe.get_doc("Lend Loan", self.make_loan(12000, 12))
		self.assertEqual(loan.status, "Active")
		self.assertEqual(len(loan.schedule), 12)
		self.assertAlmostEqual(sum(flt(r.principal) for r in loan.schedule), 12000, places=2)
		self.assertAlmostEqual(loan.instalment_amount, 1066.19, delta=0.02)
		self.assertGreater(loan.apr, 12)  # the 1% fee raises the true cost
		je = frappe.db.get_value("Lend Disbursement", {"loan": loan.name}, "journal_entry")
		gl = self.gl(je)
		self.assertEqual(gl[loan.loan_account], 12000)
		self.assertEqual(gl[loan.fee_income_account], -120)

	def test_repayment_in_order_and_its_entry(self):
		name = self.make_loan(12000, 12, disbursed_on=add_months(nowdate(), -2))
		loan = frappe.get_doc("Lend Loan", name)
		first = loan.schedule[0]
		r = self.pay(name, first.total, first.due_date)
		self.assertEqual((r.interest_paid, r.principal_paid), (first.interest, first.principal))
		gl = self.gl(r.journal_entry)
		self.assertEqual(
			gl[loan.interest_income_account], -first.interest
		)  # not accrued yet: straight to income
		self.assertEqual(gl[loan.loan_account], -first.principal)
		loan.reload()
		self.assertEqual(loan.schedule[0].status, "Paid")
		self.assertEqual(loan.total_paid, first.total)

	def test_daily_job_charges_penalty_accrues_interest_and_classifies(self):
		name = self.make_loan(6000, 12, disbursed_on=add_months(nowdate(), -5))
		tasks.daily()
		loan = frappe.get_doc("Lend Loan", name)
		self.assertGreater(loan.days_past_due, 90)
		self.assertTrue(loan.is_npa)
		self.assertGreater(loan.penalty_due, 0)
		self.assertTrue(frappe.db.exists("Lend Classification Log", {"loan": name, "became_npa": 1}))
		# a non-performing loan accrues no interest
		self.assertEqual(flt(loan.interest_receivable), 0)

	def test_performing_loan_accrues_interest_when_due(self):
		name = self.make_loan(6000, 12, disbursed_on=add_months(nowdate(), -1))
		tasks.daily(add_days(nowdate(), 1))
		loan = frappe.get_doc("Lend Loan", name)
		self.assertFalse(loan.is_npa)
		self.assertAlmostEqual(flt(loan.interest_receivable), flt(loan.schedule[0].interest), places=2)
		# paying the instalment clears the receivable, not income again
		r = self.pay(name, loan.schedule[0].total, add_days(nowdate(), 1))
		self.assertEqual(
			self.gl(r.journal_entry).get(loan.interest_receivable_account), -flt(loan.schedule[0].interest)
		)

	def test_part_prepayment_shortens_the_loan(self):
		name = self.make_loan(12000, 12, disbursed_on=add_months(nowdate(), -1))
		loan = frappe.get_doc("Lend Loan", name)
		self.pay(name, loan.schedule[0].total, loan.schedule[0].due_date)
		r = self.pay(name, 5100, loan.schedule[0].due_date, "Part Prepayment", "Fewer Instalments")
		self.assertEqual(r.prepayment_fee, 100)
		loan.reload()
		self.assertLess(len(loan.schedule), 12)
		# the 5,000 prepaid is on no instalment: the schedule repays the rest
		self.assertAlmostEqual(sum(flt(x.principal) for x in loan.schedule), 7000, places=1)
		self.assertEqual(loan.total_paid, flt(loan.schedule[0].total) + 5100)
		# cancelling it puts the schedule back
		r.cancel()
		loan.reload()
		self.assertEqual(len(loan.schedule), 12)

	def test_full_settlement_closes_the_loan(self):
		name = self.make_loan(3000, 6, disbursed_on=add_days(nowdate(), -10))
		loan = frappe.get_doc("Lend Loan", name)
		quote = servicing.quote(loan, nowdate())
		self.assertGreater(quote["broken_period_interest"], 0)
		r = self.pay(name, quote["total"], nowdate(), "Full Settlement")
		loan.reload()
		self.assertEqual(loan.status, "Closed")
		self.assertEqual(loan.principal_outstanding, 0)
		with self.assertRaises(frappe.ValidationError):
			self.pay(name, 10, nowdate())
		r.cancel()
		self.assertEqual(frappe.db.get_value("Lend Loan", name, "status"), "Active")

	def test_journal_entry_cancels_only_through_the_loan(self):
		name = self.make_loan(2000, 6)
		je = frappe.get_doc(
			"Journal Entry", frappe.db.get_value("Lend Disbursement", {"loan": name}, "journal_entry")
		)
		with self.assertRaises(frappe.ValidationError):
			je.cancel()

	def test_write_off_uses_the_provision(self):
		name = self.make_loan(6000, 12, disbursed_on=add_months(nowdate(), -5))
		tasks.daily()
		from loan_ledger.utils.risk import provision_run

		provision_run(self.company)
		held = flt(frappe.db.get_value("Lend Loan", name, "provision_held"))
		self.assertGreater(held, 0)
		w = frappe.get_doc(
			{
				"doctype": "Lend Write Off",
				"loan": name,
				"posting_date": nowdate(),
				"reason": "Borrower left the area",
			}
		)
		w.insert()
		w.submit()
		self.assertEqual(w.provision_used, held)
		self.assertEqual(frappe.db.get_value("Lend Loan", name, "status"), "Written Off")
		# a later payment is a recovery
		r = self.pay(name, 500)
		self.assertEqual(r.recovery, 500)
