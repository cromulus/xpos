import { siteValue } from "@/services/siteExtensions";
import { usePosStore } from "@/stores/posStore";
import { call, showError, showInfo } from "@/services/api";
import { getCachedReceiptContext } from "@/services/dbBridge";
import { buildReceiptHtml } from "@/services/receiptTemplate";
import type { ReceiptSnapshot } from "@/types/pos.types";
import type { ReceiptCopy } from "@/utils/tenders";
import { __ } from "@/lib/translate";
import { extractErrorMessage, isNetworkError, isOnline } from "@/utils";

export interface PrintInvoiceOptions {
	format?: string;
	doctype?: "Sales Invoice" | "POS Invoice" | "Payment Entry";
	/**
	 * Print one copy only (a reprint, MuleCity-tn49): the site's print format reads it from
	 * Frappe's print settings as `xpos_copy`. Unset: every copy the format prints.
	 */
	copy?: ReceiptCopy;
}

/** Frappe's per-print settings JSON for one copy, or "" for the whole print. */
export function copySettings(copy: ReceiptCopy | undefined): string {
	return copy ? JSON.stringify({ xpos_copy: copy }) : "";
}

/**
 * Print an HTML document from a hidden iframe. Unlike window.open, this is not caught by
 * popup blockers after an await, and needs no network.
 */
export function printHtml(html: string): HTMLIFrameElement {
	const frame = document.createElement("iframe");
	frame.setAttribute("aria-hidden", "true");
	Object.assign(frame.style, {
		position: "fixed",
		right: "0",
		bottom: "0",
		width: "0",
		height: "0",
		border: "0",
	});
	frame.onload = () => {
		const win = frame.contentWindow;
		if (!win) return;
		win.onafterprint = () => setTimeout(() => frame.remove(), 0);
		// Give the logo a moment to load before the print dialog snapshots the page.
		setTimeout(() => {
			win.focus();
			win.print();
		}, 250);
	};
	frame.srcdoc = html;
	document.body.appendChild(frame);
	return frame;
}

/**
 * Shared invoice printing helpers used by the payment dialog (genuine receipt),
 * the terminal backup receipt, and the cashier settlement screen.
 */
export function usePrintInvoice() {
	const posStore = usePosStore();

	function resolveDoctype(): "Sales Invoice" | "POS Invoice" {
		return xpos.boot?.pos_settings?.invoice_type === "POS Invoice" ? "POS Invoice" : "Sales Invoice";
	}

	/**
	 * The network printer ERPNext prints to (a "Network Printer Settings" name), or "" when
	 * the site has none. A site's print app names it in the boot's site map
	 * (xpos_site `default_network_printer`).
	 */
	function networkPrinter(): string {
		const printer = siteValue("default_network_printer");
		return typeof printer === "string" ? printer : "";
	}

	/** Count this print, so later prints of the same receipt show as reprints. Best-effort. */
	function markPrinted(doctype: string, name: string) {
		call("xpos.api.print_formats.mark_invoice_printed", { doctype, name }).catch(() => {
			/* non-fatal: reprint control is best-effort */
		});
	}

	/** Open Frappe's print view in a new window and print it on this computer's printer. */
	function printInBrowser(doctype: string, name: string, printFormat: string, noLetterhead: number, settings = "") {
		const baseUrl = window.location.origin;
		const printUrl = `${baseUrl}/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(
			name,
		)}&format=${encodeURIComponent(printFormat)}&no_letterhead=${noLetterhead}${
			settings ? `&settings=${encodeURIComponent(settings)}` : ""
		}`;
		const printWindow = window.open(printUrl, "_blank");

		if (printWindow) {
			printWindow.onload = () => {
				printWindow.onafterprint = () => {
					printWindow.close();
				};
				setTimeout(() => {
					printWindow.print();
				}, 500);
				markPrinted(doctype, name);
			};
		} else {
			window.open(printUrl, "_blank");
		}
	}

	/**
	 * Whether a failed call never got an answer from ERPNext: the till lost its connection,
	 * or something in between (e.g. the proxy, with ERPNext down) answered with a page that
	 * is not an API response.
	 */
	function erpnextUnreachable(error: unknown): boolean {
		return isNetworkError(error) || error instanceof SyntaxError;
	}

	/**
	 * Ask ERPNext to print the invoice on the network printer.
	 * Returns "printed", or "local" when the ticket should print here instead.
	 * Throws for any other failure; the ticket did not print and must not print here.
	 */
	async function printOnNetworkPrinter(
		printer: string,
		doctype: string,
		name: string,
		printFormat: string,
		noLetterhead: number,
		settings = "",
	): Promise<"printed" | "local"> {
		let result: { status?: string } | undefined;
		try {
			result = await call<{ status?: string }>("xpos.api.printing.print_on_network_printer", {
				doctype,
				name,
				printer_setting: printer,
				print_format: printFormat,
				no_letterhead: noLetterhead,
				...(settings ? { settings } : {}),
			});
		} catch (error) {
			if (erpnextUnreachable(error)) return "local"; // XPOS is effectively offline
			throw error;
		}
		if (result?.status === "print_server_unreachable") {
			showInfo(__("Could not reach the print server; printing here instead."));
			return "local";
		}
		markPrinted(doctype, name);
		return "printed";
	}

	/**
	 * Print a server-side invoice (Save & Print, backup receipts, Order History reprints).
	 *
	 * Routing: print here only when the print server is down and ERPNext can't reach
	 * it, or XPOS itself is offline. So when the site has a network printer
	 * (xpos_site `default_network_printer`):
	 * - XPOS offline, or ERPNext never answers → print here through the browser.
	 * - ERPNext answers that the print server is unreachable → notice, then print here.
	 * - ERPNext prints it → nothing opens here.
	 * - Any other failure (no Print permission, bad print format, printer error) → show the
	 *   error and do NOT print here; the cashier reprints once it is fixed.
	 * With no network printer the ticket prints here, as before. Sales saved offline never
	 * reach this function; they print XPOS's own offline receipt (printReceiptOffline).
	 */
	async function printInvoice(invoiceName: string, options: PrintInvoiceOptions = {}) {
		try {
			const printFormat = options.format || posStore?.defaultPrintFormat || "XPOS Thermal Receipt";
			const letterHead = posStore.printSettings?.letter_head || "";
			const noLetterhead = letterHead ? 0 : 1;
			const doctype = options.doctype || resolveDoctype();
			const settings = copySettings(options.copy);

			const printer = networkPrinter();
			if (printer && isOnline()) {
				try {
					const outcome = await printOnNetworkPrinter(
						printer,
						doctype,
						invoiceName,
						printFormat,
						noLetterhead,
						settings,
					);
					if (outcome === "printed") return;
				} catch (error) {
					console.error("Network print failed:", error);
					showError(
						__("{0} did not print: {1}. Use Reprint once this is fixed.", [
							invoiceName,
							extractErrorMessage(error),
						]),
					);
					return;
				}
			}

			printInBrowser(doctype, invoiceName, printFormat, noLetterhead, settings);
		} catch (error) {
			console.error("Print error:", error);
			showError(__("Failed to print invoice"));
		}
	}

	async function printInvoiceLocal(localId: number) {
		try {
			if (!window.electronAPI?.db || !window.electronAPI?.print) {
				showError(__("Print not available"));
				return;
			}

			const invoice = await window.electronAPI.db.getPendingInvoice(localId);
			if (!invoice) {
				showError(__("Invoice not found for printing"));
				return;
			}
			const snapshot = (invoice.data as Record<string, unknown>)?.receipt as
				| ReceiptSnapshot
				| undefined;
			const context = await getCachedReceiptContext(posStore.profileName);

			if (snapshot && context) {
				if (!snapshot.name) snapshot.name = `LOCAL-${localId}`;
				// The id this sale syncs with, for the receipt's scan code (MuleCity-gt9l).
				if (!snapshot.xpos_local_id && invoice.local_id) snapshot.xpos_local_id = invoice.local_id;
				// Once synced, the code names the invoice itself: /s/SI/<name> (MuleCity-dykb).
				const serverName = String(invoice.server_name || "").trim();
				if (!snapshot.scan_doc && serverName) {
					snapshot.scan_doc = { doctype: resolveDoctype(), name: serverName };
				}
				const html = buildReceiptHtml(snapshot, context);
				const result = await window.electronAPI.print.printReport(html);
				if (!result?.success) {
					showError(__("Failed to print invoice locally"));
				}
				return;
			}

			await window.electronAPI.print.printInvoice({
				localId,
				data: invoice.data,
				customerName: invoice.customer_name || "",
				grandTotal: invoice.grand_total,
				isReturn: invoice.is_return,
				printFormat: posStore.printSettings?.print_format || "POS Invoice",
				letterHead: posStore.printSettings?.letter_head || "",
				companyName: posStore.posProfile?.company || "",
			});
		} catch (error) {
			console.error("Local print error:", error);
			showError(__("Failed to print invoice locally"));
		}
	}

	/**
	 * Print a sale that exists only on this device. The server's print view is unreachable
	 * offline, so the receipt is built from the sale's snapshot and the cached receipt layout.
	 */
	async function printReceiptOffline(snapshot: ReceiptSnapshot): Promise<boolean> {
		try {
			const context = await getCachedReceiptContext(posStore.profileName);
			if (!context) {
				showError(
					__(
						"The receipt layout is not available offline. Reprint this sale from Order History once back online.",
					),
				);
				return false;
			}
			printHtml(buildReceiptHtml(snapshot, context));
			return true;
		} catch (error) {
			console.error("Offline print error:", error);
			showError(__("Failed to print invoice"));
			return false;
		}
	}

	return { printInvoice, printInvoiceLocal, printReceiptOffline };
}
