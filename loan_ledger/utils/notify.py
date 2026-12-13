"""Desk notifications, live updates for LoanLedger's pages, and finding the people to tell."""

import contextlib

import frappe

from loan_ledger.utils.roles import MANAGER, OFFICER


def publish(kind: str, **data) -> None:
	"""Tell open LoanLedger pages that something changed; they reload what they show."""
	with contextlib.suppress(Exception):
		frappe.publish_realtime("lend_update", {"kind": kind, **data}, after_commit=True)


def users_with_roles(roles=(MANAGER, OFFICER)) -> list[str]:
	users = frappe.get_all(
		"Has Role", filters={"role": ("in", list(roles)), "parenttype": "User"}, pluck="parent", distinct=True
	)
	return [
		u
		for u in frappe.get_all("User", filters={"name": ("in", users or [""]), "enabled": 1}, pluck="name")
		if u not in ("Administrator", "Guest")
	]


def notify(
	users, subject: str, message: str | None = None, doctype: str | None = None, name: str | None = None
) -> None:
	"""A Notification Log entry plus an instant pop-up in the desk (see public/js/loan_ledger.js)."""
	users = sorted({u for u in (users or []) if u and u != "Guest"})
	if not users:
		return
	try:
		from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

		enqueue_create_notification(
			users,
			{
				"type": "Alert",
				"document_type": doctype,
				"document_name": name,
				"subject": subject,
				"email_content": message or subject,
				"from_user": frappe.session.user,
			},
		)
	except Exception:
		frappe.log_error(title="LoanLedger: could not create a notification")
	for user in users:
		frappe.publish_realtime(
			"lend_alert",
			{"subject": subject, "doctype": doctype, "name": name},
			user=user,
			after_commit=True,
		)


def can_send_email() -> bool:
	return bool(frappe.conf.get("mail_server")) or bool(
		frappe.db.exists("Email Account", {"enable_outgoing": 1})
	)
