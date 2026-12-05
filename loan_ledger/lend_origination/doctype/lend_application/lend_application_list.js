frappe.listview_settings["Lend Application"] = {
	add_fields: ["status", "recommendation"],
	get_indicator: (doc) => loan_ledger.indicator(doc.status),
};
