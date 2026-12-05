frappe.ui.form.on("Lend Write Off", {
	setup(frm) {
		frm.set_query("loan", () => ({ filters: { docstatus: 1, status: "Active" } }));
	},
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.loan) {
			frm.dashboard.set_headline(__("{0} comes out of the provision and {1} is charged as a bad debt. The borrower still owes the loan: later payments are booked as recoveries.", [
				format_currency(frm.doc.provision_used), format_currency(frm.doc.expense)]));
		}
		if (frm.doc.journal_entry) frm.add_custom_button(__("Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry));
	},
});
