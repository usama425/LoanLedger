# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.accounting import product_accounts

ROOTS = {
	"loan_account": "Asset",
	"interest_receivable_account": "Asset",
	"interest_income_account": "Income",
	"penalty_income_account": "Income",
	"fee_income_account": "Income",
}


class LendProduct(Document):
	def validate(self):
		if self.company:
			for field, account in product_accounts(self.company).items():
				if account and not self.get(field):
					self.set(field, account)
		if self.interest_method not in calc.METHODS:
			frappe.throw(_("Choose the interest method."))
		if flt(self.annual_rate) < 0:
			frappe.throw(_("The rate can't be negative."))
		if flt(self.min_rate) and flt(self.max_rate) and flt(self.min_rate) > flt(self.max_rate):
			frappe.throw(_("The lowest rate is above the highest."))
		for low, high, label in (
			("min_amount", "max_amount", _("amount")),
			("min_instalments", "max_instalments", _("number of instalments")),
		):
			if flt(self.get(low)) and flt(self.get(high)) and flt(self.get(low)) > flt(self.get(high)):
				frappe.throw(_("The smallest {0} is above the largest.").format(label))
		if (
			cint(self.max_grace_instalments)
			and cint(self.max_instalments)
			and cint(self.max_grace_instalments) >= cint(self.max_instalments)
		):
			frappe.throw(_("Interest-only instalments must be fewer than the instalments."))
		for field, root in ROOTS.items():
			account = self.get(field)
			if not account:
				continue
			company, root_type, is_group = frappe.db.get_value(
				"Account", account, ["company", "root_type", "is_group"]
			)
			if company != self.company:
				frappe.throw(_("{0} belongs to {1}.").format(account, company))
			if is_group:
				frappe.throw(_("{0} is a group account.").format(account))
			if root_type != root:
				frappe.throw(_("{0} must be an {1} account.").format(self.meta.get_label(field), _(root)))
		for f in self.fees:
			if flt(f.value) < 0:
				frappe.throw(_("Fee {0} can't be negative.").format(f.fee))
			if f.charge_type == "Percent of the Loan" and flt(f.value) > 100:
				frappe.throw(_("Fee {0} is more than the loan.").format(f.fee))
		if self.fees and not self.fee_income_account and any(not f.income_account for f in self.fees):
			frappe.throw(_("Set the fee income account."))
