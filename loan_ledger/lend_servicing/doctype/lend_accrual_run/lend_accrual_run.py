# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import accruals


class LendAccrualRun(Document):
	def validate(self):
		accruals.prepare_run(self)

	def on_submit(self):
		accruals.on_run(self)

	def on_cancel(self):
		accruals.on_run_cancel(self)
