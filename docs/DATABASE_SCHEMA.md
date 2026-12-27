# Database schema

PostgreSQL 17. The exact definition is in `backend/migrations`. Every business table has
`organization_id`, row-level security, and links that include `organization_id`.

## Foundation
| Table | Holds |
|---|---|
| `users`, `sessions`, `password_resets`, `login_attempts` | People and signing in. Not tied to one business |
| `organizations`, `branches`, `devices` | The business, its shops and tills |
| `roles`, `memberships`, `membership_roles`, `membership_branches`, `invitations` | Who may do what, and where |
| `audit_log` | Who changed what. Can only be added to |
| `idempotency_keys` | Answers to requests that may be repeated |
| `document_sequences` | Receipt, order and entry numbers without gaps or repeats |
| `outbox_events`, `email_messages` | Background work and emails waiting to be sent |

## Products, stock and accounts
| Table | Holds |
|---|---|
| `categories`, `products`, `variants`, `packs` | A product, its sizes or strengths, and the packs it is sold in. Stock is counted in the smallest unit |
| `price_changes` | Every price a pack has had. Can only be added to |
| `tax_codes`, `tax_rates` | Tax types, and each rate with its starting day |
| `batches` | Batch numbers, expiry dates and recalls |
| `stock_balances` | Quantity per branch, item and batch |
| `stock_costs` | Quantity and value per branch and item. Value ÷ quantity is the weighted average cost |
| `stock_movements` | The stock ledger. Can only be added to |
| `stock_adjustments`, `stock_transfers` and their lines | Changes, counts and moves between branches |
| `accounts` | Chart of accounts |
| `journal_entries`, `journal_lines` | Double-entry accounts. Can only be added to |
| `accounting_locks` | The date up to which the books are closed |

PostgreSQL refuses an entry whose debits and credits differ, and any entry in closed books.

## Selling
| Table | Holds |
|---|---|
| `customers` | Customer details and credit limit. What they owe is always added up from `journal_lines.customer_id` |
| `customer_payments` | Money customers paid towards their debt |
| `loyalty_movements` | Points earned and used. Can only be added to |
| `shifts`, `cash_movements` | Each opening and closing of a till, and cash moved in or out |
| `payments` | All money received or given back, for any reason. Can only be added to. `is_verified` is false for everything typed in by a person |
| `sales`, `sale_lines`, `sale_line_batches` | Sales, with the price, tax rate, cost and batches of each line |
| `sale_returns`, `sale_return_lines` | Returned goods and refunds |

## Purchasing
| Table | Holds |
|---|---|
| `suppliers` | Supplier details and terms. What is owed is always added up from `journal_lines.supplier_id` |
| `purchase_orders`, `purchase_order_lines` | Orders and how much of each has arrived |
| `goods_receipts`, `goods_receipt_lines` | Deliveries, with batches and the cost of each. Also the supplier price history |
| `supplier_invoices` | Bills. One bill can cover several deliveries |
| `supplier_payments` | Payments. They settle the invoices that are due first |
| `purchase_returns` | Goods sent back |

## Expenses and staff
| Table | Holds |
|---|---|
| `expenses` | Money spent. Enters the journal only once approved |
| `employees` | People who work here, optionally linked to a sign-in account |
| `attendance` | When each person started and ended work. Corrections are kept in the audit log |

Reports have no tables. They are added up from the journal, sales and stock each time.

## Pharmacy
| Table | Holds |
|---|---|
| `medicine_classes` | Selling rules: needs a prescription, a pharmacist, a register entry |
| `medicines` | Generic name, strength, form, manufacturer and rule of a product |
| `prescriptions`, `prescription_lines` | What a prescriber wrote, and how much was given |
| `dispensings` | Register of restricted sales and their returns. Rows are only added |
| `recalls`, `recall_batches` | Batches blocked from sale. Tracing is read from stock, sales and deliveries |

## Insights and analyst
| Table | Holds |
|---|---|
| `forecast_runs` | Every forecast, or the reason there is none: model and version, data used, range, evaluation. Old runs are kept and compared with what happened |
| `anomalies` | Unusual figures, the records behind them, and the review |
| `analyst_questions` | Questions, answers, and every figure looked up. Only the person who asked can read them |

## Offline selling
| Table | Holds |
|---|---|
| `sync_issues` | What did not fit in a sale made without a connection, and how it was settled |
