frappe.ui.form.on("Lend Provision Run", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.company) {
			frm.add_custom_button(__("Get Loans"), () =>
				loan_ledger.call("provision_entries", { company: frm.doc.company }, { freeze: true }).then((rows) => {
					frm.clear_table("entries");
					(rows || []).forEach((r) => frm.add_child("entries", r));
					frm.refresh_field("entries");
					if (!(rows || []).length) frappe.msgprint(__("Every loan already holds the provision its class needs."));
				})
			);
		}
		if (frm.doc.journal_entry) frm.add_custom_button(__("Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry));
	},
});
