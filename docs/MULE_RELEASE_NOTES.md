# Mule City XPOS release notes

## mule-v2.10.1-mc77 (contains mc76)

mc76 + `lane/delivery-bugs` (`d50c8b6`..`8fbfa07`, on mc72; MuleCity-b1xl,
1qz5, w306, pfcz, 2x8r.13). Pinned by mulecity-full `lane/xpos-mc77`. This
moves Mule City from mc72 to mc76: it takes mc73's server-enforced return
rights and Dock mount, mc74's list rules and counter margins applied once,
mc75's 2-place line rates for a $ line discount and mc76's cart rounding and
batch lots for the shared till login, as their tags describe them.

- **A saved sale with a delivery charge or a custom mix can be paid**
  (MuleCity-b1xl). A reopened draft lost each line's stock kind, so Pay said
  "Only 0 ... of Delivery Charge available". `get_invoice_details` now sends
  `is_stock_item` and `is_made_to_order`, and the cart keeps them; a reopened
  mix is an order line again. **Repeat** had the same fault and the same fix
  (`get_invoice_for_repeat`, MuleCity-2x8r.13).
- **Taking the delivery line off a reopened draft makes it a pickup**
  (MuleCity-1qz5). The draft names the site's delivery item
  (`delivery_item_code`), so the till drops the address, day and miles with the
  line, and the server clears them from the saved draft. Before, a pickup posted
  as a counter delivery with its own Delivery Note. A draft that keeps its line
  stays a delivery with its address, day and miles.
- **Offline, delivery is priced and worded as the site does** (MuleCity-w306,
  pfcz). The till reads `minimum_charge` ($30) and `per_mile_minimum` ($5), not
  the retired `local_charge`: a customer's own rate a mile is no longer raised
  to $30 offline, and a short trip reads "2.7 mi, $30 minimum". A policy cached
  before the site sent the minimums still prices by its own rule.
- The site needs no change. Once every till runs this release it can stop
  sending `local_miles` / `local_charge` (`xpos_delivery_policy`).
- `test_rounding_vectors` skips on a site whose rounding method is not the
  vectors' (Banker's, GSC's) instead of failing its setUp: Mule City rounds by
  Commercial Rounding on purpose. Test only.

What mc73 to mc76 mean for Mule City (checked on an erp2 slot, mulecity-full
`lane/xpos-mc77`):

- Returns: Mule City's counter role (Mule Counter) and the owners' Manager
  role grant `sale_return`, and "Mule City Retail", its one till profile, has
  `allow_return`; replayed FilePro cash sales carry that profile. A till sale
  or a replayed cash sale returns as before. A replayed charge or a desk
  ticket has no POS Profile, so the till now refuses its return; the runbook
  already sends those to the desk.
- Rounding: Mule City rounds by Commercial Rounding and keeps 9 places on the
  line rate and discount, so the cart rounds and prices as before.
- Dock: the rows join ERPNext's rail; the Mule City home, sidebar and X POS
  navbar entry are unchanged.

## mule-v2.10.1-mc73 (contains mc72)

mc72 + #6 (the server enforces return rights, erpnext-app-qv4d) + #5 (XPOS mounts on
the ERPNext rail). Pinned by Gaston Sealey.

- **#5 Dock mount:** a standard Dock (`xpos/dock/xpos/xpos.json`, `mount_on: erpnext`)
  puts *XPOS Setup* (the X POS sidebar) and *Open XPOS* (`/xpos`) on ERPNext's rail.
  While mounted, XPOS gives up its own Apps-screen slot; Desktop Icon tiles are
  unaffected. A site can hide the rows in its site-layer Dock.

### #6: the server enforces return rights (erpnext-app-qv4d)

Behaviour change for **every site on this fork, Mule City included**.

- Until now only the till checked who may make a return (Return shows when the
  POS Profile has `allow_return` and the POS Role grants `sale_return`). The
  server checks the same now, on every path that saves or submits a return:
  `xpos.api.invoices.create_invoice` (the till's Pay, online and offline
  replay), `finalize_fiscal_invoice`, and the legacy
  `xpos.x_pos.api.invoice_processing.creation.update_invoice` /
  `submit_invoice`.
- A return is refused (`PermissionError`) unless the POS Profile has
  `allow_return`, the user holds `sale_return` for that profile (System Manager
  and Administrator hold every right, as before), and it names the original
  invoice (`return_against`), unless the profile has
  `allow_return_without_invoice` (legacy endpoints; `create_invoice` always
  required it).
- A named original must be one the user may read and must have been sold at
  the **same POS Profile**: a return no longer crosses registers (there is no
  setting for it yet). A site that returns one register's sale at another
  register loses that.
- A cart or saved invoice with a negative item quantity or payment amount but
  no `is_return` is refused outright, even for managers (the till sends those
  only in return mode). It is never posted as a sale, and never quietly turned
  into a return. A saved return draft is checked as stored before the payload
  is applied, and a payload that sets `is_return` to 0 on it is refused.
- The card reader (`save_card_draft`) refuses a refund by flag or by sign, on
  the cart and on the built draft. Hold / Send to Cashier
  (`save_draft_invoice`) refuses a return cart: it used to save the negative
  lines as a sale draft, since it never stores `is_return`.
- Cashiers whose POS Role lacks `sale_return` can no longer post returns
  through the API, and an offline return queued by such a user is refused at
  replay. Each site's POS Role config decides who keeps returns; a site that
  wants cashiers to return grants them `sale_return`. Sales are unaffected.

## mule-v2.10.1-mc72 (contains mc71)

mc71 + `lane/store-copy-every-tender` (MuleCity-kqqk). Pinned by mulecity-full
`lane/store-copy-every-tender`.

- The store copy is tender-neutral: "Store copy — keep in the store" (was
  "Store copy — keep with the card slip"; `CARD_STORE_COPY` still exports, now
  equal to `STORE_COPY`). It says how the sale was paid, a line a store-copy
  tender, by the till's label: "Paid by Cash: $20.00", "Paid by Check #1042:
  $22.10", "Paid by Credit: $42.10 · keep with the card slip". Cash less the
  change given. The site lists the card-machine modes in the boot map's new
  `card_slip_modes`; only their line names the card slip.
- Mule City now flags Cash and Check as store-copy tenders too (site side), so
  a cash or check sale saved offline prints both copies and Order History offers
  either; the card reader (Stripe / Square Card) stays customer-only.
- The offline receipt's check row carries the check's number
  (`ReceiptSnapshotPayment.reference_no`).

## mule-v2.10.1-mc71 (contains mc70)

mc70 + `fix/counter-credit-receipts` (`5576e32`..`4ce1dbf`, MuleCity-tn49).
Pinned by mulecity-full `lane/counter-credit-receipts`.

- A tender can carry a till label from the site (boot map); Mule City shows its
  card-machine mode "Credit Card" as **Credit** on Pay, split payments, Order
  History, open/close till and Receive on Account. The saved Mode of Payment
  is unchanged.
- A sale paid with a mode the site marks "print a store copy" prints the
  customer copy and a store copy; Order History offers both, customer only or
  store only. The network-print endpoint passes `xpos_` print settings through
  and flags the render as a print job, so an emailed or downloaded copy stays
  customer-only. A sale saved offline prints the store copy too.
- A return's "Credit on account" refund choice now reads "Leave on account".

## mule-v2.10.1-mc70 (contains mc69)

mc69 + #2 + the naming-series fix. Pinned by Gaston Sealey (ERPNext #259).

- A manager override needs a typed reason (required, one line, at most 100
  characters), sent to the site's `charge_override.sale` as `reason`
  (ar_credit_control 0.0.2+, shared-erpnext-improvements #37). A site whose
  method takes no `reason` ignores it (#2).
- XPOS no longer ships a Property Setter for Sales Invoice `naming_series`
  options. It set stock ERPNext's own `ACC-SINV-.YYYY.-` list, but synced on
  every migrate it replaced a site's own series (Gaston Sealey's
  `INV-.YY.-.####`). A site that never set a series keeps the same numbering.
  An existing site keeps the Property Setter record migrate already wrote; a
  site that wants its own series sets it once more (Gaston Sealey's
  install_config does on every run).

## mule-v2.10.1-mc69 (contains mc68)

mc68 + `fix/pay-ng-submitted-draft` (`d2ebf9c`, the commit mulecity-full main
pinned on 2026-12-22 for the pay_ng adoption). Pinned by mulecity-full
`lane/pay-balance-draft` (MuleCity-iln4).

- Pay by Card reuses a card draft that pay_ng already submitted instead of
  making a second sale (`d2ebf9c`).

## mule-v2.10.1-mc68 (contains mc67)

Tag on mule-bill-preview: mc67 + `fix/pay-balance-draft` (MuleCity-iln4).
Pinned by mulecity-full `lane/pay-balance-draft`, whose Mule app lets an
unsubmitted till draft hold the Pay balance line (submit is still refused).

- A reopened draft brings back its Pay balance: the Pay balance row becomes
  the cart's Pay balance again instead of a goods line, in both load paths and
  in the Offline panel's Load to Cart (`168b5a9`).

## mule-v2.10.1-mc67 (contains mc66)

Tag on `6be2753` (mule-bill-preview: mc66 + mule-counter-checks + mix v2 till
work). Pinned by mulecity-full `lane/mix-v2-release` (MuleCity-nd08.13).

- Pickup and delivery day start at the site's ready date (two business days
  out) instead of today (MuleCity-nd08.1, `3c7b008`).
- The till's mix card shows protein, fat and fiber against the mix's targets
  (MuleCity-nd08.5, `9499188`).
- Counter checks: a check payment needs its number and a named customer; the
  shift close lists each check (MuleCity-zegl, `bfe056a`). The Mule app's
  `pos_check_number` field ships in the same Mule release.

## Unreleased (branch xpos-seams): XPOS names no site app (MuleCity-py8t.76)

XPOS no longer imports or calls mulecity_erpnext. A site plugs in through the
hooks in `xpos/api/site_hooks.py` (server) and the boot map `xpos_site`
(`frontend/src/services/siteExtensions.ts`); every hook has a stock default.

**Deploy order.** The Mule lane that registers these hooks (`lane/xpos-seams`
in mulecity-full: `xpos_site_extensions`, `xpos_apply_taxes`,
`xpos_preview_cart`, `xpos_repeat_lines`, `xpos_order_line_fields`,
`xpos_customer_fields`, `xpos_payment_terminal_app`, ...) must be live **no
later than** the XPOS_REF bump to this release. With this XPOS and the old Mule
app, every Mule till feature switches off without an error: taxes use stock
`party_taxes` instead of Mule's tax context, Repeat Invoice loses the mix line,
the preview loses the stored-grain flag, `mule_vfd` and
`mule_processing_instructions` are no longer carried, and mixes, the manager
override, the offline VFD check, help, feed details and orders in flight are
off. The other order is harmless: the old XPOS ignores the new hooks, and
`pickup_invoice` returns both `mule_notice` and `xpos_notice`.

Behaviour notes:
- The site map is reactive (`siteMapChanged`, called when the boot is
  replaced). A till opened signed out and signed in inside the SPA gets the
  site's features without a reload; the login fetches the signed-in boot at
  once (`authStore.login` -> `ensureFreshSession`).
- `site_map()` lists an extension that raised in `extension_errors`. The
  offline VFD check fails closed: a till with cached feed coverage keeps
  checking while the map is incomplete (Guest/stale boot, failed extension) and
  replays through the method cached with the coverage; only a whole map without
  `vfd` clears the cache.
- Single-answer hooks: the last app in `apps.txt` wins; when several apps
  register one, the "xpos" log names the winner once per worker.
- The card reader module is never assumed: a call before the config asks
  `xpos.api.card_terminal.get_card_terminal_service`.
- Site values, not XPOS constants: `help_manual` (no default page),
  `mix.order_print_format`, `print_formats.payment_receipt` (else Standard),
  `line_identity_fields` (lines that differ in these never merge).
- The desktop (Electron) app has no boot, so no site map: stock taxes, and a
  VFD sale queued offline before this release replays through `create_invoice`
  (the server's VFD checks still run there). Mule City does not run the
  desktop app.

### The access gaps mc63 left (MuleCity-jn61)

The endpoints mc63 listed as still open (open upstream too, `version-16` at
v2.13.4 `3668fca` has no check on any of them, so there was nothing to port)
now go through mc63's helpers:

- `offers.get_pos_coupon` / `get_active_gift_coupons` (and the legacy
  `x_pos/api/offers.py` pair): new `pos_profile=None`, `company` optional. A
  customer is checked through the till's profile (`customer_in_profile`); with no
  customer picked yet the profile must still be the caller's. The coupon is
  looked up in the profile's company; another company is a PermissionError.
  Gift coupons for no customer are an empty list. The SPA's coupon box sends
  `profileName` (`offerStore.fetchCoupon` / `fetchGiftCoupons`).
- `invoices.get_last_invoice_rates` and the legacy
  `x_pos/api/invoice_processing/data.get_last_invoice_rates`: the same
  (`customer_in_profile`), new `pos_profile=None`, `company` optional. The legacy
  one no longer falls back to the site's default company. No SPA caller.
- `shifts.open_shift` and the offline sync's `create_opening_shift`
  (`opening_profile`): only on a POS Profile the caller may use
  (`resolve_pos_profile`), in its company (`profile_company`). The synced shift's
  user is the caller; a payload naming someone else is refused. The check runs
  before the `local_id` lookup, so a retry of the caller's own push still finds
  its shift. The till's Open Shift dialog lists only the caller's profiles
  already, so a cashier sees no change.

Tests: `TestCustomerAccessJn61` in `test_access_guards`,
`TestOpeningShiftOnTheCallersProfile` in `test_scope_guards`,
`frontend/tests/offerStoreProfile.spec.ts`; the refusal cases fail on
`795740d`. Still open (not in this bead): `offers.get_offers(pos_profile)` loads
the named profile without checking the caller may use it (closed below, gk78).

- `offers.get_offers` and the legacy `x_pos/api/offers.get_offers` load only a
  POS Profile the caller may use (`resolve_pos_profile`, MuleCity-gk78); someone
  else's is a PermissionError before any offer is read. The till asks with its
  own profile, so a cashier sees no change. Test:
  `TestOffersOnTheCallersProfile` in `test_access_guards` (fails on `d66dd0b`).

### Every till user may add a customer, inside the POS Profile (MuleCity-py8t.80)

Bill (2026-11-16): "everyone can add a new customer". The till's New Customer
form (`xpos.api.customers.create_customer`) still inserts without the Customer
create permission, but now:

- only through a POS Profile the caller has a seat on (`resolve_pos_profile`);
  the SPA sends the till's open profile (`customerStore.createCustomer`), else
  the caller's default is used. No seat: PermissionError, nothing is made.
- a `company` other than the profile's is refused (`profile_company`); the
  stray `customer.company` assignment (stock Customer has no `company` field) is gone.
- the customer goes in one of the profile's customer groups
  (`customers.new_customer_group`): the requested group if it is a leaf inside
  the profile's groups, else the profile's own `customer_group` (a site field;
  stock has none), else Selling Settings' default if it is such a leaf, else
  the first leaf of the profile's first group (tree order, not alphabetical:
  Mule City Customers at Mule City). Nothing fits: ValidationError naming the
  profile. Never All Customer Groups.
- the site's `tax_exempt_reason` field (xpos_customer_fields) still saves.

The legacy `xpos.x_pos.api.customers.create_customer` (and its
`x_pos.api.customer.create_customer` wrapper; no SPA caller) does the same: the
profile is resolved by the name in `pos_profile_doc`, never taken from the
JSON (`allow_duplicate_customer_names` is the saved profile's), the referral
company is the profile's, and `method="update"` needs `require_customer_access`
write through the profile. It still saves under the caller's permissions.

Unchanged: an invoice naming a customer that does not exist yet
(`_settle_invoice_customer`, py8t.79) still needs Customer create and refuses
when the default group is outside the profile.

Tests: `test_create_customer_scope` (20 of its 27 fail on mc65 `732d284`),
`frontend/tests/customerPreload.spec.ts`.

## mule-v2.10.1-mc63 (contains mc62)

### The access gaps mc62 left (MuleCity-0bsc)

mc62 took upstream's record-access fixes; a review of it found these still open
(on mc62 and on prod's mc60). mc62 is a net improvement over mc61; mc63 closes
them.

Invoices (`x_pos/api/invoice_processing/creation.py`):
- `update_invoice` / `submit_invoice` on a saved invoice (`_guard_saved_invoice`):
  `get_pos_invoice` allows the write because of the stored POS Profile and
  company, so the payload may not change either (a different one is a
  PermissionError). `owner`, `creation`, `modified_by` and `docstatus` are
  dropped from the payload. A changed `pos_opening_shift` must be a shift of the
  same profile that the caller may use (`ensure_shift_access`): a draft resumed
  on the till's next shift still moves to it. A changed customer goes through
  `require_customer_access` on the invoice's profile. A draft saved without a
  profile takes the caller's, as a new invoice does.
- A new invoice (`_guard_new_invoice`): the resolved profile and its company
  (another company is refused), its customer and opening shift checked the same
  way; a customer name not yet on file is still left to the create-customer step.

Customers (`api/customers.py`):
- `add_delivery_address(..., pos_profile=None)`: checked through the till's own
  profile; the SPA sends `profileName` online and stores it on an address queued
  offline (`QueuedAddress.pos_profile`; one queued before mc63 replays with the
  till's current profile). `make_primary_shipping` needs Customer write (no
  caller sends it today; Mule's hook still makes a customer's first address
  their shipping one by itself).
- `get_customer_credit(customer, company=None, pos_profile=None)`: read in the
  profile's company; another company is a PermissionError (`profile_company`,
  `customer_in_profile`). The same for `api/payments.get_available_credit` and
  legacy `x_pos/api/payments.get_available_credit`, which had no check at all
  (no SPA caller). `get_customer_balance` is not whitelisted; the till passes the
  profile's company already.
- `make_address` keeps read access (Mule's counter login adds delivery addresses
  in Edit Customer) but a caller without Customer write gets
  `is_primary_address` / `is_shipping_address` 0; a walk-in account is refused,
  as `add_delivery_address`.

Shift closing:
- Desk endpoints, from upstream `86425a7` / `882e1a8`: `submit_closing_shift`
  needs submit on POS Closing Shift, read on the opening shift and the right to
  close it (`ensure_may_close`), takes only a new closing (a saved one is
  refused) and builds it on the server (`build_closing_shift`, below): from the
  payload only the opening shift and each mode's counted `closing_amount` (it
  saved the whole payload, whatever doctype it named); saved without
  `ignore_permissions`. No XPOS screen calls it. `make_closing_shift_from_opening`
  needs create plus read on the opening shift; `get_pos_invoices` and
  `get_payments_entries` (`ensure_opening_shift_read`; `get_pos_invoices` also
  submits printed drafts), `get_closing_shift_overview` and
  `get_payment_reconciliation_details` need read. Mule's Front Desk roles hold
  these (`xpos_settings.SHIFT_GRANTS`); the till's own Close Shift does not call
  them.
- `close_shift` and the offline sync's `create_closing_shift`
  (`ensure_may_close`): `close_shift` on the shift's own profile, as a user of it.
  One server-side builder, `build_closing_shift`, for the till's Close Shift, the
  sync and the desk endpoint: the shift's profile and company, the caller as
  user, now as the dates, totals, taxes and transactions from the shift's
  invoices, Payment Entries from the till, opening and expected amounts
  recomputed. From the payload only each mode's counted `closing_amount`. The
  sync and the desk endpoint reconcile every mode the shift opened with or
  expects (`reconciliation_rows`): one not counted counts as 0. The till's Close
  Shift keeps the modes it sends (as before). A mode counted twice is refused.
  The synced closing now also lists taxes and transactions, as `close_shift`'s. Counts
  (opening float, closing count) are range-checked (`counted_amount`, `bb17c4f`).

Legacy quotations (`x_pos/api/quotations.py`): `update_quotation` /
`submit_quotation` saved the payload's doctype with `ignore_permissions`, so any
logged-in user could create any document. Now Quotation only, behind Quotation
write / create / submit, checked on the type and again on the built or changed
document (its company and customer, under User Permissions). The SPA does not
call them.

Tests: `test_scope_guards` (new: invoice scope, shift closing, desk closing,
quotations) and `TestCustomerAccessMc63` in `test_access_guards`, stubbed so they
run on a Mule slot; `frontend/tests/addressQueue.spec.ts`. The refusal cases
fail on mc62 (43 of the 60 in the two modules; the rest are the allowed paths).
The offline e2e `offline-delivery.cy.ts` made its yard address primary shipping
through the counter login's `make_address`, which mc63 no longer allows a
Customer reader; the yard is now the new customer's own (primary) address. The
till's Edit Customer never sends those flags.

Still open, not in mc63 (also upstream): `offers.get_pos_coupon` /
`get_active_gift_coupons` and both `get_last_invoice_rates` take a customer and
company with no access check; `open_shift` / `create_opening_shift` do not check
the profile is the caller's.

## mule-v2.10.1-mc62 (contains mc61)

### Upstream record-access security fixes (MuleCity-0bsc)

Upstream kodlyft/xpos `version-16` (v2.13.4) fixed endpoints that loaded
customers, invoices, shifts and sales orders by a name from the request with
no permission check. mc62 takes those fixes onto mc61; it is not a merge of
`version-16` (that stays for the xpos-improvements rebase).

Taken from upstream:
- `9cf8318` enforce record access on POS endpoints (#187): invoices load
  through `get_pos_invoice` (Sales/POS Invoice only, the caller's POS Profile
  or Desk permission); customer endpoints go through `require_customer_access`;
  `get_customers` resolves the caller's own POS Profile instead of trusting the
  one named; legacy `xpos.x_pos.api` endpoints too.
- `2f14e6f` customer access and visibility (#198, GHSA-q25h-gwpw-jjr2): the
  profile's customer groups bind Desk users and Administrator too; User
  Permissions always apply; changing a customer needs Customer write;
  balances, credit limit and loyalty are per POS Profile company; addresses
  honour Address User Permissions.
- `bb17c4f`, sales-order part only (#181): Sales Order / Quotation endpoints
  need a usable profile with Allow Sales Order and stay in its company; the
  unguarded legacy `xpos.x_pos.api.sales_orders` is removed.
- From `86425a7`: `get_shift_summary` only for the shift's cashier or someone
  with `close_shift`, on a profile they may use. From `882e1a8`:
  `mark_invoice_printed` needs read on the invoice.

Mule behaviour kept:
- The profile's walk-in accounts (`xpos_walk_in_customers`, the profile's
  default customer) count as inside its customer groups, for the list and for
  `require_customer_access` (MuleCity-yn4b).
- `get_customers` keeps the fork's search, ranking, preload and picker rows.
- `get_customer_balance` keeps the `xpos_customer_balance` hook (MuleCity-biez).
- `make_address` keeps its single JSON `args`; the till's `pos_profile` is in it.
  It checks read access to the customer (groups, walk-in, User Permissions), not
  upstream's Customer write: the shared counter login (Customer read only) adds
  delivery addresses in Edit Customer. `create_customer` inserts its new
  customer's address itself (`_insert_customer_address`).
- `get_default_pos_profile`: ERPNext v16's POS Settings has no `pos_profile`
  field, so a superuser without a profile row no longer hits a ValidationError.
- `resolve_pos_profile` refuses Guest with a PermissionError (403).
- `get_customer_balance(customer, company=None)`: the till passes its profile's
  company (upstream); Mule's own callers may still pass the customer only.
- `get_invoice_for_repeat` keeps its `check_permission("read")`.

Fork endpoints given the same checks: `add_delivery_address`, `quote_delivery`
(also refuses an address that is not the customer's), `get_customer_credit`.

Tests: `test_access_guards` (stubbed, runs on a Mule slot: refusals for a
customer outside the groups, a reader changing one, User Permissions, someone
else's or a forged profile, another till's or company's invoice, other doctypes;
walk-in and own records pass); `test_sales_orders`; new cases in `test_shifts`.
Upstream's live `test_record_access`, renamed `live_record_access` (helpers in `record_access_fixtures.py`,
plus `TestForkEndpointScope`) needs ERPNext's `_Test` records, so it does not run
on a Mule site. Stories in `test_customers`, `test_delivery`, `test_order_notes`
and others stub the new gates.

Not taken (not access fixes, or features): `27d0727` (MariaDB 11.6+ snapshot
isolation on row locks; Mule runs 11.8.6, follow-up bead), `6915c61` (the
fork's `_get_shift_invoices` already filters consolidated invoices), the rest
of `bb17c4f`, `86425a7`, `882e1a8`, and every feature commit.

## mule-v2.10.1-mc59 (contains mc58)

### Delivery billed to the tenth of a mile, to the cent (MuleCity-qgvv)

Bill 2026-11-05: "lets not round deliveries, or, round to pennies. if it's 1.5
miles, it's $7.50." Supersedes mc57's "miles rounded down".

- `billedMiles` replaces `wholeMiles`: the line's qty is the address's miles to
  the tenth (12.37 -> 12.4; 17.9 stays 17.9), UOM "Mile"; `deliveryLine` and
  `perMileLine` charge qty x rate to the cent, halves up as ERPNext rounds a
  line (`cents`, float-noise safe: 57.1 x $3.75 = $214.13). A customer's own $5
  rate a mile to 1.5 mi is $7.50.
- `round_to` is gone from `DeliveryPolicy` (the site no longer sends it).
- The cart keeps the quote's line when the clerk keeps its amount, comparing
  with the same `cents` (a half-cent product no longer falls back to qty 1).
- Vectors re-copied from the site (`tests/fixtures/delivery_charge_vectors.json`).

## mule-v2.10.1-mc58 (contains mc57)

### A customer's own delivery price or rate a mile stays (MuleCity-ua51)

Bill 2026-11-05: "we have an override: if there is a historical delivery price,
or historical price per mile, that stays. otherwise we use the default."

- **Offline quote** (`services/delivery.ts`): a customer row's
  `xpos_delivery.rate_per_mile` (sent by the site's `xpos_delivery_customers`;
  older sites send none) prices the line as whole miles x that rate whatever the
  load weighs (`perMileLine`, never below the local charge), source `per_mile`.
  Precedence follows the site's `quote_line`: no charge, standing charge, rate
  a mile, default by the mile, else typed. The shared vectors
  (`tests/fixtures/delivery_charge_vectors.json`) carry the site's new
  `per_mile_cases` and `quote_cases`.
- A `per_mile` quote from typed miles is described and flagged like a `miles`
  one (`pricedByMiles`; server `note_typed_miles`).

## mule-v2.10.1-mc57 (contains mc56)

### Offline suite specs follow Frappe 16.54 and delivery by the mile (MuleCity-wx9f, 31dv)

Test-only release; no till or server code changes.

- `offline-vfd.cy.ts` and `offline-delivery.cy.ts` read a sale's comments from
  the form timeline (`frappe.desk.form.load.getdoc` docinfo, new support helper
  `invoiceComments`). Frappe 16.54 refuses `_comments` in `get_list` ("a cache
  column, never a readable field"), so every erp2:offline run since the 16.54
  pin failed these three stories.
- `offline-delivery.cy.ts` compares the delivery line's amount, not its rate:
  since mc56 the line is sold by the mile (qty = miles, rate a mile).

Validation: erp2:offline (yarn test:offline, headless Chrome) on an erp2 slot
at this tag: vitest 90/90, cypress 20/20.

## mule-v2.10.1-mc56 (contains mc55)

### Pay balance: a payment on account as a cart line (MuleCity-biez)

Bill 2026-11-05: "we should be able to add as an item in the cart 'pay
balance'. it's an item to add to the cart."

- **Cart:** the site's Pay balance item (hook `xpos_pay_balance`, Mule City's
  `MC-ITEM-PAYBAL`) is found in item search, and the customer row offers
  "Pay balance $X" when they owe something (Receive on Account's gate). Its
  dialog starts at the balance; type less for a part payment, more for a
  credit. The line is kept apart from the sale's lines: never taxed,
  discounted, priced or previewed, added to the total last, shown in the cart
  and Pay summaries. Another customer, or clearing the cart, drops it.
- **Pay:** a cart holding it goes to the site's checkout
  (`checkout_method`), which posts a Payment Entry per tender paying the
  balance and XPOS's own ticket for the rest. Refused offline (never queued),
  in a return, for the walk-in account, with On Account and on the card
  reader. A payment-only cart prints the payment receipt (`receipt_format`);
  F4 and the menu's Process Payment take it too.
- **Server:** `xpos.api.payments.get_pay_balance_settings` (gated by
  `can_settle_outstanding`); `get_customer_balance` uses the site's
  `xpos_customer_balance` hook when there is one; `receive_on_account` lets
  ERPNext's reference re-check read exactly the references it allocated (the
  till's login cannot read Journal Entries, so a customer's opening-balance
  journal refused the payment).

### Delivery sold by the mile (MuleCity-bi3t)

Bill 2026-11-05: "for delivery, we should have the unit be 'miles', and should
automatically add the right number of miles to the cart. should round the
number of miles down."

- `deliveryLine` mirrors the site's `delivery_line`: qty = the address's miles
  rounded down, UOM "Mile", at the weight band's rate a mile; under the local
  miles the flat local charge (qty 1). The quote's qty/uom/rate fill the
  delivery line; a standing, free or typed charge is qty 1 in the item's own
  unit; another address re-sets the miles on the one line. Vectors re-copied.

Validation: full frontend suite (102 files, 1,079 tests), TypeScript checks and
production build pass; native server tests on erp2 (test_counter_balance_payment,
test_xpos_delivery, test_delivery_miles, test_endpoint_exposure,
test_xpos_counter_settings and the delivery and charge suites) pass;
browser-checked on an erp2 slot: Pay balance alone (Credit Card), with feed
(part payment, cash), and delivery by the mile (7.5 mi -> 7 Mile, changed to
14.5 mi -> 14 Mile). erp2:offline not run (broken today by MuleCity-wx9f).

## mule-v2.10.1-mc55 (contains mc54)

### No customer means the default sales tax; a busy server never strands the till (MuleCity-s9jt)

Bill 2026-11-05: "saving a draft pos cart, we get this error: 'Tax lookup
failed. Reselect the customer to retry before taking payment.' should be
default sales tax if we have no customer."

Cause: saving a draft resets the cart to the walk-in, and that tax lookup
landed in a staging deploy's maintenance window (HTTP 503, staging nginx log
09:51:41). The 503 page is not JSON, so `call()` threw a bare SyntaxError; the
till treated it as a failed lookup, never retried, and asked to reselect a
customer on an empty walk-in cart.

- `call()`: a non-JSON error page is an error carrying its HTTP status.
- A 502/503/504 is treated like offline: the tax context this till kept for the
  customer, else their category's. Any other failure is asked once more, and
  the message has a Retry button.
- A cart with no customer asks `tax_context` with none; the server answers with
  the walk-in's default (NC Sales Tax 6.75%). Needs the matching Mule City
  backend (`pos_workspace.tax_context` with no customer).
- A named customer whose lookup really fails is never charged the default rate
  (a farm or resale customer would be overcharged); payment stays blocked until
  Retry answers. Offline behaviour is unchanged. Saving a draft was never
  blocked by the lookup.

Validation: 1,068 frontend tests (new `tillDefaultTax.spec.ts`, a non-JSON case
in `csrfRetry.spec.ts`), typecheck and production build; browser check on an
erp2 slot with the shared counter login (no customer 6.75%, draft save under a
sustained 503 with no error, reopen, exempt 0%, clear back to 6.75%, a failing
named lookup then Retry).

## mule-v2.10.1-mc54 (contains mc53)

### Find a farm by its contacts and phone numbers (MuleCity-1ptj)

Bill 2026-11-05: "in pos I should be able to search not only the farm, but the
contacts as well. in both the search and the customer lookup" and "phone
numbers as well."

- **Server:** `get_customers` also finds a customer through a linked Contact
  (Dynamic Link): its full name or first and last name, email, or phone. Phones
  compare digits only, on Contact Phone rows and the customer's own phone fields
  (`mobile_no` and any Phone field): a full number however it is typed, or 4+
  of its digits (the last four). Ranking: exact name/code first, then customers
  matching on their own fields, then customers found only through a contact.
- **Customer picker (F6):** a row found through a person or a number says so,
  "via Jane Whitaker · (919) 555-7314". The newest search wins (an earlier,
  slower reply no longer replaces it; a search typed during one in flight is no
  longer dropped).
- **Search (Ctrl+K, the navbar Search):** a Customers group above Items; Enter
  or click picks that customer for the sale. A phone number there is a search,
  not a calculator sum (sums need an operator other than "-", or "=").
- **Offline:** the picker and Search match the contacts, emails and phones
  already cached on each customer row (IndexedDB, and Electron through the same
  matcher), ranked the same way.

Validation: full frontend suite (100 files, 1,070 tests), TypeScript checks and production
build pass; native server tests on erp2 (test_customer_contact_search and the
customer picker suites) pass; browser-checked on an erp2 slot online and offline
in both places. Deployment remains separate from this fork release.

## mule-v2.10.1-mc53 (contains mc52)

The customer email icon opens the contact editor. Mixes defaults to the selected
customer's library, shows the composition and recorded run size, and adds that
size directly to the cart. Switching bags/pounds preserves feed weight.
Feed details show recorded FilePro guarantees separately from calculated recipe
nutrition, with the current custom order's pull and nutrition deviations.
Requires the matching Mule City backend (POS customer context and order comparison).

Validation: 1,045 frontend tests across the full suite and final dialog additions;
TypeScript checks and production build pass. Native backend tests are recorded in
the Mule City application's xpos-product-context documentation. Deployment remains
separate from this fork release.

## mule-v2.10.1-mc52 (unreleased; contains mc51)

### Pay by Card uses the register's own reader's Mode of Payment (MuleCity-bjjv.5)

Bill 2026-11-04: Heartland stays the default, a reader is turned on per
register, and Square is the alternative to Stripe. With both a Stripe and a
Square gateway mapped for the company, mc51 saved the card draft with the
first card mode alphabetically ("Square Card" before "Stripe Card") even on a
register whose reader is Stripe, leaving a stray 0.00 row of the other mode.

- **Server:** `get_card_terminal_config` returns each offered reader's
  `mode_of_payment` (its gateway's mapping) and takes the draft's card mode
  from the register's readers; a reader whose gateway maps no mode for the
  company is not offered. `card_modes` (hidden from the tender buttons) is
  unchanged: every reader mode of the company.
- **Pay box:** the reader list offers only readers whose gateway fills the
  draft's card mode (the pending payment keeps it across a reload).
- Unchanged: no reader configured means Pay by Card is off and the Pay box is
  exactly as in mc50. The off switch is the Payment Terminal's Disabled box
  (that register) or the gateway's Terminal Enabled (every register).

## mule-v2.10.1-mc51 (unreleased; contains mc50)

### Pay by Card on a Stripe Terminal reader (MuleCity-bjjv.3)

Needs Bill's payments fork (cromulus/payments `mule-v16-mc2` or later) with
Stripe Settings, a dedicated card-reader Mode of Payment (e.g. "Stripe Card",
not Heartland's "Credit Card") and a paired Payment Terminal on the register's
POS Profile, plus mulecity-full's `payment_terminal_pos_session_validators`
hook (the open XPOS shift is the reader's POS session). Without all of that
the Pay box is exactly as in mc50.

- **Server (`xpos.api.card_terminal`):** `save_card_draft` saves the cart as a
  draft with `create_invoice`'s own builder and checks and a 0.00 row for the
  reader's mode (`build_tender_legs(keep_zero_modes=...)`; other callers still
  drop 0.00 rows). The payments app collects the card balance and submits that
  draft; XPOS never submits it. Saving again (reload, lost response) returns
  the same draft, untouched while a payment is unresolved, or the posted sale.
  Refunds, On Account, orders, points, write-off, change and non-cash legs are
  refused. `get_card_terminal_config` is off unless a paired reader of an
  enabled gateway is assigned to the profile. A POS Closing Shift is refused
  while a card payment of the shift is unresolved, and closing never deletes a
  draft with card payment history.
- **Pay box:** Pay by Card (the whole ticket on one tender; the rest after the
  cash legs of a split, cash confirmed first), the reader's prompts while it
  polls, Cancel, and after a decline or cancel the reason (the fork's
  readable message when sent), Try card again or Other tender (the draft stays
  and Pay completes it). On approval the invoice the payments app submitted is
  printed and the cart cleared. The reader's mode is never a tender button.
- **Reload and shift:** the payment in progress is kept in the browser; a
  reload resumes watching it instead of charging again; Close Shift waits for
  it; polling continues through a dropped connection. Off offline and in the
  desktop app; card sales are never queued.

## mule-v2.10.1-mc50 (unreleased; contains mc49)

### Receive on Account and Settle are in cents

- **Money in cents (MuleCity-vz28.17.14.4, Bill 2026-11-02):** the Receive on
  Account and Settle amount boxes had no precision, so they used the site's
  3-decimal float precision: the balance prefilled as "19.750" and a typed
  $14.755 was sent and posted (ACC-PAY-00004 on a test slot, the customer left
  at -$0.005). Both boxes now use the currency's precision (`moneyPrecision`),
  the prefill is rounded to it, and the amount sent is rounded once more. On
  the site, `receive_on_account` and `settle_outstanding_invoice` round the
  amount with `to_cents` (Frappe's `flt` at Payment Entry's paid_amount
  precision), and `receive_on_account` returns the `paid_amount` it posted.
  mulecity-full also rounds every Payment Entry (`payment_cents`).

## mule-v2.10.1-mc49 (unreleased; contains mc48)

### The till on the 820 px counter tablet; Pay at pickup gives no change; Help (?)

Bill (2026-11-01) approved the front desk ringing sales on the 820 px tablet
as well as the 1366 px counter computer.

- **Tablet layout (MuleCity-vz28.17.42):** below lg (1024 px) the cart is
  384 px, not 560, so the items keep ~430 px. An item pane under 640 px shows
  the list with names on two lines (the chosen grid/list returns when wide).
  The search has its own row, the scanner the next. The header drops the
  "X POS" text and the "in sync" words below lg (offline or pending keep their
  words) and nothing in it shrinks, so Close Shift stays on screen. In the
  cart the customer's name keeps 9rem and the buttons wrap under it. On a
  touch screen the item info button and the cart line's -/+, quantity, Disc
  and remove are finger-sized and not hidden until hover. lg and up (the
  counter computer) look as in mc48.
- **Pay at pickup gives no change (MuleCity-vz28.17.14.3):** the amount
  tendered follows the amount due when it moves (Pay now / Pay at pickup, the
  site's quote arriving) unless the cashier typed another amount; with nothing
  due nothing is tendered. Before, Pay at pickup showed Amount Due 0.00 with
  "Change $11.48", sent it as cash change, and with a non-cash first method the
  site refused the sale ("Only cash can be given back as change").
- **Help (?) in the header (MuleCity-vz28.17.20):** the counter's procedures
  from the manual (`mulecity_erpnext.in_app_help.get_help`, screen `xpos`),
  each opening its `/manual` page in a new tab. Needs mulecity-full with the
  in-app help and the Wiki manual (the staff-learning release); on a site
  without them the button says help isn't available, it opens nothing.

## mule-v2.10.1-mc47 (unreleased; contains mc46)

### The cart says when Pay will need a manager; the Reports tab drops the branch summaries

- **Credit hold before Pay (MuleCity-ibwx):** when the site's quote for a
  cart with custom mixes finds a credit hold (over the limit or past due:
  `counter_quote`'s `credit_hold`), the cart's mix line says "Needs a
  manager's PIN at Pay: <reason>" in amber. Pay itself is unchanged: its
  refusal opens the manager override (mc44's `ManagerOverride.vue`).
- **Reports tab (2026-10-14):** Branch Item Summary and Branch Set Summary are
  not offered, by list or by link (`MULE_HIDDEN_REPORTS`). Mule City has one
  branch, and they read Stock Entry, which the counter login may not
  (mulecity-full fix/xpos-report-roles gives the till the other 14 reports).

## mule-v2.10.1-mc46 (unreleased; contains mc44)

### The cart's custom mix line: pull list, fixes, grain, bulk, Send to desk (MuleCity-erqg.17)

Bill (2026-10-14) OK'd the till UX for custom mixes. Under each mix line to
order (`MixLineOptions.vue`), from the site's cart check (`counter_check`):

- **Pull list:** "2,000 lb asked → 2,040 lb pulled, 4 loads" (the order bills
  the pulled pounds; production options, MuleCity-erqg.11).
- **No workable pull list:** the fixes the site's rounder found, each with its
  consequence (a nearby size, one more load, an ingredient in 5 lb steps or
  weighed, weigh exact). Tapping one re-checks and re-prices the cart; a size
  changes the line's quantity. A wider nutrient band is an owner's choice at
  the desk: shown, not tappable (the site refuses it from the till too).
- **Stored grain** (All / None / Up to N lb) and **Bulk to truck (no bags)**
  travel with the line (`muleOrderFields`: `mule_stored_grain_use`,
  `mule_stored_grain_use_lbs`, `mule_bulk_no_bags`, `mule_pull_remedy_json`).
- **Send to desk:** saves the mix as a draft Sales Order on the site and
  assigns it (a native ToDo) to someone at the desk with a note
  (`counter_send_to_desk`, `counter_desk_users`); the line leaves the cart and
  the cart says "Sent to <name> as a draft order SO-…". The rest of the cart
  checks out as usual. Works when no pull list passes.
- Warnings (the 500 lb minimum, a pull-list warning) stay amber in the cart's
  mix line (mc42).

Needs mulecity-full with `counter_send_to_desk` (feat/erqg17-till-mix).

## mule-v2.10.1-mc44 (unreleased; contains mc43)

### The till's error log never keeps a manager's PIN (MuleCity-zstm.13)

`services/errorLog` redacts `override_pwd` like any password, so an override
call that fails with a server error (not a refusal, which is never logged)
keeps no PIN in the log on the register.

## mule-v2.10.1-mc43 (unreleased; contains mc42)

### A refused charge offers a manager override with a PIN (MuleCity-zstm.13)

Bill (2026-09-30, 2026-10-14): a charge refused by the credit limit or the
past-due stop shows the clerk a clear message, not a red error toast, and Ben
or Matt can let it through with their PIN. The site (mulecity-full
`credit_override`) refuses such a charge with `CreditHoldValidationError`, in
staff language: who, how much over the limit or past due, and that a manager
can override. The Pay dialog shows that message in an amber "Charge refused"
box (`ManagerOverride.vue`) with a **Manager override** button: pick the
manager (only those who have set a PIN are listed), type the PIN, **Approve
and save**. The same cart is paid again through
`mulecity_erpnext.credit_override.till_sale_with_override`, which checks the
PIN (five wrong PINs lock that manager out on this register for five minutes)
and posts the sale with the approver, the reason and the time recorded on the
invoice. The PIN is sent once, as its own `override_pwd` argument (masked in
the site's and the till's error logs), never inside the cart, which the till
queues on disk; the box is emptied after every try. A cart with custom mixes
is paid again through `counter_checkout` the same way. Both refusals are
answers, kept out of the till's error badge. Cash and card sales are never
refused. A site without the app API never sends `CreditHoldValidationError`,
so nothing changes there.

## mule-v2.10.1-mc42 (unreleased; contains mc41)

### The cart says when a custom mix is under the 500 lb minimum (MuleCity-erqg.16)

Bill (2026-10-14): "Minimum custom-mix order is 500 lb", then: soft, warn,
don't block. The site's `counter_check` and `counter_quote` now return a
`warnings` list (mulecity-full `mix_order.minimum_warning`). The cart's mix
line under the pickup date (`mixCheckStatus`) shows them after the price, in
amber, e.g. "Ingredients on hand. Mix order $25.20. Steve's goat mix: 100 lb
is under the 500 lb custom-mix minimum. It can still be ordered." Pay is not
blocked. A site that sends no `warnings` shows the line as before.

## mule-v2.10.1-mc41 (unreleased; contains mc40)

### The receipt's QR is a URL to the sale on the site (MuleCity-dykb)

Bill (2026-10-11, greenfield: no Mule code has been printed): every printed
code is a URL to its document on the site's own domain, so a phone opens it
and the Scan Inbox decodes the same text. Design:
`docs/erpnext/scan-redesign-design.md` (mulecity-full), sections A and E.

- **What prints.** `<base>/s/SI/<invoice name>` once the sale has its ERPNext
  name (the desktop app's local print of a synced queue row, whose
  `server_name` is now read), else `<base>/s/XPOS/<xpos_local_id>` (a sale
  printed before sync). The app's `/s/` router sends staff to the desk record,
  a customer to the portal copy, anyone else to log in and back; an
  `/s/XPOS/` id resolves after sync. A site whose POS Settings make POS
  Invoices has no alias for them, so those receipts keep the local id. Names
  are quoted as the app quotes them: `frappe.utils.quoted`'s safe set without
  `/`, `?` and `#` (`SCAN_NAME_SAFE` = the app's `scan_code.NAME_SAFE`).
- **The base.** `scan_base_url` from `mulecity_erpnext.printouts.print_brand`
  (the site's `get_url()`), cached with the brand at each online start (mc40),
  else the desktop app's server, else the page's origin: the first that is a
  plain https origin. http, localhost, an IP (the ZeroTier address), a path or
  credentials are refused: the receipt prints **without** a code and the
  console says why, rather than print a wrong one. From an app that does not
  send `scan_base_url` yet, the receipt uses the desktop server or the page's
  origin when that is https, else prints no code.
- **Size.** ECC M, byte mode, quiet zone 4 as before. The box is the smallest
  of 0.8in, 0.9in, ... with modules of at least 0.49 mm: 0.8in for an
  invoice URL (QR version 4), 0.9in for the 71-character offline URL
  (version 5). The head's right-hand cell grows to fit.
- **Removed.** `encodeScanPayload` / `offlineScanPayload` and the `MCDOC1:`
  text; the block's `data-scan-payload` is now `data-scan-url`.
- **Ship with the app.** The app's decoder reads only `/s/` URLs after the
  same redesign, so this tag and the app's scan redesign deploy in one window.
- **Tests.** `scanCode.spec.ts` pins the shared URL strings
  (`tests/fixtures/scan_url_cases.json`, the app's `test_scan_url` reads the same),
  refused bases, quoting, QR versions and box sizes, and decodes the printed
  QR back to the URL; the shared cases file is a byte-for-byte copy of the
  app's `mule_documents/scan_url_cases.json`; `offlinePrint.spec.ts` (offline sale, desktop queue row
  before and after sync, POS Invoice fallback, no code without an https base);
  `offlineReceiptStorage.spec.ts` (`scan_base_url` cached, empty from an
  older app).

## mule-v2.10.1-mc40 (unreleased)

### The offline receipt prints like the Mule City Ticket (MuleCity-mon6)

mc39 staging walk (2026-10-06): an offline sale's receipt printed as plain
stacked text, with a broken logo, the date as "06-10-2026" (read as June 10 by
US staff) and the QR's id wrapping onto two lines.

- **Why it was unstyled (longstanding, since a0d543b, 2026-07-07).**
  `buildReceiptHtml` never had CSS of its own: it printed
  `<style>${ctx.css}</style>`, where `ctx.css` is the CSS *field* of the POS
  profile's print format (`get_receipt_context`), and its class names were
  XPOS Thermal Receipt's. Mule City's format, the Mule City Ticket, keeps its
  CSS inside its Jinja template and leaves the field empty, so the cached
  layout had no CSS, online or offline. The date was a hard-coded day-month
  swap (`fmtDate`), and the logo was the Company's `company_logo` (the app
  icon) by a relative URL that does not load offline.
- **Look and wording.** Mirrors the Ticket (kht3 CSS from mulecity_erpnext
  `print_style.css` and `mule_city_ticket.json`): compact letterhead (name;
  address · phone · website), "Customer copy", Ticket #, date and time, Cashier;
  Customer, Delivery (qajl.5: address, miles, day), Notes, Items (Quantity /
  Item or service / Description / Price / Total; a discounted line prints its
  list price and the amount off each), Totals & payment (transaction type,
  payments, change, subtotal, discount, each tax row, total) and "Thank you
  for your business!". One copy, the customer's, as the top half of a Letter
  sheet (the Ticket's store and bag copies are not printed offline). XPOS's
  receipt header/footer HTML, Tax ID, barcode text and "Powered by XPOS" are gone.
- **CSS inline.** `RECEIPT_CSS` in `services/receiptTemplate.ts`; the receipt
  is a whole document with no stylesheet, font, script or URL, so the browser
  iframe, the desktop app's `print:report` and the online/offline cases print
  the same. The print format's CSS field is no longer used.
- **Brand and logo.** Each online start (with the receipt layout,
  `refreshReceiptContext`) asks `mulecity_erpnext.printouts.print_brand`
  (MuleCity-kht3.2) and caches it in the receipt context; a set `logo_url` is
  fetched once and stored as a data URI there (IndexedDB / the desktop app's
  SQLite), so it survives an offline cold start. Not a service-worker
  precache: the logo is a site setting, not a build asset (mc32's content-named
  asset check), and the desktop app has no service worker. No logo cached: the
  name prints in type, no `<img>`. Footer and accent colour print only when
  set (black otherwise). A site without `print_brand` (older app): nothing is
  logged, the last cached brand is kept, else the receipt context's company
  prints in type. `company_logo` is never printed.
- **Site locale.** `utils/siteLocale.ts`: the site's `date_format`,
  `time_format`, `number_format`, `currency`, `currency_precision`,
  `float_precision` and `time_zone` (only those seven). The web till reads them
  from the boot (online, or the saved offline boot, q8aq, which keeps
  sysdefaults and strips secrets). The desktop app has no boot: each online
  start saves them under the `site_locale` meta key from
  `get_receipt_context`'s new `locale` block, and startup restores them.
  The receipt prints dates in the site's format (Mule: `10-06-2026`) and the
  time in its time format; `formatLocalDate` without a locale uses the site's
  day/month order; Orders, the offline pending panel, drafts and the open
  orders' "fetched at" and the sync status times use the site's order and
  time zone; `datetime/formats`
  falls back to the saved locale. Money already followed the boot / cached
  settings.
- **QR caption.** Short and on one line: "Offline sale · …" and the local
  id's last 8 characters (the submitted invoice's name when known). The QR
  still carries the whole `MCDOC1:XPOS:<local_id>`; it sits in the head's
  right-hand slot, where the Ticket's own QR goes (gytr).
- **Tests.** `receiptTemplate.spec.ts` (inline style, nothing external,
  mm-dd-yyyy from sysdefaults, day-first and unknown formats, the desktop
  app's context locale, letterhead line, data-URI logo, no `<img>` without
  one, footer/accent, Ticket sections and columns, discounted line,
  cash/charge), `scanCode.spec.ts` (caption, no wrap, the QR still decodes to
  the full payload), `siteLocale.spec.ts` (seven-value whitelist, saved and
  restored without a boot, screens' order and time zone, money with the
  site's number format), `offlineReceiptStorage.spec.ts` (brand cached, logo
  as data URI, previous brand kept, older site).

## mule-v2.10.1-mc39 (unreleased)

### Offline receipts print a scan code (MuleCity-gt9l, part of MuleCity-gytr)

Bill (2026-10-06): every printed document that goes out and comes back (signed,
returned) carries a QR code, so the page scanned at the store's Ricoh files
itself onto its record.

- **What prints.** Receipts XPOS renders itself (`buildReceiptHtml`: the
  browser's offline sale via `printReceiptOffline`, and the desktop app's
  `printInvoiceLocal`, which also prints its "Sent to cashier" backup slips)
  carry a QR code top-right of the receipt, with the id in large text beside it
  as a human fallback. The receipt is a single copy, so it carries one code.
- **Payload** (agreed with the Mule app's Scan Inbox lane; same string as the
  app's `mule_documents/scan_code.py` `encode_payload`): a sale queued offline
  has no server name yet, so its code is `MCDOC1:XPOS:<local_id>`, the id the
  queue syncs with (`local_id`, stored on the invoice as `xpos_local_id`), not
  the `OFFLINE-<n>`/`LOCAL-<n>` number; the app resolves it after sync. A
  snapshot that names its submitted invoice (`scan_doc`) prints
  `MCDOC1:Sales Invoice:<name>`; no XPOS print path sets it yet. No URL, no
  checksum.
- **QR.** ECC level M, one byte-mode segment of the UTF-8 bytes (no ECI),
  4-module quiet zone, drawn as inline SVG in a 0.8in square that includes the
  quiet zone (the Ricoh scans at 200 dpi). Inline styles only: the Mule City
  Ticket print format, whose CSS the offline receipt uses, has none.
- **Not here.** Online prints (`printInvoice`: the network printer or the
  browser's `/printview`) render ERPNext's Mule City Ticket; its code is the
  Mule app's (MuleCity-gytr).
- **Library.** `qrcode` 1.5.4 (encoder, runs offline; `@types/qrcode` dev).
- **Code.** `services/scanCode.ts`; `ReceiptSnapshot.xpos_local_id` /
  `scan_doc`; `offlineStore.saveOffline` also returns `xposLocalId`.
- **Tests.** `scanCode.spec.ts`: both payload strings, the app's refusals, the
  printed SVG decodes back (ZXing) to the payload with ECC M and byte segments
  equal to its UTF-8 bytes (incl. a non-ASCII name), quiet zone, 0.8in box,
  placement top-right of the receipt; `offlinePrint.spec.ts`: both print paths
  print the queue's local id; `offlineSale.spec.ts`,
  `offlineReceiptStorage.spec.ts` updated.

## mule-v2.10.1-mc38 (unreleased)

### Receive on Account opens one dialog (MuleCity-6ev6)

mc37 staging walk 2026-10-04: one click on Receive on Account opened two
stacked copies of its dialog (one payment was created).

- **Cause.** PosView mounts two Carts (the desktop panel and the mobile tab;
  one is hidden only by CSS), and each Cart mounted `ReceiveOnAccountDialog`,
  opened from the store (`customerStore.showReceiveOnAccount`), so both opened.
  `CustomerEditDialog` (`customerStore.showCustomerEditDialog`) had the same
  shape and also opened twice.
- **Fix.** Both store-opened dialogs moved out of Cart into
  `components/cart/CartDialogs.vue`, mounted once by PosView beside the Carts.
  No behaviour change otherwise (same props, close and refresh on receive).
- **Tests.** `receiveOnAccountOnce.spec.ts`: PosView's layout (two Carts plus
  CartDialogs); one click on the empty cart's Receive on Account opens exactly
  one dialog (the old layout gave two).

### A Google pick no longer sends miles_source "manual" (MuleCity-6ev6, p644)

- **Cause.** `useDelivery.addDeliveryAddress` always sent
  `miles_source: "manual"` online, also after a Google pick with no typed
  miles. The site ignores the source when no miles are typed and stores
  "routes", so no data was harmed, but the request was wrong.
- **Fix.** `miles_source: "manual"` is sent only with typed miles; otherwise
  none is sent and the site decides (Google's Routes miles).
- **Tests.** `addressTypeahead.spec.ts` (pick without miles: no
  `miles_source`; pick with typed miles: `"manual"`), `delivery.spec.ts`
  updated.

### Prepaid mix order pickup keeps the order's tax rate (MuleCity-6ad5, app)

No XPOS change: the Mule app's `pos_workspace._copy_order_taxes` pins the
pickup invoice to its Sales Order's tax rows (see the app's commit).

## mule-v2.10.1-mc37 (unreleased)

### Cashier initials on Receive on Account and Settle (MuleCity-b9df)

Bill (2026-10-03): payments taken at the till on the shared pos@ login must ask
for listed cashier initials like Pay does, so the close sheet's By Cashier table
files them under the cashier instead of "(none)" (the mc25 49ue walk's open
question).

- **Till.** The Receive on Account dialog (cart, customer balance) and the
  Settle Invoice dialog (open tabs dialog, Unpaid tab, a past ticket) show the same Cashier initials box as Pay
  (`CashierInitialsField`, hint "Required to take the payment") when
  `requireCashierInitials` is on (profile `xpos_require_cashier_initials` and
  the user's row is a Shared Login). Take Payment stays disabled until the
  initials match the profile's cashier list (`cashierInitialsOk`); they are sent
  as `pos_cashier`, and after the payment is taken the avatar shows them
  (`rememberCashier`). The box is cleared for each customer/ticket. Enter in the box does
  nothing here (in Pay it moves to the amount); the amount is prefilled with the
  whole balance, so a quick "LE"+Enter must not take it in one keystroke. A named
  login sees no box and sends no `pos_cashier`; the server records their name.
  Shared by both dialogs through `composables/useTillCashier`. Both payments are
  online only (no offline queue), as before.
- **Server.** `payments.stamp_till_payment` no longer saves a shared-login
  payment without initials: it applies `invoices.apply_pos_cashier` with
  `payment=True`, so `receive_on_account` and `settle_outstanding_invoice` on a
  shared login refuse missing initials ("Enter your cashier initials to take
  this payment.") or unlisted ones ("Cashier initials ZZ are not on the cashier
  list of POS Profile …") before the Payment Entry is inserted. The Mule app's
  prepaid mix order (`counter_mix_orders._prepay`) goes through the same helper;
  its Pay already refuses without listed initials (`_check_cashier_initials`),
  so nothing changes there.
- **Tests.** `tillPaymentInitials.spec.ts` (both dialogs: blocked without listed
  initials, sends `pos_cashier`, avatar updated, named login not asked);
  `xpos.api.tests.test_till_payment_cashier` (refusal and stamping as the shared
  login, named login, flag off, nothing inserted on refusal).

### Pay button on a prepaid pickup shows what is left (MuleCity-m2s4)

mc36 staging walk 2026-10-03: a fully prepaid mix order loaded for pickup
(SAL-ORD-00014, advance $3.75) showed "Pay $3.75" on the cart while the Pay
dialog said Amount Due $0.00. The cart keeps the loaded ticket's
`total_advance` (from the app's `pickup_invoice`, `orderAdvance`), and the Pay
button reads `cartStore.amountDue`: the server preview's amount due once Pay has
priced the cart (the figure the dialog shows), before that the total less the
order's advance, never below zero. A new cart forgets the advance. Tests:
`prepaidPickupPayButton.spec.ts` (full, part and no advance; after the preview
the button and dialog agree).

## mule-v2.10.1-mc36 (unreleased)

### Prepaid mix orders show the order's own tax (MuleCity-3urg, MuleCity-af3t)

Bill (2026-10-02): prepaid counter mix orders are taxed. The Mule app
(`fix/af3t-mix-tax`) now gives a counter mix Sales Order the customer's native
tax (Tax Category, Tax Rule, template rows; 0% for Exempt/Resale), so
`counter_check`/`counter_quote` return tax-inclusive totals and each order's
own tax, Pay now prepays the order's grand total, and the pickup bills the
order's tax with nothing more owed.

- **Pay dialog breakdown.** The Subtotal and tax lines under Amount Due now
  read the cart summary's figures (`summarySubtotal`, `summaryTaxes`): once the
  site has priced a cart with mix orders, the order lines at the order's own
  amounts and "Tax on mix orders" from the order's own tax. The till's
  estimate (the mc27 walk's "Sales Tax 6.75% +$0.17" under an untaxed order,
  SAL-ORD-00013) is no longer shown for a mix order. Amount Due and the
  prepayment were already the orders' total, now tax-inclusive.
- **Amber answers.** Short ingredients / no price stay amber in the cart's
  check line, under Pay and in the Pay dialog (mc35); verified, unchanged.
- **Tests.** `mixOrderTax.spec.ts` mounts the Pay dialog for an untaxed and a
  taxed mix order (both fail on mc35).

## mule-v2.10.1-mc35 (unreleased)

### Sale dates on their own day (MuleCity-jh8j)

- **Date-only values read as local days.** The Orders list showed
  ACC-SINV-49747/49748 (posting_date 2026-10-01, rung ~22:45 EDT) as
  "Sep 30, 2026": `new Date("2026-10-01")` is UTC midnight, the evening before
  in US Eastern. One helper, `utils/localDate` (`parseLocalDate`,
  `formatLocalDate`), reads a `YYYY-MM-DD` value as local midnight and leaves
  anything with a time to `new Date`. Used by the Orders, Cashier, Expense,
  Bank Drop and purchase lists/dialogs, Stock Receiving and the receipt's
  delivery day (`deliveryDayLabel`, mc23). The printed receipt's date was
  already string-based and is unchanged.
- **Tests.** `localDate.spec.ts` runs in `America/New_York` and first asserts
  the old parse shows Sep 30.

### Saved dates are the till's day, not UTC's (MuleCity-jh8j, coordinator)

- **Expense, Bank Drop, purchase invoices and the desktop opening shift saved
  tomorrow's date after 8pm Eastern.** They took "today" from
  `new Date().toISOString().slice(0, 10)`, which is the UTC day. They now use
  `nowDate()` (`utils/datetime`), the same as the cart's `posting_date`: the
  boot's user or system time zone, else the browser's. Also the date pickers'
  Today/Now (`DateTimePicker`, `DateTimeInput`) and the offline pricing
  engine's validity date. The desktop (Electron) SQLite fallbacks for
  posting/opening dates use the machine's local day (`localToday`). Download
  file names still use UTC (nothing saved).
- **Tests.** `savedDatesLocal.spec.ts` runs at 21:00 America/New_York (UTC
  already Oct 2) and fails on the old code.

### The cart's mix check answers in amber (MuleCity-ra6h follow-up)

- "Can't order yet: Short ingredients ..." and a mix with no price are the
  site's answers (417 refusals), now amber in the cart as under Pay. A check
  that failed for another reason (5xx, bad response) stays red. The store keeps
  `mixCheckAnswered` from the call's `answered` flag. Offline stays red in the
  cart (unchanged).
- **Tests.** `tillCustomMixes.spec.ts`.

### Close Shift shows its Done screen (MuleCity-yn4b mc33 walk note)

- After a close the till jumped straight to Open Shift: `posStore.closeShift`
  hid the Close Shift sheet itself, so its Done screen (Print Summary, Done)
  never showed. The sheet now stays up after the close; Done closes it onto
  Open Shift. **Tests.** `shiftManagement.spec.ts`.

## mule-v2.10.1-mc34 (unreleased)

### Close Shift lists each tax account once (MuleCity-uimf, 50i proof 2026-10-02)

- **No 0.00 tax row on the close.** A shift with taxed and tax-exempt or
  resale sales listed "NC Sales Tax Payable" twice in the Close Shift tax
  breakdown: 0.00 from the 0% Tax Exempt / Resale template rows, and the real
  total. `_get_shift_tax_summary` (used by `get_shift_summary` and the saved
  POS Closing Shift's `taxes`) now leaves out any account/rate row that totals
  0.00. Rows of one account at different nonzero rates still stay apart, as
  ERPNext's own closing keeps them; a negative total (returns) still shows.
- **Tests.** Python `test_shifts.TestCloseTaxBreakdown`.

## mule-v2.10.1-mc33 (unreleased)

### Walk-in cash sales offline (MuleCity-yn4b, mc31 staging check 2026-10-02)

- **The walk-in account reaches the offline customer cache.** On staging the
  POS Profile "Mule City Retail" syncs only the "Mule City Customers" group,
  while its default customer, "Walk-In Customer", sits under "Mule City
  Internal References". `get_customers` applied the group filter to it, so the
  till never cached it, and offline the search could not find it. The group
  filter now lets through the profile's default customer and the site's
  walk-in accounts (`xpos_walk_in_customers`, i.e. Mule City's FilePro 338),
  if enabled, and nothing else from outside the groups. A preload that the
  profile's cap cuts short still carries them. Online search finds them too.
- **An offline start is on the walk-in customer.** The till put the profile's
  default customer on the cart by asking the server (`frappe.client.get`), at
  start and on "clear cart"; offline that call failed and the cart had no
  customer. Start, clear cart, clear customer and the ticket after an offline
  sale now share one helper (`services/defaultCustomer.ts`): the customer by
  ID at once, then its full row (tax category, group, territory) from the
  till's cache, from the server only when online.
- **Unchanged:** walk-in customers still get no delivery (mc23).
- **A till that cached customers before this build** gets the walk-in at its
  next online start or sync.
- **Tests.** Python `test_walk_in_cache` (a profile restricted to one group,
  capped at one customer, as a cashier-only login); vitest
  `walkInOffline.spec.ts` (the IndexedDB cache, offline); the bench story
  `offline-cold-start.cy.ts` starts offline on the walk-in, finds it by
  "walk", sells for cash and checks the sale posts to it.

### Pay waits for the buyer's tax (mc33 erp2 offline run, 2026-10-02)

- **Pay pressed while the buyer's tax is still loading now opens once it
  settles.** Before, `openPaymentDialog` returned without a word while the
  tax context was pending (just after choosing a customer; offline the
  server call has to fail first). The Pay button is disabled then, but the
  Pay key and the `xpos:process-payment` event were dropped. One erp2 run of
  the merged mc33 failed `offline-reload.cy.ts` this way (Pay never opened; a
  rerun of the same build passed). A failed tax lookup still keeps payment
  closed.

### Deploying this build

- **Reload each till once after the update.** The old service-worker cache
  is purged on the load after the new worker activates, not on the first
  load. Until that second load the old cache is still on the device.

## mule-v2.10.1-mc32 (2026-10-02, staging)

### No fixed-name file under /assets, and no logged-in page in the precache (MuleCity-68mo, staging audit 2026-10-02)

- **The precache held the logged-in till page as "icons".** vite-plugin-pwa
  added `pwa-192x192.svg`, `pwa-512x512.svg`, `apple-touch-icon.svg` and
  `manifest.webmanifest` to the precache as bare names. `modifyURLPrefix` only
  rewrites glob entries, so these resolved against `/xpos/sw.js` to
  `/xpos/<name>`. Frappe answers any `/xpos/<path>` with the till page, so on
  staging (mc31) the precache stored that page, with its CSRF token, three
  times. Removed: the plugin no longer writes the manifest or adds icons
  (`manifest: false`, `includeManifestIcons: false`). Workbox deletes
  precache entries a new build does not list, so a till sheds them on its
  first online load of mc32.
- **One manifest, at a no-store URL.** The page linked `./manifest.webmanifest`
  (from `/xpos` that is `/manifest.webmanifest`, a 404) and the plugin's
  `/assets/xpos/xpos/manifest.webmanifest`, a fixed name cached for a year.
  The page now links only `/xpos/manifest.webmanifest`, which `xpos/pwa.py`
  serves with `no-store`. `scripts/webManifest.ts` writes it.
- **Icons are content-named.** The PWA icons moved from `public/` to
  `src/assets/pwa/` and build as `assets/pwa-192x192-<hash>.svg`. The manifest
  links them by absolute URL, and `apple-touch-icon` too. The duplicate
  `public/xpos-logo-*.svg` copies are gone; the favicon was already hashed.
  The build's top level now holds only `index.html`, `sw.js`,
  `manifest.webmanifest` and `offline-shell-<hash>.html`.
- **Build check.** `yarn build` ends with `scripts/checkAssetNames.mjs`. It
  fails the build when the page or shell references a fixed-name or relative
  URL, when a precache entry is not an absolute content-named URL under
  `/assets/xpos/xpos/`, when a manifest icon is not, or when a new
  fixed-name file appears at the top level. `tests/assetNames.spec.ts` runs
  it against mc31's real build (fixture), which it rejects.
- **No cache holds the session.** `tests/swNoSessionCache.spec.ts` resolves
  every entry of the built precache the way the worker fetches it (against
  `/xpos/sw.js`). Each must come from a static file under `/assets/xpos/xpos/`,
  never `/xpos/<anything>`, `/app` or `/api`. No precached body may contain a
  CSRF token or the boot. It also checks that the runtime routes cache none
  of those URLs. The bench story `offline-no-session-cache.cy.ts` (in
  `yarn test:offline`) runs the till logged in, reads back every entry of
  every cache, and checks the same: `/assets` or `/files` only, and no body
  with the page's CSRF token or the boot.
- mc32 is this fix only.

## mule-v2.10.1-mc31 (2026-10-02, staging)

### Offline starts run this build's code, and a page the server sent keeps the till (MuleCity-q8aq, mc30 staging walk 2026-10-02)

- **The app shell is named after its content: `offline-shell-<hash>.html`.**
  On staging, mc30's worker precached `/assets/xpos/xpos/offline-shell.html`,
  and Cloudflare answered with mc29's shell (`cf-cache-status: HIT`; Frappe
  serves `/assets` with `max-age=31536000`). Workbox fetches the plain URL and
  keeps its revision only in the cache key, so a cached older file goes into
  the precache. Offline, the till then started on mc29's code. That code
  registered the old `/xpos/` worker and showed the old "No profiles found",
  which is why mc30's offline message never appeared. Every build now has a
  new shell URL that no cache has seen. The worker finds it in its precache
  manifest. No infra change: `/assets` keeps its year-long cache, which is
  right for content-named files.
- **The browser offline while the worker still reaches the server.** A
  page's offline switch does not always reach its service worker. Chromium's
  emulation (ATC's walk) shows this, and a laptop whose Wi-Fi drops mid-request
  can see it too. The worker then passes the server's page through, with its
  own boot and token, and every call from the page fails. The till now carries
  on offline as that page's user instead of showing the login, and fetches a
  fresh boot and token before its first write, as from the shell.
- **Tests.** The bench story `offline-cold-start.cy.ts` now runs behind a
  stand-in for that cache: the fixed shell URL answers with an earlier
  build's shell. It adds a case where the page is offline but the worker is
  not. Locally, ATC's Playwright method (fresh context, one online load of
  `/xpos`, `setOffline`, new tabs at `/xpos/` and `/xpos`) gets the earlier
  build's shell and the login on mc30, and the till or the offline message
  on mc31.

## mule-v2.10.1-mc30 (unreleased)

### The till starts offline from /xpos, the bookmark (MuleCity-q8aq, mc29 staging walk 2026-10-02)

- **`/xpos` and `/xpos/` start offline.** On mc29 an offline cold start of
  either failed with "No internet": the worker was registered with scope
  `/xpos/`, and Frappe redirects `/xpos/` to `/xpos` (what staff bookmark and
  Desk links to), which is outside that scope. The worker is now registered
  with scope `/xpos`, which covers `/xpos` and every `/xpos/...` page. Its
  script stays at `/xpos/sw.js`; the wider scope is allowed by the header the
  app already sends with it, now `Service-Worker-Allowed: /xpos`
  (`xpos/pwa.py`). This is an app change only: nothing in nginx, Cloudflare or
  site config. The manifest's `scope` and `start_url` are `/xpos`. On the first
  online load of mc30 the till unregisters mc29's `/xpos/` worker, which would
  otherwise keep `/xpos/...` pages (the longer scope wins).
- **An offline start with nothing saved says so.** The boot is saved at every
  online start of the till, before anything else runs, whether or not a shift
  is open. The offline start now waits for the database's own open (8 s limit)
  instead of a 5 s timer that could give up on a slow device, which ended on
  the login page. With no boot saved on the device, the login says the till is
  offline and has no saved session, and that it must be opened online once.
  An expired session after reconnecting is said there too, and that the
  waiting sales are kept.
- **No shift open, offline: a clear message.** Opening a shift needs the
  server, so offline it is not offered. Instead of "No profiles found. Check
  server connection", the opening screen says the till is offline and that a
  shift can only be opened with the internet on. The profiles load by
  themselves when the internet is back, or with Try again. A till with a shift
  open starts from its cached shift and sells offline as before.
- **Tests.** `tests/e2e/bench/offline-cold-start.cy.ts`: a fresh browser runs
  X POS online once, then `/xpos` and `/xpos/` are opened as a new page
  offline, with a shift open (sells, syncs with a fresh CSRF token) and
  without one (the offline message). Also `tests/offlineColdStart.spec.ts`,
  `xpos/api/tests/test_service_worker.py`, and a manifest check in
  `tests/offlineServiceWorker.spec.ts`.

## mule-v2.10.1-mc29 (unreleased)

### The till opens and reloads with the internet down (MuleCity-q8aq)

- **F5 or switching the counter PC on while offline now opens the till.**
  Before, the browser showed "No internet": the generated service worker bound
  its navigation route to `index.html`, which is never precached (Frappe
  renders `/xpos` with the session's boot and CSRF token), so it threw
  `non-precached-url` while starting up and registered none of its routes. The
  worker is now our own (`frontend/sw/sw.ts`, vite-plugin-pwa
  `injectManifest`).
- **Online, `/xpos` always comes from the server.** Till navigations
  (`/xpos`, `/xpos/*`, never Desk or other routes) go to the network; only
  when the network cannot be reached at all does the worker answer with the
  precached **app shell** (`/assets/xpos/xpos/offline-shell.html`: the built
  page with no boot, no token and no template placeholder; the build fails if
  any remain). A server answer, a 503 included, is passed through as it is.
- **What the device now stores.** On every online start the page saves its
  boot in IndexedDB (`xpos_offline_v3`, meta `offline_boot`) with the CSRF
  token and every key naming a secret removed at any depth (`csrf*`,
  `*token*`, `*secret*`, `*password*`, `api_key`, `sid`, `sentry_dsn`,
  `ipinfo`). It still holds what the till runs on: the user's name, email and
  roles, the user's POS rights, site defaults, POS and selling settings,
  branding, translations. It is removed at logout and never saved for a
  Guest. Started from the shell, the till runs offline as that boot's user
  and sells into the queue as before.
- **What the device does not store.** No CSRF token or session id, and no
  page HTML: the HTML cache (`xpos-html-cache`, 7 days of `/xpos` with boot
  and token) is gone and deleted on activate, with the old `xpos-api-cache`.
  The GET `/api/method/` cache keeps only an allowlist, which is empty: every
  read the till makes is a POST (not cacheable by a service worker) and comes
  from IndexedDB offline; the only GETs are `xpos.api.auth.get_csrf_token`
  and the new `get_session_boot`, which are never cached. The files cache now
  takes public `/files/` only, not `/private/files/`; assets and public files
  are cached as before, same-origin only.
- **Before the first write after reconnecting, a fresh boot and token.** A
  page started from the shell, or one that lost the network, marks its
  session stale; the next call (`services/api.ts`) first GETs the new
  `xpos.api.auth.get_session_boot` (boot + CSRF token, as `/xpos` embeds
  them; Guests refused) and replaces `window.xpos.boot` and the token. The
  offline sync does this before replaying addresses and sales. If the server
  says the session has expired, nothing is sent, the till shows its login,
  and the queue stays as it was (no retry counted, nothing to the
  need-attention list); the sales sync after signing in.
- **Tests.** `tests/offlineBoot.spec.ts` (no token saved, refresh before
  writes, expiry), `tests/offlineSessionSync.spec.ts` (queue intact),
  `tests/offlineServiceWorker.spec.ts` (worker routes and the built `sw.js`),
  and the bench story `tests/e2e/bench/offline-reload.cy.ts`. The bench
  Cypress config treats the bench origin as secure so the plain-http erp2
  slot has its service worker.

## mule-v2.10.1-mc28 (unreleased)

### Status reads "in sync" soon after reconnecting (MuleCity-rcxk, mc23 staging walk 2026-10-02)

- **After the till goes offline and back online, the caches refresh.** The
  status control read "Online · check data sync" for up to 5 minutes although
  everything was cached: the stale limit equalled the 5-minute refresh
  interval, and the periodic refresh that fell while offline was skipped, so
  nothing refreshed until the next tick. `offlineStore.handleOnline` now also
  schedules the cache refresh (customers and addresses, products and stock,
  taxes, open orders: `syncOfflineData`) 3 s after the network comes back,
  debounced, and cancelled if the till goes offline again first, so a flapping
  network refreshes once. The stale limit is now 1.5x the interval (7.5 min,
  `utils/cacheFreshness.ts`, shared by `CacheSyncStatus` and the store). A
  failed, incomplete or missing refresh still reads "check data sync".
- **The console's 503s for `/xpos/orders` and `/xpos/pos` are not XPOS.** They
  are Cloudflare Speed Brain on the staging zone (`nmc-atelier.com`): its
  `Speculation-Rules: "/cdn-cgi/speculation"` header has Chrome prefetch a
  link on pointerdown, Cloudflare answers the uncached prefetch with 503, and
  the SPA router handles the click. Production (`erp.mulecity.com`) sends no
  such header. Turning Speed Brain off for the staging zone silences them; no
  XPOS change. (Separately found: the generated service worker's navigation
  route throws `non-precached-url` because `index.html` is not precached, so
  the runtime caching routes after it never register; left as is here,
  follow-up bead.)

### A return refunds what ERPNext posts, to the cent (MuleCity-2un7, mc23 staging walk 2026-10-02)

- **Cause.** ACC-SINV-49757 sold $5 + $1 at NC 6.75%: tax on the $6 net is
  $0.405, which ERPNext (System Settings "Commercial Rounding", tax summed on
  the net and rounded once since Accounts Settings `round_row_wise_tax` is off)
  posts as $0.41, $6.41. Its offline return ACC-SINV-49758 refunded $6.40: the
  cart rounded the return's -$0.405 with JS `Math.round`, which rounds half
  toward +infinity (`Math.round(-40.5)` is -40), so -$0.40. ERPNext posted
  -$6.41, leaving -$0.01 outstanding. Online returns had it too: a return
  skips the server preview and pays the cart's own total.
- **Till.** The cart rounds money half away from zero, as Frappe's Commercial
  Rounding does (`utils/numberFormat.roundTo`, checked against
  `frappe.utils.data._round_away_from_zero`): each line's net to the cent (as
  the invoice line's amount), the tax rows, the Net Total discount shares, the
  grand total and the rounded total (-$6.50 rounds to -$7 as ERPNext's
  `rounded_total`, not -$6), the cart line's shown total and the receipt
  snapshot. No negative zero. `tests/returnRounding.spec.ts` replays 49757/49758.
- **Server safety net** (`invoices.absorb_replay_rounding`). An offline sale or
  return replayed (`create_invoice` with `local_id`) exactly one smallest
  currency unit short of the invoice's total, in the invoice's own direction,
  writes that cent off to the POS Profile's write-off account (ERPNext's POS
  `write_off_amount`, cost center from the profile) instead of posting a cent
  owing (or refusing a sale as a partial payment). The payment stays what the
  drawer took or paid out, and the timeline says so ("Offline return synced
  paid $6.40 against the invoice total of $6.41: the $0.01 rounding difference
  was written off to ..."). Two cents or more, online sales, credit sales (no
  payment) and over-refunds (ERPNext refuses those) are left alone.
  `xpos.api.tests.test_replay_rounding` sells as the shared counter login.

## mule-v2.10.1-mc27 (2026-10-02, staging)

### Till mix check polish (MuleCity-ra6h, mc26 staging walk 2026-10-02)

- **A mix line shows what its order bills.** Treehouse Treasures Mix 4AC2EE,
  100 lb: the line said $25.20, the check and the order $25.16. Cause: the web
  till takes its settings from the page's boot, which had no
  `currency_precision`, so the cart rounded every line rate to a 3-place
  fallback ($0.291628665/lb became $0.292; less the $0.04/lb mixing rate,
  100 x 0.252 = $25.20 against ERPNext's 100 x 0.251628665 = $25.16). This hit
  every web-till line with a rate finer than 3 places (per-pound feed too), and
  the rounded rate is what the cart posts as `price_list_rate`, so a mix's free
  made bags on the ticket could be refused as "displayed price needs review".
  - `extend_bootinfo` now sends `currency_precision` (with
    `item_rate_precision`, the invoice line's 9 places), the same dict as
    `get_erp_settings` (`settings.currency_precision_settings`); an older boot
    falls back to `sysdefaults`.
  - The site's `counter_check`/`counter_quote` give each order its cart line
    (`line_index`), `rate`, `amount`, `net_total` and `taxes` (Mule app,
    MuleCity-ra6h). Once the check is in, the mix line, the summary's
    subtotal and taxes, the total and Pay use those; while it is checking the
    line and the total say "Checking…" and Pay waits ("Checking the price…").
- **Expected refusals are answers, not errors.** `call(method, args, cb,
  { answers })`: a refusal the caller expects is still thrown (with
  `answered: true`) but kept out of the error log and its badge. The cart's
  mix check and Pay's quote treat a 417 (ValidationError: "Short ingredients",
  no price) as an answer; the address lookup treats 417/429/
  AddressLookupUnavailable so. A mix order's refusal under Pay reads "Can't
  order yet: ..." (amber), and the offline "Custom mixes can't be ordered
  offline" in the payment dialog is shown in its mix block instead of a red
  toast. (The offline refusal never reached the badge; it was a red toast.)
- **Add-address tells the clerk what miles were saved.** When the site's
  Google Routes lookup replaces typed miles (by design), the delivery row and
  the success toast say "Saved: 0.8 mi (Google route), you typed 3 mi"
  (`utils/savedMiles.ts`, from `add_delivery_address`'s `miles`/
  `miles_source`). Typed miles that stood (no Google miles) say nothing.
- Needs the Mule app commit for MuleCity-ra6h (order line amounts; shortages
  read "6,171,890 lb", not "6.17189e+06 Pound"). With an older Mule app the
  line keeps the cart's own figure (now at 9 places).

## mule-v2.10.1-mc26 (2026-10-02, staging)

### Google address typeahead in the till's add-address form (MuleCity-p644)

Bill 2026-10-01 (MuleCity-gvxs): type the address, pick Google's suggestion,
and the fields fill in, with the miles. The site already proxies Google Places
(Mule app `address_lookup.autocomplete` / `resolve`, login-only, rate-limited
per user, the key never leaves the server); the till's add-address form now
uses it.

- Online, the street field of "Add new address" is a typeahead: from 4
  characters and a ~300 ms pause the site's suggestions show under it; arrows
  move, Enter or a tap picks, Esc closes the list (not the dialog). A pick fills
  street, line 2, city, state and ZIP, shows "Google: N mi one way" (and "check
  the street number" when Google does not know it as one door), and the save
  sends the county and the point (`latitude`/`longitude`) with the address.
  Changing the street, city, state or ZIP after a pick drops the pick's point.
- One UUID session token per address form; a new one after a pick and when the
  form closes.
- Fallbacks: offline, no lookups (the typed form and the queued add as before).
  When the site cannot look up (no key, Google refusing, e.g. Places API (New)
  not enabled, which comes back as AddressLookupUnavailable; too many lookups;
  no site hook) the form says "Address lookup isn't available — type the
  address", stops asking for 5 minutes, and the typed address with typed miles
  saves as before. A network failure is treated as offline (no note).
- Fork API (one surface, as `add_delivery_address`):
  `xpos.api.customers.address_autocomplete(text, session_token)` and
  `address_resolve(place_id, session_token)` call the site hooks
  `xpos_address_autocomplete` / `xpos_address_resolve`; with no hook they refuse
  and the till types. `add_delivery_address` takes optional `latitude` /
  `longitude`, passed to the site hook only when given (older hooks keep
  working); an offline-queued add replays them too.
- Needs the Mule app commit that registers the two hooks (MuleCity-p644).
  Until Places API (New) is enabled on the key, the till shows the note and
  works as typed.

### The cart's mix check places nothing (MuleCity-ynb9)

The cart's ingredient check (debounced 600 ms on every cart change) called the
Mule app's `counter_mix_orders.counter_quote`, which places the Sales Order, its
Work Order and Stock Reservation Entries in a savepoint and rolls them back: Bin
row locks and a full order on every change. It now calls the app's read-only
`counter_mix_orders.counter_check`, same answer and shape (`orders`,
`orders_total`, `ticket`, `ticket_due`, or the "Short ingredients" refusal).
Pay still asks `counter_quote`, and `counter_checkout` places the order.

- `cartStore.checkMixOrders` asks `counter_check`; `openMixOrderPayment` is
  unchanged. Needs a Mule app with `counter_check` (MuleCity-ynb9).
- vitest: `tillCustomMixes.spec.ts` checks the cart asks `counter_check` and
  never `counter_quote`, and Pay still asks `counter_quote`.

## mule-v2.10.1-mc25 (2026-10-02, staging)

### Close Shift counts the till's Payment Entries (MuleCity-49ue)

On the mc24 staging walk (2026-10-02) a custom mix order paid now in cash
(advance Payment Entry ACC-PAY-05006, $0.28) was not in the shift's expected
cash, so the drawer was over. The pickup ticket later uses the advance and takes
no cash, so that money was never expected in any shift. Payments on account and
settled tickets (also Payment Entries) were missing from the till's close the
same way.

- A Payment Entry taken at the till carries its POS Opening Shift in
  `reference_no`, the tag `receive_on_account` and `settle_outstanding_invoice`
  already set and the desk closing (`closing_processing.data.get_payments_entries`)
  already reads. The Mule app's mix-order prepayment now sets it too (it used
  the cart id; the cart id stays on the Sales Order and in the remarks).
- `xpos.api.shifts.get_shift_till_payments(shift)`: submitted Payment Entries
  with `reference_no` = the shift, Receive counted in, Pay counted out, in the
  cash account's currency. `get_shift_expected_amounts` adds them, so the close
  sheet's Expected and the saved POS Closing Shift's `payment_reconciliation`
  include them; `close_shift` also lists them in the closing's `pos_payments`.
- No double counting: the pickup ticket's advance is in its `advances` table,
  not a payment row, so the later shift expects only the cash that ticket took.
- New custom field `Payment Entry.pos_cashier` (Cashier). The helper
  `xpos.api.payments.stamp_till_payment(pe, pos_profile, shift, initials)` sets
  the shift tag and the cashier the invoice way (`apply_pos_cashier`); the Mule
  app's prepayment passes the initials typed at Pay. `receive_on_account` and
  `settle_outstanding_invoice` take an optional `pos_cashier`; their dialogs
  don't ask yet, so on the shared login those payments count under "(none)".
- `get_shift_summary` returns `till_payments` (`{mode: {count, amount,
  currency}}`) and `by_cashier` rows gain `payments_count`/`payments_total`.
  `payment_summary` stays the invoice payment rows only.
- Close Shift shows "Payments received" (mode, count, amount) and, when there
  are any, Payments and Payments Total columns in By Cashier.
- Tests: `xpos/api/tests/test_shifts.py` (`TestTillPaymentsInTheShift`),
  `frontend/tests/closingTillPayments.spec.ts`; Mule app
  `test_counter_mix_orders` (prepay in one shift, pickup in a later shift and in
  the same shift) and `test_xpos_counter_settings` (payment on account).

## mule-v2.10.1-mc24 (2026-10-02, staging)

### Close Shift waits for offline sales (MuleCity-86ea)

On staging (2026-10-01) a queued sale was refused at sync ("1 need attention")
and Close Shift closed anyway, so that sale's cash was not in the closing.

- `ClosingDialog.vue` reads this browser's offline queue when it opens and again
  on Close Shift (`frontend/src/utils/closeShiftGuard.ts`). Every Close Shift
  entry point (navbar, menu, Ctrl+Shift+O) opens this dialog.
- Counted: every queued sale for this till's POS Profile, from any shift (a
  stuck sale from an earlier shift is still missing money). Held drafts and
  another profile's sales are not counted.
- Waiting sales (pending, syncing, failed and retrying): when online the dialog
  syncs them first; when offline it says to reconnect (closing is online-only).
- Sales that need attention (refused or out of retries): a red list with the
  customer, amount and error, and "Open offline invoices" to fix (Requeue) or,
  where the profile allows deleting offline invoices, remove them.
- Close Shift stays disabled while either list is not empty. There is no
  "close anyway": the profile's existing `allow_delete_offline_invoice` is the
  manager's way out.
- Tests: `frontend/tests/closeShiftQueue.spec.ts`.

### Batch picker reads Serial and Batch Bundle stock (MuleCity-86ea)

- `xpos.api.items._get_batch_data` summed `Stock Ledger Entry.batch_no`, which
  is empty when stock moves through a Serial and Batch Bundle (ERPNext v15+), so
  `get_item_detail` returned `batches: []` for a lot with 20 on the shelf. It now
  uses ERPNext's `get_batch_qty(item_code, warehouse, for_stock_levels=True)`,
  which reads bundle entries and legacy `sle.batch_no` rows together, in the
  Stock Settings pick order. `for_stock_levels` avoids taking unconsolidated POS
  Invoice qty off twice (`get_pending_batch_qty` already does). Expired and
  sold-out lots are still left out.
- The picker shows "Made: <date>" when a lot has no expiry
  (`manufacturing_date` on each `get_item_detail` batch row).
- The shared cashier login (Mule POS Cashier + Desk User) gets the same list:
  the helper's queries and `frappe.get_all` on Batch need no read permission.
- A chosen lot travels as `batch_no` on the invoice row; ERPNext turns it into
  the outward bundle.
- Tests: `xpos.api.tests.test_batch_picker`.

### Custom mixes can be ordered from the item list (MuleCity-zstm.20)

mc23 staging walk (2026-10-02): every custom mix showed "Out of Stock $0.00"
and could not be put in the cart; the walk's mix orders were placed from the
bench. Bill (2026-09-30): a mix is ordered at the till (pickup or delivery, on
account or paid there), and the till shows whether its ingredients are there
before ordering. **Needs the Mule app's `xpos_list_rate` hook and its Stock
Reservation Entry grant for the till login (MuleCity-zstm.20 app commits);**
with an older app a mix still lists as made to order but shows "No price" and
can't be added. No migrate needed for XPOS.

- Item card, list row and search: a made-to-order item (`is_made_to_order`,
  from the site's `xpos_made_to_order_items` hook since mc13) is never "Out of
  Stock" and can be tapped; with nothing made its badge reads "Made to order".
  The cart already let it in (`checkAvailability`); the tiles didn't.
- New site hook `xpos_list_rate` (`xpos.api.items.LIST_RATE_HOOK`): callables
  `(item_code, price_list, uom, conversion_factor, customer, transaction_date,
  qty)` returning a list rate or None. `selling_price` asks it first, so the
  item list, `get_sale_unit` (unit change), the barcode/detail lookups, the
  invoice price lock and Repeat all price a mix the same way. Mule City answers
  with the mix's recipe price (`mix_price.bom_list_rate`, the base its Sales
  Order gets). None keeps ERPNext's Item Price lookup.
- `get_pos_items`: an item whose price raises (a mix whose recipe needs review)
  is listed at rate 0 with `price_error` (the reason), and the rest of the page
  still loads. The tile shows "No price" with the reason on hover, never $0.00.
- Cart (`cartStore.addItem`, `addItemWithDetails`): a made-to-order item with no
  price is refused with the reason. Offline, a mix is refused unless it is made
  bags on hand at a price the till already has ("Custom mixes can't be ordered
  offline..."); orders stay online-only, as before.
- Cart: with a mix to order and a pickup date, the cart asks the site's
  `counter_mix_orders.counter_quote` (debounced, the same check Pay makes) and
  shows "Ingredients on hand. Mix order $X." or the site's refusal, e.g. "Can't
  order yet: Short ingredients: ..." (MuleCity-mxwy.16). Pay still asks again;
  it is the gate. No override at the till.
- Tests: `frontend/tests/tillCustomMixes.spec.ts`,
  `xpos.api.tests.test_made_to_order` (TestSitePricedItems), Mule
  `test_till_custom_mixes` (as the till's own login).
- Touched in `xpos/api/items.py`: `selling_price` and the pricing loop of
  `get_pos_items` only (plus the `LIST_RATE_HOOK` constant).

## mule-v2.10.1-mc23 (2026-10-02, staging)

Bill's counter review of 2026-10-01 (epic MuleCity-qajl). **Migrate needed**
(new custom fields on Sales Invoice and POS Invoice, and `pos_notes`,
`pos_delivery_miles` and `pos_delivery_miles_source` on the Sales Order header). Needs the Mule app's
`xpos_delivery_customers` change (address title, line 2, state, ZIP and the
primary/shipping flags); with an older app the picker still works but has
nothing to preselect or search by beyond street and town.

### Offline cache of addresses, contacts and miles (MuleCity-qajl.4)

Bill: "we should cache addresses and contact info for customers so offline can
still do shipping!"

- Each cached customer row carries its delivery addresses in full (`xpos_delivery.
  addresses[]`: name, title, both street lines, town, state, ZIP, miles,
  miles source, `is_primary_address`, `is_shipping_address`) and its contacts
  (`xpos_contacts[]`: name, full name, phones, emails, `is_primary_contact`;
  `xpos.api.customers._customer_contacts`, three batched queries). They refresh
  with the customer cache: at till open and on every sync, as the tax contexts do.
- The cache panel lists "Addresses" (how many, when refreshed; it fails when the
  customers or the delivery policy could not be fetched).
- Electron: the `customers` table keeps every key the browser keeps, in one JSON
  column `xpos_row` (schema.sql and a startup migration). Before, the extra keys
  (`xpos_delivery`, `xpos_has_*`, ...) failed the insert, so an Electron till's
  customer cache was not filled by the preload (the 6nb1 gap).
- Tests: `frontend/tests/offlineAddressCache.spec.ts`,
  `xpos.api.tests.test_customers` (TestCachedContacts), Mule
  `test_xpos_delivery`.

### Delivery facts stored on the sale (MuleCity-qajl contract)

- New fields on Sales Invoice and POS Invoice: `pos_delivery_miles` (Float) and
  `pos_delivery_miles_source` (Select: `address` | `manual`). **Migrate needed.**
- `create_invoice` and `save_draft_invoice` store, through `apply_delivery_facts`:
  the standard `shipping_address_name` with its `shipping_address` display
  (ERPNext's `get_address_display`), the day (`pos_delivery_date`; the draft path
  did not save it before) and the miles with their source. They ride in the
  sale's data, so an offline sale keeps them through the queue. A parked tab
  returns them (`get_invoice_details`).
- The offline receipt snapshot (`ReceiptSnapshot.delivery`: address name, full
  address, miles, miles source, day) is filled for a delivery sale. Printing it
  is the prints lane's (qajl.5); `receiptTemplate.ts` is unchanged.

### Customer card (MuleCity-qajl.2)

- Recent purchases is gone (Repeat in the top bar does it). Credit limit stays.
- Add delivery is its own button on a line below the account row. Once added,
  the line shows where it goes, its miles and the day, which can be changed
  there. Who sees it: see "The delivery address rule" below (it replaced "only
  when the customer has an address").

### The delivery address rule (Bill 2026-10-01 22:52, MuleCity-qajl.2/.3)

Bill: a delivery always needs a real customer; use the customer's one address,
else their one shipping address, else pick from the list, or add a new address
right at the till. **Needs the Mule app's `address_lookup.py`**
(`xpos_add_delivery_address`, `xpos_walk_in_customers` hooks) and its
`address_type` on cached addresses; without them the walk-in list is the POS
Profiles' default customers only and adding an address is refused.

- **No delivery for walk-ins.** `xpos.api.delivery.walk_in_customers()` = every
  POS Profile's default customer plus the site's `xpos_walk_in_customers` hook
  (Mule City: Walk-In Customer and FilePro's CASH 338). It rides on the cached
  delivery policy (`walk_in_customers`), so the till hides Add delivery for them
  online and offline. The server refuses (`refuse_walk_in_delivery`, called by
  `apply_delivery_facts` and `resolve_new_shipping_address`) a sale, parked tab
  or preview to a walk-in or no customer that carries a shipping address, an
  address typed offline, delivery miles or the site's delivery line: "Delivery
  needs a named customer, not ...". A day alone is not a delivery. Returns pass
  (a FilePro-era 338 sale with a DEL line can still be returned).
- **Who sees the button:** any named, non-walk-in customer on a sale (not a
  return) when the site quotes delivery, online or offline, address or not.
- **Which address:** the only address; else the only Shipping-type address
  (`address_type`; `is_shipping_address` is Frappe's single *preferred* shipping
  flag, so it cannot say "one shipping address"); quoted and added at once when
  it has a price. Otherwise the picker (primary shipping preselected). "Change
  delivery" always opens the picker.
- **Add new address**, always in the picker; with no addresses the button opens
  it directly: street, line 2, city, state (NC by default), ZIP, optional name and
  miles. Online `xpos.api.customers.add_delivery_address` (thin wrapper on the
  site hook) makes a Shipping Address of the customer, or returns the one with the
  same lines, looks up Google's miles and answers with the cached address shape,
  `address_display`, `miles_pending`, `latitude`/`longitude` with
  `geolocation_pending` (coordinates are None until MuleCity-gvxs adds the
  Address fields; cached addresses carry them too, nothing geocodes) and a
  quote; when Google finds no miles the
  form asks for typed miles (kept on the Address as `manual`, flagged for review)
  or the clerk types the charge. The new address goes on the customer's cached
  row at once.
- **Offline:** the add is queued (`services/addressQueue.ts`, sync meta, browser
  and Electron) under a `LOCAL-ADDR-` id that the cart uses as the address name.
  At sync the queue is replayed first, with typed miles as `manual_offline`; the
  local id -> Address pair goes to the sync id map, and each queued sale's local
  id is swapped for the real name before it is sent. A sale still carries the
  whole address (`xpos_new_shipping_address` with state, ZIP and `local_id`), so
  if the replay did not run (the Electron sync engine pushes sales on its own),
  `resolve_new_shipping_address` makes it through the same site hook: one
  Address either way. An add the site refuses is kept and listed in the sync
  errors, not retried.
- Tests: `frontend/tests/delivery.spec.ts` ("Bill's address rule"),
  `frontend/tests/addressQueue.spec.ts` (replay order, refusal, network drop),
  `xpos.api.tests.test_delivery` (TestNoDeliveryForWalkIns,
  TestAddADeliveryAddressAtTheTill), Mule `test_address_lookup` and
  `test_xpos_delivery`, bench stories in `tests/e2e/bench/offline-delivery.cy.ts`
  (no-address customer adds one offline and syncs; walk-in sees no Add delivery).

### Add delivery picker and the delivery day (MuleCity-qajl.3)

Bill: "if they have multiple addresses, it pops up the addresses with the
primary shipping address as default, but can select others. and can search. it
should show miles and cost." / the clerk picks the delivery day at the POS.

- One address with a price (miles, standing charge or free): quoted and added at
  once, as before. Several, one with no miles, or offline: the picker opens on
  the primary shipping address (else shipping, else primary, else the first),
  with a search box (street, line 2, town, name, ZIP) and each row's miles (or
  "no miles") and cost. Row costs are the till's own quote from the cached
  policy (`quoteOffline`); the chosen row is quoted by the site online, as before.
  A standing charge or free delivery shows on every row.
- An address with no miles: the clerk types its one-way miles; they are priced by
  the policy, the line says "miles typed at the till", and the sale keeps
  `pos_delivery_miles_source = manual` (the site adds its review Comment, as for
  miles typed offline). Leaving the miles empty still lets the clerk type the
  charge. The typed miles are not written back to the Address.
- Delivery day: a date in the picker (default the day already chosen, else
  today), changeable on the card. It is the sale's `pos_delivery_date`; with a
  counter order in the cart it also sets the mix pickup date, which the Mule app
  uses as the Sales Order's `delivery_date`.
- Removing the delivery line drops the delivery (address, miles, day facts) from
  the sale.
- Offline it behaves the same from the cache. One address with a price is now
  added at once offline too (the rule above); the add-address form is in the
  picker online and offline.
- Tests: `frontend/tests/delivery.spec.ts` (picker stories online and offline),
  `xpos.api.tests.test_delivery`, bench story in
  `tests/e2e/bench/offline-delivery.cy.ts` (three addresses, primary shipping
  preselected, search, a no-miles row priced from typed miles, synced sale keeps
  address, day and miles).

### Clear the customer and basket (MuleCity-zstm.22)

Bill: "on xpos, in staging, STILL no way to clear out the current customer."

- A control beside the customer's name (`ClearCustomer.vue`, `data-testid=
  "clear-customer"`) clears the customer, every line, discounts and delivery,
  and puts back the profile's default (walk-in) customer (`cartStore.clearAll`;
  the walk-in row comes from the till's cache, else the server). It asks first
  when the basket has lines; with only a customer it clears at once. Disabled for
  walk-in with an empty basket; hidden in return mode (the return banner has its
  own exit). Pure client state: works offline. The trash button is unchanged
  (basket only, customer kept).
- Tests: `frontend/tests/clearCustomer.spec.ts`.

### Orders in flight and the indicator at the customer's name (MuleCity-zstm.23, mxwy.10)

Bill: the top-bar Orders defaults to the selected customer's orders, still
searchable; no customer = every order in flight; a clear indicator next to the
customer's name when they have orders in flight or ready for pickup.

- **Needs the Mule app's `pos_workspace.find_orders` change** (customer optional,
  `limit`, `readiness`/`progress` per row; app branch `feat/qajl-orders`). It
  still returns a list, so mc22 keeps working against the new app; with an older
  app this release lists orders without readiness.
- `/orders` opens two tabs: **Orders in flight** (default) and **Sales history**
  (the old Orders view, reprint unchanged; `?tab=history`). In flight = submitted
  Sales Orders, not Closed/Completed, `per_billed < 100`: what the till's pickup
  closes (`pickup_invoice` refuses a fully billed order; its invoice updates
  stock, so one pickup bills and delivers). Scope: the cart's customer (walk-in =
  everyone), or `?customer=`; "Show all orders" / "Only <customer>" switch it.
  Each row says how far along it is (Ready for pickup / With the mill / Partly
  picked up / Waiting, from the order's Work Orders); ready rows stand out.
- **Delivered orders are not pickups** (MuleCity-x4kb, the till never moves
  stock twice): an order with goods on a submitted Delivery Note (all or part)
  is listed as "Delivered — not billed" (`readiness: delivered`, its notes named),
  Load for payment is disabled with "Already delivered on <DN>; bill it from the
  Delivery Note at the desk", and the indicator never counts it as ready. The
  Mule app's `pickup_invoice` refuses it too.
- **Load for payment** does what the Mule City dialog did: `pickup_invoice` (the
  delivery-to-pickup notice, fxh advances), `cartStore.loadFromInvoice`, back to
  the till. It needs an empty basket and the internet.
- The indicator (`CustomerOrdersBadge.vue`) sits after the customer's name: a
  quiet "N orders" when they have orders in flight, a green "N ready" when any is
  ready. Click opens their orders. Walk-in or none: nothing.
- Offline: every unsearched list is kept in the sync-meta store
  (`open_orders::<profile>::<customer|*>`, the way the tax contexts are), and the
  background sync refreshes the everyone list. Offline, the view and the
  indicator show that last known list with its time, searched on the till (a
  customer never fetched alone is read from a complete everyone list); with
  nothing kept the view says it does not know and the indicator shows nothing.
  Never "no orders" it does not know.
- Tests: `frontend/tests/openOrders.spec.ts`, bench story
  `tests/e2e/bench/offline-orders.cy.ts`; Mule `test_find_orders`.

### Screen cleanup (MuleCity-qajl.1)

Bill: "we don't need Cart" / "we don't need this line anymore: Mule City,
Customer Mixes, Orders for Pickup, Practice site" / a red Practice site banner
lower left / "online and in sync can be combined into one thing" / "we don't
need Main - MCSF!" / "we do need the initials of the current user where the
profile is."

- No "Cart" heading: the customer button has the line.
- The Mule City row is gone. Its dialog stays (`MuleWorkspace.vue`): `open('mixes')`
  and `open('orders')` are exposed and answer the window event
  `xpos:open-mule-workspace` (`{detail: {mode}}`). Customer Mixes opens from a
  **Mixes** button on the customer card; open orders come through the Orders view.
- **Practice site**: a fixed red banner lower left (`PracticeSiteBanner.vue` in
  `DefaultLayout.vue`, browser and Electron), only when
  `boot.mule_practice_site` is true. Never on production.
- **One status control** (`CacheSyncStatus.vue`, `utils/statusSummary.ts`): one
  label for connection, pending sales and the offline cache ("Online · in sync",
  "Offline · 1 pending · saved data", "Online · 2 pending · check data sync");
  the cache detail, Refresh now and Pending sales sit behind it. Shown with
  offline mode or pending sales, as before.
- The warehouse badge ("Main - MCSF") is gone.
- The avatar shows initials. A named login: its own (`initialsOf(userFullName)`).
  The shared register login (1p4i): the initials last accepted at Pay this
  session (`posStore.lastCashierInitials`, in memory, set when Pay submits), a
  neutral mark before the first sale. Pay still asks every sale.
- Electron `MenuBar.vue` is unchanged (it never had the warehouse, avatar or
  sync label).
- Tests: `statusSummary.spec.ts`, `cashierInitials.spec.ts` (initials),
  `muleWorkspace*.spec.ts` (banner, dialog by event).

### Delivery on the offline receipt (MuleCity-qajl.5, XPOS half)

Bill: "delivery should both be a line item on the printed receipt, but also a
section on the receipt."

- `buildReceiptHtml` prints a Delivery section after the customer, from the
  snapshot's `delivery`: the address ("Address not recorded" when none), then
  "Miles: 12 mi · Day: Monday, October 5, 2026". Miles read "12 mi", "12 mi,
  typed" (miles the clerk typed) or "miles not known"; the day is the prints'
  long style, read as a local date. Same wording as the Mule City Ticket's
  section (Mule app `print_delivery`), so offline and online prints match.
- The DEL line still prints with the items. A pickup sale (no `delivery` on the
  snapshot, including snapshots queued by an older till) prints no section.
- The receipt note keeps its line breaks.
- New custom fields `pos_delivery_miles` (Float) and `pos_delivery_miles_source`
  (Select: `address` | `manual`) on the **Sales Order header**, defined as on
  Sales Invoice (read-only, `no_copy`), after `delivery_date`. **Migrate
  needed.** The till does not fill them; the Mule app writes the miles at order
  time on counter orders for the order slip and Work Order.
- A delivery priced by a standing charge or a no-charge exception still keeps the
  address's miles on the sale (`pos_delivery_miles`, source `address`) whenever
  the address has miles: the quote carries them and `apply_delivery_facts`
  stores what the cart sends. Pinned in `frontend/tests/delivery.spec.ts`.
- Tests: `frontend/tests/receiptTemplate.spec.ts` ("the Delivery section").

### Cashier initials on returns, and the close sheet by cashier (MuleCity-qajl.6)

Bill: "we should do initials for returns as well."

- Returns already asked (mc22, confirmed on staging 2026-10-01: ACC-SINV-49748,
  `pos_cashier` BI). New vitest cases pin it: a return on the shared login is
  blocked until the initials are on the list, and sends `is_return`,
  `pos_cashier` and its note, online and queued offline
  (`frontend/tests/cashierInitials.spec.ts`).
- `get_shift_summary` reads `pos_cashier` and returns `by_cashier`: one row per
  initials (sales count and total, returns count and total; ERPNext's
  `grand_total`, so return totals are negative), sorted by initials, then a
  "(none)" row for invoices saved without initials (a named login). The Close
  Shift sheet shows it as a "By Cashier" table under Returns (return totals as
  positive amounts). Closing is online only. An older server without
  `by_cashier` shows no table.
- Tests: `xpos.api.tests.test_shifts` (TestCloseSheetByCashier),
  `frontend/tests/closingByCashier.spec.ts`.

### Notes on sales, orders and returns (MuleCity-qajl.7)

Bill: "we should be able to add notes to sales, orders, and returns as well."

- New custom field `pos_notes` (Small Text, "POS Notes", after `delivery_date`,
  editable after submit) on the **Sales Order header**. **Migrate needed.**
  Same fieldname as Sales Invoice / POS Invoice and never `no_copy`, so ERPNext's
  `make_sales_invoice` carries an order's note onto its pickup invoice.
- The cart's note box (POS Profile `display_additional_notes`, turned on by the
  Mule app's v9 seed) shows in return mode too. The note goes as `pos_notes` with
  a sale, a return (its own note; the sold invoice's note is not copied) and a
  counter order (the Mule app's `counter_checkout` puts it on each Sales Order's
  header); XPOS's own `create_sales_order` saves it on the header too.
- An order loaded for pickup (`loadFromInvoice`) brings its note into the box.
- The note is trimmed; a blank note is not sent and the receipt prints nothing.
  It rides in the invoice data, so an offline sale or return keeps it through
  the queue, and the offline receipt prints it.
- Tests: `frontend/tests/notes.spec.ts`, `xpos.api.tests.test_order_notes`,
  Mule `test_counter_mix_orders` (the order's note and its slip).

### /xpos is never website-cached (MuleCity-urx9, P0 security)

- `xpos/www/xpos.py` sets `no_cache = 1` (and `sitemap = 0`). The page renders
  `window.xpos.boot` and the session CSRF token, and Frappe's website cache
  (keyed by path, shared by every visitor, 30 min) served one visitor's copy to
  everyone: a cached logged-out copy broke login with CSRFTokenError, and a
  cached logged-in copy leaked that user's boot and token. Both route rules
  (`/xpos`, `/xpos/<path>`) render this one page; there are no other XPOS www
  pages. The fix does not depend on the site's `disable_website_cache` (the
  2026-10-02 mitigation on staging and prod, which can be removed after
  deploying this).
- Tests: `xpos.api.tests.test_csrf_token` (TestXposPageIsNeverWebsiteCached:
  the module flags, the routes, and Frappe's `TemplatePage` reading `no_cache`
  so `can_cache()` refuses the page).

### Offline database open can no longer hang the till (MuleCity-pg10)

Bill's Safari stopped after loading tax_context and never asked for items:
opening the offline IndexedDB (`xpos_offline_v3`) waited forever.

- `XPosDB.open()` (also Dexie's implicit auto-open behind every table access)
  gives up when the open is blocked (another tab or window holds an older
  version and does not let go) or takes longer than `DB_OPEN_TIMEOUT_MS`
  (8 s). It rejects with `OfflineDbUnavailableError` (`reason`: `blocked` |
  `timeout`, `userMessage`) and closes the database with auto-open off, so every
  later offline-data call fails at once instead of queueing behind the stuck
  open. The till does not retry on its own, and never deletes the database in
  that state (the old "reset on open error" path could delete and block too;
  its delete is now under the same timeout).
- The till carries on online: `posStore.useOfflineMode` is off while the
  database is unavailable, and a 30 s error toast tells the cashier what to do:
  blocked: "Offline data is locked by another X POS tab or window. Close the
  other X POS tabs, then reload this page. The till keeps working online;
  offline sales are off until then." Timeout: the same advice, plus "if it
  keeps happening, clear this site's data in the browser settings (offline
  sales not yet synced from this device would be lost)". Clear Cached Data
  (Ctrl+Shift+R) needs the database open, so it is not offered there.
- `versionchange`: Dexie already closes the connection so another tab can
  upgrade (its default handler); unchanged.
- Tests: `frontend/tests/offlineDbOpen.spec.ts` (fake-indexeddb, new dev
  dependency: a blocking older-version connection, a never-answering open, the
  implicit open, `useOfflineMode`).

## mule-v2.10.1-mc22

### Named logins (MuleCity-1p4i): initials only on a shared login

Bill (2026-09-30): owners and front desk also sell at the register under their
own logins; only the shared counter login is asked for initials.

- POS Profile User: `xpos_shared_login` ("Shared Login", off by default). Migrate needed.
- The initials rule is now: the profile's `xpos_require_cashier_initials` AND the
  signed-in user's row is a Shared Login. Pay shows the box only then
  (`initialsRequiredFor`, the posStore's `requireCashierInitials`; PaymentDialog
  unchanged). `apply_pos_cashier` refuses a shared login's sale without listed
  initials as before; anyone else's sale is saved with `pos_cashier` = their
  full name, whatever was typed. Profile flag off: unchanged (nothing set).
- A profile that requires initials but marks no row as shared asks nobody.
- Tests: `xpos.api.tests.test_cashier_initials`, `frontend/tests/cashierInitials.spec.ts`.

### Customer Mixes labels (MuleCity-c6dp): Customer Mixes say what the evidence is

- Each mix is named by the `display_name` and `owner_name` that `find_mixes`
  already returns ("CORN, OATS, SOYBEAN MEAL" / "Recipe of ALBERT ADKINS"), not
  its generated "Formula A846D90316" title or the owner-search text; the
  product's own name stays on hover and in search.
- "Last made … · made N times" becomes "Last ordered … · ordered N times": the
  recall index counts orders and sales, not batches. The latest submitted
  invoice shows as "Last bought <date> by <buyer> · <bags / lb> · <amount>".
  Nothing says "made" until the server supplies manufacture records.
- The empty mix search no longer points to the removed formula library; the
  cart says "Credit limit" instead of "Limit"; the product list's info button
  has an accessible label.

## Native formula entry candidate (2026-09-29; not released)

Workstream: `codex/native-formula-entry`, reconciled with mc20 `fe403000`.
MuleCity-jr36.11 and MuleCity-phjf track integration.

- Preserve mc19 shared-register restrictions: no formula editor or Desk
  shortcuts. Formula creation remains in the native Desk workflow.
- Cart rows preserve Sales Order, source row, BOM and literal mill instructions.
  Distinct order rows or instructions stay separate. Retired quote fields are
  dropped from invoice transport.
- Pickup prices use b3's MuleCity-jfdy `9f53a07` (local cherry-pick `edc26d4`).
  The same source row supplies mill instructions, overriding cart edits.
  This candidate adds no second order-price or ingredient-price engine.
- Prior candidate validation: 511 frontend tests, typecheck, build and 41 backend
  adapter tests passed before mc19 reconciliation. After reconciliation, all
  566 frontend tests, typecheck and build pass with Node 24.8.0. The same
  gates passed again after the mc20 merge on 2026-09-30.
  Native backend, installed browser and combined app integration remain release
  gates; ATC runs erp2 tests on assigned slot 6 under MuleCity-2ea0.
  Feature branch publication is authorized; ATC owns tags, platform pins,
  main/staging integration and deployment.

## mule-v2.10.1-mc20 (2026-09-29): cash sales with change post (MuleCity-ztb9)

- A cash sale paid with change posts again, online and offline. Every such sale
  was refused with "POS Change Leg Row #1: Value missing for: Currency": the
  change row's Currency fetched the Mode of Payment's tender currency on save,
  and Mule City's Cash has none, so it blanked the currency the server set.
  The field now fetches only when empty (`fetch_if_empty`), so migrate is needed.
- Queued sales were in the right shape and need no change. Offline sales that
  already went to "need attention" are not retried by reconnecting; retry them
  from the pending list once this is deployed.
- Tests: `xpos.api.tests.test_change_legs` (fork) and an offline e2e story
  paying $50 cash for one bag in `tests/e2e/bench/offline-selling.cy.ts`.

## mule-v2.10.1-mc19 (2026-09-29): cashier initials at Pay (`feat/cashier-switching`, MuleCity-fb00.2)

Bill (2026-09-29): the register signs in as one shared "POS" user; every sale
and return records who rang it by the cashier's initials. Replaces the earlier
PIN / cashier-switching design.

- POS Profile: `xpos_require_cashier_initials` (off by default; off behaves
  exactly as before) and `xpos_cashiers`, a list of "XPOS Cashier" rows
  (`initials`, `cashier_name`).
- Pay asks for "Cashier initials", empty and focused on every sale, and shows
  the matched name; initials not on the list keep Pay disabled. Enter moves on
  to the amount. The initials go in the payload as `pos_cashier`, including a
  sale queued offline (the profile and its list are in the cached shift data).
- `create_invoice` refuses a sale or return without listed initials and stores
  them trimmed and uppercase on the new Sales Invoice (and POS Invoice) field
  `pos_cashier` (read-only, no-copy, a standard filter). A sale replayed from
  the offline queue is never refused: it is saved with what was typed and a
  comment on the invoice says the initials were missing or not listed.
- Receipts print the initials as "Cashier" when present (XPOS Thermal Receipt
  and the register's own receipt), else the user's name as before.
- POS Profile validate refuses the same initials twice (stored trimmed, uppercase).
- The Mule City bar drops its desk shortcuts (New order, Account payment, Prepare
  order, Edit in formula editor, Full formula library): the shared login only
  sells; account payments are Pay's Receive on Account (Bill, 2026-09-29).
- Offline e2e helper types the initials at Pay (`payWithEnter`); a timed-out wait
  prints what it last read.
- Gate (on mc18, 9839236): vitest 561, vue-tsc clean, fork CI green (run
  36645218348); erp2 slot 4 with Mule feat/cashier-accounts 426ee812: natives
  RESULT PASS ran=405 failures=0 skipped=1 (incl. xpos test_cashier_initials,
  test_invoices, test_pricing_rules, test_discount_cap, test_printing,
  test_made_to_order); offline RESULT PASS vitest 33/33, Cypress 3/3.
- Found, fixed separately (MuleCity-ztb9, fix/offline-change-legs): an offline sale paid with change dead-letters on sync with
  "POS Change Leg Row #1: Value missing for: Currency".

## mule-v2.10.1-mc7 (2026-09-28)

- Customer lookup uses the active POS profile when called from the picker,
  preserving group restrictions and company sales context. Hosted acceptance
  caught the missing profile; a regression test now covers that call path.

## mule-v2.10.1-mc6 — customer recognition and recent purchases (2026-09-28)

Workstream: `feat/customer-recent-purchases`, based on `0d2042c` (mc5),
tracked in MuleCity-lt2x. Tagged release for the reproducible staging deployment.

- Recent purchases is directly below the selected customer; history includes
  item names, quantities and units. Replacing a nonempty cart asks first.
- Customer lookup searches linked Contact Phone rows with punctuation ignored
  (at least four digits). Browser cache retains linked numbers for offline lookup.
- Picker shows one familiar FilePro code, omits generic group/territory/address
  clutter, and shows recorded Mule customer kind when available.
- Phone and email values stay out of picker rows. Address/email/phone icons
  show on-file checks or missing-data minus marks, with accessible labels and
  a small legend. Linked active addresses and contact records supply the status.
  Unknown status in an older cache is not mislabeled missing.
- Customer since uses the historical Mule date when available, never the ERP
  import creation timestamp. Southern Woods is dated 2007-08-16.
- Company-scoped trailing-12-month net sales use submitted invoices, including
  returns, excluding consolidated Sales Invoices to avoid counting POS twice.
  Amounts exclude tax and use company currency; invoice read permission is required.
- Phone and sales reads are batched per result set, not per customer.
- Staging data check: all customer mobile fields were empty but linked Contact
  phones exist; all Mule customer-kind fields were blank. No inferred reseller,
  farmer or delivery labels were added. Southern Woods (2980) has 210 invoices;
  candidate history correctly returned its latest 20 with item details.
- Validation: 428 frontend tests, frontend typecheck/build, 3 focused backend
  unit tests, and read-only candidate queries against staging. Full backend
  suite and deployed browser acceptance remain release gates.

## Unreleased: ticket discount cap (`fix/discount-cap`)

Based on `mule-v2.10.1-mc5`. MuleCity-mxwy.2: for a POS Role without
`allow_change_price`, `create_invoice`/`preview_invoice` refuse a ticket whose
line discounts (percentage or amount) and additional discount (percentage or
amount) together take off more than the POS Profile's
`max_discount_percentage_allowed`, measured against each line's rate after
Pricing Rules (ERPNext's engine, as the cart runs it), so a Pricing Rule's own
discount, such as a custom-mix rate, is not a counter discount. Returns and
free items are left alone. Before, only a line's discount percentage was
checked. Also: the server's stock guard follows the profile's "Block sale
beyond available qty"; a stored 0 used to read as 1. Pairs with mulecity-full
`feat/counter-discount-cap` (the 25% cap, the counter's discount rights, and
blocking sales beyond stock on the Mule City profile).

## Unreleased: set tax exemption on the desk (`feat/tax-category-link`)

## Unreleased: `feat/tax-exempt-reason` (MuleCity-mxwy.28)

Built on `feat/tax-category-link` (`24301fc`, from mc5; not on the dropped
`feat/customer-type-picker`).

- From `feat/tax-category-link`: front desk sets a customer's tax exemption
  on the desk (mulecity-full `a473f290`; the Customer history records who).
  **Set tax exemption** on Edit Customer opens
  `/desk/customer/<name>#tax_category` in a new tab; Frappe scrolls the form
  to that field. Nothing is created at the counter (no Customer Tax Change
  Request).
- New Customer: an optional **Tax exemption reason** picker (None (taxable) /
  Farm / Reseller (resale certificate)) replaces that branch's "Set tax
  exemption" checkbox: the reason is saved with the customer, so no desk tab
  is needed. The choices come from the Customer field
  `mule_tax_exempt_reason` (boot `xpos_customer_tax_exempt_reasons`), only
  when the site has it and the user may write its permission level; elsewhere
  the picker is not shown.
- `create_customer` takes `mule_tax_exempt_reason`, checked against those
  choices, and inserts through the Customer's normal validation, where
  mulecity_erpnext sets the Tax Category from it. The unused
  `mule_customer_kind` / `request_tax_exemption` arguments are removed (the
  mc1 follow-up below).
- The Mule City bar shows "Tax exempt: <reason>" for the chosen customer
  (`tax_context`'s `tax_exempt_reason`; absent on older apps) and the same
  **Set tax exemption** link. Needs the frontend rebuilt at deploy and
  mulecity_erpnext with the field (`feat/tax-exempt-reason`).

## mule-v2.10.1-mc5 (2026-09-27)

mc4 plus the fixes from the Sunday staging rehearsal:

- `fix/shift-float-and-close` (`84f68ba`, `499589d`):
  - MuleCity-88ck: Open Shift saves the typed cash float (the client's
    `opening_amount` is mapped to the detail's `amount`, as
    `create_opening_shift` already did); the opening form lists payment methods
    in the POS Profile's order (Cash first for Mule City).
  - MuleCity-oygn: closing or summarising a shift with no linked invoices only
    falls back to unlinked, not-yet-closed invoices created after the shift
    opened, so an earlier closed shift's sales are never counted again.
  - MuleCity-u497: the Close Shift tax breakdown reads the server's `amount`.
    Needs the frontend rebuilt at deploy.
- `fix/customer-picker-codes` (`e7721b4`, `2de5294`), MuleCity-ilog:
  - Customer search also searches the Customer's standard search fields
    (Mule City puts the FilePro codes first), ranks an exact code first, and
    the picker shows the customer ID and those values under each name, as the
    desk does. Offline search matches the same values. Generic; upstreamable.
  - The Mule City panel shows each mix's last-made date and times made
    (sorted by mulecity_erpnext `find_mixes`, newest first), and "View recipe"
    scrolls the recipe into view.

Known follow-ups: MuleCity-rm58 (cancelling a closing clears the invoices'
closing link), the Close Shift "Total Taxes" card reads a field the server
never sends.

Verified: vitest 426/426, `vue-tsc` clean, `yarn build` OK; every
`xpos.api.tests` module passes on the pinned sidecar (ERPNext 16.36.0 /
Frappe 16.35.0). Needs mulecity_erpnext with the `find_mixes` ordering
(fix/ilog-customer-codes) for the mix dates.

## mule-v2.10.1-mc4 (2026-09-27)

mc3 plus: the Mule City panel (Customer Mixes / Orders for Pickup) shows the
buyer's name instead of the Customer ID ("MC-CUST-3820"); the ID stays as the
hover text. Verified: vitest 420/420, `vue-tsc` clean, `yarn build` OK.

## mule-v2.10.1-mc3 (2026-09-27)

mc2 plus these changes (Bill, 2026-09-27):

- `b53d2d0` high-contrast theme, closer to the VT100 terminal the counter is
  used to (not full xterm): a near-black dark theme with a green accent,
  stronger borders and focus rings, and darker muted text in light. Dark is the
  default for new browsers; a browser that already opened XPOS keeps its saved
  theme until someone clicks the Theme toggle. Colour tokens in `style.css` plus
  a few hard-coded colours on the sale screen, cart and payment dialog.
  Generic; could go upstream as an option.
- The Purchasing menu (Purchase Order, Purchase Invoice, Stock Receiving) shows
  only when the POS Profile allows purchase orders / receipts, and those routes
  plus Expenses and Bank Drops send you back to the POS when the profile
  doesn't allow them (keyboard shortcuts and typed URLs included). Generic;
  upstreamable.

Verified: vitest 420/420, `vue-tsc` clean, `yarn build` OK. No server code
changed since mc2.

## mule-v2.10.1-mc2 (2026-09-27)

mc1 plus these changes:

- `fix/mule-grain` (`92bfea9`: `60e03e1`, `87b2d3e`, `f054c05`, `92bfea9`):
  - Before payment, the register asks the server for a preview
    (`preview_invoice` -> `mulecity_erpnext.pos_workspace.preview_cart`) and
    charges what the preview shows. A grain depositor pays only for Mule's
    grain, by card or by cash (parity gap 02 closed).
  - The preview is gated like a sale (`check_may_sell`). The sale is held to
    the total the register showed; a stale preview is refused, never short- or
    over-paid.
- `6b7f14f`: test-only. XPOS unit tests stub the site tax adapter, because
  mulecity_erpnext now copies a return's original taxes.
- It requires mulecity_erpnext main at `fefc35f4` or later, which has
  `preview_cart`, returns that copy their taxes, the counter settings seed and
  the FBR field fixture.

Verified on `6b7f14f`. Bench `f9xpos` has mulecity-full `fefc35f4`, migrated.
- Frontend: vitest 420/420, `vue-tsc` clean, and `yarn build` OK.
- xpos: 272/272 unit tests and 6/6 integration tests pass.
- Grain probes: 16/16 pass.
- Main parity probes: 24 of 31 pass. The open gaps are 04b and 10. The old
  test_02 simulates the cart before the preview existed, and g02 replaces it.
- Probe maintenance: the other failures are harness drift, not XPOS code.
  - 05, 05c and 05e: host main now seeds `hide_unavailable_items=1` and item
    groups = Mule City Counter. That hides the probe's fixture items; with
    those settings off, all three pass.
  - 07a: it calls a host test helper that was renamed (`_imported_formula` ->
    `_replayed_formula`).
- mulecity_erpnext full native suite (`--skip-before-tests`, with xpos
  installed): 635/635 unit, 20/20 integration and 5/5 other, with 0 failures.

Follow-ups carried from mc1: the P2 shift and rights gates, and the P2
Electron offline tile UOM.

## mule-v2.10.1-mc1 (2026-09-27)

XPOS is Mule City's only POS. This fork's `main` is the release branch.
Base: upstream kodlyft/xpos v2.10.1 (`374b76b`). Target platform: ERPNext
16.36.0 / Frappe 16.35.0 with `mulecity_erpnext` installed.

### What is in it

- `mule-city-demo` (`19943ea`, `d4bdde7`): the pilot's committed edits.
- Pilot delta (`4cd69c1`): New Customer no longer shows "Customer type" or
  "Request tax exemption". The form always sent `mule_customer_kind`, and
  `create_customer` refuses that while the Customer custom fields are absent,
  which they are in `mulecity_erpnext`.
- `fix/bep-repeat-pricing` (`9d9dbc8`): repeat, tiles and the server price lock
  use ERPNext's price-list resolver (`selling_price`: customer, date, UOM);
  line rate and discount keep the field's precision; a past custom mix repeats
  as its mix Item.
- `feat/browser-cache-controls` (`6818a15`), `fix/durable-invoice-retries`
  (`9edd8d9`, `695c250`), `perf/batch-catalog-stock` (`44e70cb`): the reviewed
  versions of the cache, retry and stock features already in `mule-city-demo`.
  They add formatting and one retry test.
- `fix/mule-cart` (`721add0`: `494176f`, `923a107`, `d43b1bc`, `c66504b`,
  `2e861b3`, `e4e6565`, `721add0`):
  - Tiles, scans and cart lines use the Item's Default Sales UOM and its
    conversion (standard ERPNext Item config). Cow Feed 2 Bag = 100 lb, $18.
    This replaces the pilot/demo UOM handling with the standard setting.
  - `create_invoice` checks Sales Invoice create permission and the caller's
    seat at the register.
  - Repeat leaves out lines that have no Item.
  - `check_may_sell` gates create, save_draft and delete_draft. The server
    derives `conversion_factor` from the Item for the price lock. Scans keep
    `conversion_factor`. A duplicate replay is read-checked.
- `fece670`, `244d6c2`: test-only. Mocks follow bep's `selling_price` and
  mule-cart's register gate.

### Deploying

- It needs `mulecity_erpnext`. `xpos/api/invoices.py` imports
  `mulecity_erpnext` (taxes, order fields, mix repeat), so this build does not
  run standalone.
- Run `bench migrate`. It adds four POS Profile fields: Browser Customer
  Limit, Customer Order, Browser Product Limit and Product Order.
- Build the SPA (`cd frontend && yarn install --frozen-lockfile && yarn build`).
  Built assets are not committed.
- XPOS adds a Pakistan FBR tax field to Item's Foreign Trade section.
  `mulecity_erpnext` p0/xpos-settings hides it with a UI fixture. A bench
  without that branch fails one test. The fork is unchanged for this.
- Upstream `develop` commits `1ff0e58` and `a056d2d` are in the history
  because the three PR branches were cut from `develop`. Their flit_core
  `>=4.1` bump was reverted at merge, so the build pin stays v2.10.1's
  `>=3.12,<4`.

### Verified (on `bde2442`)

- Frontend: vitest 411/411, `vue-tsc --noEmit` clean, and `yarn build` OK.
- XPOS on bench `f9xpos` (restored 9/26 base, bootstrapped, ERPNext 16.36.0,
  Frappe 16.35.0):
  - `run-tests --app xpos`: 267/267 unit tests and 6/6 integration tests
    pass.
  - Parity probes: 25 of 31 pass. These now pass: 03, 07 and 12 (bep); 05,
    05b–05e, 08b, 10c, 14, 15 and 16 (mule-cart). The 6 that still fail are
    known gaps (see below).
- `mulecity_erpnext` full native suite: see the tag message.

### Known gaps and follow-ups for mc2

- DONE in mc1: `save_draft_invoice` now has the permission and register gate
  (`check_may_sell`, 721add0).
- P2: shift and rights gates. `open_shift` does not check that the user is on
  the POS Profile, so non-sellers (Joe, Paul) can open a shift on Mule City
  Retail, although their sales are still refused. `close_shift` does not check
  whose shift it is, so one cashier can close another's with any count. The
  sync endpoint trusts client amounts. XPOS rights (returns, discounts) are
  enforced only in the UI, not in `create_invoice`.
- P2: the Electron offline tile still uses the stock UOM, not the Default
  Sales UOM.
- Parity 02: the cart charges the pre-split total for a grain depositor
  (needs a server cart preview).
- Parity 04b: `find_mixes` / `mix_details` miss mixes in job sub-groups
  (server side, `mulecity_erpnext`).
- Parity 06: XPOS returns carry no tax rows.
- Parity 08c: Lisa cannot open or close her till. Config: a POS Role on her
  POS Profile User row.
- Parity 09: config: `POS Profile.default_print_format = Mule City Ticket`.
- Parity 10: repeat search does not find a FilePro ticket number.

### Mule-specific logic and what could replace it

One line per item. Status is either "keep" or "follow-up: remove, replace with ...".

**mule-city-demo `19943ea`**
- Browser cache limits and order (POS Profile fields, sync status): generic XPOS feature, configured on POS Profile. Keep; offer upstream.
- Durable invoice journal and retry identity: generic. Keep; offer upstream.
- Batched catalog stock: generic. Keep; offer upstream.
- `MuleWorkspace.vue` (customer mixes, pickup orders, prepare order, formula editor): Mule-specific, and no config replaces it. Keep.
- `muleOrderFields.ts` / `_mule_order_fields` (carry `mule_*` quote fields to the invoice): Mule-specific, and Mule's validation requires it. Keep.
- Cart `muleTax*` and server `apply_customer_taxes`: follow-up: remove, replace with a generic XPOS change that resolves taxes through ERPNext `get_party_details` (Tax Rule + Customer Tax Category). Config alone cannot do this, because XPOS applies the POS Profile template.

**mule-city-demo `d4bdde7`**
- Counter search across the POS Settings search fields (alias such as `mule_legacy_product_code`): generic, and configured in POS Settings. Keep.
- Repeat search by customer and customer name: generic. Keep; offer upstream.
- Removed the "Loyalty Program" cart button: follow-up: remove, replace with upstream's button behind a POS Profile or POS Role toggle. Upstream has no toggle today, so this is a hard-coded removal.
- `create_customer` address validation: generic. Keep.
- `create_customer` `mule_customer_kind` / `request_tax_exemption`: follow-up: remove. The UI no longer sends them (pilot delta). If needed later, replace with Customer Group and a Tax Category request on the desk. Removed in `feat/tax-exempt-reason` (replaced by `mule_tax_exempt_reason`).

**Pilot delta `4cd69c1`**
- Removes Mule UI (customer type, exemption request). Keep.

**fix/bep-repeat-pricing `9d9dbc8`**
- `selling_price` (ERPNext `get_price_list_rate_for`) in tiles, repeat and the price lock: generic. It replaces custom lookups with ERPNext's own. Keep; offer upstream.
- `_item_field_precision`: generic. Keep; offer upstream.
- `_mule_repeat_lines` (a past custom mix repeats as its mix Item): Mule-specific, and no config replaces it. Keep, behind the adapter.

**fix/mule-cart `c66504b`**
- Default Sales UOM on tiles, scans and cart: generic. It uses standard ERPNext Item config and replaces the demo's UOM handling. Keep; offer upstream.
- `create_invoice` / draft permission + register gate (`check_may_sell`), server-derived conversion factor: generic. Keep; offer upstream.
- Repeat skips lines with no Item: generic. Keep.

**Fork PR branches (browser-cache-controls, durable-invoice-retries, batch-catalog-stock)**
- Generic XPOS improvements with no Mule logic. Keep; offer upstream as PRs.
