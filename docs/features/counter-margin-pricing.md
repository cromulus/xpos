# Counter pricing and native margins (erpnext-app-s6i8)

ERPNext Item Price and Pricing Rule remain authoritative. The native invoice
applies margin before discount. XPOS already calls ERPNext for a preview and
stores Pricing Rules offline, but mc73 drops the returned margin in both paths.
POS Profile settings and role permissions cannot correct how the cart reads that
response. No extra selling price list, scripts or ERPNext patches are needed.

Keep the original rate on the cart row for subsequent pricing requests. Display
the server's gross rate including margin and retain the discount separately.
An explicit rate edit takes precedence. The existing offline engine must apply
the same order to supported cached rules. Check both paths on XPOS upgrades
against a native invoice, including changes of customer, rate and unit. Remove
this adaptation when upstream handles those cases.

The invoice builder treats the submitted rate as a list rate. Send the
pre-margin price for sales so that ERPNext applies its margin once even for a
user who may change prices. Receipts retain the displayed rate. With a $5,749
list price, the isolated retail case is $6,208.92 and the Dealer case is
$4,718.78. The retail invoice input stays at $5,749 in both permission modes.
