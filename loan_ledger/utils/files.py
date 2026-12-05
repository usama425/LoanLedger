"""Files uploaded from the website (base64 from the browser), stored private and attached to a document."""

import base64
import re

import frappe
from frappe import _

ALLOWED = {"pdf", "png", "jpg", "jpeg", "doc", "docx", "odt"}
MAX_MB = 10


def safe_name(name: str) -> str:
	name = re.sub(r"[^\w.\- ]", "_", (name or "file").strip())[:120]
	return name or "file"


def decode(file_name: str, data: str) -> bytes:
	extension = (file_name.rsplit(".", 1)[-1] if "." in (file_name or "") else "").lower()
	if extension not in ALLOWED:
		frappe.throw(_("Files of this type can't be uploaded ({0}).").format(extension or _("no extension")))
	if "," in (data or "")[:100]:
		data = data.split(",", 1)[1]
	try:
		content = base64.b64decode(data or "", validate=True)
	except Exception:
		frappe.throw(_("The file could not be read."))
	if not content or len(content) > MAX_MB * 1024 * 1024:
		frappe.throw(_("Files can be up to {0} MB.").format(MAX_MB))
	return content


def attach(doctype: str, name: str, file_name: str, content: bytes, field: str | None = None) -> str:
	"""Save a private file attached to a document and return its URL."""
	doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": safe_name(file_name),
			"content": content,
			"is_private": 1,
			"attached_to_doctype": doctype,
			"attached_to_name": name,
			"attached_to_field": field,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc.file_url
