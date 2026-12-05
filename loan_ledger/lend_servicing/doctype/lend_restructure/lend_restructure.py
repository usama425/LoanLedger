# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import restructure


class LendRestructure(Document):
	def validate(self):
		# worked out again when submitted, against the loan as it is then
		restructure.prepare(self)

	def on_submit(self):
		restructure.on_submit(self)

	def on_cancel(self):
		restructure.on_cancel(self)
