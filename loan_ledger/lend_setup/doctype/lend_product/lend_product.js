frappe.ui.form.on("Lend Product", {
	setup(frm) {
		const leaf = (root_type) => () => ({ filters: { company: frm.doc.company, is_group: 0, root_type } });
		frm.set_query("loan_account", leaf("Asset"));
		frm.set_query("interest_receivable_account", leaf("Asset"));
		["interest_income_account", "penalty_income_account", "fee_income_account"].forEach((f) => frm.set_query(f, leaf("Income")));
		frm.set_query("income_account", "fees", leaf("Income"));
		frm.set_query("scorecard", () => ({ filters: { is_active: 1 } }));
	},
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("Try a Loan"), () => frappe.set_route("loan-calculator", { product: frm.doc.name }));
		}
	},
});
