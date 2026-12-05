# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import risk


class LendWriteOff(Document):
	def validate(self):
		if self.docstatus == 0:
			risk.prepare_write_off(self)

	def on_submit(self):
		risk.on_write_off(self)

	def on_cancel(self):
		risk.on_write_off_cancel(self)
