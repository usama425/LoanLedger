# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


def _num(value):
	if value in (None, ""):
		return None
	try:
		return float(value)
	except (TypeError, ValueError):
		frappe.throw(_("{0} isn't a number.").format(value))


class LendCreditScorecard(Document):
	def validate(self):
		if flt(self.refer_at) > flt(self.approve_at):
			frappe.throw(_("The referral score can't be above the approval score."))
		for r in self.rules:
			low, high = _num(r.from_value), _num(r.to_value)
			if low is not None and high is not None and low > high:
				frappe.throw(_("Row {0}: From is above To.").format(r.idx))
			if r.when_missing and (low is not None or high is not None):
				frappe.throw(_("Row {0}: a band for unknown values has no limits.").format(r.idx))
