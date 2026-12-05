from frappe import _

from loan_ledger.portal import products

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.title = _("Loan Calculator")
	context.products = products()
