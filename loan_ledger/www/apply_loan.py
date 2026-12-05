import frappe
from frappe import _

from loan_ledger.portal import my_profile, products
from loan_ledger.utils.settings import setting, setting_int

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("Apply for a Loan")
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/apply-loan"
		raise frappe.Redirect
	context.open = setting_int("portal_applications", 1)
	context.intro = setting("portal_intro")
	context.profile = my_profile()
	context.products = products()
	context.required = {
		p.name: [
			d.strip()
			for d in (frappe.db.get_value("Lend Product", p.name, "required_documents") or "").splitlines()
			if d.strip()
		]
		for p in context.products
	}
