# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class LendGroup(Document):
	def validate(self):
		members = [m.borrower for m in self.members]
		if len(members) != len(set(members)):
			frappe.throw(_("A borrower is listed twice."))
		for m in self.members:
			group = frappe.db.get_value("Lend Borrower", m.borrower, "lending_group")
			if group and group != self.name:
				frappe.throw(_("{0} is in group {1}.").format(m.borrower_name or m.borrower, group))
		if len([m for m in self.members if m.role == "Leader"]) > 1:
			frappe.throw(_("A group has one leader."))

	def on_update(self):
		members = {m.borrower for m in self.members}
		for name in frappe.get_all("Lend Borrower", filters={"lending_group": self.name}, pluck="name"):
			if name not in members:
				frappe.db.set_value("Lend Borrower", name, "lending_group", None)
		for name in members:
			frappe.db.set_value("Lend Borrower", name, "lending_group", self.name)
