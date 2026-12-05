import frappe
from frappe import _

from loan_ledger.portal import loan_detail

no_cache = 1


def get_context(context):
	context.no_cache = 1
	name = frappe.form_dict.get("name")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = (
			f"/login?redirect-to=/my-loans/{frappe.utils.quote(name or '')}"
		)
		raise frappe.Redirect
	try:
		context.update(loan_detail(name))
	except (frappe.DoesNotExistError, frappe.PermissionError):
		frappe.clear_messages()
		context.loan = None
	context.title = _("Loan {0}").format(name) if context.loan else _("Loan")
