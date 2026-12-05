# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import risk


class LendPenaltyWaiver(Document):
	def validate(self):
		# worked out again when submitted, against the loan as it is then
		risk.prepare_waiver(self)

	def on_submit(self):
		risk.apply_waiver(self, 1)

	def on_cancel(self):
		risk.apply_waiver(self, -1)
