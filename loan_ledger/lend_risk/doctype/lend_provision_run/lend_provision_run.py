# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import risk


class LendProvisionRun(Document):
	def validate(self):
		risk.prepare_provision_run(self)

	def on_submit(self):
		risk.on_provision_run(self)

	def on_cancel(self):
		risk.on_provision_run_cancel(self)
