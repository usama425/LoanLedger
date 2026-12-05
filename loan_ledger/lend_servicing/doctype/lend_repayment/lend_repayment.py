# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import servicing


class LendRepayment(Document):
	def validate(self):
		# worked out again when submitted, against the loan as it is then
		servicing.prepare_repayment(self)

	def on_submit(self):
		servicing.on_repayment(self)

	def on_cancel(self):
		servicing.on_repayment_cancel(self)
