"""Helpers for LoanLedger's print formats and emails."""

import frappe
from frappe.utils import flt, getdate, money_in_words, nowdate


def lend_company(company: str | None = None) -> frappe._dict:
	"""The company's name, logo and address for letterheads."""
	company = company or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return frappe._dict(name="", logo=None, address="")
	address = frappe.db.sql(
		"""select a.address_line1, a.address_line2, a.city, a.country from `tabAddress` a
		join `tabDynamic Link` l on l.parent = a.name and l.parenttype = 'Address'
		where l.link_doctype = 'Company' and l.link_name = %s order by a.is_primary_address desc limit 1""",
		company,
		as_dict=True,
	)
	parts = (
		[address[0].address_line1, address[0].address_line2, address[0].city, address[0].country]
		if address
		else []
	)
	return frappe._dict(
		name=company,
		logo=frappe.get_cached_value("Company", company, "company_logo"),
		address=", ".join(p for p in parts if p),
	)


def lend_statement(loan: str) -> list[dict]:
	"""The loan's account: disbursement, instalments falling due, payments, waivers and write-off, with the
	balance the borrower owes after each line (penalties included once charged)."""
	doc = frappe.get_doc("Lend Loan", loan)
	today = getdate(nowdate())
	lines = []
	for d in frappe.get_all(
		"Lend Disbursement",
		filters={"loan": loan, "docstatus": 1},
		fields=["name", "posting_date", "amount", "fees"],
	):
		lines.append(
			{
				"date": getdate(d.posting_date),
				"order": 0,
				"text": "Loan paid out",
				"ref": d.name,
				"debit": d.amount,
				"credit": 0,
			}
		)
	for r in doc.schedule:
		if getdate(r.due_date) <= today:
			lines.append(
				{
					"date": getdate(r.due_date),
					"order": 1,
					"text": f"Interest, instalment {r.instalment}",
					"ref": "",
					"debit": flt(r.interest),
					"credit": 0,
				}
			)
			if flt(r.penalty):
				lines.append(
					{
						"date": getdate(r.penalty_upto or r.due_date),
						"order": 2,
						"text": f"Late payment penalty, instalment {r.instalment}",
						"ref": "",
						"debit": flt(r.penalty),
						"credit": 0,
					}
				)
	for p in frappe.get_all(
		"Lend Repayment",
		filters={"loan": loan, "docstatus": 1},
		fields=[
			"name",
			"posting_date",
			"amount",
			"broken_period_interest",
			"prepayment_fee",
			"repayment_type",
		],
	):
		extra = flt(p.broken_period_interest) + flt(p.prepayment_fee)
		if extra:
			lines.append(
				{
					"date": getdate(p.posting_date),
					"order": 3,
					"text": "Settlement interest and fees",
					"ref": p.name,
					"debit": extra,
					"credit": 0,
				}
			)
		lines.append(
			{
				"date": getdate(p.posting_date),
				"order": 4,
				"text": f"Payment received ({p.repayment_type})",
				"ref": p.name,
				"debit": 0,
				"credit": p.amount,
			}
		)
	for w in frappe.get_all(
		"Lend Penalty Waiver",
		filters={"loan": loan, "docstatus": 1},
		fields=["name", "posting_date", "amount"],
	):
		lines.append(
			{
				"date": getdate(w.posting_date),
				"order": 5,
				"text": "Penalty waived",
				"ref": w.name,
				"debit": 0,
				"credit": w.amount,
			}
		)
	for r in frappe.get_all(
		"Lend Restructure",
		filters={"loan": loan, "docstatus": 1},
		fields=["name", "posting_date", "arrears_capitalised", "penalty_waived"],
	):
		# overdue interest left the old instalments when the loan was restructured: what was capitalised is owed
		# again as principal (unaccrued interest was waived and simply disappears from both sides)
		if flt(r.arrears_capitalised):
			lines.append(
				{
					"date": getdate(r.posting_date),
					"order": 5,
					"text": "Overdue interest added to the principal",
					"ref": r.name,
					"debit": r.arrears_capitalised,
					"credit": 0,
				}
			)
		if flt(r.penalty_waived):
			lines.append(
				{
					"date": getdate(r.posting_date),
					"order": 5,
					"text": "Penalty waived on restructuring",
					"ref": r.name,
					"debit": 0,
					"credit": r.penalty_waived,
				}
			)
	lines.sort(key=lambda x: (x["date"], x["order"]))
	balance = 0.0
	for line in lines:
		balance = flt(balance + flt(line["debit"]) - flt(line["credit"]), 2)
		line["balance"] = balance
	return lines


def lend_group_sheet(group: str, on=None) -> list[dict]:
	"""For the group meeting: each member's loans with the instalment due and the arrears."""
	on = getdate(on or nowdate())
	members = frappe.get_all(
		"Lend Group Member",
		filters={"parent": group, "parenttype": "Lend Group"},
		fields=["borrower", "borrower_name", "role"],
		order_by="idx asc",
	)
	out = []
	for m in members:
		loans = frappe.get_all(
			"Lend Loan",
			filters={"borrower": m.borrower, "docstatus": 1, "status": "Active"},
			fields=[
				"name",
				"next_due_date",
				"next_due_amount",
				"overdue_amount",
				"penalty_due",
				"principal_outstanding",
			],
		)
		for loan in loans or [
			frappe._dict(
				name="",
				next_due_date=None,
				next_due_amount=0,
				overdue_amount=0,
				penalty_due=0,
				principal_outstanding=0,
			)
		]:
			due = (
				flt(loan.next_due_amount) if loan.next_due_date and getdate(loan.next_due_date) <= on else 0.0
			)
			out.append(
				{**m, **loan, "due_now": flt(due + flt(loan.overdue_amount) + flt(loan.penalty_due), 2)}
			)
	return out


def lend_in_words(amount, currency: str | None = None) -> str:
	return money_in_words(flt(amount), currency)


def lend_borrower(name: str) -> frappe._dict:
	"""The borrower's details for agreements and letters."""
	if not name:
		return frappe._dict()
	return (
		frappe.db.get_value(
			"Lend Borrower",
			name,
			[
				"borrower_name",
				"borrower_type",
				"national_id",
				"mobile_no",
				"email_id",
				"address_line",
				"city",
				"country",
				"occupation",
			],
			as_dict=True,
		)
		or frappe._dict()
	)
