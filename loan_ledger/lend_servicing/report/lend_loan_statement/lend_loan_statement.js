frappe.query_reports["Lend Loan Statement"] = {
	filters: [
	{ fieldname: "loan", label: __("Loan"), fieldtype: "Link", options: "Lend Loan", reqd: 1, get_query: () => ({ filters: { docstatus: 1 } }) },
	],
};
