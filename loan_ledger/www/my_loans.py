import frappe
from frappe import _

from loan_ledger.portal import my_loans

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("My Loans")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/my-loans"
		raise frappe.Redirect
	context.update(my_loans())
