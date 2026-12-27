# Changelog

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
