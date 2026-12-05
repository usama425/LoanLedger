# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from loan_ledger.utils import origination


class LendApplication(Document):
	def validate(self):
		if self.status in origination.OPEN:
			origination.check(self)
			origination.assess(self)

	def on_trash(self):
		if self.status not in ("Draft", "Withdrawn", "Rejected"):
			frappe.throw(_("Only draft, withdrawn or rejected applications can be deleted."))
