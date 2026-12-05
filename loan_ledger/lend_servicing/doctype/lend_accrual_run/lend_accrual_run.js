frappe.ui.form.on("Lend Accrual Run", {
	refresh(frm) {
		if (frm.doc.journal_entry) frm.add_custom_button(__("Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry));
	},
});
