# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate, validate_email_address


class LendBorrower(Document):
	def validate(self):
		self.borrower_name = (self.borrower_name or "").strip()
		if self.email_id:
			self.email_id = self.email_id.strip().lower()
			validate_email_address(self.email_id, throw=True)
		if self.national_id:
			self.national_id = self.national_id.strip().upper()
			other = frappe.db.get_value(
				"Lend Borrower", {"national_id": self.national_id, "name": ("!=", self.name)}
			)
			if other:
				frappe.throw(_("Borrower {0} has the same ID number.").format(other))
		if self.date_of_birth and getdate(self.date_of_birth) > getdate(nowdate()):
			frappe.throw(_("The date of birth is in the future."))
		if self.status == "Blacklisted" and not (self.blacklist_reason or "").strip():
			frappe.throw(_("Say why the borrower is blacklisted."))
		if self.kyc_status == "Verified" and not any(d.verified for d in self.documents):
			frappe.throw(_("Verify at least one identity document first."))
		if self.user:
			other = frappe.db.get_value("Lend Borrower", {"user": self.user, "name": ("!=", self.name)})
			if other:
				frappe.throw(_("{0} is already the login of borrower {1}.").format(self.user, other))

	def on_update(self):
		from loan_ledger.utils.borrowers import ensure_customer

		ensure_customer(self)
