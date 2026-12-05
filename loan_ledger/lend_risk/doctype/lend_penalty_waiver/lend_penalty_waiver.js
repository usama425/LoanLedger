frappe.ui.form.on("Lend Penalty Waiver", {
	setup(frm) {
		frm.set_query("loan", () => ({ filters: { docstatus: 1, status: "Active", penalty_due: [">", 0] } }));
	},
	loan(frm) {
		if (frm.doc.loan) frappe.db.get_value("Lend Loan", frm.doc.loan, "penalty_due").then(({ message }) => frm.set_value("amount", message.penalty_due));
	},
});
