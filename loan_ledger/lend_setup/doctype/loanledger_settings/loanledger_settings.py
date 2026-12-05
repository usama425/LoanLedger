# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from loan_ledger.utils.settings import clear_cache


class LoanLedgerSettings(Document):
	def validate(self):
		starts = [cint(r.from_days) for r in self.classification_rules]
		if len(starts) != len(set(starts)):
			frappe.throw(_("Two classes start at the same days past due."))
		if self.classification_rules and min(starts) != 0:
			frappe.throw(_("The first class must start at 0 days past due."))
		self.classification_rules.sort(key=lambda r: cint(r.from_days))
		for i, r in enumerate(self.classification_rules, 1):
			r.idx = i
			if not 0 <= flt(r.provision_percent) <= 100:
				frappe.throw(_("Row {0}: the provision is a percent from 0 to 100.").format(i))
		npa = [cint(r.is_npa) for r in self.classification_rules]
		if npa != sorted(npa):
			frappe.throw(_("Once a class is non-performing, every later class must be too."))
		roles = [r.role for r in self.approval_limits]
		if len(roles) != len(set(roles)):
			frappe.throw(_("A role has two approval limits."))

	def on_update(self):
		clear_cache()
