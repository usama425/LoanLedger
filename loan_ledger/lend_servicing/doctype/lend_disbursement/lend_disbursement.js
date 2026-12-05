frappe.ui.form.on("Lend Disbursement", {
	setup(frm) {
		frm.set_query("loan", () => ({ filters: { docstatus: 1, status: "Sanctioned" } }));
		frm.set_query("paid_from_account", () => ({ filters: { company: frm.doc.company, is_group: 0, account_type: ["in", ["Bank", "Cash"]] } }));
	},
	refresh(frm) {
		if (frm.doc.docstatus === 0 && flt(frm.doc.net_amount)) {
			frm.dashboard.set_headline(__("{0} goes to the borrower after {1} of fees.", [format_currency(frm.doc.net_amount, frm.doc.currency), format_currency(frm.doc.fees, frm.doc.currency)]));
		}
		if (frm.doc.journal_entry) frm.add_custom_button(__("Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry));
		if (frm.doc.docstatus === 1) frm.add_custom_button(__("Voucher"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Disbursement Voucher")));
	},
});
