import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from loan_ledger.utils.roles import ANALYST, COLLECTOR, MANAGER, OFFICER

ROLES = (MANAGER, OFFICER, ANALYST, COLLECTOR)
EVERYONE = ROLES
DESK = (MANAGER, OFFICER, COLLECTOR)

# Read access to the ERPNext records LoanLedger's roles work with (link searches, forms and posting entries)
READ_ACCESS = {
	"Customer": EVERYONE,
	"Company": EVERYONE,
	"Account": EVERYONE,
	"Cost Center": EVERYONE,
	"Branch": EVERYONE,
	"Gender": EVERYONE,
	"Mode of Payment": DESK,
	"Customer Group": (MANAGER, OFFICER),
	"Territory": (MANAGER, OFFICER),
	"Journal Entry": (MANAGER,),
}

CLASSES = [
	# class, from days past due, non-performing, provision %
	("Standard", 0, 0, 1),
	("Watch", 31, 0, 5),
	("Substandard", 91, 1, 25),
	("Doubtful", 181, 1, 50),
	("Loss", 366, 1, 100),
]
APPROVAL_LIMITS = [(OFFICER, 5000), (ANALYST, 25000)]

SCORECARD = "Microfinance Standard"
RULES = [
	# factor label, from, to, points, when unknown, knockout, band label
	("Age (years)", None, "17.99", 0, 0, 1, "under 18"),
	("Age (years)", "18", "24.99", 6, 0, 0, ""),
	("Age (years)", "25", "55", 10, 0, 0, ""),
	("Age (years)", "55.01", "70", 6, 0, 0, ""),
	("Age (years)", "70.01", None, 0, 0, 1, "over 70"),
	("Age (years)", None, None, 6, 1, 0, "business"),
	("Debt-to-income ratio (%)", None, "30", 25, 0, 0, "comfortable"),
	("Debt-to-income ratio (%)", "30.01", "45", 15, 0, 0, ""),
	("Debt-to-income ratio (%)", "45.01", "60", 5, 0, 0, "stretched"),
	("Debt-to-income ratio (%)", "60.01", None, 0, 0, 1, "unaffordable"),
	("Years in business or employment", None, "0.99", 2, 0, 0, ""),
	("Years in business or employment", "1", "2.99", 6, 0, 0, ""),
	("Years in business or employment", "3", None, 10, 0, 0, ""),
	("Instalments paid on time (%)", "95", None, 20, 0, 0, "excellent"),
	("Instalments paid on time (%)", "80", "94.99", 12, 0, 0, ""),
	("Instalments paid on time (%)", None, "79.99", 0, 0, 0, "poor"),
	("Instalments paid on time (%)", None, None, 10, 1, 0, "first loan"),
	("Worst days past due on past loans", None, "15", 10, 0, 0, ""),
	("Worst days past due on past loans", "16", "90", 3, 0, 0, ""),
	("Worst days past due on past loans", "91", None, 0, 0, 1, "past default"),
	("Worst days past due on past loans", None, None, 6, 1, 0, "first loan"),
	("Active loans with us", None, "0", 5, 0, 0, ""),
	("Active loans with us", "1", "1", 3, 0, 0, ""),
	("Active loans with us", "2", None, 0, 0, 0, ""),
	("Collateral cover (%)", "100", None, 10, 0, 0, "fully secured"),
	("Collateral cover (%)", "50", "99.99", 6, 0, 0, ""),
	("Collateral cover (%)", None, "49.99", 2, 0, 0, ""),
	("Guarantors", "1", None, 5, 0, 0, ""),
	("Guarantors", None, "0", 0, 0, 0, ""),
	("Member of a lending group (1/0)", "1", None, 5, 0, 0, ""),
	("Member of a lending group (1/0)", None, "0", 0, 0, 0, ""),
	("Identity verified (1/0)", "1", None, 5, 0, 0, ""),
	("Identity verified (1/0)", None, "0", 0, 0, 1, "identity not verified"),
]


def custom_fields() -> dict:
	"""Fields LoanLedger adds to ERPNext documents (created on install and on every migrate)."""
	ro = {"read_only": 1, "no_copy": 1}
	return {
		"Journal Entry": [
			{
				"fieldname": "lend_loan",
				"label": "Loan",
				"fieldtype": "Link",
				"options": "Lend Loan",
				"insert_after": "user_remark",
				"search_index": 1,
				**ro,
			},
			{
				"fieldname": "lend_reference_type",
				"label": "Loan Transaction Type",
				"fieldtype": "Link",
				"options": "DocType",
				"insert_after": "lend_loan",
				"hidden": 1,
				**ro,
			},
			{
				"fieldname": "lend_reference",
				"label": "Loan Transaction",
				"fieldtype": "Dynamic Link",
				"options": "lend_reference_type",
				"insert_after": "lend_reference_type",
				**ro,
			},
		],
		"Customer": [
			{
				"fieldname": "lend_borrower",
				"label": "Borrower",
				"fieldtype": "Link",
				"options": "Lend Borrower",
				"insert_after": "customer_group",
				**ro,
			},
		],
	}


def after_install():
	create_roles()
	create_custom_fields(custom_fields(), update=True)
	grant_read_access()
	create_masters()
	setup_settings()
	frappe.db.commit()
	print(
		_(
			"LoanLedger installed. Open /desk/loanledger, set up the accounts in LoanLedger Settings and create your loan products."
		)
	)


def after_migrate():
	create_roles()
	create_custom_fields(custom_fields(), update=True)


def before_tests():
	frappe.clear_cache()
	after_install()


def before_uninstall():
	for doctype, fields in custom_fields().items():
		for field in fields:
			frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})
		frappe.clear_cache(doctype=doctype)


def create_roles():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)
	if not frappe.db.exists("Role", "Customer"):
		# ERPNext's role for customer portal users: borrowers log in with it
		frappe.get_doc({"doctype": "Role", "role_name": "Customer", "desk_access": 0}).insert(
			ignore_permissions=True
		)


def grant_read_access():
	"""Add read-only permission rules (Custom DocPerm) where a role has none yet. Never removes anything."""
	from frappe.permissions import add_permission

	for doctype, roles in READ_ACCESS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in roles:
			customised = frappe.db.exists("Custom DocPerm", {"parent": doctype})
			source = "Custom DocPerm" if customised else "DocPerm"
			if frappe.db.exists(source, {"parent": doctype, "role": role, "permlevel": 0}):
				continue
			frappe.db.savepoint("lend_perm")
			try:
				add_permission(doctype, role, 0, "read")
			except Exception:
				frappe.db.rollback(save_point="lend_perm")
				frappe.log_error(title=f"LoanLedger: could not grant read on {doctype} to {role}")


def create_masters():
	if not frappe.db.exists("Lend Credit Scorecard", SCORECARD):
		frappe.get_doc(
			{
				"doctype": "Lend Credit Scorecard",
				"scorecard_name": SCORECARD,
				"description": _(
					"Affordability, track record and security for small business and personal loans."
				),
				"approve_at": 70,
				"refer_at": 50,
				"rules": [
					{
						"factor": f,
						"from_value": lo,
						"to_value": hi,
						"points": pts,
						"when_missing": miss,
						"knockout": ko,
						"label": label,
					}
					for f, lo, hi, pts, miss, ko, label in RULES
				],
			}
		).insert(ignore_permissions=True)


def setup_settings():
	s = frappe.get_single("LoanLedger Settings")
	if not s.classification_rules:
		for name, start, npa, percent in CLASSES:
			s.append(
				"classification_rules",
				{"classification": name, "from_days": start, "is_npa": npa, "provision_percent": percent},
			)
	if not s.approval_limits:
		for role, limit in APPROVAL_LIMITS:
			s.append("approval_limits", {"role": role, "max_amount": limit})
	defaults = {
		"default_scorecard": SCORECARD,
		"move_off_holidays": 1,
		"dpd_tolerance": 1,
		"four_eyes": 1,
		"reverse_interest_on_npa": 1,
		"monthly_provisioning": 1,
		"portal_applications": 1,
		"reminder_days": 3,
		"overdue_notice_every": 7,
		"daily_digest": 1,
	}
	for field, value in defaults.items():
		if s.get(field) in (None, ""):
			s.set(field, value)
	company = frappe.db.get_single_value("Global Defaults", "default_company")
	if company and not s.company:
		s.company = company
	s.flags.ignore_permissions = True
	s.save()
