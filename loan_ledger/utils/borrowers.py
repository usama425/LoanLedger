"""Borrowers: their ERPNext customer, their portal login and their track record."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from loan_ledger.utils import calculations as calc
from loan_ledger.utils.settings import setting

BORROWER = "Lend Borrower"


def _leaf(doctype: str, preferred: str | None) -> str | None:
	if preferred:
		return preferred
	return frappe.db.get_value(doctype, {"is_group": 0}, "name", order_by="lft asc") or frappe.db.get_value(
		doctype, {}, "name"
	)


def ensure_customer(borrower) -> str:
	"""Every borrower is an ERPNext customer, so the loan's entries can name a party and the borrower can use
	the rest of ERPNext (invoices for other services, statements)."""
	if borrower.customer and frappe.db.exists("Customer", borrower.customer):
		if frappe.db.get_value("Customer", borrower.customer, "customer_name") != borrower.borrower_name:
			frappe.db.set_value("Customer", borrower.customer, "customer_name", borrower.borrower_name)
		return borrower.customer
	customer = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": borrower.borrower_name,
			"customer_type": "Company" if borrower.borrower_type == "Business" else "Individual",
			"customer_group": _leaf("Customer Group", setting("customer_group")),
			"territory": _leaf("Territory", setting("territory")),
			"mobile_no": borrower.mobile_no,
			"email_id": borrower.email_id,
			"lend_borrower": borrower.name,
		}
	)
	customer.flags.ignore_permissions = True
	customer.flags.ignore_mandatory = True
	customer.insert()
	borrower.db_set("customer", customer.name, update_modified=False)
	return customer.name


def borrower_of(user: str | None = None) -> str | None:
	user = user or frappe.session.user
	if user in ("Guest", None):
		return None
	return frappe.db.get_value(BORROWER, {"user": user}, "name")


def require_borrower() -> str:
	name = borrower_of()
	if not name:
		frappe.throw(_("Your login isn't linked to a borrower yet."), frappe.PermissionError)
	return name


def invite(name: str) -> str:
	"""A website login for the borrower (ERPNext's Customer role), with the welcome email."""
	b = frappe.get_doc(BORROWER, name)
	if b.user:
		return b.user
	if not b.email_id:
		frappe.throw(_("Add {0}'s email first.").format(b.borrower_name))
	user = frappe.db.get_value("User", {"name": b.email_id}) or frappe.db.get_value(
		"User", {"email": b.email_id}
	)
	if user and frappe.db.get_value(BORROWER, {"user": user}):
		frappe.throw(_("{0} is already the login of another borrower.").format(user))
	if not user:
		first, _sep, last = b.borrower_name.partition(" ")
		doc = frappe.get_doc(
			{
				"doctype": "User",
				"email": b.email_id,
				"first_name": first,
				"last_name": last,
				"user_type": "Website User",
				"send_welcome_email": 0 if frappe.flags.in_test or frappe.flags.in_lend_demo else 1,
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
		user = doc.name
	if frappe.db.exists("Role", "Customer") and "Customer" not in frappe.get_roles(user):
		u = frappe.get_doc("User", user)
		u.flags.ignore_permissions = True
		u.add_roles("Customer")
	b.db_set("user", user)
	if b.customer and frappe.db.table_exists("Portal User"):
		# ERPNext 15+ lists the users who may see a customer's portal pages on the customer
		if not frappe.db.exists(
			"Portal User", {"parenttype": "Customer", "parent": b.customer, "user": user}
		):
			c = frappe.get_doc("Customer", b.customer)
			c.append("portal_users", {"user": user})
			c.flags.ignore_permissions = True
			c.save()
	return user


def refresh_stats(name: str) -> None:
	"""Active loans, amounts, on-time record and worst arrears, for scoring the next application."""
	loans = frappe.get_all(
		"Lend Loan",
		filters={"borrower": name, "docstatus": 1},
		fields=["name", "status", "disbursed_amount", "principal_outstanding", "days_past_due"],
	)
	names = [x.name for x in loans] or [""]
	late = frappe.get_all(
		"Lend Instalment",
		filters={"parent": ("in", names), "parenttype": "Lend Loan", "status": "Paid"},
		pluck="days_late",
	)
	worst_logged = frappe.db.sql(
		"select max(days_past_due) from `tabLend Classification Log` where loan in %(loans)s",
		{"loans": names},
	)[0][0]
	frappe.db.set_value(
		BORROWER,
		name,
		{
			"active_loans": sum(1 for x in loans if x.status == "Active"),
			"total_borrowed": flt(sum(flt(x.disbursed_amount) for x in loans), 2),
			"outstanding": flt(sum(flt(x.principal_outstanding) for x in loans if x.status == "Active"), 2),
			"on_time_share": calc.on_time_share([cint(d) for d in late], tolerance_days=3) or 0,
			"worst_dpd": max([cint(x.days_past_due) for x in loans] + [cint(worst_logged)]),
		},
		update_modified=False,
	)


def group_arrears(group: str) -> float:
	"""What the group's members owe in arrears: joint liability makes it everyone's business."""
	return flt(
		frappe.db.sql(
			"""select sum(l.overdue_amount) from `tabLend Loan` l
			where l.lending_group = %s and l.docstatus = 1 and l.status = 'Active'""",
			group,
		)[0][0],
		2,
	)
