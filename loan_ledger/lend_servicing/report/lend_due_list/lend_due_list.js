frappe.query_reports["Lend Due List"] = {
	filters: [
	{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
	{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), 7), reqd: 1 },
	{ fieldname: "include_overdue", label: __("Include Earlier Arrears"), fieldtype: "Check", default: 1 },
	{ fieldname: "show_paid", label: __("Show Paid Instalments"), fieldtype: "Check" },
	{ fieldname: "lending_group", label: __("Lending Group"), fieldtype: "Link", options: "Lend Group" },
	{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
	{ fieldname: "product", label: __("Product"), fieldtype: "Link", options: "Lend Product" },
	{ fieldname: "branch", label: __("Branch"), fieldtype: "Link", options: "Branch" },
	{ fieldname: "loan_officer", label: __("Loan Officer"), fieldtype: "Link", options: "User" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status" && data.status === "Overdue") value = `<span class="text-danger">${value}</span>`;
		return value;
	},
};
