# Changelog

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
