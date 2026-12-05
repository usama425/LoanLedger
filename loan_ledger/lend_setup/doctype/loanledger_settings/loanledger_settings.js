frappe.ui.form.on("LoanLedger Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Set Up Accounts"), () => {
			frappe.prompt(
				[{ fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company"), reqd: 1, default: frm.doc.company || frappe.defaults.get_default("company") }],
				(v) =>
					loan_ledger.call("setup_accounts", { company: v.company }, { freeze: true }).then((made) => {
						frappe.msgprint({
							title: __("Accounts Ready"),
							indicator: "green",
							message: Object.values(made || {}).map((a) => `<div>${loan_ledger.e(a)}</div>`).join(""),
						});
						frm.reload_doc();
					}),
				__("Create the loan accounts"),
				__("Create")
			);
		});
		frm.add_custom_button(__("Run Daily Jobs Now"), () =>
			loan_ledger.call("run_daily_jobs").then(() => frappe.show_alert({ message: __("Penalties, classes and accruals are being updated"), indicator: "blue" }))
		, __("Tools"));
		frm.add_custom_button(__("Load Sample Data"), () =>
			frappe.confirm(__("Create sample products, borrowers and loans with their whole history?"), () =>
				loan_ledger.call("load_sample_data", {}, { freeze: true, freeze_message: __("Lending money to imaginary people...") }).then((r) =>
					frappe.msgprint({ title: __("Sample Data Loaded"), indicator: "green", message: __("{0} borrowers and {1} loans.", [r.borrowers, r.loans]) })
				)
			)
		, __("Tools"));
	},
});
