# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class LendCollateral(Document):
	def validate(self):
		if flt(self.market_value) <= 0:
			frappe.throw(_("Enter the market value."))
		if not 0 <= flt(self.haircut_percent) < 100:
			frappe.throw(_("The haircut is a percent from 0 to 99."))
		self.lendable_value = flt(flt(self.market_value) * (1 - flt(self.haircut_percent) / 100), 2)
		if self.status == "Pledged" and self.has_value_changed("market_value") and not self.is_new():
			frappe.msgprint(_("The loan keeps the value it was pledged at."), alert=True)
