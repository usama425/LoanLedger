frappe.ui.form.on("Lend Borrower", {
	setup(frm) {
		frm.set_query("loan_officer", () => ({ filters: { user_type: "System User", enabled: 1 } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("New Application"), () => frappe.new_doc("Lend Application", { borrower: frm.doc.name }), __("Create"));
		frm.add_custom_button(__("Collateral"), () => frappe.new_doc("Lend Collateral", { borrower: frm.doc.name }), __("Create"));
		frm.add_custom_button(__("Loans"), () => frappe.set_route("List", "Lend Loan", { borrower: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Applications"), () => frappe.set_route("List", "Lend Application", { borrower: frm.doc.name }), __("View"));
		if (!frm.doc.user && frm.doc.email_id) {
			frm.add_custom_button(__("Invite to the Portal"), () =>
				loan_ledger.call("invite_borrower", { borrower: frm.doc.name }, { freeze: true }).then((user) => {
					frappe.show_alert({ message: __("{0} can now sign in", [user]), indicator: "green" });
					frm.reload_doc();
				})
			);
		}
		const bits = [
			loan_ledger.pill(frm.doc.status),
			loan_ledger.pill(frm.doc.kyc_status === "Verified" ? __("Identity verified") : __("Identity check: {0}", [__(frm.doc.kyc_status)]), frm.doc.kyc_status === "Verified" ? "green" : "orange"),
		];
		if (frm.doc.risk_grade) bits.push(loan_ledger.pill(__("Grade {0}", [frm.doc.risk_grade]), loan_ledger.COLORS[frm.doc.risk_grade]));
		if (cint(frm.doc.active_loans)) bits.push(`<span class="text-muted">${__("{0} active loans, {1} outstanding", [frm.doc.active_loans, format_currency(frm.doc.outstanding)])}</span>`);
		frm.dashboard.set_headline(bits.join(" "));
	},
});
