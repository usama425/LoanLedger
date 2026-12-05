frappe.query_reports["Lend Portfolio Summary"] = {
	filters: [
	{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: ["Product", "Branch", "Loan Officer", "Class", "Lending Group", "Interest Method", "Company"].join("\n"), default: "Product" },
	{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company") },
	{ fieldname: "product", label: __("Product"), fieldtype: "Link", options: "Lend Product" },
	{ fieldname: "branch", label: __("Branch"), fieldtype: "Link", options: "Branch" },
	{ fieldname: "loan_officer", label: __("Loan Officer"), fieldtype: "Link", options: "User" },
	],
};
