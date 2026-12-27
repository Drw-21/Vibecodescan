# Implementation status

**Working** = built and covered by tests that pass. **Planned** = not built.

| Phase | Status |
|---|---|
| 1. Accounts, businesses, branches, staff, security | Working |
| 2. Products, stock and accounting engine | Working |
| 3. Till, sales and customers | Working. Receipts print through the browser; tested without a real receipt printer or scanner |
| 4. Purchasing and suppliers | Working. Goods cannot be reserved against an order yet |
| 5. Accounting reports, expenses, employees | Working. No payroll. An accountant has not checked the reports |
| 6. Dashboard | Working |
| 7. Pharmacy | Working. The selling rules are starting points; a pharmacist and the regulator must confirm them |
| 8. Forecasting and insights | Working on made-up history only. No real shop's sales have been forecast yet |
| 8. AI analyst | Built and tested with a stand-in for the outside AI service. **Never tried with the real service**, which needs a paid account |
| 9. Selling offline | Working, tested in Chromium with the connection cut. Not tried on real phones or a real unstable network. See [OFFLINE_SELLING.md](OFFLINE_SELLING.md) |
| 10. Security review | Done by the developer (an AI). No independent penetration test |
| 10. Load tests and failure drills | Done on a development machine. See [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) |
| 10. Encrypted backups and restore | Working, and practised on test data |
| 10. Running on a public server | **Not done.** Needs a server and a domain name |
| Alerts when something breaks | Planned. Until then, use an outside uptime service |

## Needs someone outside the software
- **EFRIS (tax invoices):** needs registration with Uganda Revenue Authority. Not built.
- **Verified mobile money:** needs approved MTN and Airtel merchant accounts. Not built.
- **Email:** needs an email service. Without one, no invitations arrive.
- **Sign-off** by an accountant, a pharmacist and a lawyer before real use.
