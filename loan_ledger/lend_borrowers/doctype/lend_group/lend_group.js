frappe.ui.form.on("Lend Group", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Collection Sheet"), () => window.open(loan_ledger.print_url(frm.doctype, frm.doc.name, "Lend Group Collection Sheet")));
		frm.add_custom_button(__("Loans"), () => frappe.set_route("List", "Lend Loan", { lending_group: frm.doc.name }));
	},
});
