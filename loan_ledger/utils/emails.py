"""LoanLedger's emails to borrowers and lending managers. A failed email never stops the action that sent it."""

import frappe
from frappe import _
from frappe.utils import format_date, get_url, get_url_to_form

from loan_ledger.utils.notify import can_send_email, users_with_roles
from loan_ledger.utils.roles import MANAGER


def _send(
	recipients, subject: str, template: str, args: dict, reference: tuple | None = None, attach_print=None
) -> bool:
	recipients = [r for r in dict.fromkeys(recipients or []) if r and r not in ("Administrator", "Guest")]
	if not recipients or not can_send_email() or frappe.flags.in_test or frappe.flags.in_lend_demo:
		return False
	try:
		attachments = None
		if attach_print:
			attachments = [
				frappe.attach_print(attach_print[0], attach_print[1], print_format=attach_print[2])
			]
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			template=template,
			args={"site_url": get_url(), **args},
			reference_doctype=reference[0] if reference else None,
			reference_name=reference[1] if reference else None,
			attachments=attachments,
			delayed=True,
		)
	except Exception:
		frappe.log_error(title=f"LoanLedger: could not send {template}")
		return False
	else:
		return True


def borrower_email(borrower: str) -> list[str]:
	email = frappe.db.get_value("Lend Borrower", borrower, "email_id")
	return [email] if email else []


def portal_link(path: str) -> str:
	return get_url(path)


def application_received(app) -> bool:
	return _send(
		borrower_email(app.borrower),
		_("We received your loan application {0}").format(app.name),
		"lend_application_received",
		{"app": app, "link": portal_link("/my-loans")},
		(app.doctype, app.name),
	)


def application_decision(app) -> bool:
	approved = app.status == "Approved"
	return _send(
		borrower_email(app.borrower),
		_("Your loan application is approved")
		if approved
		else _("About your loan application {0}").format(app.name),
		"lend_application_decision",
		{"app": app, "approved": approved, "link": portal_link("/my-loans")},
		(app.doctype, app.name),
		attach_print=(app.doctype, app.name, "Lend Sanction Letter") if approved else None,
	)


def disbursed(loan, disbursement) -> bool:
	return _send(
		borrower_email(loan.borrower),
		_("Your loan {0} has been paid out").format(loan.name),
		"lend_disbursed",
		{"loan": loan, "disbursement": disbursement, "link": portal_link(f"/my-loans/{loan.name}")},
		(loan.doctype, loan.name),
		attach_print=(loan.doctype, loan.name, "Lend Repayment Schedule"),
	)


def receipt(loan, repayment) -> bool:
	return _send(
		borrower_email(loan.borrower),
		_("Receipt for your payment of {0}").format(
			frappe.format(repayment.amount, {"fieldtype": "Currency", "options": loan.currency})
		),
		"lend_repayment_receipt",
		{"loan": loan, "repayment": repayment, "link": portal_link(f"/my-loans/{loan.name}")},
		(repayment.doctype, repayment.name),
	)


def closed(loan) -> bool:
	return _send(
		borrower_email(loan.borrower),
		_("Loan {0} is fully repaid").format(loan.name),
		"lend_loan_closed",
		{"loan": loan, "link": portal_link(f"/my-loans/{loan.name}")},
		(loan.doctype, loan.name),
		attach_print=(loan.doctype, loan.name, "Lend No Dues Certificate"),
	)


def due_reminder(loan, row) -> bool:
	return _send(
		borrower_email(loan.borrower),
		_("Instalment {0} of your loan is due on {1}").format(row.instalment, format_date(row.due_date)),
		"lend_due_reminder",
		{
			"loan": loan,
			"row": row,
			"due": format_date(row.due_date),
			"link": portal_link(f"/my-loans/{loan.name}"),
		},
		(loan.doctype, loan.name),
	)


def overdue_notice(loan) -> bool:
	return _send(
		borrower_email(loan.borrower),
		_("Your loan {0} is overdue").format(loan.name),
		"lend_overdue_notice",
		{"loan": loan, "link": portal_link(f"/my-loans/{loan.name}")},
		(loan.doctype, loan.name),
	)


def daily_digest(figures: dict) -> bool:
	return _send(
		users_with_roles((MANAGER,)),
		_("Lending digest"),
		"lend_digest",
		{"f": figures, "link": get_url("/desk/loanledger")},
	)


def desk_link(doctype: str, name: str) -> str:
	return get_url_to_form(doctype, name)
