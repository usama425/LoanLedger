# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from loan_ledger.utils import servicing


class LendLoan(Document):
	def validate(self):
		if self.docstatus != 0:
			return
		product = frappe.get_cached_doc("Lend Product", self.product)
		if self.is_new() and not self.loan_account:
			servicing.apply_product(self, keep_rate=bool(self.annual_rate))
		elif self.is_new() or self.has_value_changed("principal") or self.has_value_changed("product"):
			self.set("fees", servicing.fee_lines(product, self.principal))
		if self.application:
			borrower = frappe.db.get_value("Lend Application", self.application, "borrower")
			if borrower != self.borrower:
				frappe.throw(_("Application {0} is for another borrower.").format(self.application))
		collateral = [c.collateral for c in self.collateral]
		if len(collateral) != len(set(collateral)):
			frappe.throw(_("Collateral is listed twice."))
		self.cost_center = self.cost_center or frappe.get_cached_value("Company", self.company, "cost_center")
		servicing.check_terms(self)
		servicing.build(self)

	def on_submit(self):
		servicing.on_sanction(self)

	def on_cancel(self):
		servicing.on_loan_cancel(self)

	def before_update_after_submit(self):
		if not self.flags.from_loan_ledger:
			before = self.get_doc_before_save()
			if before and len(before.schedule) != len(self.schedule):
				frappe.throw(
					_("The schedule changes only through repayments, prepayments and restructuring.")
				)
