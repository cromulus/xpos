# Copyright (c) 2026, Ali Raza and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.query_builder.functions import Sum
from frappe.utils import cint, flt, getdate, nowdate

from xpos.api.utilities import SAFE_FIELDNAME, get_invoice_type, get_item_search_settings

# Site hook: callables(pos_profile) -> item codes made to order (Mule City's
# custom mixes). They are sold before any stock exists, so the "hide
# unavailable items" filter keeps them and the cart doesn't refuse them for
# lacking stock; each item carries ``is_made_to_order``.
MADE_TO_ORDER_HOOK = "xpos_made_to_order_items"

# Site hook: callables(item_code, price_list, uom, conversion_factor, customer,
# transaction_date, qty) -> list rate or None. An item the site prices itself
# (Mule City's custom mixes, priced from their recipe and never given an Item
# Price) answers here; None leaves the item to ERPNext's Item Price. A site that
# cannot price its item raises, and the error says why (MuleCity-zstm.20).
LIST_RATE_HOOK = "xpos_list_rate"


def made_to_order_items(pos_profile: str | None) -> set[str]:
	"""The item codes the site's ``xpos_made_to_order_items`` hooks name for this profile."""
	codes: set[str] = set()
	if not pos_profile:
		return codes
	for method in frappe.get_hooks(MADE_TO_ORDER_HOOK):
		codes.update(frappe.get_attr(method)(pos_profile) or [])
	return codes


def selling_price(
	item_code: str,
	price_list: str | None,
	*,
	uom: str | None = None,
	conversion_factor: float | None = None,
	customer: str | None = None,
	transaction_date=None,
	qty: float = 1,
) -> float:
	"""Price-list rate for one item, chosen the way ERPNext's ``get_item_details`` does.

	Uses ``get_price_list_rate_for``, the Item Price step of ``get_item_details``:
	only prices valid on the date, the customer's own price before the generic
	one, the price for the UOM or else the stock-UOM price times the conversion
	factor, and the template's price for a variant with none. It is read-only
	(the full ``get_item_details`` may insert Item Prices and needs a document
	context), and Pricing Rules are applied separately by ``pricing_rules``, so
	a list price must not include them. A first-found ``Item Price`` row
	ignores all of this: it can return a future price, another customer's
	price, or a per-pound price for a line in tons.
	"""
	from erpnext.stock.get_item_details import get_conversion_factor, get_price_list_rate_for

	if not price_list:
		return 0.0
	item = frappe.get_cached_value("Item", item_code, ["stock_uom", "variant_of"], as_dict=True)
	if not item:
		return 0.0
	uom = uom or item.stock_uom
	if not conversion_factor:
		conversion_factor = (
			1.0 if uom == item.stock_uom else get_conversion_factor(item_code, uom)["conversion_factor"]
		)
	for method in frappe.get_hooks(LIST_RATE_HOOK):
		rate = frappe.get_attr(method)(
			item_code=item_code,
			price_list=price_list,
			uom=uom,
			conversion_factor=flt(conversion_factor) or 1.0,
			customer=customer,
			transaction_date=transaction_date or nowdate(),
			qty=flt(qty) or 1.0,
		)
		if rate is not None:
			return flt(rate)
	ctx = {
		"price_list": price_list,
		"customer": customer,
		"uom": uom,
		"stock_uom": item.stock_uom,
		"conversion_factor": flt(conversion_factor) or 1.0,
		"qty": flt(qty) or 1.0,
		"transaction_date": transaction_date or nowdate(),
	}
	rate = get_price_list_rate_for(ctx, item_code)
	if rate is None and item.variant_of:
		rate = get_price_list_rate_for(ctx, item.variant_of)
	return flt(rate)


def sale_uoms(item_codes: list[str]) -> dict[str, tuple[str, float]]:
	"""The unit a new sale line starts in, per item, with its factor to the stock unit.

	ERPNext's ``get_item_details`` starts a selling line in ``Item.sales_uom``,
	else the stock UOM; the counter must do the same, or a feed stocked in
	pounds and sold by the 50 lb bag rings up as pounds at the bag price. A
	sales UOM with no conversion row on the item falls back to the stock UOM:
	``get_conversion_factor`` would answer 1.0 there and sell a Bag as 1 lb. A
	serial number is one stock unit, so a serialised item sells its stock unit.
	"""
	if not item_codes:
		return {}
	items = frappe.get_all(
		"Item",
		filters={"name": ["in", list(item_codes)]},
		fields=["name", "stock_uom", "sales_uom", "has_serial_no"],
	)
	wanted = [
		item
		for item in items
		if item.sales_uom and item.sales_uom != item.stock_uom and not item.has_serial_no
	]
	factors = {}
	if wanted:
		rows = frappe.get_all(
			"UOM Conversion Detail",
			filters={
				"parenttype": "Item",
				"parent": ["in", [item.name for item in wanted]],
				"uom": ["in", list({item.sales_uom for item in wanted})],
			},
			fields=["parent", "uom", "conversion_factor"],
		)
		factors = {(row.parent, row.uom): flt(row.conversion_factor) for row in rows}
	units = {}
	for item in items:
		factor = factors.get((item.name, item.sales_uom))
		units[item.name] = (item.sales_uom, factor) if factor else (item.stock_uom, 1.0)
	return units


def sale_unit(
	item_code: str, price_list: str | None, uom: str | None = None, customer: str | None = None
) -> dict:
	"""uom, conversion_factor and rate for a new sale line of one item.

	The item's default sale unit (``sale_uoms``) unless a unit is given, e.g. a
	barcode printed for the Bag; priced for that unit by ``selling_price``.
	"""
	from erpnext.stock.get_item_details import get_conversion_factor

	if uom:
		stock_uom = frappe.get_cached_value("Item", item_code, "stock_uom")
		factor = 1.0 if uom == stock_uom else flt(get_conversion_factor(item_code, uom)["conversion_factor"])
	else:
		uom, factor = sale_uoms([item_code]).get(item_code, (None, 1.0))
	return {
		"uom": uom,
		"conversion_factor": factor,
		"rate": selling_price(item_code, price_list, uom=uom, conversion_factor=factor, customer=customer),
	}


@frappe.whitelist()
def get_sale_unit(item_code: str, pos_profile: str, uom: str, customer: str | None = None) -> dict:
	"""uom, conversion_factor and rate for a cart line switched to ``uom``.

	The counter switches a line between the Bag and the Pound (MuleCity-mxwy.8).
	The rate is the one the invoice price lock will charge (``selling_price``:
	the Item Price for that unit, else the stock-unit price times the unit's
	factor, the customer's own price first), so the cart never shows one price
	and posts another. Only a unit on the Item is accepted: ERPNext answers 1.0
	for any other, which would sell a Bag as one pound.
	"""
	stock_uom = frappe.get_cached_value("Item", item_code, "stock_uom")
	if not stock_uom:
		frappe.throw(_("Item {0} not found").format(item_code))
	if uom != stock_uom and not frappe.db.exists(
		"UOM Conversion Detail", {"parent": item_code, "parenttype": "Item", "uom": uom}
	):
		frappe.throw(_("{0} is not a unit of {1}").format(uom, item_code))
	price_list = frappe.get_cached_value(
		"POS Profile", pos_profile, "selling_price_list"
	) or frappe.db.get_single_value("Selling Settings", "selling_price_list")
	return sale_unit(item_code, price_list, uom=uom, customer=customer)


def resolve_scanned_item_code(term: str, config: dict) -> str | None:
	"""Resolve a typed or scanned value to an item code via serial or batch lookup.

	Returns None when neither lookup is enabled: plain barcodes are already covered
	by the LIKE on item_code.
	"""
	if not (config["search_serial_no"] or config["search_batch_no"]):
		return None

	from xpos.x_pos.api.item_processing.barcode import search_serial_or_batch_or_barcode_number

	scan = search_serial_or_batch_or_barcode_number(
		term, config["search_serial_no"], config["search_batch_no"]
	)
	return scan.get("item_code")


def build_item_search_or_filters(term: str, config: dict) -> list[list]:
	"""or_filters for frappe.get_list, over the configured Item columns."""
	pattern = f"%{term}%"
	return [[fieldname, "like", pattern] for fieldname in config["fields"]]


def build_item_search_sql(config: dict) -> str:
	"""OR fragment for the raw-SQL count query, over the configured Item columns."""
	clauses = [
		f"COALESCE(i.`{fieldname}`, '') LIKE %(search)s"
		for fieldname in config["fields"]
		if SAFE_FIELDNAME.match(fieldname)
	]
	return " OR ".join(clauses)


@frappe.whitelist()
def get_pos_items(
	pos_profile: str,
	search_term: str = "",
	item_group: str = "",
	start: int = 0,
	page_length: int = 40,
	include_templates: bool = False,
	include_uoms: bool = False,
):
	pos = frappe.get_cached_doc("POS Profile", pos_profile)
	warehouse = pos.warehouse

	filters = {"disabled": 0, "is_sales_item": 1}

	if not (include_templates or pos.get("show_template_items")):
		filters["has_variants"] = 0
	elif pos.get("hide_variants_items"):
		filters["variant_of"] = ["in", ["", None]]

	if item_group and item_group != "All Item Groups":
		lft, rgt = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"])
		groups = frappe.get_all("Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name")
		filters["item_group"] = ["in", groups]
	elif pos.item_groups:
		allowed_names = [ig.item_group for ig in pos.item_groups]
		all_groups: set[str] = set()
		for group_name in allowed_names:
			lft_rgt = frappe.db.get_value("Item Group", group_name, ["lft", "rgt"])
			if lft_rgt:
				lft, rgt = lft_rgt
				descendants = frappe.get_all(
					"Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name"
				)
				all_groups.update(descendants)
		if all_groups:
			filters["item_group"] = ["in", list(all_groups)]

	config = get_item_search_settings()
	or_filters = []
	if search_term:
		term = search_term.strip()
		resolved_item_code = resolve_scanned_item_code(term, config)
		if resolved_item_code:
			filters["item_code"] = resolved_item_code
		else:
			or_filters = build_item_search_or_filters(term, config)

	hide_unavailable = pos.get("hide_unavailable_items") and warehouse
	use_pos_deduction = bool(get_invoice_type() == "POS Invoice")
	made_to_order = made_to_order_items(pos_profile)

	if hide_unavailable:
		wh_list = [warehouse]
		if frappe.db.get_value("Warehouse", warehouse, "is_group"):
			wh_list = frappe.db.get_descendants("Warehouse", warehouse) or []

		in_stock_items = frappe.get_all(
			"Bin",
			filters={"warehouse": ["in", wh_list], "actual_qty": [">", 0]},
			pluck="item_code",
		)

		if use_pos_deduction and in_stock_items:
			pending_map = _get_pending_pos_qty_map(wh_list, item_codes=in_stock_items)
			if pending_map:
				from frappe.query_builder import DocType as DT
				from frappe.query_builder.functions import Sum as SumFn

				BinDT = DT("Bin")
				bin_rows = (
					frappe.qb.from_(BinDT)
					.select(BinDT.item_code, SumFn(BinDT.actual_qty).as_("actual_qty"))
					.where(BinDT.item_code.isin(in_stock_items))
					.where(BinDT.warehouse.isin(wh_list))
					.groupby(BinDT.item_code)
					.run(as_dict=True)
				)
				bin_map = {r.item_code: flt(r.actual_qty) for r in bin_rows}
				in_stock_items = [
					ic for ic in in_stock_items if (bin_map.get(ic, 0) - pending_map.get(ic, 0)) > 0
				]

		non_stock_items = frappe.get_all(
			"Item",
			filters={"is_stock_item": 0, "disabled": 0, "is_sales_item": 1},
			pluck="name",
		)
		available_items = list(set(in_stock_items + non_stock_items) | made_to_order)
		if not available_items:
			return []
		filters["name"] = ["in", available_items]

	effective_page_length = cint(page_length)
	search_limit = cint(config["item_search_limit"])
	if search_term and search_limit > 0:
		effective_page_length = (
			min(effective_page_length, search_limit) if effective_page_length > 0 else search_limit
		)

	product_order = pos.get("xpos_product_order") or "Alphabetical"
	metric = {
		"Most Recent Purchase": "last_purchase",
		"Most Revenue": "revenue",
		"Most Transactions": "transactions",
	}.get(product_order)
	# Rank eligible names first; fetch price/stock/details only for the requested page.
	page_codes = None
	if metric:
		eligible = frappe.get_list(
			"Item",
			filters=filters,
			or_filters=or_filters,
			fields=["name"],
			order_by="item_name asc, name asc",
			limit_page_length=0,
		)
		ranking = get_item_sales_ranking(pos.company, metric)
		eligible.sort(key=lambda row: ranking.get(row.name, len(ranking)))
		page_codes = [
			row.name
			for row in eligible[
				cint(start) : cint(start) + effective_page_length if effective_page_length else None
			]
		]
		if not page_codes:
			return []
		filters["name"] = ["in", page_codes]

	items = frappe.get_list(
		"Item",
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name as item_code",
			"item_name",
			"local_item_name",
			"item_group",
			"stock_uom",
			"sales_uom",
			"image",
			"description",
			"has_batch_no",
			"has_serial_no",
			"has_variants",
			"variant_of",
			"is_stock_item",
			"brand",
			"max_discount",
			# The load's weight prices a delivery offline (xpos.api.delivery).
			"weight_per_unit",
			# Cache the configured search values too, so aliases work offline.
			*[
				field
				for field in config["fields"]
				if field not in {"name", "item_code", "item_name", "local_item_name", "description"}
			],
		],
		order_by={"Item Code": "name asc", "Recently Updated": "modified desc, name asc"}.get(
			pos.get("xpos_product_order"), "item_name asc, name asc"
		),
		limit_start=0 if page_codes is not None else cint(start),
		limit_page_length=effective_page_length,
	)

	if page_codes is not None:
		positions = {code: index for index, code in enumerate(page_codes)}
		items.sort(key=lambda item: positions[item.item_code])

	price_list = pos.selling_price_list or frappe.db.get_single_value(
		"Selling Settings", "selling_price_list"
	)

	stock = get_stock_qty_map([item.item_code for item in items], warehouse, pos_profile)
	units = sale_uoms([item.item_code for item in items])
	for item in items:
		# One tap sells one of the item's sale unit (a 50 lb Bag of a feed stocked
		# in pounds). Tiles are cached per register, not per customer: today's
		# generic price for that unit.
		item.uom, item.conversion_factor = units.get(item.item_code, (item.stock_uom, 1.0))
		try:
			item.rate = selling_price(
				item.item_code, price_list, uom=item.uom, conversion_factor=item.conversion_factor
			)
		except frappe.ValidationError as error:
			# A site-priced item that can't be priced today (a custom mix whose
			# recipe needs review) is listed with the reason, never as $0.00, and
			# one such item doesn't fail the whole page (MuleCity-zstm.20).
			frappe.clear_last_message()
			item.rate = 0.0
			item.price_error = str(error)

		item.actual_qty = stock.get(item.item_code, 0)
		item.is_made_to_order = int(item.item_code in made_to_order)

	if include_uoms and items:
		item_codes = [item.item_code for item in items]
		uom_rows = frappe.get_all(
			"UOM Conversion Detail",
			filters={"parent": ["in", item_codes]},
			fields=["parent as item_code", "uom", "conversion_factor"],
			order_by="parent asc",
		)
		uom_map: dict[str, list] = {}
		for row in uom_rows:
			uom_map.setdefault(row.item_code, []).append(
				{"uom": row.uom, "conversion_factor": flt(row.conversion_factor)}
			)
		for item in items:
			item.uoms = uom_map.get(item.item_code, [])

	return items


@frappe.whitelist()
def get_items_count(pos_profile: str, search_term: str = "", item_group: str = ""):
	"""Get total count of items matching the filters."""
	pos = frappe.get_cached_doc("POS Profile", pos_profile)

	conditions = "i.disabled = 0 AND i.is_sales_item = 1 AND i.has_variants = 0"
	values = {}
	bin_join = ""

	if pos.get("hide_unavailable_items") and pos.warehouse:
		bin_join = "LEFT JOIN `tabBin` bin ON bin.item_code = i.name AND bin.warehouse = %(warehouse)s"
		made_to_order = made_to_order_items(pos_profile)
		if made_to_order:
			conditions += " AND (i.is_stock_item = 0 OR bin.actual_qty > 0 OR i.name IN %(made_to_order)s)"
			values["made_to_order"] = tuple(made_to_order)
		else:
			conditions += " AND (i.is_stock_item = 0 OR bin.actual_qty > 0)"
		values["warehouse"] = pos.warehouse

	if item_group and item_group != "All Item Groups":
		ig = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
		if ig:
			conditions += " AND i.item_group IN (SELECT name FROM `tabItem Group` WHERE lft >= %(lft)s AND rgt <= %(rgt)s)"
			values["lft"] = ig.lft
			values["rgt"] = ig.rgt
	elif pos.item_groups:
		# POS Profile restricts to specific item groups — apply as baseline filter
		allowed_names = [ig.item_group for ig in pos.item_groups]
		all_groups: set[str] = set()
		for group_name in allowed_names:
			lft_rgt = frappe.db.get_value("Item Group", group_name, ["lft", "rgt"])
			if lft_rgt:
				lft, rgt = lft_rgt
				descendants = frappe.get_all(
					"Item Group", filters={"lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name"
				)
				all_groups.update(descendants)
		if all_groups:
			placeholders = ", ".join([f"%(ig_{i})s" for i in range(len(all_groups))])
			for i, g in enumerate(all_groups):
				values[f"ig_{i}"] = g
			conditions += f" AND i.item_group IN ({placeholders})"

	if search_term:
		config = get_item_search_settings()
		fragment = build_item_search_sql(config)
		if fragment:
			conditions += f" AND ({fragment})"
			values["search"] = f"%{search_term.strip()}%"

	sql = "SELECT COUNT(DISTINCT i.name) FROM `tabItem` i " + bin_join + " WHERE " + conditions
	count = frappe.db.sql(sql, values)
	return count[0][0] if count else 0


@frappe.whitelist()
def get_item_groups(pos_profile: str | None = None):
	"""Get item groups, filtered to POS Profile item_groups when configured."""
	if pos_profile:
		pos = frappe.get_cached_doc("POS Profile", pos_profile)
		allowed_names = [ig.item_group for ig in (pos.item_groups or [])]
		if allowed_names:
			parent_groups = frappe.get_all(
				"Item Group",
				filters={"name": ["in", allowed_names]},
				fields=["name", "parent_item_group", "image"],
				order_by="lft asc",
				limit_page_length=0,
			)
			all_leaf_names: set[str] = set()
			for group_name in allowed_names:
				lft_rgt = frappe.db.get_value("Item Group", group_name, ["lft", "rgt"])
				if lft_rgt:
					lft, rgt = lft_rgt
					descendants = frappe.get_all(
						"Item Group",
						filters={"lft": [">=", lft], "rgt": ["<=", rgt], "is_group": 0},
						pluck="name",
					)
					all_leaf_names.update(descendants)
			groups = (
				frappe.get_all(
					"Item Group",
					filters={"name": ["in", list(all_leaf_names)]},
					fields=["name", "parent_item_group", "image"],
					order_by="name asc",
					limit_page_length=0,
				)
				if all_leaf_names
				else []
			)
			return {"groups": groups, "parent_groups": parent_groups}

	groups = frappe.get_all(
		"Item Group",
		filters={"is_group": 0},
		fields=["name", "parent_item_group", "image"],
		order_by="name asc",
		limit_page_length=0,
	)
	parent_groups = frappe.get_all(
		"Item Group",
		filters={"is_group": 1},
		fields=["name", "parent_item_group", "image"],
		order_by="lft asc",
		limit_page_length=0,
	)
	return {"groups": groups, "parent_groups": parent_groups}


@frappe.whitelist()
def search_barcode(barcode: str, pos_profile: str | None = None):
	"""Search item by barcode, flagging a made-to-order item (see made_to_order_items)."""
	result = _search_barcode(barcode, pos_profile)
	if result:
		result["is_made_to_order"] = int(result["item_code"] in made_to_order_items(pos_profile))
	return result


def _search_barcode(barcode: str, pos_profile: str | None = None):
	"""Search item by barcode.

	Also supports scale barcodes (weighted items) if configured on the POS Profile.
	"""
	barcode = (barcode or "").strip()
	if not barcode:
		return None

	price_list = None
	pos = None
	warehouse = None
	if pos_profile:
		pos = frappe.get_cached_doc("POS Profile", pos_profile)
		price_list = pos.selling_price_list
		warehouse = pos.warehouse
	if not price_list:
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")

	def _get_item_rate(item_code):
		return selling_price(item_code, price_list)

	def _unit(item_code, uom=None):
		return sale_unit(item_code, price_list, uom=uom)

	barcode_data = frappe.db.get_value(
		"Item Barcode",
		{"barcode": barcode},
		["parent as item_code", "barcode", "uom"],
		as_dict=True,
	)

	if barcode_data:
		item = frappe.get_cached_doc("Item", barcode_data.item_code)
		return {
			"item_code": item.name,
			"item_name": item.item_name,
			"local_item_name": item.get("local_item_name"),
			"barcode": barcode_data.barcode,
			**_unit(item.name, barcode_data.uom),
			"stock_uom": item.stock_uom,
			"has_batch_no": item.has_batch_no,
			"has_serial_no": item.has_serial_no,
			"is_stock_item": item.is_stock_item,
			"image": item.image,
			"actual_qty": get_stock_qty(item.name, warehouse, pos_profile=pos_profile) if warehouse else 0,
		}

	if frappe.db.exists("Item", barcode):
		item = frappe.get_cached_doc("Item", barcode)
		return {
			"item_code": item.name,
			"item_name": item.item_name,
			"local_item_name": item.get("local_item_name"),
			"barcode": barcode,
			**_unit(item.name),
			"stock_uom": item.stock_uom,
			"has_batch_no": item.has_batch_no,
			"has_serial_no": item.has_serial_no,
			"is_stock_item": item.is_stock_item,
			"image": item.image,
			"actual_qty": get_stock_qty(item.name, warehouse, pos_profile=pos_profile) if warehouse else 0,
		}

	config = get_item_search_settings()
	if config["search_serial_no"] or config["search_batch_no"]:
		from xpos.x_pos.api.item_processing.barcode import search_serial_or_batch_or_barcode_number

		scan = search_serial_or_batch_or_barcode_number(
			barcode, config["search_serial_no"], config["search_batch_no"]
		)
		if scan.get("item_code"):
			item = frappe.get_cached_doc("Item", scan["item_code"])
			return {
				"item_code": item.name,
				"item_name": item.item_name,
				"local_item_name": item.get("local_item_name"),
				"barcode": scan.get("barcode") or barcode,
				"batch_no": scan.get("batch_no"),
				"serial_no": scan.get("serial_no"),
				**_unit(item.name),
				"stock_uom": item.stock_uom,
				"has_batch_no": item.has_batch_no,
				"has_serial_no": item.has_serial_no,
				"is_stock_item": item.is_stock_item,
				"image": item.image,
				"actual_qty": get_stock_qty(item.name, warehouse, pos_profile=pos_profile)
				if warehouse
				else 0,
			}

	result = resolve_scale_barcode(barcode)
	if result:
		scale_price = result.pop("scale_price", None)
		rate = _get_item_rate(result["item_code"])
		if scale_price is not None and flt(result.get("qty")):
			rate = flt(scale_price) / flt(result["qty"])
		result["rate"] = rate
		result["actual_qty"] = (
			get_stock_qty(result["item_code"], warehouse, pos_profile=pos_profile) if warehouse else 0
		)
		return result

	return None


@frappe.whitelist()
def get_item_detail(
	item_code: str,
	pos_profile: str,
	warehouse: str | None = None,
	price_list: str | None = None,
	customer: str | None = None,
):
	"""Get detailed info for a single item including batches, serial nos, UOMs, and pricing.

	Only for a profile the caller has a seat on, and only for its warehouse (or one
	under it when it is a group): the lots below are read without ERPNext's Batch
	permission, so the shared till login sees them (Beads erpnext-app-6gst).
	"""
	from xpos.api.profiles import resolve_pos_profile

	pos = resolve_pos_profile(pos_profile)
	warehouse = _profile_warehouse(pos, warehouse)
	price_list = price_list or pos.selling_price_list
	today = nowdate()

	item = frappe.get_cached_doc("Item", item_code)
	result = {
		"item_code": item.name,
		"item_name": item.item_name,
		"local_item_name": item.get("local_item_name"),
		"description": item.description,
		"stock_uom": item.stock_uom,
		"image": item.image,
		"item_group": item.item_group,
		"brand": item.brand,
		"has_batch_no": item.has_batch_no,
		"has_serial_no": item.has_serial_no,
		"has_variants": item.has_variants,
		"is_stock_item": item.is_stock_item,
		"max_discount": item.max_discount,
		"allow_negative_stock": item.allow_negative_stock,
	}

	result["is_made_to_order"] = int(item_code in made_to_order_items(pos_profile))

	# The qty dialog opens in the item's sale unit, priced for this customer.
	unit = sale_unit(item_code, price_list, customer=customer)
	result.update(unit, price_list_rate=unit["rate"])

	result["actual_qty"] = get_stock_qty(item_code, warehouse, pos_profile=pos_profile) if warehouse else 0

	batches = []
	if item.has_batch_no and warehouse:
		pending_batches = get_pending_batch_qty(warehouse, pos_profile)
		for b in _get_batch_data(item_code, warehouse, today):
			batch_no = b["batch_no"]
			batches.append(
				{
					"batch_no": batch_no,
					"qty": flt(b.get("batch_qty", 0)) - pending_batches.get(batch_no, 0.0),
					"expiry_date": b.get("expiry_date"),
					"manufacturing_date": b.get("manufacturing_date"),
				}
			)
	result["batches"] = batches

	serial_numbers = []
	if item.has_serial_no and warehouse:
		rows = frappe.get_all(
			"Serial No",
			filters={
				"item_code": item_code,
				"status": "Active",
				"warehouse": warehouse,
			},
			fields=["name"],
		)
		serial_numbers = [r.name for r in rows]
	result["serial_numbers"] = serial_numbers

	uoms = frappe.get_all(
		"UOM Conversion Detail",
		filters={"parent": item_code},
		fields=["uom", "conversion_factor"],
		order_by="idx asc",
	)
	stock_uom_exists = any(u.get("uom") == item.stock_uom for u in uoms)
	if not stock_uom_exists:
		uoms.insert(0, {"uom": item.stock_uom, "conversion_factor": 1.0})
	result["uoms"] = uoms

	barcodes = frappe.get_all(
		"Item Barcode",
		filters={"parent": item_code},
		fields=["barcode", "uom"],
	)
	result["item_barcode"] = barcodes

	return result


@frappe.whitelist()
def get_item_variants(
	pos_profile: str,
	parent_item_code: str,
	price_list: str | None = None,
	customer: str | None = None,
):
	"""Return all variants of a template item with attribute metadata."""
	pos = frappe.get_cached_doc("POS Profile", pos_profile)
	price_list = price_list or pos.selling_price_list
	warehouse = pos.warehouse

	variants = frappe.get_all(
		"Item",
		filters={"variant_of": parent_item_code, "disabled": 0},
		fields=[
			"name as item_code",
			"item_name",
			"local_item_name",
			"description",
			"stock_uom",
			"image",
			"item_group",
			"has_batch_no",
			"has_serial_no",
			"is_stock_item",
			"brand",
			"max_discount",
		],
		order_by="item_name asc",
	)

	if not variants:
		return {"variants": [], "attributes_meta": {}}

	for v in variants:
		v["rate"] = selling_price(v["item_code"], price_list)
		v["actual_qty"] = (
			get_stock_qty(v["item_code"], warehouse, pos_profile=pos_profile) if warehouse else 0
		)

	from collections import defaultdict

	variant_codes = [v["item_code"] for v in variants]
	attr_rows = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", variant_codes]},
		fields=["parent", "attribute", "attribute_value"],
	)

	attributes_meta = defaultdict(set)
	item_attr_map = defaultdict(list)
	for row in attr_rows:
		attributes_meta[row.attribute].add(row.attribute_value)
		item_attr_map[row.parent].append(
			{
				"attribute": row.attribute,
				"attribute_value": row.attribute_value,
			}
		)

	attributes_meta = {k: sorted(v) for k, v in attributes_meta.items()}
	for v in variants:
		v["item_attributes"] = item_attr_map.get(v["item_code"], [])

	return {"variants": variants, "attributes_meta": attributes_meta}


@frappe.whitelist()
def get_item_attributes(item_code: str):
	"""Get item attribute definitions for variant selection."""
	return frappe.get_all(
		"Item Attribute",
		fields=["name", "attribute_name"],
		filters={
			"name": [
				"in",
				[
					attr.attribute
					for attr in frappe.get_all(
						"Item Variant Attribute",
						fields=["attribute"],
						filters={"parent": item_code},
					)
				],
			]
		},
	)


@frappe.whitelist()
def get_stock_availability(items: str | list, warehouse: str | None = None, pos_profile: str | None = None):
	"""Bulk-fetch stock for multiple items.

	Accepts two calling conventions:
	1. items = JSON list of item-code strings + warehouse as a separate param.
	2. items = JSON list of dicts with item_code, warehouse, and optional batch_no.

	Returns:
	        list of {"item_code": str, "actual_qty": float}
	"""
	if isinstance(items, str):
		items = json.loads(items)
	if not items:
		return []

	use_pos_deduction = bool(pos_profile and get_invoice_type() == "POS Invoice")
	pending_map: dict[str, float] = {}
	if use_pos_deduction and warehouse:
		wh_list = [warehouse]
		if frappe.db.get_value("Warehouse", warehouse, "is_group"):
			wh_list = frappe.db.get_descendants("Warehouse", warehouse) or []
		all_item_codes = []
		for d in items:
			if isinstance(d, str):
				all_item_codes.append(d)
			elif d.get("item_code"):
				all_item_codes.append(d.get("item_code"))
		pending_map = _get_pending_pos_qty_map(wh_list, item_codes=all_item_codes)

	results = []
	for d in items:
		if isinstance(d, str):
			item_code = d
			item_warehouse = warehouse
			batch_no = ""
		else:
			item_code = d.get("item_code")
			item_warehouse = d.get("warehouse") or warehouse
			batch_no = d.get("batch_no", "")

		if not item_code or not item_warehouse:
			continue

		if batch_no:
			from erpnext.stock.doctype.batch.batch import get_batch_qty

			qty = flt(get_batch_qty(batch_no, item_warehouse))
			if use_pos_deduction:
				qty -= get_pending_batch_qty(item_warehouse, pos_profile).get(batch_no, 0.0)
		else:
			qty = flt(get_stock_qty(item_code, item_warehouse))
			if use_pos_deduction:
				qty -= pending_map.get(item_code, 0.0)

		results.append({"item_code": item_code, "actual_qty": qty})

	return results


@frappe.whitelist()
def get_price_for_uom(
	item_code: str,
	uom: str,
	pos_profile: str | None = None,
	price_list: str | None = None,
	customer: str | None = None,
):
	"""Return the price for a specific UOM: its own Item Price, else the stock-UOM price × factor."""
	if not price_list and pos_profile:
		price_list = frappe.db.get_value("POS Profile", pos_profile, "selling_price_list")
	if not price_list:
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
	return {"rate": selling_price(item_code, price_list, uom=uom, customer=customer)}


def get_item_sales_ranking(company: str, metric: str) -> dict[str, int]:
	"""Lifetime company sales; returns net revenue, and consolidated tickets count once."""
	if metric not in {"last_purchase", "revenue", "transactions"}:
		frappe.throw(_("Invalid product ranking"))
	# ``metric`` is one of the three column names checked above; company is a parameter.
	rows = frappe.db.sql(  # nosemgrep: frappe-sql-format-injection
		f"""
		SELECT item_code, MAX(CASE WHEN is_return = 0 THEN posted END) AS last_purchase,
		SUM(base_net_amount) AS revenue,
		COUNT(DISTINCT CASE WHEN is_return = 0 THEN ticket END) AS transactions
		FROM (
		 SELECT i.item_code, TIMESTAMP(s.posting_date,s.posting_time) AS posted,
		 s.is_return, i.base_net_amount, CONCAT('SI:',s.name) AS ticket
		 FROM `tabSales Invoice Item` i JOIN `tabSales Invoice` s ON i.parent = s.name
		 WHERE s.docstatus = 1 AND s.company = %(company)s AND IFNULL(s.is_consolidated,0) = 0
		 UNION ALL
		 SELECT i.item_code, TIMESTAMP(s.posting_date,s.posting_time), s.is_return,
		 i.base_net_amount, CONCAT('POS:',s.name)
		 FROM `tabPOS Invoice Item` i JOIN `tabPOS Invoice` s ON i.parent = s.name
		 WHERE s.docstatus = 1 AND s.company = %(company)s
		) sales GROUP BY item_code ORDER BY {metric} DESC, item_code ASC
	""",
		{"company": company},
		as_dict=True,
	)
	return {row.item_code: index for index, row in enumerate(rows)}


def get_stock_qty_map(item_codes: list[str], warehouse: str, pos_profile: str | None = None):
	"""Read a catalog page's stock together, preserving pending POS deductions."""
	if not item_codes or not warehouse:
		return {}
	warehouses = [warehouse]
	if frappe.db.get_value("Warehouse", warehouse, "is_group"):
		warehouses = frappe.db.get_descendants("Warehouse", warehouse) or []
	Bin = DocType("Bin")
	rows = (
		frappe.qb.from_(Bin)
		.select(Bin.item_code, Sum(Bin.actual_qty).as_("actual_qty"))
		.where(Bin.item_code.isin(item_codes))
		.where(Bin.warehouse.isin(warehouses))
		.groupby(Bin.item_code)
		.run(as_dict=True)
	)
	stock = {row.item_code: flt(row.actual_qty) for row in rows}
	if pos_profile and get_invoice_type() == "POS Invoice":
		pending = _get_pending_pos_qty_map(warehouses, item_codes=item_codes)
		for code in item_codes:
			stock[code] = stock.get(code, 0) - pending.get(code, 0)
	return stock


def get_stock_qty(item_code: str, warehouse: str, pos_profile: str | None = None):
	"""Get actual qty from Bin, supporting warehouse groups."""
	if not warehouse:
		return 0

	warehouses = [warehouse]
	if frappe.db.get_value("Warehouse", warehouse, "is_group"):
		warehouses = frappe.db.get_descendants("Warehouse", warehouse) or []

	from frappe.query_builder import DocType
	from frappe.query_builder.functions import Sum

	Bin = DocType("Bin")
	rows = (
		frappe.qb.from_(Bin)
		.select(Sum(Bin.actual_qty).as_("actual_qty"))
		.where(Bin.item_code == item_code)
		.where(Bin.warehouse.isin(warehouses))
		.run(as_dict=True)
	)
	bin_qty = flt(rows[0].actual_qty) if rows else 0

	if pos_profile and get_invoice_type() == "POS Invoice":
		pending_map = _get_pending_pos_qty_map(warehouses, item_codes=[item_code])
		bin_qty -= pending_map.get(item_code, 0.0)

	return bin_qty


def get_pending_batch_qty(warehouse: str, pos_profile: str | None) -> dict[str, float]:
	"""Return batch_no -> qty already sold on unconsolidated POS Invoices."""

	if not warehouse or not pos_profile or get_invoice_type() != "POS Invoice":
		return {}

	warehouses = [warehouse]
	if frappe.db.get_value("Warehouse", warehouse, "is_group"):
		warehouses = frappe.db.get_descendants("Warehouse", warehouse) or []

	pending: dict[str, float] = {}
	for (batch_no, _wh), qty in get_pending_pos_batch_qty_map(warehouses).items():
		pending[batch_no] = pending.get(batch_no, 0.0) + qty

	return pending


def _get_pending_pos_qty_map(
	warehouses: list[str],
	item_codes: list[str] | None = None,
) -> dict[str, float]:
	"""Return qty sold in submitted but unconsolidated POS Invoices.

	Returns a dict mapping item_code -> total pending qty across the
	given warehouses.  Only submitted (docstatus=1) POS Invoices that
	have not yet been consolidated are considered.
	"""
	from frappe.query_builder import DocType
	from frappe.query_builder.functions import Sum

	POSInv = DocType("POS Invoice")
	POSItem = DocType("POS Invoice Item")

	query = (
		frappe.qb.from_(POSItem)
		.join(POSInv)
		.on(POSItem.parent == POSInv.name)
		.select(
			POSItem.item_code,
			Sum(POSItem.stock_qty).as_("total_qty"),
		)
		.where(POSInv.docstatus == 1)
		.where((POSInv.consolidated_invoice == "") | (POSInv.consolidated_invoice.isnull()))
		.where(POSItem.warehouse.isin(warehouses))
		.groupby(POSItem.item_code)
	)

	if item_codes:
		query = query.where(POSItem.item_code.isin(item_codes))

	rows = query.run(as_dict=True)
	return {r.item_code: flt(r.total_qty) for r in rows}


def get_pending_pos_batch_qty_map(
	warehouses: list[str],
	batch_nos: list[str] | None = None,
) -> dict[tuple[str, str], float]:
	"""
	Return qty sold per batch in submitted but unconsolidated POS Invoices.
	"""

	if not warehouses:
		return {}

	POSInv = DocType("POS Invoice")
	POSItem = DocType("POS Invoice Item")

	query = (
		frappe.qb.from_(POSItem)
		.join(POSInv)
		.on(POSItem.parent == POSInv.name)
		.select(
			POSItem.batch_no,
			POSItem.warehouse,
			Sum(POSItem.stock_qty).as_("total_qty"),
		)
		.where(POSInv.docstatus == 1)
		.where((POSInv.consolidated_invoice == "") | (POSInv.consolidated_invoice.isnull()))
		.where(POSItem.warehouse.isin(warehouses))
		.where(POSItem.batch_no.notnull())
		.where(POSItem.batch_no != "")
		.groupby(POSItem.batch_no, POSItem.warehouse)
	)

	if batch_nos:
		query = query.where(POSItem.batch_no.isin(batch_nos))

	rows = query.run(as_dict=True)
	return {(r.batch_no, r.warehouse): flt(r.total_qty) for r in rows}


def _profile_warehouse(pos, warehouse: str | None = None) -> str | None:
	"""``warehouse`` if it is the profile's own or one under it, else refuse.

	Stands in for the warehouse check ERPNext's ``get_batch_qty`` makes
	(``require_user_permission``): a cashier reads stock where their register sells.
	"""
	if not warehouse or warehouse == pos.warehouse:
		return pos.warehouse
	if pos.warehouse and frappe.db.get_value("Warehouse", pos.warehouse, "is_group"):
		if warehouse in (frappe.db.get_descendants("Warehouse", pos.warehouse) or []):
			return warehouse
	frappe.throw(
		_("POS Profile {0} does not sell from warehouse {1}.").format(pos.name, warehouse),
		frappe.PermissionError,
	)


def _get_batch_data(item_code: str, warehouse: str, today: str | None = None):
	"""Fetch available (non-expired) batches for an item in warehouse.

	ERPNext v15+ moves batched stock through a Serial and Batch Bundle, so the
	Stock Ledger Entry's own ``batch_no`` is empty and summing it found nothing
	(MuleCity-86ea). ERPNext's ``get_batch_qty`` reads the bundle entries and the
	legacy ``sle.batch_no`` rows together, ordered by the Stock Settings pick
	order (FIFO / LIFO / Expiry). ``for_stock_levels`` keeps it from taking the
	unconsolidated POS Invoice qty off: ``get_pending_batch_qty`` does that here.
	The shared cashier login has no read on Batch or the bundle. ERPNext 16.62's
	``get_batch_qty`` refuses it (``has_permission("Batch", "select")``), so this
	reads through the function that one wraps, as ERPNext's own returns and
	reservations do. The caller, ``get_item_detail``, has checked the cashier's
	seat on the profile and held the warehouse to the profile's (erpnext-app-6gst).
	"""
	today = today or nowdate()
	try:
		from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import (
			get_batch_qty_for_stock,
		)
	except ImportError:  # an ERPNext before the wrapper checked permissions
		from erpnext.stock.doctype.batch.batch import get_batch_qty as get_batch_qty_for_stock

	rows = get_batch_qty_for_stock(item_code=item_code, warehouse=warehouse, for_stock_levels=True) or []

	qty_by_batch: dict[str, float] = {}
	for row in rows:
		if row.get("warehouse") and row.get("warehouse") != warehouse:
			continue
		batch_no = row.get("batch_no")
		if batch_no:
			qty_by_batch[batch_no] = qty_by_batch.get(batch_no, 0.0) + flt(row.get("qty"))

	if not qty_by_batch:
		return []

	meta = {
		b.name: b
		for b in frappe.get_all(
			"Batch",
			filters={"name": ("in", list(qty_by_batch))},
			fields=["name", "expiry_date", "manufacturing_date"],
		)
	}

	result = []
	for batch_no, batch_qty in qty_by_batch.items():
		if batch_qty <= 0:
			continue
		batch = meta.get(batch_no) or frappe._dict()
		if batch.expiry_date and getdate(batch.expiry_date) < getdate(today):
			continue

		result.append(
			{
				"batch_no": batch_no,
				"batch_qty": batch_qty,
				"expiry_date": batch.expiry_date,
				"manufacturing_date": batch.manufacturing_date,
			}
		)
	return result


def resolve_scale_barcode(barcode: str):
	"""Decode a scale barcode into an item and its weighed quantity."""
	from xpos.x_pos.api.item_processing.barcode import (
		get_scale_barcode_settings,
		parse_scale_barcode_data,
	)

	data = parse_scale_barcode_data(barcode)
	if not data or not data.get("item_code"):
		return None

	settings = get_scale_barcode_settings()
	weight_configured = (
		settings and cint(settings.weight_starting_digit) and cint(settings.weight_total_digits)
	)
	if weight_configured and data.get("qty") is None:
		return None

	decoded = data["item_code"]
	item_code = None
	uom = None

	if frappe.db.exists("Item", decoded):
		item_code = decoded
	else:
		row = frappe.db.get_value(
			"Item Barcode", {"barcode": decoded}, ["parent as item_code", "uom"], as_dict=True
		)
		if row:
			item_code = row.item_code
			uom = row.uom

	if not item_code:
		return None

	item = frappe.get_cached_doc("Item", item_code)
	qty = flt(data.get("qty"))

	return {
		"item_code": item.name,
		"item_name": item.item_name,
		"local_item_name": item.get("local_item_name"),
		"barcode": barcode,
		"uom": uom or item.stock_uom,
		"stock_uom": item.stock_uom,
		"has_batch_no": item.has_batch_no,
		"has_serial_no": item.has_serial_no,
		"is_stock_item": item.is_stock_item,
		"image": item.image,
		"qty": qty,
		"is_scale_barcode": True,
		"scale_price": flt(data["price"]) if data.get("price") is not None else None,
	}
