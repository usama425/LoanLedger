# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import servicing


class LendDisbursement(Document):
	def validate(self):
		if self.docstatus == 0:
			servicing.prepare_disbursement(self)

	def on_submit(self):
		servicing.on_disburse(self)

	def on_cancel(self):
		servicing.on_disbursement_cancel(self)
