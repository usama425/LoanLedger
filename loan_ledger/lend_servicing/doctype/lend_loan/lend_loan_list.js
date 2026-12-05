frappe.listview_settings["Lend Loan"] = {
	add_fields: ["status", "days_past_due", "is_npa", "classification"],
	get_indicator(doc) {
		if (doc.status === "Active" && cint(doc.days_past_due) > 0) {
			return [__("{0} days past due", [doc.days_past_due]), cint(doc.days_past_due) > 90 ? "red" : "orange", "days_past_due,>,0"];
		}
		return loan_ledger.indicator(doc.status);
	},
};
