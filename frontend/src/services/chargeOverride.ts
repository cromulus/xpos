/**
 * Manager override for a refused charge: a site feature (xpos_site ``charge_override``:
 * ``{approvers, sale}`` method names). Off without it.
 *
 * The site refuses a charge sale over the customer's credit limit or past due
 * with ``CreditHoldValidationError``. The Pay dialog shows its message and a
 * "Manager override": a manager picks their name, types their PIN and the reason
 * (required, one line, at most ``MAX_REASON`` characters), and the same cart is
 * paid again through the site's ``sale`` method, which checks the reason and the
 * PIN and posts the sale under their approval, keeping the reason on the sale
 * (ar_credit_control ``reason``). The PIN goes in that one request only, as ``override_pwd``
 * (the site's and this till's error logs mask any "pwd" argument); it is never
 * part of the cart, so it is never queued or stored on this register.
 */
import { call } from "@/services/api";
import { requireSiteMethod } from "@/services/siteExtensions";
import type { RefusalInfo } from "@/utils/refusals";
import type { InvoiceData } from "@/types/pos.types";

export const CREDIT_HOLD = "CreditHoldValidationError";
export const OVERRIDE_REFUSED = "OverridePinError";
/** The longest typed reason the site keeps (ar_credit_control ``core.MAX_NOTE``). */
export const MAX_REASON = 100;

export interface OverrideApprover {
	user: string;
	full_name: string;
	has_pin: boolean;
}

/** The site refused this charge sale, and a manager may override it. */
export function isChargeRefusal(error: unknown): boolean {
	return (error as { excType?: string } | null)?.excType === CREDIT_HOLD;
}

/** Expected answers, shown in the dialog, kept out of the till's error log. */
export function isOverrideAnswer(refusal: RefusalInfo): boolean {
	return refusal.excType === CREDIT_HOLD || refusal.excType === OVERRIDE_REFUSED;
}

export function listApprovers(): Promise<OverrideApprover[]> {
	return call<OverrideApprover[]>(requireSiteMethod("charge_override.approvers"));
}

/** The typed reason on one line, as the site stores it ("" when blank). */
export function cleanReason(reason: string): string {
	return reason.split(/\s+/).filter(Boolean).join(" ");
}

/** Pay this cart again with a manager's PIN and typed reason; ``mix`` for a cart holding custom mixes. */
export function payWithOverride<T>(
	invoiceData: InvoiceData,
	approver: string,
	pin: string,
	reason: string,
	mix = false,
): Promise<T> {
	return call<T>(
		requireSiteMethod("charge_override.sale"),
		{ data: JSON.stringify(invoiceData), approver, override_pwd: pin, reason, mix: mix ? 1 : 0 },
		undefined,
		{ answers: isOverrideAnswer },
	);
}
