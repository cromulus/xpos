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
 *   next to the customer's (the card machine's slip is filed with it). The site's print
 *   format prints it; the till uses the list to offer "Customer copy" / "Store copy" on a
 *   reprint, and for its own offline receipt.
 *
 * Reads are reactive (siteExtensions): call them in a computed or a template.
 */
import { siteValue } from "@/services/siteExtensions";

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
