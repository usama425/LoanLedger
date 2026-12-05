app_name = "loan_ledger"
app_title = "LoanLedger"
app_publisher = "Usama Abdullah"
app_description = "Microfinance and lending on ERPNext: loan products, borrowers and groups, credit scoring, flat and reducing-balance EMI schedules, disbursal and repayment Journal Entries, interest accrual, daily penalties, NPA classification and provisioning, write-offs, collections and a borrower portal"
app_email = "uabdullah425@gmail.com"
app_license = "MIT"
required_apps = ["frappe", "erpnext"]

add_to_apps_screen = [
	{
		"name": "loan_ledger",
		"logo": "/assets/loan_ledger/images/loanledger-logo.svg",
		"title": "LoanLedger",
		"route": "/desk/loanledger",
		"has_permission": "loan_ledger.utils.roles.has_app_permission",
	}
]

# Assets
app_include_css = "/assets/loan_ledger/css/loan_ledger.css"
app_include_js = "/assets/loan_ledger/js/loan_ledger.js"
web_include_css = "/assets/loan_ledger/css/loan_ledger_web.css"

# Installation
after_install = "loan_ledger.install.after_install"
after_migrate = "loan_ledger.install.after_migrate"
before_uninstall = "loan_ledger.install.before_uninstall"
before_tests = "loan_ledger.install.before_tests"

# The borrower portal: ERPNext's Customer role
portal_menu_items = [
	{"title": "My Loans", "route": "/my-loans", "role": "Customer"},
	{"title": "Apply for a Loan", "route": "/apply-loan", "role": "Customer"},
]

website_route_rules = [
	{"from_route": "/my-loans/<name>", "to_route": "my-loan"},
]

# A Journal Entry made by LoanLedger is cancelled through the loan transaction that made it
doc_events = {
	"Journal Entry": {"before_cancel": "loan_ledger.utils.accounting.guard_journal_entry"},
}

scheduler_events = {
	"cron": {
		# penalties, days past due, classes and interest accrual, early in the morning
		"15 1 * * *": ["loan_ledger.tasks.daily"],
		"30 7 * * *": ["loan_ledger.tasks.reminders"],
		"0 8 * * *": ["loan_ledger.tasks.send_daily_digest"],
	},
	"monthly": ["loan_ledger.tasks.monthly"],
}

jinja = {
	"methods": [
		"loan_ledger.utils.jinja.lend_company",
		"loan_ledger.utils.jinja.lend_statement",
		"loan_ledger.utils.jinja.lend_group_sheet",
		"loan_ledger.utils.jinja.lend_in_words",
		"loan_ledger.utils.jinja.lend_borrower",
	],
}
