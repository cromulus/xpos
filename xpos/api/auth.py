# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt


import frappe
from frappe import _
from frappe.sessions import get as session_boot
from frappe.sessions import get_csrf_token as session_csrf_token
from frappe.utils import cint, flt

ALL_PERMISSION_KEYS = (
	"close_shift",
	"allow_reprint_invoice",
	"print_draft_invoice",
	"shift_report",
	"apply_additional_discount",
	"show_edit_discount_field",
	"allow_change_price",
	"sale_return",
	"recall_other_shift_tabs",
	"settle_outstanding_invoice",
	"expense",
	"bank_drop",
	"current_stock_by_brand",
	"current_stock_report",
	"manage_role_permissions",
)

DEFAULT_ROLE = "Cashier"
DEFAULT_DISCOUNT_LIMIT = 100
ROLE_CACHE_KEY = "xpos_role_permissions"


def resolve_role_permissions(role_name: str) -> dict:
	"""Build the full permission map for a role from its POS Role Permission rows."""
	perms = {key: False for key in ALL_PERMISSION_KEYS}

	if not role_name or not frappe.db.exists("POS Role", role_name):
		return perms

	rows = frappe.get_all(
		"POS Role Permission",
		filters={"parent": role_name, "parenttype": "POS Role"},
		fields=["permission", "enabled"],
		ignore_permissions=True,
	)
	for row in rows:
		if row.permission in perms:
			perms[row.permission] = bool(row.enabled)

	return perms


def get_user_pos_role(user: str, pos_profile: str | None = None) -> str:
	"""Resolve a user's POS Role from the POS Profile User child rows."""
	filters = {"user": user, "parenttype": "POS Profile"}
	if pos_profile:
		filters["parent"] = pos_profile

	rows = frappe.get_all(
		"POS Profile User",
		filters=filters,
		fields=["pos_role"],
		order_by="parent asc, idx asc",
		ignore_permissions=True,
	)
	for row in rows:
		if row.pos_role:
			return row.pos_role

	return DEFAULT_ROLE


def get_role_permissions(role_name: str) -> dict:
	"""Cached accessor for :func:`resolve_role_permissions`."""
	role_name = role_name or DEFAULT_ROLE
	return frappe.cache().hget(
		ROLE_CACHE_KEY,
		role_name,
		generator=lambda: resolve_role_permissions(role_name),
	)


def clear_role_permission_cache(role_name: str | None = None) -> None:
	"""Invalidate the cached permission map for a role (or all roles)."""
	if role_name:
		frappe.cache().hdel(ROLE_CACHE_KEY, role_name)
	else:
		frappe.cache().delete_key(ROLE_CACHE_KEY)


def all_enabled() -> dict:
	"""Permission map with every flag granted (System Manager / Administrator)."""
	return {key: True for key in ALL_PERMISSION_KEYS}


def is_superuser(user: str) -> bool:
	return user == "Administrator" or "System Manager" in frappe.get_roles(user)


def is_pos_manager(user: str | None = None) -> bool:
	"""Whether ``user`` may act on POS records owned by another cashier."""
	user = user or frappe.session.user
	if user == "Guest":
		return False
	if is_superuser(user):
		return True
	return user_has_pos_permission("recall_other_shift_tabs", user)


def user_has_pos_permission(key: str, user: str | None = None, pos_profile: str | None = None) -> bool:
	"""Whether ``user``'s POS Role grants the permission ``key``."""
	user = user or frappe.session.user
	if user == "Guest":
		return False
	if is_superuser(user):
		return True
	role_name = get_user_pos_role(user, pos_profile)
	return bool(get_role_permissions(role_name).get(key))


def _rows(invoice, field: str) -> list:
	return [row for row in invoice.get(field) or [] if hasattr(row, "get")]


def is_return_invoice(invoice) -> bool:
	"""Whether a cart payload or invoice document posts a return (erpnext-app-qv4d).

	Any truthy ``is_return`` counts, even ``"0"``: the invoice builders read it
	so. So does a negative item quantity or payment amount, whatever the flag
	says: the till sends those only in return mode.
	"""
	if invoice.get("is_return"):
		return True
	return any(flt(row.get("qty")) < 0 for row in _rows(invoice, "items")) or any(
		flt(row.get("amount")) < 0 for row in _rows(invoice, "payments")
	)


def _original_invoice(invoice, return_against: str):
	"""The invoice a return names, loaded only if the caller may read it."""
	from xpos.api.invoices import get_pos_invoice
	from xpos.api.utilities import get_invoice_type

	doctype = invoice.get("doctype") or get_invoice_type()
	# As _validate_return_invoice: a Sales Invoice return may name a POS Invoice sale.
	if doctype == "Sales Invoice" and not frappe.db.exists(doctype, return_against):
		if frappe.db.exists("POS Invoice", return_against):
			doctype = "POS Invoice"
	return get_pos_invoice(doctype, return_against, "read")


def require_return_rights(invoice, user: str | None = None) -> None:
	"""Refuse a return the till would not offer this user (erpnext-app-qv4d).

	``invoice`` is a cart payload or an invoice document; what counts as a
	return is :func:`is_return_invoice`. Negative lines without ``is_return``
	are refused outright. A return needs the POS Profile's
	``allow_return``, the user's ``sale_return`` right for that profile, and the
	invoice it returns (``return_against``) unless the profile has
	``allow_return_without_invoice``. A named original must be one the caller
	may read, sold at the same POS Profile: no return crosses registers. A
	sale returns at once, reading nothing.
	"""
	if not is_return_invoice(invoice):
		return
	if not invoice.get("is_return"):
		# Never posted as a sale, never quietly made a return: the original's checks must run.
		frappe.throw(
			_("This invoice has a negative quantity or payment but is not marked as a return. Use Return."),
			frappe.PermissionError,
		)
	user = user or frappe.session.user
	profile = invoice.get("pos_profile")
	settings = (
		frappe.db.get_value(
			"POS Profile", profile, ["allow_return", "allow_return_without_invoice"], as_dict=True
		)
		if profile
		else None
	) or frappe._dict()
	if not cint(settings.get("allow_return")):
		frappe.throw(_("POS Profile {0} does not allow returns.").format(profile), frappe.PermissionError)
	if not user_has_pos_permission("sale_return", user, profile):
		frappe.throw(
			_("You are not permitted to make returns at POS Profile {0}.").format(profile),
			frappe.PermissionError,
		)
	return_against = invoice.get("return_against")
	if not return_against:
		if not cint(settings.get("allow_return_without_invoice")):
			frappe.throw(
				_("A return at POS Profile {0} must name the original invoice.").format(profile),
				frappe.PermissionError,
			)
		return
	original = _original_invoice(invoice, return_against)
	if original.get("pos_profile") != profile:
		frappe.throw(
			_("Invoice {0} was sold at POS Profile {1}; return it there.").format(
				return_against, original.get("pos_profile")
			),
			frappe.PermissionError,
		)


def can_manage_role_permissions(user: str | None = None) -> bool:
	"""Whether ``user`` may view and edit the POS role permission matrix."""
	return user_has_pos_permission("manage_role_permissions", user)


def require_manage_permissions() -> None:
	if not can_manage_role_permissions():
		frappe.throw(
			_("You are not permitted to manage POS role permissions."),
			frappe.PermissionError,
		)


@frappe.whitelist()
def get_my_pos_permissions(pos_profile: str | None = None) -> dict:
	"""Return POS permission flags for the current logged-in user (browser mode)."""
	user = frappe.session.user
	if user == "Guest":
		return {key: False for key in ALL_PERMISSION_KEYS}

	if is_superuser(user):
		return all_enabled()

	role_name = get_user_pos_role(user, pos_profile)
	return get_role_permissions(role_name)


def get_current_user_permissions() -> dict:
	"""Return the current session user's xPOS role and permission flags."""
	user = frappe.session.user
	if user == "Guest":
		return {}

	role_name = get_user_pos_role(user)

	if is_superuser(user):
		permissions = all_enabled()
	else:
		permissions = get_role_permissions(role_name)

	return {
		"role": role_name,
		"permissions": permissions,
	}


@frappe.whitelist(methods=["GET"])
def get_csrf_token() -> str:
	"""Return the session's CSRF token, so a page loaded from the offline cache can recover.

	GET is not CSRF-checked, which is what lets a page holding a stale token ask for the current one.
	"""
	if frappe.session.user == "Guest":
		frappe.throw(_("Not logged in"), frappe.AuthenticationError)
	return session_csrf_token()


@frappe.whitelist(methods=["GET"])
def get_session_boot() -> dict:
	"""The session's boot and CSRF token, as the /xpos page embeds them (xpos/www/xpos.py).

	A till that started offline runs from the precached app shell with the last boot saved on the
	device, which holds no CSRF token (MuleCity-q8aq). Before its first write after reconnecting it
	asks for both here. GET, so a page without a valid token can ask; a Guest (expired session) is
	refused, and the till then shows its login with the offline queue kept.
	"""
	if frappe.session.user == "Guest":
		frappe.throw(_("Not logged in"), frappe.AuthenticationError)
	return {"boot": session_boot(), "csrf_token": session_csrf_token()}


@frappe.whitelist()
def get_pos_users(
	limit_start: int = 0,
	limit_page_length: int = 100,
):
	"""Return POS-enabled Frappe users for offline authentication sync.

	Returns:
	    list[dict]: One record per user with at minimum
	"""
	limit_start = cint(limit_start)
	limit_page_length = cint(limit_page_length)

	profile_users = frappe.db.sql(
		"""
        SELECT user, pos_profile, pos_role, discount_limit, warehouse, company
        FROM (
            SELECT pu.user, pu.parent AS pos_profile, pu.pos_role, pu.discount_limit,
                   pp.warehouse, pp.company,
                   ROW_NUMBER() OVER (
                       PARTITION BY pu.user ORDER BY pu.parent ASC, pu.idx ASC
                   ) AS rn
            FROM `tabPOS Profile User` pu
            INNER JOIN `tabPOS Profile` pp ON pp.name = pu.parent
            WHERE pp.disabled = 0
        ) ranked
        WHERE rn = 1
        ORDER BY user
        LIMIT %(limit)s OFFSET %(offset)s
        """,
		{"limit": limit_page_length, "offset": limit_start},
		as_dict=True,
	)

	if not profile_users:
		return []

	user_meta = {
		u.name: u
		for u in frappe.get_all(
			"User",
			filters={"name": ["in", [r.user for r in profile_users]]},
			fields=["name", "username", "full_name", "enabled", "modified"],
			ignore_permissions=True,
		)
	}

	results = []
	for pu in profile_users:
		user = user_meta.get(pu.user)
		if not user:
			continue
		role_name = pu.pos_role or DEFAULT_ROLE
		perms = get_role_permissions(role_name)
		discount_limit = (
			flt(pu.discount_limit) if pu.discount_limit not in (None, "") else DEFAULT_DISCOUNT_LIMIT
		)
		row = {
			"name": user.name,
			"username": user.username or user.name,
			"full_name": user.full_name or user.name,
			"enabled": cint(user.enabled),
			"modified": str(user.modified) if user.modified else None,
			"password_hash": "",
			"role": role_name,
			"pos_profile": pu.pos_profile or "",
			"warehouse": pu.warehouse or "",
			"company": pu.company or "",
			"theme": "Default",
			"discount_limit": discount_limit,
			**{key: cint(perms.get(key, False)) for key in ALL_PERMISSION_KEYS},
		}
		results.append(row)

	return results


@frappe.whitelist()
def get_role_permission_matrix() -> dict:
	"""Return the full role/permission matrix for the admin UI.

	Shape::

	    {
	        "roles": [{"name", "role_name"}],
	        "permissions": [{"name", "label", "group"}],
	        "matrix": {role_name: {permission_name: bool}},
	    }
	"""
	require_manage_permissions()
	roles = frappe.get_all(
		"POS Role",
		fields=["name", "role_name"],
		order_by="role_name asc",
		ignore_permissions=True,
	)
	permissions = frappe.get_all(
		"POS Permission",
		fields=["name", "permission_label as label"],
		ignore_permissions=True,
	)
	# Order permissions by the canonical catalog order; tag with group.
	from xpos.install import POS_PERMISSIONS

	group_of = {name: group for name, _label, group in POS_PERMISSIONS}
	order = {name: idx for idx, (name, _l, _g) in enumerate(POS_PERMISSIONS)}
	for perm in permissions:
		perm["group"] = group_of.get(perm.name, "Other")
	permissions.sort(key=lambda p: order.get(p["name"], len(order)))

	matrix: dict[str, dict[str, bool]] = {}
	for role in roles:
		matrix[role.name] = resolve_role_permissions(role.name)

	return {"roles": roles, "permissions": permissions, "matrix": matrix}


@frappe.whitelist()
def set_role_permission(role: str, permission: str, enabled: bool | int | str) -> dict:
	"""Upsert a single POS Role Permission child row and bust the cache."""
	require_manage_permissions()
	if not frappe.db.exists("POS Role", role):
		frappe.throw(_("POS Role {0} not found").format(role))

	enabled = 1 if cint(enabled) else 0
	doc = frappe.get_doc("POS Role", role)

	target = next((row for row in doc.permissions if row.permission == permission), None)
	if target:
		target.enabled = enabled
	else:
		doc.append("permissions", {"permission": permission, "enabled": enabled})

	doc.save(ignore_permissions=True)
	clear_role_permission_cache(role)

	return {"role": role, "permission": permission, "enabled": enabled}
