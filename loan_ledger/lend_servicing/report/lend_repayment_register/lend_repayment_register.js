frappe.query_reports["Lend Repayment Register"] = {
	filters: [
	{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1), reqd: 1 },
	{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
	{ fieldname: "repayment_type", label: __("Type"), fieldtype: "Select", options: ["", "Instalment", "Part Prepayment", "Full Settlement"].join("\n") },
	{ fieldname: "collected_by", label: __("Collected By"), fieldtype: "Link", options: "User" },
	{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
	{ fieldname: "product", label: __("Product"), fieldtype: "Link", options: "Lend Product" },
	{ fieldname: "branch", label: __("Branch"), fieldtype: "Link", options: "Branch" },
	{ fieldname: "loan_officer", label: __("Loan Officer"), fieldtype: "Link", options: "User" },
	],
};
