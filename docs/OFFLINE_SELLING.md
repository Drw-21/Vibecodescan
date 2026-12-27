# Selling without a connection

## In plain words
1. While connected, open the till once on each device. It stores the till's page and the list of
   items. The cloud button at the top says whether the device is ready.
2. If the connection breaks, keep selling. Receipts have **OFF** in their number.
3. Sales wait on that device and are sent when the connection is back, oldest first.
4. A manager looks at **Sales → Offline sales to check** for anything that did not fit the records.

**Do not clear the browser's data, or lose the device, while sales are waiting.** Until they are
sent they exist nowhere else.

## Two tills and the last item
A till without a connection cannot know what another till sells, so both can sell the last item.
Stock is not reserved per till: with few items per product, reservations would mostly stop good
sales. Instead, goods that left the shop are always accepted. The stock goes below zero, and the sale
is listed for a manager, who counts, records a missing delivery, or says which batch the goods came
from. If this happens often, connect the tills to each other through the same internet line with a
backup, such as a phone hotspot.

## What needs a connection
| Not possible offline | Why |
|---|---|
| Opening or closing a till, refunds | The cash count must be complete |
| Selling on credit or for points | The balance may have changed |
| Medicine that needs a prescription or pharmacist | The approval is checked by the server |
| Discounts above the cashier's limit | A manager's PIN is checked by the server |
| Signing in | Passwords are never stored on the device |
| Selling after 72 hours without contact | Prices and stock would be too old. The business can change this |

Expired batches cannot be recognised offline, because the device knows only totals. Stock shown never
included expired batches, but staff must look at the date on the pack.

## How it stays correct
- **No sale is made twice.** A sale keeps one key from the first try. If the server saved it but the
  answer was lost, sending it again finds the first one.
- **The server decides.** It checks permissions, the till, the receipt number and the total again. It
  keeps the prices and tax the customer paid, and reports where these were out of date.
- **A clock on the device that is wrong** by more than 5 minutes is corrected by comparing it with the server's.
- **A till closed too early** (for example from another device) gets its cash count corrected.
- **Refused sales** stay on the device with the reason, and can be tried again.
- **Someone else's waiting sales** are sent only by that person or a manager.
- **Every sale received** is in the audit log as `sale.synced`.

## Known limits
- Items, customers' names on waiting receipts, and prices are stored on the device without
  encryption. Use a screen lock. Signing out removes everything except waiting sales.
- A browser may delete stored data when the disk is full or, in Safari, after a week without use.
  Installing the app and connecting daily lowers this risk.
- Tested in Chromium by cutting the browser's connection. Not tested on real phones, in Safari or
  Firefox, or on a real unstable mobile network.
