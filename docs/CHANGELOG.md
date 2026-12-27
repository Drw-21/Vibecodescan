# Changelog

## Phase 10: Security, speed and backups
- Load tests from 10 to 1,000 people, failure drills, and a check that no sale is lost or doubled.
- Fixed: a rush of people could make the API stop answering. Requests now wait in line, and are told
  "busy" after 8 seconds. Tills then save the sale offline.
- Nightly encrypted backups, and a restore that never overwrites current data.
- Browsers are told to use only HTTPS. Log files are limited in size. Slow questions to the database are logged.
- Known weaknesses in the software we use are checked on every push.

## Phase 9: Selling without a connection
- The till opens, finds items and sells without a connection. It can be installed as an app.
- Waiting sales are sent by themselves, never twice, and a cloud button shows what is waiting.
- A list for managers of offline sales that did not fit the stock, prices, tax or rules.
- A till cannot be closed while its sales are waiting. Late sales correct the cash count.

## Phase 8: Insights and AI analyst
- What to order, from forecast demand, stock on order and measured delivery times.
- What changed between two periods, reliable trends, busy times, product and customer groups.
- Sales, cash and demand forecasts with a likely range, tested against simple methods before use.
- Unusual sales, refunds, expenses, stock losses and supplier prices, to review.
- An optional AI analyst that can only read, and whose every figure is checked before it is shown.

## Phase 7: Pharmacy
- Generic names, strength, form, manufacturer and registration number. Brands can be found by generic name.
- Selling rules set by each business: prescription, pharmacist approval, register.
- Prescriptions given out in parts, a register that cannot be edited, and recalls with full tracing.
- Patient records are visible only to people with the Pharmacist role, not even to owners.

## Phases 5 and 6: Accounts, expenses, staff records and overview
- Profit and loss, balance sheet, cash flow, trial balance, account history and tax summary.
- Journal entries by hand, reversals, own accounts and closing the books.
- Expenses with approval, payment from the till and cancellation. Storekeepers may now ask for expenses.
- Employee records, optional working hours and sales by person.
- Overview with sales, profit, best sellers, payment methods and what needs attention now.

## Phase 4: Purchasing
- Suppliers with terms, balances, account history and measured delivery times.
- Orders, deliveries in parts, invoices, payments, cancellations and returns to suppliers.
- Goods owed for but not yet invoiced are kept apart from what suppliers have billed.

## Phase 3: Till and customers
- Till with barcode scanning, discounts, split payments, credit, loyalty points and printed receipts.
- Opening and closing of tills with a cash count, and cash moved to or from the bank or owner.
- Returns and refunds. Large discounts, extra credit and refunds need a manager's PIN.
- Customers with credit limits, payments, account history, and erasing of personal details.
- Every new branch starts with one till. Till codes are unique within a branch.

## Phase 2: Products, stock and accounting engine
- Products with sizes, packs, barcodes, price history, and import from a spreadsheet.
- Stock by branch and batch: earliest expiry first, expired stock never sold, weighted average cost.
- Stock changes with approval, counts, and moves between branches.
- Double-entry accounts posted automatically, manual entries with reversal, and closing of books.
- Tax types with dated rates. No rate is built in.

## Phase 1: Foundation
- Replaced the previous project in this repository.
- Accounts, two-step sign-in, password reset, several businesses per person.
- Branches, tills, staff, roles, invitations, approval PINs, activity log.
- Separation between businesses enforced by PostgreSQL.
- Screens for signing in, setting up a business, settings and staff.
- Containers, automated checks and documents.
