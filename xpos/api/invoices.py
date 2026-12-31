# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import json
from collections import defaultdict

import frappe
from frappe import _, cstr
from frappe.permissions import has_user_permission
from frappe.utils import cint, flt, getdate, now_datetime, nowdate
from frappe.utils.background_jobs import enqueue

from xpos.api import site_hooks
from xpos.api.auth import is_return_invoice, require_return_rights
from xpos.api.delivery import (
	delivery_item_code,
	note_typed_miles,
	refuse_walk_in_delivery,
	resolve_new_shipping_address,
)
from xpos.api.exchange import get_currency_precision
from xpos.api.items import get_stock_qty, made_to_order_items, selling_price
from xpos.api.profiles import resolve_pos_profile, user_may_use_profile
from xpos.api.tender import build_change_legs, build_tender_legs, invoice_currency_of
from xpos.api.utilities import can_recall_other_shift_tabs, get_invoice_type, is_pos_cashier


def enforce_stock_availability(invoice_doc):
	"""
	Block the sale when it would take stock below zero.
	"""

	from xpos.x_pos.api.invoice_processing.stock import validate_stock_on_invoice
	from xpos.x_pos.api.item_processing.stock import lock_bins_for_update

	if invoice_doc.get("is_return"):
		return

	lock_bins_for_update(
		[
			{"item_code": row.item_code, "warehouse": row.warehouse}
			for row in (invoice_doc.get("items") or []) + (invoice_doc.get("packed_items") or [])
		]
	)
	validate_stock_on_invoice(invoice_doc)


def line_field_precision(fieldname, item_doctype="Sales Invoice Item", currency=None):
	"""Decimals ERPNext keeps on an invoice line's rate-like field.

	ERPNext rounds the line's rate and discount to the field's own precision: a
	Currency field with none set takes the currency's (2 at GSC), and a site may set
	more (Mule City keeps 9 for per-pound feed prices). The cart and this module
	round to the same places, so ERPNext does not round the line again and move it
	off what the cart showed (Beads erpnext-app-ialh: float_precision 3 over a
	2-place rate posted $6.66 off 4 bags as $33.36, not the $33.34 shown).
	"""
	from frappe.model.meta import get_field_precision

	field = frappe.get_meta(item_doctype).get_field(fieldname)
	if not field:
		return cint(frappe.db.get_default("float_precision")) or 3
	return cint(get_field_precision(field, currency=currency or frappe.db.get_default("currency")))


def _item_field_precision(invoice_doc, fieldname):
	"""Decimals ``invoice_doc``'s lines keep for a rate-like field (``line_field_precision``)."""
	return line_field_precision(
		fieldname, invoice_doc.meta.get_field("items").options, currency=invoice_doc.get("currency")
	)


def _resolve_invoice_posting_date(pos, requested_posting_date=None, current_posting_date=None):
	"""Respect the POS Profile posting-date setting while validating client input."""
	if not cint(pos.get("allow_change_posting_date")):
		return nowdate()

	candidate = requested_posting_date or current_posting_date
	if not candidate:
		return nowdate()

	try:
		return str(getdate(candidate))
	except Exception:
		frappe.throw(_("Posting Date must be a valid date"))


def _detect_invoice_doctype(invoice_name: str):
	"""Detect whether an invoice name belongs to Sales Invoice or POS Invoice."""
	if frappe.db.exists("Sales Invoice", invoice_name):
		return "Sales Invoice"
	if frappe.db.exists("POS Invoice", invoice_name):
		return "POS Invoice"
	frappe.throw(_("Invoice {0} not found").format(invoice_name))


INVOICE_DOCTYPES = ("Sales Invoice", "POS Invoice")


def ensure_invoice_doctype(doctype: str) -> None:
	if doctype not in INVOICE_DOCTYPES:
		frappe.throw(_("{0} is not an invoice type.").format(doctype), frappe.PermissionError)


def get_pos_invoice(doctype: str, name: str, ptype: str = "read"):
	"""Load an invoice Frappe grants `ptype` on, or one of the caller's own POS Profile and company that their User Permissions allow."""
	ensure_invoice_doctype(doctype)
	denied = _("You are not permitted to access invoice {0}.").format(name)
	scope = frappe.db.get_value(doctype, name, ["pos_profile", "company"], as_dict=True)
	if not scope:
		frappe.throw(denied, frappe.PermissionError)
	doc = frappe.get_doc(doctype, name)
	if doc.has_permission(ptype):
		return doc
	profile = scope.pos_profile
	if (
		profile
		and user_may_use_profile(profile)
		and frappe.db.get_value("POS Profile", profile, "company") == scope.company
		and has_user_permission(doc)
	):
		return doc
	frappe.throw(denied, frappe.PermissionError)


def _mark_xpos_delivery_charges_managed(invoice_doc):
	"""Keep delivery-charge selection under xpos API control for this request."""
	if getattr(invoice_doc, "flags", None) is None:
		invoice_doc.flags = frappe._dict()
	invoice_doc.flags.xpos_skip_auto_delivery_charges = True


DELIVERY_MILES_SOURCES = ("address", "manual")


def apply_delivery_facts(invoice_doc, data: dict):
	"""Keep a delivery's facts as they were at the till (Mule City, MuleCity-qajl).

	Where it goes (standard ``shipping_address_name``, its display filled by
	ERPNext's own formatter), the day (``pos_delivery_date``) and the one-way
	miles it was priced from (``pos_delivery_miles``, with
	``pos_delivery_miles_source``: "address" when they were the Address's,
	"manual" when the clerk typed them). Prints read these, never today's
	Address. They travel in the sale's data, so an offline sale keeps them.
	A walk-in or customer-less sale carrying a delivery is refused first
	(Bill 2026-10-01 22:52, ``delivery.refuse_walk_in_delivery``).
	A draft that was a delivery and comes back without one (its line was removed)
	is a pickup: it loses its day, miles and address (MuleCity-1qz5). A draft with
	only an address keeps it: ERPNext fills that in from the customer.
	"""
	refuse_walk_in_delivery(data)
	was_delivery = bool(invoice_doc.get("pos_delivery_date")) or flt(invoice_doc.get("pos_delivery_miles")) > 0
	invoice_doc.pos_delivery_date = data.get("pos_delivery_date") or None
	if was_delivery and not data.get("shipping_address_name") and not data.get("pos_delivery_date"):
		invoice_doc.shipping_address_name = None
		invoice_doc.shipping_address = None
	if data.get("shipping_address_name"):
		invoice_doc.shipping_address_name = data["shipping_address_name"]
		from frappe.contacts.doctype.address.address import get_address_display

		invoice_doc.shipping_address = get_address_display(data["shipping_address_name"])
	miles = flt(data.get("pos_delivery_miles"))
	source = data.get("pos_delivery_miles_source")
	invoice_doc.pos_delivery_miles = miles if miles > 0 else None
	invoice_doc.pos_delivery_miles_source = source if miles > 0 and source in DELIVERY_MILES_SOURCES else None


def _apply_invoice_delivery_charge_fields(invoice_doc, data: dict):
	"""Apply the delivery-charge selection supplied by the xpos client."""
	_mark_xpos_delivery_charges_managed(invoice_doc)
	selected_charge = data.get("pos_delivery_charges") or None
	invoice_doc.pos_delivery_charges = selected_charge
	invoice_doc.pos_delivery_charges_rate = (
		flt(data.get("pos_delivery_charges_rate", 0)) if selected_charge else 0
	)


def _apply_invoice_loyalty_fields(invoice_doc, data: dict):
	"""Apply loyalty redemption fields without trusting the client amount."""
	redeem_points = cint(data.get("loyalty_points", 0))
	redeem_loyalty = cint(data.get("redeem_loyalty_points", 0)) and redeem_points > 0
	invoice_doc.redeem_loyalty_points = 1 if redeem_loyalty else 0
	invoice_doc.loyalty_points = redeem_points if redeem_loyalty else 0
	invoice_doc.loyalty_amount = 0


def resolve_return_sales_person(return_against: str | None) -> str | None:
	"""Sales person credited on the invoice being returned, if any."""
	if not return_against:
		return None

	doctype = _detect_invoice_doctype(return_against)
	return frappe.db.get_value(
		"Sales Team",
		{"parent": return_against, "parenttype": doctype},
		"sales_person",
		order_by="idx asc",
	)


def apply_sales_person(doc, sales_person: str | None, pos_profile: str | None = None):
	"""Attribute the whole document to a single sales person."""
	if not doc.meta.get_field("sales_team"):
		return

	doc.set("sales_team", [])
	if not sales_person:
		return

	if pos_profile:
		from xpos.api.customers import get_allowed_sales_persons

		if sales_person not in get_allowed_sales_persons(pos_profile):
			frappe.throw(
				_("Sales Person {0} is not allowed on POS Profile {1}.").format(sales_person, pos_profile)
			)

	if not frappe.db.get_value("Sales Person", sales_person, "enabled"):
		frappe.throw(_("Sales Person {0} is disabled.").format(sales_person))

	doc.append("sales_team", {"sales_person": sales_person, "allocated_percentage": 100})


def _prepare_invoice_totals_for_loyalty_validation(invoice_doc):
	"""Pre-calculate invoice totals before ERPNext validates loyalty redemption."""
	from xpos.x_pos.api.invoice import apply_tax_inclusive, calc_delivery_charges

	calc_delivery_charges(invoice_doc)
	apply_tax_inclusive(invoice_doc)
	invoice_doc.calculate_taxes_and_totals()


def _resolve_loyalty_paid_amount(invoice_doc) -> float:
	"""Let ERPNext derive the redeemable loyalty amount from the selected points."""
	if not (getattr(invoice_doc, "redeem_loyalty_points", 0) and getattr(invoice_doc, "loyalty_points", 0)):
		invoice_doc.loyalty_amount = 0
		return 0

	from erpnext.accounts.doctype.loyalty_program.loyalty_program import (
		validate_loyalty_points,
	)

	invoice_doc.loyalty_amount = 0
	validate_loyalty_points(invoice_doc, cint(invoice_doc.loyalty_points))
	return round(flt(invoice_doc.loyalty_amount or 0), 2)


def _coerce_amount(value) -> float:
	"""Coerce invoice amounts without depending on request-local Frappe state."""
	try:
		return round(float(value or 0), 2)
	except (TypeError, ValueError):
		return 0.0


def _get_unpaid_balance(invoice_doc) -> float:
	"""Return the unpaid balance remaining on an invoice after applied settlements."""
	outstanding_amount = _coerce_amount(getattr(invoice_doc, "outstanding_amount", 0))
	if outstanding_amount > 0:
		return outstanding_amount

	grand_total = abs(
		_coerce_amount(getattr(invoice_doc, "rounded_total", 0) or getattr(invoice_doc, "grand_total", 0))
	)
	settled_amount = abs(_coerce_amount(getattr(invoice_doc, "paid_amount", 0))) + abs(
		_coerce_amount(getattr(invoice_doc, "write_off_amount", 0))
	)
	return max(0.0, round(grand_total - settled_amount, 2))


def _guard_stale_draft(doctype: str, invoice_name: str, client_modified) -> None:
	"""Reject a write that was built on a stale copy of a shared open tab.

	Once a tab can be recalled from another shift, two terminals can hold the same
	draft at once and the second save would silently wipe the first one's lines.
	The client echoes back the ``modified`` timestamp it loaded; if the row has
	moved on since, the write is refused so the cashier can reload and retry.

	No token means no check, which keeps offline replay and every pre-existing
	caller working exactly as before.
	"""
	if not client_modified:
		return

	current_modified = frappe.db.get_value(doctype, invoice_name, "modified")
	if current_modified and str(current_modified) != str(client_modified):
		frappe.throw(
			_("This tab was changed on another terminal. Reload it and try again."),
			frappe.TimestampMismatchError,
		)


REFUND_PAID_OUT = "Paid out"
REFUND_ON_ACCOUNT = "Credit on account"
REFUND_MAIL_CHECK = "Mail a check"
REFUND_METHODS = (REFUND_PAID_OUT, REFUND_ON_ACCOUNT, REFUND_MAIL_CHECK)
REFUND_METHOD_FIELD = "pos_refund_method"


def is_check_mode(mode_of_payment: str | None) -> bool:
	"""A paper check, by the Mode of Payment's name (as the till's tender icons tell)."""
	name = (mode_of_payment or "").lower()
	return "check" in name or "cheque" in name


def apply_refund_method(invoice_doc, data: dict, tender_rows: list[dict]) -> None:
	"""How a return gives the money back (Mule City, Bill 2026-11-12, MuleCity-rj2o).

	- Paid out: cash, card or a check written at the counter. A check needs its number.
	- Credit on account: nothing paid out; the return is a credit note the customer
	  spends later (its outstanding stays negative, the native ERPNext credit).
	- Mail a check: the same credit note, and the accountant is asked to mail the
	  check (a site app may assign the return when it is submitted); the check's
	  Payment Entry is made from the credit note when it is written.
	"""
	method = (data.get("pos_refund_method") or "").strip() or REFUND_PAID_OUT
	if method not in REFUND_METHODS:
		frappe.throw(_("Unknown refund method {0}.").format(method))
	if method == REFUND_PAID_OUT:
		for row in tender_rows:
			if is_check_mode(row.get("mode_of_payment")) and not row.get("reference_no"):
				frappe.throw(_("Write the number of the refund check before saving the return."))
	elif tender_rows:
		frappe.throw(
			_("{0} pays nothing out at the till. Take the payment rows off and try again.").format(_(method))
		)
	if invoice_doc.meta.has_field(REFUND_METHOD_FIELD):
		invoice_doc.set(REFUND_METHOD_FIELD, method)


def _validate_unpaid_balance_permissions(invoice_doc, pos_profile_doc, data: dict):
	"""Enforce POS Profile permissions before submitting an invoice with a balance due."""
	if cint(getattr(invoice_doc, "is_return", 0)):
		return

	outstanding_amount = _get_unpaid_balance(invoice_doc)
	if outstanding_amount <= 0.009:
		return

	allow_credit_sale = cint(pos_profile_doc.get("allow_credit_sale"))
	allow_partial_payment = cint(pos_profile_doc.get("allow_partial_payment"))
	requested_credit_sale = cint(data.get("is_credit_sale"))
	settled_amount = abs(_coerce_amount(getattr(invoice_doc, "paid_amount", 0))) + abs(
		_coerce_amount(getattr(invoice_doc, "write_off_amount", 0))
	)

	if requested_credit_sale or settled_amount <= 0.009:
		if not allow_credit_sale:
			frappe.throw(_("Credit sale is not allowed for POS Profile {0}.").format(pos_profile_doc.name))
		return

	if not (allow_partial_payment or allow_credit_sale):
		frappe.throw(_("Partial payment is not allowed for POS Profile {0}.").format(pos_profile_doc.name))


def _get_default_pos_payment_mode(pos_profile_doc) -> str:
	"""Return the default mode of payment configured on the POS Profile."""
	payments = getattr(pos_profile_doc, "payments", None) or []
	if payments:
		mode_of_payment = getattr(payments[0], "mode_of_payment", None)
		if mode_of_payment:
			return mode_of_payment
	return "Cash"


def _ensure_pos_invoice_payment_row(invoice_doc, pos_profile_doc, require_payment_row: bool):
	"""Seed a zero-amount payment row so ERPNext accepts POS sale submissions."""
	if not require_payment_row:
		return

	existing_payments = None
	if hasattr(invoice_doc, "get"):
		try:
			existing_payments = invoice_doc.get("payments")
		except Exception:
			existing_payments = None

	if existing_payments is None:
		existing_payments = getattr(invoice_doc, "payments", None)

	if existing_payments:
		return

	invoice_doc.append(
		"payments",
		{
			"mode_of_payment": _get_default_pos_payment_mode(pos_profile_doc),
			"amount": 0,
		},
	)


def find_invoice_by_local_id(local_id: str | None, warehouse: str | None = None) -> tuple[str, str] | None:
	"""Return (doctype, name) of an invoice already created for this client local_id.

	The desktop/offline client assigns every cart a stable ``local_id`` and may
	re-push it after a dropped response. Looking it up here makes invoice creation
	idempotent so a retry returns the original invoice instead of creating a second
	real Sales Invoice (double stock depletion + double revenue).
	"""
	if not local_id:
		return None
	for dt in ("Sales Invoice", "POS Invoice"):
		name = frappe.db.get_value(
			dt, {"xpos_local_id": local_id, "set_warehouse": warehouse, "docstatus": 1}, "name"
		)
		if name:
			return dt, name
	return None


def _sales_order_line(row):
	"""The submitted Sales Order Item a cart line bills, or None.

	Read server-side, so the client can't pick the rate: the line must name a
	submitted order's row for the same item.
	"""
	so_detail = row.get("so_detail")
	if not so_detail:
		return None
	fields = [
		"parent",
		"item_code",
		"rate",
		"price_list_rate",
		"discount_percentage",
		"discount_amount",
		"docstatus",
	]
	# A site's order-line fields the order row is the authority for (xpos_order_line_server_fields).
	meta = frappe.get_meta("Sales Order Item")
	fields += [field for field in site_hooks.order_line_server_fields() if meta.has_field(field)]
	line = frappe.db.get_value(
		"Sales Order Item",
		so_detail,
		fields,
		as_dict=True,
	)
	if not line or line.docstatus != 1 or line.item_code != row.get("item_code"):
		return None
	if row.get("sales_order") and row.get("sales_order") != line.parent:
		return None
	return line


def _set_order_advances(invoice_doc) -> None:
	"""A ticket billing a Sales Order uses what was paid on that order (Mule City, MuleCity-fxh).

	A customer may pay for an order when it is placed and pick it up later.
	ERPNext takes a Payment Entry against the order as an advance, but it never
	allocates advances to a POS invoice by itself (``allocate_advances_automatically``
	is skipped for ``is_pos``). So the order's own advances are set here, capped
	at this ticket's total the native way (``set_advances``), and the register
	collects only the rest. A site app may link them to the ticket on submit.
	Unallocated payments that
	aren't for these orders are left alone.
	"""
	company_currency = frappe.get_cached_value("Company", invoice_doc.company, "default_currency")
	if not invoice_doc.get("conversion_rate") and invoice_doc.currency == company_currency:
		invoice_doc.conversion_rate = 1
	invoice_doc.only_include_allocated_payments = 1
	invoice_doc.calculate_taxes_and_totals()
	invoice_doc.set_advances()


ORDER_LINE_FIELDS = ("sales_order", "so_detail", "bom_no")


def _order_line_fields(row):
	"""Carry native source links, plus the site's order-line fields (xpos_order_line_fields);
	the sales document validates the exact BOM."""
	fields = ORDER_LINE_FIELDS + site_hooks.order_line_fields()
	return {field: row.get(field) for field in fields if row.get(field) is not None}


class TicketChangedError(frappe.ValidationError):
	"""The ticket no longer totals what the register showed and charged."""


def check_expected_total(invoice_doc, data: dict) -> None:
	"""Refuse a sale whose ticket totals something other than the register showed.

	Before payment the register prices the cart on the server (``preview_invoice``)
	and charges that total. Server rules can change the ticket in between, e.g. a
	grain depositor's stored grain used by another ticket. Without this check the
	difference would post silently: as change never handed back, a card credit,
	or (with credit sale on) a balance left owing. The customer's payment is
	compared with the total by ERPNext; this compares the total itself, so it
	holds for credit sales too. Nothing posts; the register previews again.
	"""
	expected = data.get("expected_total")
	if expected in (None, "") or cint(invoice_doc.get("is_return")):
		return
	# What the register collected: the total less anything paid on the order before.
	posted = flt(invoice_doc.get("rounded_total") or invoice_doc.get("grand_total")) - flt(
		invoice_doc.get("total_advance")
	)
	precision = get_currency_precision(invoice_currency_of(invoice_doc))
	if flt(posted, precision) != flt(expected, precision):
		currency = invoice_currency_of(invoice_doc)
		frappe.throw(
			_(
				"The ticket changed after it was checked: it now totals {0}, not the {1} shown. "
				"Nothing was saved. Press Pay again to see the new ticket; if a card was "
				"already run for {1}, adjust it."
			).format(
				frappe.utils.fmt_money(posted, currency=currency),
				frappe.utils.fmt_money(flt(expected), currency=currency),
			),
			title=_("Ticket changed"),
			exc=TicketChangedError,
		)


def _capped_lines(invoice_doc) -> list:
	"""The lines a discount cap applies to: free items carry no price."""
	return [row for row in invoice_doc.get("items") if not cint(row.get("is_free_item"))]


def pricing_rule_rates(invoice_doc, pos) -> list[float]:
	"""Each capped line's rate after the site's Pricing Rules, before any counter discount.

	A Pricing Rule's discount (Mule City's custom-mix rates, say) is the price the
	business set, not a discount given at the counter; the cart sends it as a
	plain line discount. So the cap starts from the rate ERPNext's pricing engine
	gives each line, run as the cart runs it (xpos.api.pricing_rules). With the
	profile ignoring Pricing Rules, or if the engine fails, the list rate is used.
	A line billed from a Sales Order starts from the order's own rate: its
	discount was agreed on the order, not given at the counter (MuleCity-jfdy).
	"""
	lines = _capped_lines(invoice_doc)
	rates = _engine_rates(invoice_doc, pos, lines)
	return [flt(row.rate) if row.get("so_detail") else rate for row, rate in zip(lines, rates)]


def _engine_rates(invoice_doc, pos, lines) -> list[float]:
	"""The pricing engine's rate for each line, or its list rate."""
	from erpnext.stock.get_item_details import get_conversion_factor

	from xpos.api.pricing_rules import (
		apply_item_rules,
		build_invoice_context,
		enrich_lines,
		pricing_rules_ignored,
	)

	list_rates = [flt(row.price_list_rate) for row in lines]
	if not lines or pricing_rules_ignored(pos.name):
		return list_rates
	try:
		cart = [
			{
				"item_code": row.item_code,
				"qty": row.qty,
				"uom": row.uom,
				"conversion_factor": get_conversion_factor(row.item_code, row.uom).get("conversion_factor")
				or 1,
				"price_list_rate": row.price_list_rate,
				"rate": row.price_list_rate,
				"warehouse": row.warehouse,
			}
			for row in lines
		]
		enrich_lines(cart)
		ctx = frappe._dict(
			company=invoice_doc.company,
			customer=invoice_doc.customer,
			price_list=invoice_doc.selling_price_list,
			currency=invoice_doc.currency,
			posting_date=invoice_doc.posting_date,
			pos_profile=pos.name,
		)
		priced = apply_item_rules(build_invoice_context(ctx, cart))["priced_rows"]
		return [flt(row.rate) for row in priced]
	except Exception:
		frappe.log_error(title="XPOS: discount cap could not apply pricing rules")
		return list_rates


def check_discount_cap(invoice_doc, max_discount: float, rule_rates: list[float] | None = None) -> None:
	"""Refuse a ticket discounted at the counter by more than the POS Profile allows.

	The cart hides discounts beyond ``max_discount_percentage_allowed``, but only
	a line's discount percentage was checked here: a line discount amount, the
	additional discount or a header discount amount could take off any sum.
	This compares what the ticket charges before tax with its lines at
	``rule_rates`` (each line's rate after Pricing Rules, see
	``pricing_rule_rates``; the price list rate when not given), so line and
	additional discounts count together and a Pricing Rule's own discount does
	not. Callers skip it for a POS Role that may change the price (it could set
	any rate). Free items carry no price and are left out.
	"""
	if max_discount <= 0:
		return
	lines = _capped_lines(invoice_doc)
	if rule_rates is None:
		rule_rates = [flt(row.price_list_rate) for row in lines]
	before = sum(abs(flt(row.qty)) * flt(rate) for row, rate in zip(lines, rule_rates))
	if before <= 0:
		return
	charged = sum(abs(flt(row.qty)) * flt(row.rate) for row in lines)
	if flt(invoice_doc.get("additional_discount_percentage")):
		charged *= 1 - flt(invoice_doc.additional_discount_percentage) / 100
	else:
		charged -= abs(flt(invoice_doc.get("discount_amount")))
	discount = flt((1 - charged / before) * 100, 2)
	if discount > flt(max_discount, 2):
		frappe.throw(
			_("The discounts on this ticket come to {0}% off; at most {1}% is allowed.").format(
				discount, flt(max_discount, 2)
			),
			title=_("Discount too large"),
		)


def check_may_sell(pos_profile: str | None, customer: str | None = None) -> None:
	"""Refuse a caller who may not sell at this register, or to this customer.

	Invoices are inserted with ignore_permissions (the cart sets fields a
	cashier may not set directly), so the right to sell is checked here: create
	permission on the invoice doctype and a seat at the POS Profile. With the
	cart's ``customer``, it must also be one the profile may sell to
	(``require_customer_access``: inside its Customer Groups or one of its
	walk-in accounts, and allowed by the caller's User Permissions;
	MuleCity-py8t.81). Every till sale path passes it: create_invoice (an
	offline replay too: the replay flag is the caller's own argument, and a
	refused replay stays in the till's dead-letter list), save_draft_invoice,
	preview_invoice and card_terminal.save_card_draft. These never make a
	customer, so an unknown name is refused here.
	"""
	frappe.has_permission(get_invoice_type(), "create", throw=True)
	pos = resolve_pos_profile(pos_profile)
	if customer:
		from xpos.api.customers import require_customer_access

		require_customer_access(customer, pos_profile=pos.name)


def normalize_initials(value) -> str:
	"""Cashier initials as stored and compared: trimmed and uppercase ("le " -> "LE")."""
	return cstr(value).strip().upper()


def is_shared_login(pos, user: str) -> bool:
	"""Whether ``user``'s row on the POS Profile is marked ``xpos_shared_login``
	(a register login several cashiers share, MuleCity-1p4i)."""
	return any(
		row.get("user") == user and cint(row.get("xpos_shared_login"))
		for row in pos.get("applicable_for_users") or []
	)


def apply_pos_cashier(invoice_doc, pos, typed, replay: bool = False, payment: bool = False) -> str | None:
	"""Stamp who rang this sale (Mule City, MuleCity-fb00.2, MuleCity-1p4i).

	When the POS Profile's ``xpos_require_cashier_initials`` is on, a sale rung
	on a shared login (its profile row has ``xpos_shared_login``) asks the
	cashier for their initials at Pay (honor system, no PIN); they must match a
	row of the profile's ``xpos_cashiers`` list. Anyone signed in as themselves
	is not asked: the sale records their full name. Returns go through here
	too. With the flag off the field is ignored and nothing is set.

	An offline sale being replayed (``replay``) was paid while the register was
	offline; the customer has gone, so refusing it would lose a paid sale. It is
	saved with whatever was typed and a note for the invoice's timeline is
	returned. Otherwise returns None.

	``payment``: the document is a Payment Entry taken at the till (Receive on
	Account, Settle; ``payments.stamp_till_payment``, MuleCity-b9df). Same rule,
	worded for a payment.
	"""
	if not cint(pos.get("xpos_require_cashier_initials")):
		return None

	user = frappe.session.user
	if not is_shared_login(pos, user):
		invoice_doc.pos_cashier = frappe.utils.get_fullname(user)
		return None

	initials = normalize_initials(typed)
	known = {normalize_initials(row.get("initials")) for row in pos.get("xpos_cashiers") or []}
	if initials and initials in known:
		invoice_doc.pos_cashier = initials
		return None

	if not replay:
		if not initials:
			if payment:
				frappe.throw(_("Enter your cashier initials to take this payment."))
			frappe.throw(_("Enter your cashier initials to complete this sale."))
		frappe.throw(
			_("Cashier initials {0} are not on the cashier list of POS Profile {1}.").format(
				initials, pos.name
			)
		)

	invoice_doc.pos_cashier = initials or None
	if initials:
		return _(
			"Offline sale synced with cashier initials {0}, which are not on the cashier list of POS Profile {1}."
		).format(initials, pos.name)
	return _("Offline sale synced without cashier initials.")


def absorb_replay_rounding(invoice_doc, pos) -> str | None:
	"""Write off the last cent an offline sale or return was paid short of its total.

	The till paid an offline sale at its own total; the invoice is totalled by
	ERPNext on replay. Where the two round a half cent differently the payment is
	a cent short and the sale would post a cent owing (MuleCity-2un7: a return
	refunded $6.40 against an ERPNext total of $6.41, leaving -$0.01). The customer
	has gone and the cash moved as the till said, so the payment stays as paid
	and the cent goes to the POS Profile's write-off account, the way ERPNext
	itself settles a POS shortfall (``write_off_amount``). Only one smallest
	currency unit, only a shortfall in the invoice's own direction (an overpaid
	sale is change, an over-refund is refused by ERPNext), and only with a
	payment. Returns a note for the invoice's timeline, else None.
	"""
	if not cint(invoice_doc.get("is_pos")) or cint(invoice_doc.get("is_consolidated")):
		return None
	currency = invoice_currency_of(invoice_doc)
	precision = get_currency_precision(currency)
	step = 10.0**-precision
	outstanding = flt(invoice_doc.get("outstanding_amount"), precision)
	paid = flt(invoice_doc.get("paid_amount"), precision)
	total = flt(invoice_doc.get("rounded_total") or invoice_doc.get("grand_total"), precision)
	if not paid or not outstanding or abs(outstanding) > step + step / 10:
		return None
	if (outstanding > 0) != (total > 0):
		return None
	account = pos.get("write_off_account") or frappe.get_cached_value(
		"Company", invoice_doc.company, "write_off_account"
	)
	if not account:
		return None

	invoice_doc.write_off_amount = flt(flt(invoice_doc.get("write_off_amount")) + outstanding, precision)
	invoice_doc.write_off_account = account
	invoice_doc.write_off_cost_center = (
		invoice_doc.get("write_off_cost_center")
		or pos.get("write_off_cost_center")
		or frappe.get_cached_value("Company", invoice_doc.company, "cost_center")
	)
	invoice_doc.save(ignore_permissions=True)

	def fmt(amount):
		return frappe.utils.fmt_money(abs(amount), currency=currency)

	return _(
		"Offline {0} synced paid {1} against the invoice total of {2}: the {3} rounding "
		"difference was written off to {4}."
	).format(
		_("return") if cint(invoice_doc.get("is_return")) else _("sale"),
		fmt(paid),
		fmt(total),
		fmt(outstanding),
		account,
	)


def discount_applies_on(data: dict, pos) -> str:
	"""The cart's apply_discount_on, else the POS Profile's (as ERPNext sets it), else Grand Total."""
	return data.get("apply_discount_on") or pos.get("apply_discount_on") or "Grand Total"


def _build_invoice_doc(data: dict, local_id: str | None = None, keep_zero_modes=frozenset()):
	"""Build the unsaved invoice a cart payload becomes: lines, price lock, taxes, payments.

	Shared by ``create_invoice``, ``preview_invoice`` and ``card_terminal.save_card_draft``
	so the preview shows exactly what saving will post. ``keep_zero_modes``: payment
	rows of these modes are kept at 0.00 (a card reader's row, filled in on capture).
	Returns ``(invoice_doc, pos_profile_doc, doctype, is_existing_draft)``.
	"""
	pos_profile = data.get("pos_profile")
	customer = data.get("customer")
	items = data.get("items", [])
	payments = data.get("payments", [])
	pos_opening_shift = data.get("pos_opening_shift")
	is_return = data.get("is_return", 0)
	return_against = data.get("return_against")
	additional_discount_percentage = flt(data.get("additional_discount_percentage", 0))
	discount_amount = flt(data.get("discount_amount", 0))

	if not pos_profile:
		frappe.throw(_("POS Profile is required"))
	if not customer:
		frappe.throw(_("Customer is required"))
	if not items:
		frappe.throw(_("At least one item is required"))

	pos = frappe.get_cached_doc("POS Profile", pos_profile)

	doctype = get_invoice_type()

	debit_to = None
	if hasattr(pos, "debit_to") and pos.get("debit_to"):
		debit_to = pos.debit_to
	if not debit_to:
		debit_to = frappe.db.get_value("Company", pos.company, "default_receivable_account")

	invoice_name = data.get("name")
	is_existing_draft = False

	if invoice_name and frappe.db.exists(doctype, invoice_name):
		invoice_doc = frappe.get_doc(doctype, invoice_name)
		if invoice_doc.docstatus != 0:
			frappe.throw(_("Only draft invoices can be updated and submitted"))

		_guard_stale_draft(doctype, invoice_name, data.get("modified"))

		if invoice_doc.get("pos_awaiting_settlement") and not is_pos_cashier(
			frappe.session.user, pos_profile
		):
			frappe.throw(_("Only a cashier can settle this invoice."), frappe.PermissionError)

		is_existing_draft = True
		invoice_doc.set("items", [])
		invoice_doc.set("payments", [])
		invoice_doc.set("taxes", [])
		if hasattr(invoice_doc, "coupons"):
			invoice_doc.set("coupons", [])
		if hasattr(invoice_doc, "offers"):
			invoice_doc.set("offers", [])
	else:
		invoice_doc = frappe.new_doc(doctype)

	invoice_doc.is_pos = 1
	if local_id:
		invoice_doc.xpos_local_id = local_id
	invoice_doc.pos_profile = pos_profile
	invoice_doc.customer = customer
	invoice_doc.company = pos.company
	invoice_doc.debit_to = debit_to
	if pos.allow_change_posting_date:
		invoice_doc.set_posting_time = 1
		invoice_doc.posting_date = _resolve_invoice_posting_date(
			pos,
			data.get("posting_date"),
			getattr(invoice_doc, "posting_date", None) if is_existing_draft else None,
		)
		invoice_doc.posting_time = now_datetime().strftime("%H:%M:%S")
	else:
		invoice_doc.set_posting_time = 0
		invoice_doc.posting_date = nowdate()
		invoice_doc.posting_time = now_datetime().strftime("%H:%M:%S")

	invoice_doc.set_warehouse = pos.warehouse
	invoice_doc.update_stock = cint(pos.get("update_stock")) or 1
	invoice_doc.currency = (
		data.get("currency")
		or pos.currency
		or frappe.db.get_value("Company", pos.company, "default_currency")
	)
	invoice_doc.selling_price_list = data.get("selling_price_list") or pos.get("selling_price_list")

	if data.get("conversion_rate"):
		invoice_doc.conversion_rate = flt(data["conversion_rate"])
	if data.get("price_list_currency"):
		invoice_doc.price_list_currency = data["price_list_currency"]
	if data.get("plc_conversion_rate"):
		invoice_doc.plc_conversion_rate = flt(data["plc_conversion_rate"])

	invoice_doc.is_return = 1 if is_return else 0
	if is_return:
		invoice_doc.is_return = 1
		if return_against:
			invoice_doc.return_against = return_against
			items = _validate_return_invoice(return_against, customer, items)
		else:
			frappe.throw(_("Return Against invoice is required for returns"))
	else:
		invoice_doc.return_against = None

	if additional_discount_percentage:
		invoice_doc.additional_discount_percentage = additional_discount_percentage
		invoice_doc.apply_discount_on = discount_applies_on(data, pos)
	elif discount_amount:
		invoice_doc.discount_amount = discount_amount
		invoice_doc.apply_discount_on = discount_applies_on(data, pos)

	invoice_doc.pos_notes = data.get("pos_notes", "")
	# Where a quoted delivery goes, its day and miles (xpos.api.delivery, MuleCity-6nb1, qajl).
	apply_delivery_facts(invoice_doc, data)

	sales_person = data.get("sales_person") or None
	if sales_person:
		apply_sales_person(invoice_doc, sales_person, pos_profile)
	else:
		apply_sales_person(invoice_doc, resolve_return_sales_person(invoice_doc.return_against))

	_apply_invoice_loyalty_fields(invoice_doc, data)

	if data.get("write_off_amount"):
		invoice_doc.write_off_amount = flt(data["write_off_amount"])
		invoice_doc.write_off_account = data.get("write_off_account") or pos.get("write_off_account")
		invoice_doc.write_off_cost_center = data.get("write_off_cost_center") or pos.get(
			"write_off_cost_center"
		)

	rate_precision = _item_field_precision(invoice_doc, "rate")
	discount_precision = _item_field_precision(invoice_doc, "discount_amount")

	from xpos.api.auth import user_has_pos_permission

	allow_rate_change = user_has_pos_permission("allow_change_price", pos_profile=pos.name)

	for item_data in items:
		item_rate = flt(item_data.get("rate", 0), rate_precision)
		item_qty = flt(item_data.get("qty", 1), 3)
		is_free_item = cint(item_data.get("is_free_item"))
		# A line billed from a Sales Order keeps the order's price (Mule City,
		# MuleCity-jfdy): the customer was quoted it, and may have prepaid it.
		order_line = None if is_return else _sales_order_line(item_data)
		# A return row names the sold row it refunds (_validate_return_invoice) and
		# takes that row's price; the price list never re-prices a refund.
		source_row = is_return and (item_data.get("sales_invoice_item") or item_data.get("pos_invoice_item"))
		if order_line:
			# Drop the till's own price and discount for this line; the order's
			# rates are set on the row below.
			item_data = {**item_data, "discount_percentage": 0, "discount_amount": 0}

		if not allow_rate_change and not is_free_item and not order_line and not source_row:
			price_list = pos.get("selling_price_list")
			if price_list:
				# The price this customer pays today in this UOM, as ERPNext chooses it.
				price_list_rate = selling_price(
					item_data.get("item_code"),
					price_list,
					uom=item_data.get("uom") or item_data.get("stock_uom"),
					# The factor comes from the Item's UOM conversion, never the client:
					# a Bag sent with factor 1 would lock the pound price.
					customer=invoice_doc.customer,
					transaction_date=invoice_doc.posting_date,
					qty=abs(item_qty),
				)
				if price_list_rate and flt(price_list_rate, rate_precision) != item_rate:
					item_rate = flt(price_list_rate, rate_precision)

		item = invoice_doc.append("items", {})
		item.item_code = item_data.get("item_code")
		item.item_name = item_data.get("item_name")
		item.local_item_name = frappe.db.get_value(
			"Item", item_data.get("item_code"), "local_item_name"
		) or item_data.get("item_name")
		item.qty = item_qty
		item.uom = item_data.get("uom") or item_data.get("stock_uom")
		item.warehouse = item_data.get("warehouse") or pos.warehouse
		item.update(_order_line_fields(item_data))
		# A line's own description, e.g. the delivery quote's "42 mi, band 3 (2,500 lb)".
		if item_data.get("description"):
			item.description = item_data["description"]

		if is_return:
			item.warehouse = item_data.get("warehouse") or item_data.get("source_warehouse") or item.warehouse
			for fieldname in (
				"sales_invoice_item",
				"pos_invoice_item",
				"sales_order",
				"delivery_note",
				"so_detail",
				"dn_detail",
				"expense_account",
				"pos_invoice",
			):
				if item_data.get(fieldname) is not None:
					try:
						setattr(item, fieldname, item_data.get(fieldname))
					except Exception:
						pass

		disc_pct = flt(item_data.get("discount_percentage", 0), 2)
		disc_amt = flt(item_data.get("discount_amount", 0), discount_precision)

		max_discount = flt(pos.get("max_discount_percentage_allowed", 0))
		# An order's own discount was agreed at the desk, not typed at the till.
		if (
			max_discount > 0
			and disc_pct > max_discount
			and not is_free_item
			and not order_line
			and not source_row
		):
			frappe.throw(
				_("Item {0}: Discount {1}% exceeds maximum allowed {2}%").format(
					item_data.get("item_code"), disc_pct, max_discount
				)
			)

		if is_free_item:
			item.is_free_item = 1
			if item_data.get("pricing_rules"):
				item.pricing_rules = item_data["pricing_rules"]

		item.price_list_rate = item_rate
		if disc_pct:
			item.discount_percentage = disc_pct
			item.rate = flt(item_rate * (1.0 - disc_pct / 100.0), rate_precision)
		elif disc_amt:
			item.discount_amount = disc_amt
			item.rate = flt(item_rate - disc_amt, rate_precision)
		else:
			item.rate = item_rate
		if order_line:
			item.price_list_rate = flt(order_line.price_list_rate, rate_precision)
			item.discount_percentage = flt(order_line.discount_percentage)
			item.discount_amount = flt(order_line.discount_amount, discount_precision)
			item.rate = flt(order_line.rate, rate_precision)
			for field in site_hooks.order_line_server_fields():
				if field in order_line:
					setattr(item, field, order_line.get(field))
		if source_row:
			item.price_list_rate = flt(item_data.get("price_list_rate"), rate_precision)
			item.discount_percentage = flt(item_data.get("discount_percentage"))
			item.discount_amount = flt(item_data.get("discount_amount"), discount_precision)
			item.rate = flt(item_data.get("rate"), rate_precision)
			item.is_free_item = cint(item_data.get("is_free_item"))
			if item_data.get("pricing_rules"):
				item.pricing_rules = item_data["pricing_rules"]
		if item_data.get("serial_no"):
			item.serial_no = item_data.get("serial_no")
		if item_data.get("batch_no"):
			item.batch_no = item_data.get("batch_no")
		if item_data.get("item_tax_template"):
			item.item_tax_template = item_data.get("item_tax_template")

		if item_data.get("additional_notes"):
			try:
				item.additional_notes = item_data["additional_notes"]
			except Exception:
				pass
		if item_data.get("delivery_date"):
			try:
				item.delivery_date = item_data["delivery_date"]
			except Exception:
				pass

	# A return refunds what the sale charged; _validate_return_invoice holds it to that.
	if not allow_rate_change and not is_return:
		max_discount = flt(pos.get("max_discount_percentage_allowed", 0))
		if max_discount > 0:
			check_discount_cap(invoice_doc, max_discount, pricing_rule_rates(invoice_doc, pos))

	existing_account_heads = set()
	if pos.taxes_and_charges:
		invoice_doc.taxes_and_charges = pos.taxes_and_charges
		tax_template = frappe.get_doc("Sales Taxes and Charges Template", pos.taxes_and_charges)
		for tax in tax_template.taxes:
			invoice_doc.append(
				"taxes",
				{
					"charge_type": tax.charge_type,
					"account_head": tax.account_head,
					"description": tax.description,
					"rate": tax.rate,
					"cost_center": tax.cost_center,
					"included_in_print_rate": tax.included_in_print_rate,
				},
			)
			existing_account_heads.add(tax.account_head)

	from xpos.x_pos.api.utilities import add_taxes_from_tax_template

	for item_row in invoice_doc.items:
		if getattr(item_row, "item_tax_template", None):
			add_taxes_from_tax_template(
				{"item_tax_template": item_row.item_tax_template},
				invoice_doc,
			)

	# The site's tax rule (xpos_apply_taxes), else ERPNext's party resolution.
	site_hooks.apply_taxes(invoice_doc)
	_apply_invoice_delivery_charge_fields(invoice_doc, data)
	if not is_return and any(row.get("so_detail") for row in invoice_doc.items):
		_set_order_advances(invoice_doc)

	loyalty_paid = 0
	if invoice_doc.redeem_loyalty_points and invoice_doc.loyalty_points:
		_prepare_invoice_totals_for_loyalty_validation(invoice_doc)
		loyalty_paid = _resolve_loyalty_paid_amount(invoice_doc)

	rate_cache: dict = {}
	tender_rows, total_payment = build_tender_legs(payments, invoice_doc, rate_cache, keep_zero_modes)
	for row in tender_rows:
		invoice_doc.append("payments", row)
	if is_return:
		apply_refund_method(invoice_doc, data, tender_rows)

	_ensure_pos_invoice_payment_row(invoice_doc, pos, bool(invoice_doc.is_pos and not invoice_doc.is_return))

	if loyalty_paid and hasattr(invoice_doc, "set_paid_amount"):
		_original_set_paid_amount = invoice_doc.set_paid_amount

		def _set_paid_amount_with_loyalty():
			_original_set_paid_amount()
			invoice_doc.paid_amount = flt(invoice_doc.paid_amount + loyalty_paid, 2)
			invoice_doc.base_paid_amount = flt(
				invoice_doc.base_paid_amount + (loyalty_paid * flt(invoice_doc.conversion_rate or 1)),
				2,
			)

		invoice_doc.set_paid_amount = _set_paid_amount_with_loyalty

	if is_return and doctype == "POS Invoice":
		invoice_doc.validate_change_amount = lambda: None
	else:
		paid_precision = get_currency_precision(invoice_currency_of(invoice_doc))
		invoice_doc.paid_amount = flt(total_payment + loyalty_paid, paid_precision)
		invoice_doc.base_paid_amount = flt(
			invoice_doc.paid_amount * flt(invoice_doc.conversion_rate or 1), paid_precision
		)

	change_legs, change_total = build_change_legs(data.get("pos_change_legs") or [], invoice_doc, rate_cache)
	if change_legs:
		invoice_doc.set("pos_change_legs", [])
		for leg in change_legs:
			invoice_doc.append("pos_change_legs", leg)

	change_amount = change_total if change_legs else flt(data.get("change_amount", 0))
	if change_amount > 0:
		invoice_doc.change_amount = change_amount

	if pos_opening_shift:
		try:
			invoice_doc.pos_opening_shift = pos_opening_shift
		except Exception:
			pass

	pos_coupons_data = data.get("coupons_detail") or []
	for coupon_row in pos_coupons_data:
		try:
			invoice_doc.append(
				"coupons",
				{
					"coupon": coupon_row.get("coupon"),
					"coupon_code": coupon_row.get("coupon_code"),
					"type": coupon_row.get("type"),
					"pos_offer": coupon_row.get("pos_offer"),
					"applied": cint(coupon_row.get("applied", 1)),
					"customer": coupon_row.get("customer") or customer,
				},
			)
		except Exception:
			pass

	pos_offers_data = data.get("offers_detail") or []
	for offer_row in pos_offers_data:
		try:
			invoice_doc.append(
				"offers",
				{
					"offer_name": offer_row.get("offer_name"),
					"offer": offer_row.get("offer"),
					"apply_on": offer_row.get("apply_on"),
					"offer_applied": cint(offer_row.get("offer_applied", 1)),
					"coupon_based": cint(offer_row.get("coupon_based", 0)),
					"coupon": offer_row.get("coupon"),
				},
			)
		except Exception:
			pass

	try:
		enforce_return_validity = cint(pos.get("enable_return_validity"))
		if enforce_return_validity and not is_return:
			return_days = cint(pos.get("return_validity_days")) or 0
			if return_days > 0:
				from datetime import timedelta

				invoice_doc.return_valid_upto = getdate(nowdate()) + timedelta(days=return_days)
	except Exception:
		pass

	return invoice_doc, pos, doctype, is_existing_draft


@frappe.whitelist()
def create_invoice(data: str | dict, local_id: str | None = None):
	"""Create a POS Sales Invoice from cart data.

	Args:
	    data: JSON string (or dict) containing the cart payload.
	    local_id: Stable client-side id used to deduplicate sync retries so the
	        same cart is never committed twice (exactly-once invoice creation).
	"""
	data = json.loads(data) if isinstance(data, str) else data

	# Only the offline queue passes ``local_id`` as its own argument (the browser
	# queue's sync and retry, the desktop sync engine): it is replaying a sale
	# already paid at the till. Pay online sends the id inside ``data`` only.
	# Keep this before the fallback below; apply_pos_cashier relies on it.
	replaying_offline_sale = bool(local_id)
	local_id = local_id or data.get("local_id")

	warehouse = data.get("warehouse")
	if not warehouse and data.get("pos_profile"):
		warehouse = frappe.get_cached_doc("POS Profile", data["pos_profile"]).warehouse
	# A replay of a sale that is already posted answers "duplicate" first, so an
	# offline retry never dead-letters a committed sale.
	existing = find_invoice_by_local_id(local_id, warehouse)
	if existing:
		dt, name = existing
		doc = frappe.get_doc(dt, name)
		# Only someone who may read the sale learns about it.
		doc.check_permission("read")
		return {**_build_invoice_response(doc), "duplicate": True}

	check_may_sell(data.get("pos_profile"), data.get("customer"))
	# Offline replays too: local_id is the caller's to send.
	require_return_rights(data)
	# An address typed at the till while offline is made before the sale ships there.
	resolve_new_shipping_address(data)

	invoice_doc, pos, doctype, is_existing_draft = _build_invoice_doc(data, local_id)
	# Checked here, not in _build_invoice_doc: preview_invoice shares the builder
	# and runs before the cashier reaches Pay.
	cashier_note = apply_pos_cashier(invoice_doc, pos, data.get("pos_cashier"), replay=replaying_offline_sale)
	submit_in_background = cint(data.get("submit_in_background", 0))

	try:
		if is_existing_draft:
			invoice_doc.save(ignore_permissions=True)
		else:
			invoice_doc.insert(ignore_permissions=True)
	except (frappe.exceptions.UniqueValidationError, frappe.QueryDeadlockError):
		# Concurrent attempts may contend on the naming series before reaching the unique ID.
		frappe.db.rollback()
		existing = find_invoice_by_local_id(local_id, warehouse)
		if existing:
			dt, name = existing
			return {**_build_invoice_response(frappe.get_doc(dt, name)), "duplicate": True}
		raise

	rounding_note = absorb_replay_rounding(invoice_doc, pos) if replaying_offline_sale else None

	if cashier_note:
		invoice_doc.add_comment("Comment", cashier_note)
	if rounding_note:
		invoice_doc.add_comment("Comment", rounding_note)
	note_typed_miles(invoice_doc, data)

	enforce_stock_availability(invoice_doc)

	check_expected_total(invoice_doc, data)
	_validate_unpaid_balance_permissions(invoice_doc, pos, data)

	from xpos.x_pos.integrations import fbr

	client_fbr_number = cstr(data.get("fbr_invoice_number") or "").strip()
	if client_fbr_number:
		fbr.apply_fiscal_number(invoice_doc, client_fbr_number)
		invoice_doc.save(ignore_permissions=True)
	else:
		outcome = fbr.prepare_fiscalization(invoice_doc)
		if outcome.status == "local_required":
			return {
				"status": "fbr_local_required",
				"name": invoice_doc.name,
				"doctype": doctype,
				"fbr_payload": outcome.payload,
				"fbr_local_service_url": outcome.local_service_url,
				"grand_total": invoice_doc.grand_total,
				"customer": invoice_doc.customer,
				"customer_name": invoice_doc.customer_name,
			}
		if outcome.status == "cloud":
			fbr.apply_fiscal_number(invoice_doc, outcome.fbr_invoice_number, outcome.posted_on)
			invoice_doc.save(ignore_permissions=True)

	if submit_in_background:
		enqueue(
			_submit_invoice_job,
			queue="short",
			timeout=300,
			invoice_name=invoice_doc.name,
			doctype=doctype,
		)
		return {
			"name": invoice_doc.name,
			"status": "Queued",
			"grand_total": invoice_doc.grand_total,
			"customer": invoice_doc.customer,
			"customer_name": invoice_doc.customer_name,
		}

	invoice_doc.submit()

	return _build_invoice_response(invoice_doc)


@frappe.whitelist(methods=["POST"])
def preview_invoice(data: str | dict):
	"""The lines and totals saving this cart would post, without saving anything.

	Server rules can change a cart after the register priced it (a site's
	save-time hook may move a line onto a $0 line, or retax it). The register
	shows and charges this preview instead of its own sum, so a card is never
	overcharged. The doc is built by the same code as ``create_invoice``; the
	preview (``site_hooks.preview_cart``: the site's ``xpos_preview_cart``, else
	XPOS's own) runs the save-time rules and rolls them back.
	"""
	data = dict(json.loads(data) if isinstance(data, str) else data)
	# Only someone who may sell at this register, to this customer, may price a sale here.
	check_may_sell(data.get("pos_profile"), data.get("customer"))
	# A saved draft is previewed as itself (its header kept); nothing is written,
	# no local id is claimed and no tender is recorded.
	for key in ("local_id", "payments", "pos_change_legs", "change_amount"):
		data.pop(key, None)
	invoice_doc = _build_invoice_doc(data)[0]
	return site_hooks.preview_cart(invoice_doc)


def _submit_invoice_job(invoice_name: str, doctype: str = "Sales Invoice"):
	"""Background job to submit an invoice."""
	user = frappe.session.user
	try:
		doc = frappe.get_doc(doctype, invoice_name)
		enforce_stock_availability(doc)
		doc.submit()
		frappe.db.commit()
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error(f"Failed to submit {doctype} {invoice_name}: {e}", "X POS Invoice Submission")
		frappe.publish_realtime(
			"pos_invoice_submit_error",
			{"invoice": invoice_name, "error": str(e)},
			user=user,
		)


@frappe.whitelist()
def finalize_fiscal_invoice(name: str, fbr_invoice_number: str, doctype: str | None = None):
	"""Stamp a locally-obtained FBR number on a pending draft and submit it.

	Completes the offline-fiscalization handshake started by ``create_invoice`` when
	it returned ``fbr_local_required``: the client fetched the number from the local
	fiscalization service and passes it here to finalize the sale.
	"""
	from xpos.x_pos.integrations import fbr

	doctype = doctype or get_invoice_type()
	fbr_invoice_number = cstr(fbr_invoice_number or "").strip()
	if not fbr_invoice_number:
		frappe.throw(_("FBR invoice number is required to finalize this invoice."))

	invoice_doc = frappe.get_doc(doctype, name)
	if invoice_doc.docstatus != 0:
		return _build_invoice_response(invoice_doc)

	if invoice_doc.get("pos_profile") and not is_pos_cashier(frappe.session.user, invoice_doc.pos_profile):
		frappe.throw(_("Only a cashier can finalize this invoice."), frappe.PermissionError)
	require_return_rights(invoice_doc)

	fbr.apply_fiscal_number(invoice_doc, fbr_invoice_number)
	invoice_doc.save(ignore_permissions=True)
	enforce_stock_availability(invoice_doc)
	invoice_doc.submit()
	return _build_invoice_response(invoice_doc)


@frappe.whitelist()
def discard_draft_invoice(name: str, doctype: str | None = None) -> dict:
	"""Delete a draft invoice left pending when fiscalization could not complete.

	Used when both the FBR cloud and the local service are unreachable, so the sale
	could not be finalized and the draft should not linger.
	"""
	doctype = doctype or get_invoice_type()
	ensure_invoice_doctype(doctype)
	if not frappe.db.exists(doctype, name):
		return {"deleted": False}

	invoice_doc = get_pos_invoice(doctype, name, "delete")
	if invoice_doc.docstatus != 0:
		frappe.throw(_("Only a draft invoice can be discarded."))
	if invoice_doc.get("pos_profile") and not is_pos_cashier(frappe.session.user, invoice_doc.pos_profile):
		frappe.throw(_("Only a cashier can discard this invoice."), frappe.PermissionError)

	frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
	return {"deleted": True}


@frappe.whitelist()
def save_draft_invoice(data: str | dict):
	"""Save invoice as draft without submitting.

	If data contains a ``name`` field that matches an existing draft invoice,
	that draft is updated in place rather than creating a new document.
	"""
	data = json.loads(data) if isinstance(data, str) else data
	check_may_sell(data.get("pos_profile"), data.get("customer"))
	# A held draft is always a sale (is_return is not saved here): a return is
	# finished or cleared, never held with negative lines (erpnext-app-qv4d).
	if is_return_invoice(data):
		frappe.throw(_("A return cannot be held as a draft. Finish it or clear it."))

	pos_profile = data.get("pos_profile")
	customer = data.get("customer")
	items = data.get("items", [])
	pos_opening_shift = data.get("pos_opening_shift")
	invoice_name = data.get("name")

	if not pos_profile or not customer or not items:
		frappe.throw(_("POS Profile, Customer, and Items are required"))

	pos = frappe.get_cached_doc("POS Profile", pos_profile)

	doctype = get_invoice_type()

	debit_to = None
	if hasattr(pos, "debit_to") and pos.get("debit_to"):
		debit_to = pos.debit_to
	if not debit_to:
		debit_to = frappe.db.get_value("Company", pos.company, "default_receivable_account")

	is_update = False
	if invoice_name and frappe.db.exists(doctype, invoice_name):
		invoice_doc = frappe.get_doc(doctype, invoice_name)
		if invoice_doc.docstatus != 0:
			frappe.throw(_("Invoice {0} is not a draft and cannot be updated").format(invoice_name))
		_guard_stale_draft(doctype, invoice_name, data.get("modified"))
		is_update = True
		invoice_doc.set("items", [])
		invoice_doc.set("taxes", [])
	else:
		invoice_doc = frappe.new_doc(doctype)

	invoice_doc.is_pos = 1
	invoice_doc.pos_profile = pos_profile
	invoice_doc.customer = customer
	invoice_doc.company = pos.company
	invoice_doc.debit_to = debit_to
	if pos.allow_change_posting_date:
		invoice_doc.set_posting_time = 1
		invoice_doc.posting_date = _resolve_invoice_posting_date(
			pos,
			data.get("posting_date"),
			getattr(invoice_doc, "posting_date", None) if is_update else None,
		)
		invoice_doc.posting_time = now_datetime().strftime("%H:%M:%S")
	else:
		invoice_doc.set_posting_time = 0
		invoice_doc.posting_date = nowdate()
		invoice_doc.posting_time = now_datetime().strftime("%H:%M:%S")
	invoice_doc.set_warehouse = pos.warehouse
	invoice_doc.update_stock = cint(pos.get("update_stock")) or 1
	invoice_doc.currency = (
		data.get("currency")
		or pos.currency
		or frappe.db.get_value("Company", pos.company, "default_currency")
	)
	invoice_doc.selling_price_list = data.get("selling_price_list") or pos.get("selling_price_list")

	if data.get("additional_discount_percentage"):
		invoice_doc.additional_discount_percentage = flt(data["additional_discount_percentage"])
		invoice_doc.apply_discount_on = discount_applies_on(data, pos)
	elif data.get("discount_amount"):
		invoice_doc.discount_amount = flt(data["discount_amount"])
		invoice_doc.apply_discount_on = discount_applies_on(data, pos)

	try:
		invoice_doc.pos_notes = data.get("pos_notes") or ""
	except Exception:
		pass

	apply_sales_person(invoice_doc, data.get("sales_person") or None, pos_profile)
	resolve_new_shipping_address(data)
	apply_delivery_facts(invoice_doc, data)

	rate_precision = _item_field_precision(invoice_doc, "rate")
	discount_precision = _item_field_precision(invoice_doc, "discount_amount")

	for item_data in items:
		item_rate = flt(item_data.get("rate", 0), rate_precision)
		disc_pct = flt(item_data.get("discount_percentage", 0), 2)
		disc_amt = flt(item_data.get("discount_amount", 0), discount_precision)

		item = invoice_doc.append("items", {})
		item.item_code = item_data.get("item_code")
		item.item_name = item_data.get("item_name")
		item.qty = flt(item_data.get("qty", 1))
		item.uom = item_data.get("uom") or item_data.get("stock_uom")
		item.warehouse = item_data.get("warehouse") or pos.warehouse
		item.update(_order_line_fields(item_data))
		if item_data.get("description"):
			item.description = item_data["description"]

		if cint(item_data.get("is_free_item")):
			item.is_free_item = 1
			if item_data.get("pricing_rules"):
				item.pricing_rules = item_data["pricing_rules"]

		item.price_list_rate = item_rate
		if disc_pct:
			item.discount_percentage = disc_pct
			item.rate = flt(item_rate * (1.0 - disc_pct / 100.0), rate_precision)
		elif disc_amt:
			item.discount_amount = disc_amt
			item.rate = flt(item_rate - disc_amt, rate_precision)
		else:
			item.rate = item_rate

		if item_data.get("serial_no"):
			item.serial_no = item_data["serial_no"]
		if item_data.get("batch_no"):
			item.batch_no = item_data["batch_no"]

	if pos.taxes_and_charges:
		invoice_doc.taxes_and_charges = pos.taxes_and_charges

	site_hooks.apply_taxes(invoice_doc)
	payments = data.get("payments", [])
	if payments:
		invoice_doc.set("payments", [])
		tender_rows, _total = build_tender_legs(payments, invoice_doc)
		for row in tender_rows:
			invoice_doc.append("payments", row)

	_ensure_pos_invoice_payment_row(invoice_doc, pos, doctype == "POS Invoice")

	if pos_opening_shift:
		try:
			invoice_doc.pos_opening_shift = pos_opening_shift
		except Exception:
			pass

	if data.get("pos_awaiting_settlement") and frappe.db.has_column(doctype, "pos_awaiting_settlement"):
		invoice_doc.pos_awaiting_settlement = 1

	_apply_invoice_delivery_charge_fields(invoice_doc, data)

	if is_update:
		invoice_doc.save(ignore_permissions=True)
	else:
		invoice_doc.insert(ignore_permissions=True)
	# A parked sale priced from typed miles is flagged now: the tab keeps the
	# Comment when it is reopened and paid (MuleCity-6nb1).
	note_typed_miles(invoice_doc, data)

	return {
		"name": invoice_doc.name,
		"grand_total": invoice_doc.grand_total,
		"customer": invoice_doc.customer,
		"customer_name": invoice_doc.customer_name,
	}


@frappe.whitelist()
def get_draft_invoices(pos_opening_shift: str, scope: str = "shift"):
	"""Get draft invoices (open tabs) for the current shift, or for the whole profile."""
	doctype = get_invoice_type()
	filters = {"docstatus": 0, "is_pos": 1}
	fields = [
		"name",
		"customer",
		"customer_name",
		"posting_date",
		"grand_total",
		"total_qty",
		"currency",
		"creation",
		"modified",
	]
	limit = 50

	if scope == "profile":
		pos_profile = frappe.db.get_value("POS Opening Shift", pos_opening_shift, "pos_profile")
		if not pos_profile:
			frappe.throw(_("A POS Profile is required to list open tabs across shifts."))

		if not can_recall_other_shift_tabs(pos_profile):
			frappe.throw(
				_("You are not permitted to recall open tabs from other shifts."),
				frappe.PermissionError,
			)

		filters["pos_profile"] = pos_profile
		filters["is_return"] = 0
		fields += ["pos_opening_shift", "owner", "paid_amount"]
		if frappe.db.has_column(doctype, "pos_awaiting_settlement"):
			fields.append("pos_awaiting_settlement")
		limit = 200
	elif pos_opening_shift:
		filters["pos_opening_shift"] = pos_opening_shift

	invoices = frappe.get_list(
		doctype,
		filters=filters,
		fields=fields,
		limit_page_length=limit,
		order_by="modified desc",
	)

	return invoices


@frappe.whitelist()
def get_unsettled_invoices(pos_profile: str | None = None):
	"""Get draft invoices awaiting cashier settlement for a POS profile.

	These are unsubmitted invoices created by a terminal in cashier-settlement
	mode (``pos_awaiting_settlement = 1``). They are listed on the Cashier screen
	regardless of which terminal, operator or shift created them. Once settled
	(submitted), they drop out of this list via the ``docstatus = 0`` filter.
	"""
	doctype = get_invoice_type()

	if not frappe.db.has_column(doctype, "pos_awaiting_settlement"):
		return []

	if not is_pos_cashier(frappe.session.user, pos_profile):
		frappe.throw(_("You are not permitted to settle invoices."), frappe.PermissionError)

	filters = {"docstatus": 0, "is_pos": 1, "pos_awaiting_settlement": 1}
	if pos_profile:
		filters["pos_profile"] = pos_profile

	return frappe.get_list(
		doctype,
		filters=filters,
		fields=[
			"name",
			"customer",
			"customer_name",
			"posting_date",
			"posting_time",
			"grand_total",
			"total_qty",
			"currency",
			"creation",
			"modified",
		],
		limit_page_length=0,
		order_by="modified desc",
	)


@frappe.whitelist()
def get_past_orders(
	pos_profile: str = "",
	from_date: str = "",
	to_date: str = "",
	search_term: str = "",
	page: int = 0,
	limit: int = 20,
	filters: str | None = None,
	order_by: str = "posting_date desc, posting_time desc",
):
	"""Get past submitted invoices with advanced filtering and pagination.

	Args:
	        pos_profile: POS Profile name
	        from_date: Start date for filter
	        to_date: End date for filter
	        search_term: Search in invoice name, customer name, customer
	        page: Page number (0-indexed)
	        limit: Number of records per page
	        filters: JSON array of filter conditions like Frappe's query builder
	                Format: [["fieldname", "operator", "value"], ...]
	                Operators: =, !=, >, <, >=, <=, like, not like, in, not in, between, is, is not
	        order_by: Order by clause (default: posting_date desc, posting_time desc)

	Returns:
	        dict with 'data' (list of orders) and 'total' (total count)
	"""
	conditions = "si.docstatus = 1 AND si.is_pos = 1"
	values = {"offset": cint(page) * cint(limit), "limit": cint(limit)}

	if pos_profile:
		conditions += " AND si.pos_profile = %(pos_profile)s"
		values["pos_profile"] = pos_profile

	if from_date:
		conditions += " AND si.posting_date >= %(from_date)s"
		values["from_date"] = getdate(from_date)

	if to_date:
		conditions += " AND si.posting_date <= %(to_date)s"
		values["to_date"] = getdate(to_date)

	if search_term:
		search_term = search_term.strip()
		conditions += """ AND (
			si.name LIKE %(search)s
			OR si.customer_name LIKE %(search)s
			OR si.customer LIKE %(search)s
		)"""
		values["search"] = f"%{search_term}%"

	if filters:
		if isinstance(filters, str):
			filters = json.loads(filters)

		valid_fields = {
			"status",
			"customer",
			"customer_name",
			"is_return",
			"return_against",
			"grand_total",
			"net_total",
			"paid_amount",
			"outstanding_amount",
			"posting_date",
			"posting_time",
			"currency",
			"owner",
			"modified_by",
		}

		for idx, f in enumerate(filters):
			if len(f) < 3:
				continue

			fieldname, operator, value = f[0], f[1].lower(), f[2]

			if fieldname not in valid_fields:
				continue

			param_name = f"filter_{idx}"
			operator = operator.strip()

			if operator == "=":
				conditions += f" AND si.{fieldname} = %({param_name})s"
				values[param_name] = value
			elif operator == "!=":
				conditions += f" AND si.{fieldname} != %({param_name})s"
				values[param_name] = value
			elif operator == ">":
				conditions += f" AND si.{fieldname} > %({param_name})s"
				values[param_name] = value
			elif operator == "<":
				conditions += f" AND si.{fieldname} < %({param_name})s"
				values[param_name] = value
			elif operator == ">=":
				conditions += f" AND si.{fieldname} >= %({param_name})s"
				values[param_name] = value
			elif operator == "<=":
				conditions += f" AND si.{fieldname} <= %({param_name})s"
				values[param_name] = value
			elif operator == "like":
				conditions += f" AND si.{fieldname} LIKE %({param_name})s"
				values[param_name] = f"%{value}%"
			elif operator == "not like":
				conditions += f" AND si.{fieldname} NOT LIKE %({param_name})s"
				values[param_name] = f"%{value}%"
			elif operator == "in":
				if isinstance(value, list) and value:
					placeholders = ", ".join([f"%({param_name}_{i})s" for i in range(len(value))])
					conditions += f" AND si.{fieldname} IN ({placeholders})"
					for i, v in enumerate(value):
						values[f"{param_name}_{i}"] = v
			elif operator == "not in":
				if isinstance(value, list) and value:
					placeholders = ", ".join([f"%({param_name}_{i})s" for i in range(len(value))])
					conditions += f" AND si.{fieldname} NOT IN ({placeholders})"
					for i, v in enumerate(value):
						values[f"{param_name}_{i}"] = v
			elif operator == "between":
				if isinstance(value, list) and len(value) == 2:
					conditions += f" AND si.{fieldname} BETWEEN %({param_name}_0)s AND %({param_name}_1)s"
					values[f"{param_name}_0"] = value[0]
					values[f"{param_name}_1"] = value[1]
			elif operator in ("is", "is not"):
				if value is None or str(value).lower() in (
					"null",
					"none",
					"set",
					"not set",
				):
					null_check = (
						"IS NULL"
						if operator == "is" or str(value).lower() in ("null", "none", "not set")
						else "IS NOT NULL"
					)
					if str(value).lower() == "set":
						null_check = "IS NOT NULL"
					elif str(value).lower() == "not set":
						null_check = "IS NULL"
					conditions += f" AND si.{fieldname} {null_check}"

	allowed_order_fields = {
		"posting_date",
		"posting_time",
		"grand_total",
		"name",
		"customer_name",
		"status",
		"modified",
	}
	order_parts = []
	for part in order_by.split(","):
		part = part.strip()
		if not part:
			continue
		tokens = part.split()
		field = tokens[0].lower()
		direction = tokens[1].upper() if len(tokens) > 1 else "DESC"
		if field in allowed_order_fields and direction in ("ASC", "DESC"):
			order_parts.append(f"si.{field} {direction}")

	order_clause = ", ".join(order_parts) if order_parts else "si.posting_date DESC, si.posting_time DESC"

	doctype = get_invoice_type()
	table = f"`tab{doctype}`"

	total = frappe.db.sql(
		f"""SELECT COUNT(*) FROM {table} si WHERE """ + conditions,
		values,
		as_list=True,
	)[0][0]

	orders = frappe.db.sql(
		f"""SELECT
			si.name,
			si.customer,
			si.customer_name,
			si.posting_date,
			si.posting_time,
			si.grand_total,
			si.net_total,
			si.total_taxes_and_charges,
			si.paid_amount,
			si.currency,
			si.status,
			si.is_return,
			si.return_against,
			si.owner,
			si.modified
		FROM {table} si
		WHERE """
		+ conditions
		+ """
		ORDER BY """
		+ order_clause
		+ """
		LIMIT %(offset)s, %(limit)s
		""",
		values,
		as_dict=True,
	)

	return {"data": orders, "total": total}


@frappe.whitelist()
def get_invoices(
	pos_opening_shift: str | None = None,
	is_return: int | None = None,
	limit: int = 50,
	pos_profile: str = "",
):
	"""Return POS invoices filtered by opening shift and optional return flag."""
	doctype = get_invoice_type()
	filters = {"docstatus": 1, "is_pos": 1}
	if pos_opening_shift:
		filters["pos_opening_shift"] = pos_opening_shift
	if is_return is not None:
		filters["is_return"] = cint(is_return)

	return frappe.get_all(
		doctype,
		filters=filters,
		fields=[
			"name",
			"customer",
			"customer_name",
			"posting_date",
			"posting_time",
			"grand_total",
			"net_total",
			"paid_amount",
			"status",
			"is_return",
			"return_against",
		],
		order_by="posting_date desc, posting_time desc, modified desc",
		limit_page_length=cint(limit) if limit else 50,
	)


def _stock_kinds(item_codes: list, pos_profile: str | None):
	"""``kind(item_code)`` -> ``{is_stock_item, is_made_to_order}``, as the item list gives them.

	A saved sale put back in the cart needs them on each line, so Pay's stock
	check skips a service line (a delivery charge) and a made-to-order one as on
	a fresh cart (MuleCity-b1xl, Bill 2026-11-17: "it seems to be expecting an
	inventory of deliveries").
	"""
	codes = sorted({code for code in item_codes if code})
	stock_items = (
		set(frappe.get_all("Item", filters={"name": ["in", codes], "is_stock_item": 1}, pluck="name"))
		if codes
		else set()
	)
	made_to_order = made_to_order_items(pos_profile)
	return lambda code: {
		"is_stock_item": int(code in stock_items),
		"is_made_to_order": int(code in made_to_order),
	}


@frappe.whitelist()
def get_invoice_details(invoice_name: str, doctype: str = ""):
	"""Get full invoice details including items and payments."""
	if not doctype:
		doctype = _detect_invoice_doctype(invoice_name)
	doc = get_pos_invoice(doctype, invoice_name)
	stock_kind = _stock_kinds([i.item_code for i in doc.items], doc.get("pos_profile"))

	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"posting_date": str(doc.posting_date),
		"posting_time": str(doc.posting_time),
		"modified": str(doc.modified),
		"pos_opening_shift": getattr(doc, "pos_opening_shift", None),
		"grand_total": doc.grand_total,
		"net_total": doc.net_total,
		"total_taxes_and_charges": doc.total_taxes_and_charges,
		"paid_amount": doc.paid_amount,
		"change_amount": doc.change_amount,
		"outstanding_amount": getattr(doc, "outstanding_amount", 0),
		"currency": doc.currency,
		"status": doc.status,
		"is_return": doc.is_return,
		"return_against": getattr(doc, "return_against", None),
		"discount_amount": getattr(doc, "discount_amount", 0),
		"additional_discount_percentage": getattr(doc, "additional_discount_percentage", 0),
		"base_discount_amount": getattr(doc, "base_discount_amount", 0),
		"total_qty": getattr(doc, "total_qty", 0),
		"total": getattr(doc, "total", 0),
		"sales_partner": getattr(doc, "sales_partner", None),
		"sales_person": doc.sales_team[0].sales_person if doc.get("sales_team") else None,
		"commission_rate": getattr(doc, "commission_rate", 0),
		"total_commission": getattr(doc, "total_commission", 0),
		"loyalty_program": getattr(doc, "loyalty_program", None),
		"loyalty_points": getattr(doc, "loyalty_points", 0),
		"loyalty_amount": getattr(doc, "loyalty_amount", 0),
		"redeem_loyalty_points": getattr(doc, "redeem_loyalty_points", 0),
		"loyalty_redemption_account": getattr(doc, "loyalty_redemption_account", None),
		"owner": doc.owner,
		"pos_profile": getattr(doc, "pos_profile", None),
		"coupon_code": getattr(doc, "coupon_code", None),
		"remarks": getattr(doc, "remarks", None),
		"pos_delivery_charges": getattr(doc, "pos_delivery_charges", None),
		"pos_delivery_charges_rate": getattr(doc, "pos_delivery_charges_rate", 0),
		"pos_delivery_charges_label": (
			frappe.get_cached_value("Delivery Charges", doc.pos_delivery_charges, "label")
			if getattr(doc, "pos_delivery_charges", None)
			else None
		),
		"items": [
			{
				**_order_line_fields(i),
				"conversion_factor": i.conversion_factor,
				"warehouse": i.warehouse,
				"item_code": i.item_code,
				"item_name": i.item_name,
				"qty": i.qty,
				"rate": i.rate,
				"price_list_rate": i.price_list_rate,
				"amount": i.amount,
				"uom": i.uom,
				"discount_percentage": i.discount_percentage,
				"discount_amount": i.discount_amount,
				"is_free_item": getattr(i, "is_free_item", 0),
				"pricing_rules": getattr(i, "pricing_rules", None),
				"serial_no": getattr(i, "serial_no", None),
				"batch_no": getattr(i, "batch_no", None),
				"description": i.description,
				**stock_kind(i.item_code),
			}
			for i in doc.items
		],
		# A parked delivery keeps where it goes, its day and its miles (MuleCity-6nb1, qajl).
		# Its line's item: with that line gone, the sale is no longer a delivery (MuleCity-1qz5).
		"delivery_item_code": delivery_item_code(),
		"shipping_address_name": doc.get("shipping_address_name"),
		"pos_delivery_date": str(doc.get("pos_delivery_date") or "") or None,
		"pos_delivery_miles": doc.get("pos_delivery_miles"),
		"pos_delivery_miles_source": doc.get("pos_delivery_miles_source"),
		"payments": [
			{
				"mode_of_payment": p.mode_of_payment,
				"amount": p.amount,
			}
			for p in doc.payments
		],
		"taxes": [
			{
				"description": t.description,
				"rate": t.rate,
				"tax_amount": t.tax_amount,
			}
			for t in doc.taxes
		],
	}


@frappe.whitelist()
def delete_draft_invoice(name: str, doctype: str = "", pos_opening_shift: str = ""):
	"""Delete a draft invoice."""
	if not doctype:
		doctype = _detect_invoice_doctype(name)
	doc = get_pos_invoice(doctype, name, "delete")
	if doc.docstatus != 0:
		frappe.throw(_("Only draft invoices can be deleted"))
	# The delete below ignores permissions, so only a parked register sale may go,
	# by someone who may sell at its register and edit this draft. Counter staff
	# discard their parked tabs; they need not hold delete rights on invoices.
	if not doc.get("is_pos") or not doc.get("pos_profile"):
		frappe.throw(_("Only a parked POS sale can be deleted here."), frappe.PermissionError)
	check_may_sell(doc.pos_profile)
	doc.check_permission("write")

	draft_shift = doc.get("pos_opening_shift")
	is_foreign_tab = bool(draft_shift) and bool(pos_opening_shift) and draft_shift != pos_opening_shift
	if is_foreign_tab and not can_recall_other_shift_tabs(doc.get("pos_profile")):
		frappe.throw(
			_("You are not permitted to delete an open tab from another shift."),
			frappe.PermissionError,
		)

	doc.delete(ignore_permissions=True)
	return {"success": True}


@frappe.whitelist()
def search_invoices_for_return(
	company: str,
	invoice_name: str = "",
	customer_name: str = "",
	customer_id: str = "",
	mobile_no: str = "",
	from_date: str = "",
	to_date: str = "",
	min_amount: float | None = None,
	max_amount: float | None = None,
	page: int = 1,
	pos_profile: str = "",
	doctype: str = "Sales Invoice",
):
	"""Search for invoices that can be returned.

	Supports multi-field customer search, date/amount filtering, and pagination.
	"""
	page = max(cint(page), 1)
	page_length = 50
	start = (page - 1) * page_length

	if doctype not in ("Sales Invoice", "POS Invoice"):
		frappe.throw(_("Invalid doctype for return search"))

	table = f"`tab{doctype}`"

	conditions = [
		f"{table}.company = %(company)s",
		f"{table}.docstatus = 1",
		f"{table}.is_return = 0",
	]
	params: dict = {"company": company}

	if from_date and to_date:
		conditions.append(f"{table}.posting_date BETWEEN %(from_date)s AND %(to_date)s")
		params["from_date"] = from_date
		params["to_date"] = to_date
	elif from_date:
		conditions.append(f"{table}.posting_date >= %(from_date)s")
		params["from_date"] = from_date
	elif to_date:
		conditions.append(f"{table}.posting_date <= %(to_date)s")
		params["to_date"] = to_date

	if min_amount and max_amount:
		conditions.append(f"{table}.grand_total BETWEEN %(min_amount)s AND %(max_amount)s")
		params["min_amount"] = flt(min_amount)
		params["max_amount"] = flt(max_amount)
	elif min_amount:
		conditions.append(f"{table}.grand_total >= %(min_amount)s")
		params["min_amount"] = flt(min_amount)
	elif max_amount:
		conditions.append(f"{table}.grand_total <= %(max_amount)s")
		params["max_amount"] = flt(max_amount)

	or_parts = []
	if invoice_name:
		or_parts.append(f"{table}.name LIKE %(inv_name)s")
		params["inv_name"] = f"%{invoice_name}%"

	if customer_name:
		or_parts.append(f"{table}.customer_name LIKE %(cust_name)s")
		params["cust_name"] = f"%{customer_name}%"

	if customer_id:
		or_parts.append(f"{table}.customer LIKE %(cust_id)s")
		params["cust_id"] = f"%{customer_id}%"

	if mobile_no:
		cust_by_mobile = frappe.db.sql(
			"SELECT name FROM `tabCustomer` WHERE mobile_no LIKE %(mob)s LIMIT 100",
			{"mob": f"%{mobile_no}%"},
			as_dict=True,
		)
		if cust_by_mobile:
			mob_ids = [c.name for c in cust_by_mobile]
			mob_placeholders = ", ".join([f"%(mob_{i})s" for i in range(len(mob_ids))])
			or_parts.append(f"{table}.customer IN ({mob_placeholders})")
			for i, mid in enumerate(mob_ids):
				params[f"mob_{i}"] = mid

	if or_parts:
		conditions.append(f"({' OR '.join(or_parts)})")

	where_clause = " AND ".join(conditions)
	# nosemgrep: frappe-sql-format-injection — table/column from validated doctype allowlist, all values parameterized
	sql = f"""
		SELECT
			{table}.name, {table}.company, {table}.customer, {table}.customer_name,
			{table}.posting_date, {table}.posting_time, {table}.grand_total, {table}.currency,
			{table}.discount_amount, {table}.additional_discount_percentage,
			{table}.is_return
		FROM {table}
		WHERE {where_clause}
		ORDER BY {table}.posting_date DESC, {table}.name DESC
		LIMIT %(limit)s OFFSET %(offset)s
		"""
	invoices = frappe.db.sql(
		sql,
		{**params, "limit": page_length + 1, "offset": start},
		as_dict=True,
	)

	has_more = len(invoices) > page_length
	if has_more:
		invoices = invoices[:page_length]

	if pos_profile:
		pos = frappe.get_cached_doc("POS Profile", pos_profile)
		enforce_return_validity = cint(pos.get("enable_return_validity"))
		if enforce_return_validity:
			for inv in invoices:
				validity_date = inv.get("return_valid_upto")
				inv["return_expired"] = (
					1 if (validity_date and getdate(nowdate()) > getdate(validity_date)) else 0
				)

	total_count = start + len(invoices) + (1 if has_more else 0)

	return {"invoices": invoices, "has_more": has_more, "total_count": total_count}


@frappe.whitelist()
def get_invoice_for_return(invoice_name: str, pos_profile: str = "", doctype: str = "Sales Invoice"):
	"""Fetch a single invoice with remaining returnable item quantities.

	Accounts for past returns to show only what can still be returned.
	"""
	doc = get_pos_invoice(doctype, invoice_name)

	# What each sold row still has to give back, by the row the earlier returns
	# named (link_field); a return made before rows were named counts against
	# its item code, oldest row first (Mule City, MuleCity-rj2o).
	link_field = "sales_invoice_item" if doctype == "Sales Invoice" else "pos_invoice_item"
	child_doctype = doctype + " Item"
	returned_by_row: dict[str, float] = {}
	unlinked_by_key: dict[tuple, float] = {}
	return_rows = frappe.get_all(
		child_doctype,
		filters={
			"parent": [
				"in",
				frappe.get_all(
					doctype,
					filters={"return_against": invoice_name, "docstatus": 1, "is_return": 1},
					pluck="name",
				)
				or [""],
			],
			"parenttype": doctype,
		},
		fields=["item_code", "qty", "batch_no", link_field],
	)
	for row in return_rows:
		source = row.get(link_field)
		if source:
			returned_by_row[source] = returned_by_row.get(source, 0) + abs(flt(row.qty))
		else:
			key = (row.item_code, row.get("batch_no") or "")
			unlinked_by_key[key] = unlinked_by_key.get(key, 0) + abs(flt(row.qty))

	items = []
	is_fully_returned = True
	for item in doc.items:
		key = (item.item_code, getattr(item, "batch_no", None) or "")
		already_returned = returned_by_row.get(item.name, 0)
		room = flt(item.qty) - already_returned
		taken = min(max(room, 0), unlinked_by_key.get(key, 0))
		unlinked_by_key[key] = unlinked_by_key.get(key, 0) - taken
		already_returned += taken
		remaining_qty = flt(item.qty) - already_returned

		if remaining_qty > 0:
			is_fully_returned = False

		items.append(
			{
				"name": item.name,
				"item_code": item.item_code,
				"item_name": item.item_name,
				"qty": item.qty,
				"rate": item.rate,
				"amount": item.amount,
				"uom": item.uom,
				"stock_uom": item.stock_uom,
				"is_free_item": cint(item.get("is_free_item")),
				"serial_no": getattr(item, "serial_no", None),
				"batch_no": getattr(item, "batch_no", None),
				"already_returned_qty": already_returned,
				"remaining_returnable_qty": max(remaining_qty, 0),
			}
		)

	return_expired = False
	if pos_profile:
		pos = frappe.get_cached_doc("POS Profile", pos_profile)
		if cint(pos.get("enable_return_validity")):
			validity_date = getattr(doc, "return_valid_upto", None)
			if validity_date and getdate(nowdate()) > getdate(validity_date):
				return_expired = True

	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"posting_date": str(doc.posting_date),
		"grand_total": doc.grand_total,
		"currency": doc.currency,
		"items": items,
		"is_fully_returned": is_fully_returned,
		"return_expired": return_expired,
		"payments": [{"mode_of_payment": p.mode_of_payment, "amount": p.amount} for p in doc.payments],
	}


@frappe.whitelist()
def fetch_exchange_rate(from_currency: str, to_currency: str):
	"""Returns exchange rate between two currencies."""
	from erpnext.setup.utils import get_exchange_rate

	rate = get_exchange_rate(from_currency, to_currency, nowdate())
	return {
		"exchange_rate": flt(rate),
		"date": nowdate(),
	}


@frappe.whitelist()
def get_last_invoice_rates(
	customer: str, item_codes: str | list, company: str | None = None, pos_profile: str | None = None
):
	"""Get the most recent invoice rates for items by customer.

	Only for a customer the till's POS Profile may see, in that profile's company (MuleCity-jn61).
	"""
	from xpos.api.customers import customer_in_profile

	company = customer_in_profile(customer, company, pos_profile)
	if isinstance(item_codes, str):
		item_codes = json.loads(item_codes)

	if not item_codes:
		return []

	item_params = {}
	for idx, code in enumerate(item_codes):
		item_params[f"item_{idx}"] = code
	item_placeholders = ", ".join([f"%(item_{i})s" for i in range(len(item_codes))])
	results = frappe.db.sql(  # nosemgrep: frappe-sql-format-injection — item_placeholders is built from %(name)s named params, all values parameterized
		f"""
		SELECT
			sii.item_code,
			sii.rate,
			si.currency,
			sii.uom,
			si.posting_date
		FROM `tabSales Invoice Item` sii
		INNER JOIN `tabSales Invoice` si ON si.name = sii.parent
		WHERE si.customer = %(customer)s
			AND si.company = %(company)s
			AND si.docstatus = 1
			AND si.is_return = 0
			AND sii.item_code IN ({item_placeholders})
		ORDER BY si.posting_date DESC, si.creation DESC
		""",
		{"customer": customer, "company": company, **item_params},
		as_dict=True,
	)

	seen = set()
	latest = []
	for r in results:
		if r.item_code not in seen:
			seen.add(r.item_code)
			latest.append(r)

	return latest


def _build_invoice_response(invoice_doc: dict) -> dict:
	"""Build a standard invoice response dict."""
	return {
		"name": invoice_doc.name,
		"grand_total": invoice_doc.grand_total,
		"net_total": invoice_doc.net_total,
		"total_taxes_and_charges": invoice_doc.total_taxes_and_charges,
		"paid_amount": invoice_doc.paid_amount,
		"change_amount": invoice_doc.change_amount,
		"outstanding_amount": getattr(invoice_doc, "outstanding_amount", 0),
		# Paid on the order before this ticket (a prepaid pickup, Mule City).
		"total_advance": getattr(invoice_doc, "total_advance", 0) or 0,
		"customer": invoice_doc.customer,
		"customer_name": invoice_doc.customer_name,
		"posting_date": str(invoice_doc.posting_date),
		"status": invoice_doc.status if invoice_doc.docstatus == 1 else "Draft",
		"is_return": invoice_doc.is_return,
		"items": [
			{
				"item_code": i.item_code,
				"item_name": i.item_name,
				"qty": i.qty,
				"rate": i.rate,
				"amount": i.amount,
			}
			for i in invoice_doc.items
		],
	}


def _validate_return_invoice(return_against: str, customer: str, items: str | list) -> list:
	"""Validate return invoice data against the original invoice and attach source row references."""
	doctype = "Sales Invoice"
	if not frappe.db.exists(doctype, return_against):
		doctype = "POS Invoice"
		if not frappe.db.exists(doctype, return_against):
			frappe.throw(_("Original invoice {0} not found").format(return_against))

	original = frappe.get_doc(doctype, return_against)

	if original.customer != customer:
		frappe.throw(
			_("Customer mismatch: Return must be for the same customer ({0}) as the original invoice").format(
				original.customer_name or original.customer
			)
		)

	original_items_by_code = defaultdict(list)
	for original_item in original.items:
		original_items_by_code[original_item.item_code].append(original_item)

	link_field = "sales_invoice_item" if doctype == "Sales Invoice" else "pos_invoice_item"
	child_doctype = "Sales Invoice Item" if doctype == "Sales Invoice" else "POS Invoice Item"
	# nosemgrep: frappe-sql-format-injection — doctype/child_doctype/link_field from hardcoded allowlist, values parameterized
	query = f"""
        SELECT {link_field} AS row_name, COALESCE(SUM(ABS(qty)), 0) AS returned_qty
        FROM `tab{child_doctype}`
        WHERE parent IN (
            SELECT name FROM `tab{doctype}` WHERE return_against = %(return_against)s AND docstatus = 1
        )
            AND IFNULL({link_field}, '') != ''
        GROUP BY {link_field}
        """

	returned_rows = frappe.db.sql(
		query,
		{"return_against": return_against},
		as_dict=True,
	)
	returned_qty_by_row = {row.row_name: flt(row.returned_qty) for row in returned_rows if row.row_name}
	allocated_qty_by_row = defaultdict(float)
	prepared_items = []

	for item in items:
		item_code = item.get("item_code")
		return_qty = abs(flt(item.get("qty", 0)))

		if item_code not in original_items_by_code:
			frappe.throw(_("Item {0} was not in the original invoice {1}").format(item_code, return_against))

		remaining_to_allocate = return_qty
		total_original_qty = sum(flt(source_item.qty) for source_item in original_items_by_code[item_code])
		total_returned = sum(
			returned_qty_by_row.get(source_item.name, 0) for source_item in original_items_by_code[item_code]
		)

		# The row the till named comes first (each sold row is its own return line);
		# what is left over falls to the item's other rows in order.
		named = item.get(link_field)
		candidates = sorted(original_items_by_code[item_code], key=lambda row: row.name != named)
		for source_item in candidates:
			already_returned = returned_qty_by_row.get(source_item.name, 0)
			already_allocated = allocated_qty_by_row.get(source_item.name, 0)
			remaining_on_row = flt(source_item.qty) - already_returned - already_allocated

			if remaining_on_row <= 0:
				continue

			allocated_qty = min(remaining_to_allocate, remaining_on_row)
			prepared_item = dict(item)
			prepared_item["qty"] = -allocated_qty
			prepared_item[link_field] = source_item.name
			# A return refunds what this row charged, whatever the till sent: the
			# same item can be on two rows at two prices (a custom mix's extra
			# bags at $0 beside the paid bags), and the till merges a code into
			# one cart line (Mule City, MuleCity-rj2o).
			prepared_item.update(_source_pricing(source_item))
			prepared_item["sales_order"] = source_item.get("sales_order")
			prepared_item["delivery_note"] = source_item.get("delivery_note")
			prepared_item["so_detail"] = source_item.get("so_detail")
			prepared_item["dn_detail"] = source_item.get("dn_detail")
			prepared_item["expense_account"] = source_item.get("expense_account")
			prepared_item["source_warehouse"] = source_item.get("warehouse")
			if doctype == "Sales Invoice":
				prepared_item["pos_invoice"] = source_item.get("pos_invoice")
				prepared_item["pos_invoice_item"] = source_item.get("pos_invoice_item")

			prepared_items.append(prepared_item)
			allocated_qty_by_row[source_item.name] += allocated_qty
			remaining_to_allocate -= allocated_qty

			if remaining_to_allocate <= 0:
				break

		remaining_returnable = total_original_qty - total_returned
		if remaining_to_allocate > 0:
			frappe.throw(
				_(
					"Item {0}: Cannot return {1} units. Only {2} units remaining for return "
					"(Original: {3}, Already returned: {4})"
				).format(
					item_code,
					return_qty,
					remaining_returnable,
					total_original_qty,
					total_returned,
				)
			)

	return prepared_items


RETURN_PRICING_FIELDS = (
	"price_list_rate",
	"discount_percentage",
	"discount_amount",
	"rate",
	"is_free_item",
	"pricing_rules",
)


def _source_pricing(source_item) -> dict:
	"""The original row's price, for the return row that refunds it."""
	return {field: source_item.get(field) for field in RETURN_PRICING_FIELDS}


@frappe.whitelist()
def search_invoices_for_repeat(
	company: str,
	search_term: str = "",
	customer: str = "",
	from_date: str = "",
	to_date: str = "",
	pos_profile: str = "",
	page: int = 1,
	doctype: str = "Sales Invoice",
):
	"""Search submitted invoices to repeat/duplicate.

	Returns a paginated list of submitted invoices matching the filters.
	"""
	if doctype not in ("Sales Invoice", "POS Invoice"):
		frappe.throw(_("Unsupported invoice type"))
	page = max(cint(page), 1)
	page_length = 20
	start = (page - 1) * page_length

	filters = {
		"company": company,
		"docstatus": 1,
		"is_return": 0,
	}

	# Match the fields promised by the counter's search box; keep company/status
	# constraints separate so the OR cannot include another company's invoices.
	term = search_term.strip()
	or_filters = (
		[[field, "like", f"%{term}%"] for field in ("name", "customer", "customer_name")] if term else []
	)
	if customer:
		filters["customer"] = customer
	if from_date and to_date:
		filters["posting_date"] = ["between", [from_date, to_date]]
	elif from_date:
		filters["posting_date"] = [">=", from_date]
	elif to_date:
		filters["posting_date"] = ["<=", to_date]

	invoices = frappe.get_list(
		doctype,
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"customer",
			"customer_name",
			"posting_date",
			"grand_total",
			"currency",
			"total_qty",
		],
		limit_start=start,
		limit_page_length=page_length + 1,
		order_by="posting_date desc, name desc",
	)

	has_more = len(invoices) > page_length
	if has_more:
		invoices = invoices[:page_length]

	# Parent get_list above enforces read permissions. Fetch lines in one batch
	# only for those authorized invoices, so the counter can recognize purchases.
	items_by_invoice = defaultdict(list)
	if invoices:
		for item in frappe.get_all(
			f"{doctype} Item",
			filters={"parent": ["in", [invoice["name"] for invoice in invoices]], "parenttype": doctype},
			fields=["parent", "item_code", "item_name", "qty", "uom"],
			order_by="parent asc, idx asc",
			limit_page_length=0,
		):
			items_by_invoice[item["parent"]].append(item)
	for invoice in invoices:
		invoice["items"] = items_by_invoice[invoice["name"]]
	return {"invoices": invoices, "has_more": has_more}


@frappe.whitelist()
def get_invoice_for_repeat(invoice_name: str, pos_profile: str = "", doctype: str = "Sales Invoice"):
	"""Fetch invoice details for repeating/duplicating into a new cart.

	Quantities and units come from the invoice; prices are today's, chosen the
	way ERPNext chooses them for this customer, date and UOM (``selling_price``),
	never an old rate or the first Item Price row found. Pricing Rules are
	applied by the cart afterwards, so discounts start at zero. A site may
	replace the lines through its ``xpos_repeat_lines`` hook (e.g. a past
	made-to-order sale repeats as its one made-to-order Item).
	"""
	ensure_invoice_doctype(doctype)
	if not frappe.db.exists(doctype, invoice_name):
		alt = "POS Invoice" if doctype == "Sales Invoice" else "Sales Invoice"
		if frappe.db.exists(alt, invoice_name):
			doctype = alt
		else:
			frappe.throw(_("Invoice {0} not found").format(invoice_name))

	doc = get_pos_invoice(doctype, invoice_name)
	doc.check_permission("read")

	price_list = warehouse = None
	if pos_profile:
		profile = frappe.db.get_value(
			"POS Profile", pos_profile, ["selling_price_list", "warehouse"], as_dict=True
		) or frappe._dict()
		price_list, warehouse = profile.selling_price_list, profile.warehouse

	lines = site_hooks.repeat_lines(doc, price_list) or [
		{
			"item_code": item.item_code,
			"item_name": item.item_name,
			"qty": abs(item.qty),
			"uom": item.uom,
			"stock_uom": item.stock_uom or item.uom,
			"conversion_factor": flt(item.conversion_factor) or 1,
			"rate": item.rate,
			"discount_percentage": flt(item.discount_percentage),
			"discount_amount": flt(item.discount_amount),
			"serial_no": getattr(item, "serial_no", None),
			"batch_no": getattr(item, "batch_no", None),
		}
		for item in doc.items
		# A row with no Item (a descriptive line on an imported ticket) cannot be sold.
		if item.item_code and not getattr(item, "is_offer", False)
	]

	stock_kind = _stock_kinds([line["item_code"] for line in lines], pos_profile)
	items = []
	for item_data in lines:
		item_data.update(stock_kind(item_data["item_code"]))
		if item_data["is_made_to_order"] and warehouse:
			# The bags already made: the till orders only what the mill still has to make.
			item_data["actual_qty"] = get_stock_qty(item_data["item_code"], warehouse)
		if price_list:
			current_rate = selling_price(
				item_data["item_code"],
				price_list,
				uom=item_data.get("uom"),
				conversion_factor=item_data.get("conversion_factor"),
				customer=doc.customer,
				qty=item_data.get("qty"),
			)
			if current_rate:
				item_data.update(
					rate=current_rate,
					price_list_rate=current_rate,
					discount_percentage=0,
					discount_amount=0,
				)
		items.append(item_data)

	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"posting_date": str(doc.posting_date),
		"grand_total": doc.grand_total,
		"currency": doc.currency,
		"items": items,
	}
