frappe.ui.form.on("Lend Restructure", {
	setup(frm) {
		frm.set_query("loan", () => ({ filters: { docstatus: 1, status: "Active" } }));
	},
	loan(frm) {
		if (!frm.doc.loan) return;
		frappe.db.get_value("Lend Loan", frm.doc.loan, ["annual_rate", "repayment_frequency", "instalments", "next_due_date"]).then(({ message: l }) => {
			frm.set_value("annual_rate", l.annual_rate);
			frm.set_value("repayment_frequency", l.repayment_frequency);
			if (!frm.doc.instalments) frm.set_value("instalments", l.instalments);
			if (!frm.doc.first_due_date) frm.set_value("first_due_date", frappe.datetime.add_months(frappe.datetime.get_today(), 1));
		});
	},
	refresh(frm) {
		if (frm.doc.new_instalment) {
			frm.dashboard.set_headline(__("Instalment {0} → {1}", [format_currency(frm.doc.old_instalment), format_currency(frm.doc.new_instalment)]));
		}
	},
});
