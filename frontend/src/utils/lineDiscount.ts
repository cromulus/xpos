/**
 * A line's money discount, between what the cashier sees and what the server posts.
 *
 * The cart keeps a line's ``discount_amount`` as the discount on the whole line
 * (type $10 on 4 bags and the line shows -$10). The server posts it per unit
 * (``xpos.api.invoices.create_invoice``: ``rate = price_list_rate -
 * discount_amount``, then ``amount = rate × qty`` to the cent), so the cart
 * divides by the quantity before posting and multiplies when it loads a line
 * back from the server or the offline queue.
 *
 * The per-unit figure keeps the invoice line's rate precision (9 places for
 * per-pound feed). Where the division does not come out even ($10 over 3
 * bags), the last place is chosen so the line the server posts comes to the
 * cent the cart showed.
 */

import { roundTo } from "@/utils/numberFormat";

/** Discount per unit = line discount / |qty|, as the server takes it. */
function share(lineDiscount: number, qty: number, precision: number): number {
	return roundTo(Math.abs(lineDiscount) / Math.abs(qty), precision);
}

/** What the server posts for the line (before sign): |qty| × its rounded rate, to the cent. */
function postedLine(units: number, rate: number, perUnit: number, precision: number): number {
	return units * roundTo(rate - perUnit, precision);
}

/**
 * The per-unit discount to post for a line whose discount the cashier sees as
 * ``lineDiscount`` on ``qty`` units at ``rate`` (the price list rate the line
 * posts). The posted line comes to the cent the screen shows: ``|qty| × rate
 * − lineDiscount`` rounded to 2 places.
 */
export function perUnitDiscount(lineDiscount: number, qty: number, rate: number, precision: number): number {
	const units = Math.abs(qty);
	if (!lineDiscount || !units) return 0;
	const first = share(lineDiscount, qty, precision);
	// The line total as the cart shows it (CartItem's lineTotal).
	const shown = Math.round((units * rate - Math.abs(lineDiscount) + Number.EPSILON) * 100) / 100;
	const step = 10 ** -precision;
	// Nudge the last place until the posted line sits inside the shown cent,
	// clear of its edges so no rounding convention can move it to the next one.
	for (let k = 0; k <= 1000; k++) {
		for (const candidate of k ? [first - k * step, first + k * step] : [first]) {
			const perUnit = roundTo(candidate, precision);
			if (Math.abs(postedLine(units, rate, perUnit, precision) - shown) < 0.005 - 1e-7) return perUnit;
		}
	}
	return first;
}

/**
 * The line discount this line can post: ``lineDiscount`` itself when a per-unit
 * figure at ``precision`` posts the line the screen shows, else the nearest one
 * below it that does. At 2 places (GSC's invoice line rate) $6.66 off 4 bags at
 * $10 cannot post: 4 × $8.33 is $33.32 and 4 × $8.34 is $33.36, never the
 * $33.34 shown. The cart then shows $6.64 off and $33.36, which is what the
 * invoice charges (Beads erpnext-app-ialh); it never gives more than was typed.
 */
export function postableLineDiscount(
	lineDiscount: number,
	qty: number,
	rate: number,
	precision: number,
): number {
	const units = Math.abs(qty);
	const typed = Math.abs(lineDiscount || 0);
	if (!typed || !units) return lineDiscount || 0;
	const shown = Math.round((units * rate - typed + Number.EPSILON) * 100) / 100;
	// perUnitDiscount's own test: the posted line inside the shown cent, clear of its edges.
	const line = postedLine(units, rate, perUnitDiscount(typed, qty, rate, precision), precision);
	if (Math.abs(line - shown) < 0.005 - 1e-7) return lineDiscount;
	const step = 10 ** -precision;
	// The largest per-unit figure at ``precision`` that takes no more off than typed and
	// leaves the line clear of a half cent: 7.25 lb at $1.22 is $8.845, which Banker's
	// Rounding (GSC) posts as $8.84 and the cart would show as $8.85.
	const largest = Math.floor(typed / units / step + 1e-9);
	for (let k = largest; k >= 0; k--) {
		const perUnit = roundTo(k * step, precision);
		const candidate = postedLine(units, rate, perUnit, precision);
		const cents = Math.abs(candidate * 100 - Math.trunc(candidate * 100));
		if (Math.abs(cents - 0.5) < 1e-6) continue;
		// Not rounded to the cent: 12.5 lb at $0.67 is $8.375, and $1.125 off leaves the
		// $7.25 posted exactly, where $1.13 off would leave $7.245, on a cent's edge.
		return Math.sign(lineDiscount) * roundTo(units * rate - roundTo(candidate, 2), 9);
	}
	return 0;
}

/** The discount on the whole line for a per-unit discount the server posted. */
export function lineDiscountFromPerUnit(perUnit: number, qty: number): number {
	return Math.abs(perUnit || 0) * Math.abs(qty || 0);
}

/**
 * A line's net as the invoice posts it, to the cent, by the site's rounding
 * (``xpos.api.invoices``: ``rate = price_list_rate × (1 − pct/100)`` or
 * ``price_list_rate − per-unit discount`` at the line's rate precision, then
 * ``amount = rate × qty``). At GSC's 2 places a % line is priced per unit first:
 * 10% off 7 at $0.95 is $0.855 a unit, posted as $0.86 (the even cent), so $6.02,
 * where 10% off the $6.65 line showed $5.99 (Beads erpnext-app-6ds1). At Mule
 * City's 9 places the two agree to the cent.
 */
export function postedLineNet(
	qty: number,
	rate: number,
	discountPercentage: number,
	lineDiscount: number,
	precision: number,
): number {
	const units = Math.abs(qty || 0);
	let netRate = rate || 0;
	const pct = roundTo(discountPercentage || 0, 2);
	if (pct) {
		netRate = roundTo(netRate * (1 - pct / 100), precision);
	} else if (lineDiscount) {
		netRate = roundTo(netRate - perUnitDiscount(lineDiscount, qty, netRate, precision), precision);
	}
	const net = roundTo(units * netRate, 2);
	return qty < 0 ? -net : net;
}
