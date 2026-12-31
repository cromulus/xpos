/**
 * Delivery priced at the till (Mule City, MuleCity-6nb1).
 *
 * Why: the site quotes delivery (xpos.api.delivery, backed by its hooks). While
 * the till is offline it cannot ask, so it prices from what it cached: the
 * site's policy and each customer's standing charge and addresses' miles.
 *
 * What: `deliveryLine` / `deliveryCharge` mirror the site's pure functions
 * (the site app's delivery charge module): since MuleCity-bi3t the line is
 * sold by the mile, unit "Mile", at the band's rate a mile; since MuleCity-qgvv
 * (Bill 2026-11-05: "lets not round deliveries, or, round to pennies. if it's
 * 1.5 miles, it's $7.50.") qty = the miles to the tenth and the charge is
 * qty x rate to the cent, never rounded to dollars. When that comes to less than
 * `minimum_charge` (Bill 2026-11-17: "yes. minimum of $30."), the flat minimum,
 * qty 1 in the item's own unit; a customer's own rate a mile floors only at
 * `per_mile_minimum` (MuleCity-8uke, w306). `quoteOffline` mirrors its
 * precedence (pricing/delivery_charge.py quote_line): no charge, then the
 * standing charge, then the customer's own rate a mile (MuleCity-ua51, Bill
 * 2026-11-05: "if there is a historical delivery price, or historical price per
 * mile, that stays. otherwise we use the default."), then the address's miles,
 * else the clerk types it. All are checked against the site's own shared cases
 * (tests/fixtures/delivery_charge_vectors.json: cases, per_mile_cases, quote_cases,
 * whose description is the line's text).
 * `cartWeight` weighs the load as ERPNext does (weight_per_unit x stock qty).
 */

export interface DeliveryPolicy {
	rate_per_mile: number;
	/** The default charge is never below this; the site has sent it since 2026-11 (MuleCity-8uke). */
	minimum_charge?: number;
	/** A customer's own rate a mile is never below this (it is not raised to minimum_charge). */
	per_mile_minimum?: number;
	/**
	 * Retired: the flat `local_charge` under `local_miles`. Read only for a policy
	 * the till cached before the site sent the minimums (MuleCity-w306); today's
	 * site still sends them for older tills, with other values.
	 */
	local_miles?: number;
	local_charge?: number;
	bands: { min_lb: number; pct: number }[];
	/** The delivery line's item (from xpos.api.delivery.get_delivery_policy). */
	item_code?: string;
	item?: { item_code: string; item_name: string; stock_uom: string; item_group?: string };
	/** Customers a delivery never goes to: the profile defaults and the site's walk-in accounts (MuleCity-qajl). */
	walk_in_customers?: string[];
}

export interface DeliveryAddress {
	/** Empty for an address typed at the till while offline (made when the sale syncs). */
	name: string;
	address_line1: string;
	city: string;
	miles: number | null;
	/** The Address's own source (the site's lookup "routes", "manual", or TYPED_OFFLINE). */
	miles_source: string | null;
	// Cached for the offline picker (MuleCity-qajl.4); older cached rows lack them.
	title?: string | null;
	address_line2?: string | null;
	state?: string | null;
	pincode?: string | null;
	is_primary_address?: boolean;
	is_shipping_address?: boolean;
	/** "Shipping" or "Billing": a customer's only Shipping address is used without asking (MuleCity-qajl). */
	address_type?: string | null;
	/** Where it is on a map (MuleCity-gvxs fills them later); null until then. */
	latitude?: number | null;
	longitude?: number | null;
}

/** Where a sale's delivery miles came from at the till: the Address's, or typed by the clerk. */
export type DeliveryMilesSource = "address" | "manual";

/** A customer's delivery details (xpos_delivery on the customer row). */
export interface CustomerDelivery {
	standing_charge: number;
	no_charge: boolean;
	/** The customer's own rate a mile (MuleCity-ua51); older sites send none. */
	rate_per_mile?: number;
	addresses: DeliveryAddress[];
}

export type QuoteSource = "exception" | "standing" | "per_mile" | "miles" | "none";

/** A quote priced from the address's miles: the default, or the customer's own rate a mile. */
export function pricedByMiles(quote: Pick<DeliveryQuote, "source">): boolean {
	return quote.source === "miles" || quote.source === "per_mile";
}

export interface DeliveryQuote {
	/** Null when the clerk must type the charge. */
	amount: number | null;
	/**
	 * The delivery line (MuleCity-bi3t, qgvv): by the mile, qty = the miles to the tenth in uom
	 * MILE_UOM at `rate` a mile; a standing, free or minimum charge is qty 1 with
	 * uom null (the item's own unit). Older sites send none: qty 1 at amount.
	 */
	qty?: number;
	uom?: string | null;
	rate?: number | null;
	source: QuoteSource;
	rule: string | null;
	miles: number | null;
	miles_source: string | null;
	band: number | null;
	description: string;
}

/** Miles typed at the till for an address made while offline (the site flags them). */
export const TYPED_OFFLINE = "manual_offline";

/** The unit the delivery line is sold in by the mile (an ERPNext UOM the site ensures). */
export const MILE_UOM = "Mile";

/**
 * The miles the line bills: to the tenth, halves up (12.37 -> 12.4; 17.9 stays 17.9),
 * the site's billed_miles. Never rounded down to a whole mile (MuleCity-qgvv); float
 * noise (16.999999999999) is not a tenth less.
 */
export function billedMiles(miles: number | null | undefined): number {
	return Math.max(Math.floor((Number(miles) || 0) * 10 + 0.5 + 1e-9) / 10, 0);
}

/**
 * To the cent, halves up, as ERPNext rounds a line (57.1 x 3.75 = 214.125 -> 214.13).
 * The product is tidied to 6 places of cents first, so float noise
 * (214.12499999999997) cannot drop the half cent; the site's _cents.
 */
export function cents(amount: number): number {
	return Math.floor(Number((amount * 100).toFixed(6)) + 0.5) / 100;
}

export interface DeliveryLine {
	qty: number;
	/** MILE_UOM by the mile; null for the flat minimum (the item's own unit). */
	uom: string | null;
	rate: number;
	amount: number;
	per_mile: boolean;
}

/** 1-based weight band: the last band whose minimum the load reaches. */
export function bandOf(policy: DeliveryPolicy, weightLb: number): number {
	let band = 1;
	policy.bands.forEach((b, i) => {
		if (weightLb >= b.min_lb) band = i + 1;
	});
	return band;
}

/** `qty` miles at `rate`, or the flat `minimum` (qty 1, the item's own unit) when they come to less. */
function lineWithMinimum(qty: number, rate: number, minimum: number): DeliveryLine {
	const amount = cents(qty * rate);
	if (amount < minimum) return { qty: 1, uom: null, rate: minimum, amount: minimum, per_mile: false };
	return { qty, uom: MILE_UOM, rate, amount, per_mile: true };
}

/** The delivery line for a load of `weightLb` driven `miles` one way (the site's delivery_line). */
export function deliveryLine(policy: DeliveryPolicy, miles: number, weightLb: number): DeliveryLine {
	const pct = policy.bands[bandOf(policy, weightLb) - 1].pct;
	const qty = billedMiles(miles);
	const rate = cents((policy.rate_per_mile * pct) / 100);
	// A policy cached before the minimum: its own rule, the flat local charge under its local miles.
	if (policy.minimum_charge == null && policy.local_charge != null && miles < (policy.local_miles ?? 0))
		return { qty: 1, uom: null, rate: policy.local_charge, amount: policy.local_charge, per_mile: false };
	return lineWithMinimum(qty, rate, policy.minimum_charge ?? policy.local_charge ?? 0);
}

/**
 * The line for a customer's own rate a mile (the site's per_mile_line, MuleCity-ua51):
 * the miles at that rate whatever the load weighs, never below `per_mile_minimum`
 * and never raised to the default's `minimum_charge`.
 */
export function perMileLine(policy: DeliveryPolicy, miles: number, ratePerMile: number): DeliveryLine {
	const qty = billedMiles(miles);
	const rate = cents(Number(ratePerMile));
	return lineWithMinimum(qty, rate, policy.per_mile_minimum ?? policy.local_charge ?? 0);
}

/** Dollar delivery charge for a load of `weightLb` driven `miles` one way. */
export function deliveryCharge(policy: DeliveryPolicy, miles: number, weightLb: number): number {
	return deliveryLine(policy, miles, weightLb).amount;
}

/** $30, $5, $12.50: whole dollars without cents, as the site words a minimum. */
function dollars(amount: number): string {
	const digits = Number.isInteger(amount) ? 0 : 2;
	return `$${amount.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

/** Whole pounds, a half to the even pound, as the site's Python format rounds them (1,612.5 -> 1,612). */
function wholePounds(weightLb: number): string {
	const down = Math.floor(weightLb);
	const up = weightLb - down > 0.5 || (weightLb - down === 0.5 && down % 2 === 1);
	return (down + (up ? 1 : 0)).toLocaleString("en-US");
}

/** The site's quote, worked out at the till from cached details (same precedence and wording). */
export function quoteOffline(
	policy: DeliveryPolicy,
	customer: CustomerDelivery | null | undefined,
	address: DeliveryAddress,
	weightLb: number,
): DeliveryQuote {
	const miles = address.miles || null;
	const base = { rule: null, miles, miles_source: address.miles_source || null, band: null, qty: 1, uom: null };
	if (customer?.no_charge)
		return { ...base, amount: 0, rate: 0, source: "exception", rule: "No delivery charge", description: "No delivery charge (standing exception)" };
	if ((customer?.standing_charge || 0) > 0)
		return { ...base, amount: customer!.standing_charge, rate: customer!.standing_charge, source: "standing", rule: "Standing delivery charge", description: "Standing rate" };
	if (miles && miles > 0 && (customer?.rate_per_mile || 0) > 0) {
		const line = perMileLine(policy, miles, customer!.rate_per_mile!);
		return {
			...base,
			amount: line.amount,
			qty: line.qty,
			uom: line.uom,
			rate: line.rate,
			source: "per_mile",
			rule: "Customer's rate a mile",
			description: line.uom ? `${miles} mi at $${line.rate.toFixed(2)} a mile (customer's rate)` : `${miles} mi, ${dollars(line.rate)} minimum (customer's rate a mile)`,
		};
	}
	if (miles && miles > 0) {
		const band = bandOf(policy, weightLb);
		const line = deliveryLine(policy, miles, weightLb);
		return {
			...base,
			amount: line.amount,
			qty: line.qty,
			uom: line.uom,
			rate: line.rate,
			source: "miles",
			rule: "Miles from HQ",
			band,
			description: line.uom ? `${miles} mi, band ${band} (${wholePounds(weightLb)} lb)` : `${miles} mi, ${dollars(line.rate)} minimum`,
		};
	}
	return { ...base, amount: null, rate: null, source: "none", description: "No miles for this address; type the delivery charge" };
}

/** The load's weight as ERPNext sums it: weight_per_unit x qty x conversion factor, per line. */
export function cartWeight(
	lines: { item_code: string; qty: number; conversion_factor?: number }[],
	weightOf: (itemCode: string) => number,
): number {
	return lines.reduce((sum, line) => sum + (weightOf(line.item_code) || 0) * line.qty * (line.conversion_factor || 1), 0);
}

/** "Street, Town" for the picker. */
export function describeAddress(address: Pick<DeliveryAddress, "address_line1" | "city">): string {
	return [address.address_line1, address.city].filter(Boolean).join(", ");
}

/** "Street, line 2, Town, State ZIP": the whole address, for the picker and the receipt. */
export function fullAddress(
	address: Pick<DeliveryAddress, "address_line1" | "city"> & Partial<Pick<DeliveryAddress, "address_line2" | "state" | "pincode">>,
): string {
	const region = [address.state, address.pincode].filter(Boolean).join(" ");
	return [address.address_line1, address.address_line2, address.city, region].filter(Boolean).join(", ");
}

/**
 * The address the picker starts on (Bill 2026-10-01, MuleCity-qajl.3): the
 * customer's shipping address (primary shipping first), else their primary
 * address, else the first listed (the site lists shipping, then primary, first).
 */
export function defaultDeliveryAddress<T extends DeliveryAddress>(addresses: T[]): T | null {
	return (
		addresses.find((a) => a.is_shipping_address && a.is_primary_address) ||
		addresses.find((a) => a.is_shipping_address) ||
		addresses.find((a) => a.is_primary_address) ||
		addresses[0] ||
		null
	);
}

/** Addresses whose title, street, town, state or ZIP contain every word typed. */
export function searchAddresses<T extends DeliveryAddress>(addresses: T[], term: string): T[] {
	const words = term.toLowerCase().split(/\s+/).filter(Boolean);
	if (!words.length) return addresses;
	return addresses.filter((a) => {
		const text = [a.title, a.address_line1, a.address_line2, a.city, a.state, a.pincode].filter(Boolean).join(" ").toLowerCase();
		return words.every((word) => text.includes(word));
	});
}

/**
 * A delivery needs a real customer (Bill 2026-10-01 22:52, MuleCity-qajl): none
 * for no customer, the POS Profile's default (walk-in) customer, or the site's
 * own walk-in accounts (Mule City: Walk-In Customer and FilePro's CASH 338),
 * which ride on the cached policy. The server refuses them too.
 */
export function isWalkInCustomer(
	customer: string | null | undefined,
	policy: Pick<DeliveryPolicy, "walk_in_customers"> | null | undefined,
	defaultCustomer?: string | null,
): boolean {
	if (!customer) return true;
	if (defaultCustomer && customer === defaultCustomer) return true;
	return !!policy?.walk_in_customers?.includes(customer);
}

/**
 * "Add delivery" is offered for a named, non-walk-in customer on a sale (not a
 * return) when the site quotes delivery, online or offline. Whether the customer
 * has an address does not matter: with none, the button opens the add-address form.
 */
export function deliveryOffered(opts: {
	policy: DeliveryPolicy | null | undefined;
	customer: string | null | undefined;
	defaultCustomer?: string | null;
	isReturnMode?: boolean;
}): boolean {
	if (!opts.policy?.item || opts.isReturnMode) return false;
	return !isWalkInCustomer(opts.customer, opts.policy, opts.defaultCustomer);
}

/** A Shipping-type address (a till- or desk-added delivery place; FilePro's are Billing). */
export function isShippingAddress(address: Pick<DeliveryAddress, "address_type">): boolean {
	return address.address_type === "Shipping";
}

/**
 * The address used without asking (Bill 2026-10-01 22:52): the customer's only
 * address; else their only Shipping address; else none (the clerk picks from
 * the list or adds one).
 */
export function autoDeliveryAddress<T extends DeliveryAddress>(addresses: T[]): T | null {
	if (addresses.length === 1) return addresses[0];
	const shipping = addresses.filter(isShippingAddress);
	return shipping.length === 1 ? shipping[0] : null;
}

/** An address added at the till while offline: its name is a local id until the sync makes it. */
export const LOCAL_ADDRESS_PREFIX = "LOCAL-ADDR-";

export function isLocalAddress(name: string | null | undefined): boolean {
	return !!name && name.startsWith(LOCAL_ADDRESS_PREFIX);
}

export function newLocalAddressId(): string {
	const random =
		typeof crypto !== "undefined" && "randomUUID" in crypto
			? crypto.randomUUID()
			: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
	return `${LOCAL_ADDRESS_PREFIX}${random}`;
}
