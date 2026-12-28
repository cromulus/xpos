/**
 * What the till calls each tender, and which tenders print a store copy (Mule City,
 * Bill 2026-12-28, MuleCity-tn49).
 *
 * Both come from the site's boot map (`xpos_site`), so the till never names a site's
 * Mode of Payment:
 * - `tender_labels`: { "<Mode of Payment>": "<label at the till>" }, e.g. Mule City's
 *   "Credit Card" (the standalone card machine) reads "Credit". The Mode of Payment's
 *   name is still what is saved; only what the cashier sees changes. No entry: its name.
 * - `store_copy_modes`: the Modes of Payment whose sale or payment prints a store copy
 *   next to the customer's (Mule City, MuleCity-kqqk: Cash, Check and "Credit Card"; Bill,
 *   "both customer and to keep in store"; not the card reader). The site's print format
 *   prints it; the till uses the list to offer "Customer copy" / "Store copy" on a
 *   reprint, and for its own offline receipt.
 * - `card_slip_modes`: the store-copy modes whose paper slip is filed with the store copy
 *   (the standalone card machine): their "Paid by" line adds "keep with the card slip".
 *
 * Reads are reactive (siteExtensions): call them in a computed or a template.
 */
import { siteValue } from "@/services/siteExtensions";
import { isCheckMode } from "@/utils/refundMethod";

export type ReceiptCopy = "customer" | "store";

/** The label the till shows for a Mode of Payment (its name when the site sets none). */
export function tenderLabel(mode: string | null | undefined): string {
	const name = String(mode ?? "");
	const labels = siteValue("tender_labels");
	if (labels && typeof labels === "object" && !Array.isArray(labels)) {
		const label = (labels as Record<string, unknown>)[name];
		if (typeof label === "string" && label.trim()) return label.trim();
	}
	return name;
}

/** The Modes of Payment whose sales and payments print a store copy. */
export function storeCopyModes(): string[] {
	const modes = siteValue("store_copy_modes");
	return Array.isArray(modes) ? modes.filter((m): m is string => typeof m === "string" && !!m) : [];
}

/** Whether a sale's payments print a store copy: a store-copy tender took a non-zero amount. */
export function paidWithStoreCopy(
	payments: { mode_of_payment?: string | null; amount?: number | string | null }[] | null | undefined,
	modes: string[] = storeCopyModes(),
): boolean {
	if (!modes.length || !payments?.length) return false;
	return payments.some((p) => modes.includes(String(p.mode_of_payment ?? "")) && Math.abs(Number(p.amount) || 0) >= 0.005);
}

/** The store-copy modes whose card machine slip is filed with the store copy. */
export function cardSlipModes(): string[] {
	const modes = siteValue("card_slip_modes");
	return Array.isArray(modes) ? modes.filter((m): m is string => typeof m === "string" && !!m) : [];
}

/** One "Paid by" line of a store copy: a store-copy tender, its till label and a check's number. */
export interface PaidByLine {
	mode: string;
	label: string;
	/** A check's number, else "". */
	reference: string;
	/** Unsigned. */
	amount: number;
	/** A return's money going back. */
	refund: boolean;
	/** The card machine: "keep with the card slip". */
	cardSlip: boolean;
}

/**
 * The store copy's "Paid by" lines, as the site's print format prints them (till_tenders
 * mule_card_slip): one a mode and check number, in the order paid, store-copy modes only, a
 * 0.00 row left out. `change` (given back from the cash) comes off the change legs' modes, else
 * off the first line that is neither a check nor the card machine.
 */
export function paidByLines(
	payments: { mode_of_payment?: string | null; amount?: number | string | null; reference_no?: string | null }[] | null | undefined,
	opts: {
		modes?: string[];
		slipModes?: string[];
		isReturn?: boolean;
		change?: number;
		changeLegs?: { mode_of_payment: string; base_amount?: number; amount?: number }[];
	} = {},
): PaidByLine[] {
	const modes = opts.modes ?? storeCopyModes();
	const slipModes = opts.slipModes ?? cardSlipModes();
	const rows = (payments || []).map((p) => ({
		mode: String(p.mode_of_payment ?? ""),
		amount: Number(p.amount) || 0,
		reference: isCheckMode(p.mode_of_payment) ? String(p.reference_no ?? "").trim() : "",
	}));
	let change = Math.max(0, Number(opts.change) || 0);
	const takeChange = (row: { amount: number }, upTo: number) => {
		const take = Math.min(upTo, Math.max(0, row.amount));
		row.amount = Math.round((row.amount - take) * 100) / 100;
		return take;
	};
	if (change > 0 && opts.changeLegs?.length) {
		for (const leg of opts.changeLegs) {
			const row = rows.find((r) => r.mode === leg.mode_of_payment && r.amount > 0);
			if (row) change -= takeChange(row, Number(leg.base_amount ?? leg.amount) || 0);
		}
	} else if (change > 0) {
		const row = rows.find((r) => r.amount > 0 && !isCheckMode(r.mode) && !slipModes.includes(r.mode));
		if (row) takeChange(row, change);
	}
	const lines: PaidByLine[] = [];
	for (const row of rows) {
		if (!modes.includes(row.mode) || Math.abs(row.amount) < 0.005) continue;
		let line = lines.find((l) => l.mode === row.mode && l.reference === row.reference);
		if (!line) {
			line = {
				mode: row.mode,
				label: tenderLabel(row.mode),
				reference: row.reference,
				amount: 0,
				refund: !!opts.isReturn || row.amount < 0,
				cardSlip: slipModes.includes(row.mode),
			};
			lines.push(line);
		}
		line.amount = Math.round((line.amount + Math.abs(row.amount)) * 100) / 100;
	}
	return lines;
}

/** "Paid by Check #1042" / "Refunded by Credit": a line's words before its amount. */
export function paidByText(line: PaidByLine): string {
	return `${line.refund ? "Refunded by" : "Paid by"} ${line.label}${line.reference ? ` #${line.reference}` : ""}`;
}
