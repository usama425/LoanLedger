# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from loan_ledger.utils import collections


class LendCollectionAction(Document):
	def validate(self):
		collections.prepare(self)
