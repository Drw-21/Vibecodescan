"""The starting chart of accounts. Owners can rename accounts and add their own."""

from typing import NamedTuple


class StartingAccount(NamedTuple):
    key: str
    code: str
    name: str
    type: str
    is_control: bool = False
    is_long_term: bool = False


CASH = "cash"
BANK = "bank"
MOBILE_MONEY_MTN = "mobile_money_mtn"
MOBILE_MONEY_AIRTEL = "mobile_money_airtel"
CARD_CLEARING = "card_clearing"
RECEIVABLE = "accounts_receivable"
INVENTORY = "inventory"
GOODS_IN_TRANSIT = "goods_in_transit"
INPUT_TAX = "input_tax"
PAYABLE = "accounts_payable"
GOODS_RECEIVED_NOT_INVOICED = "goods_received_not_invoiced"
OUTPUT_TAX = "output_tax"
OWNER_CAPITAL = "owner_capital"
OWNER_DRAWINGS = "owner_drawings"
OPENING_BALANCE = "opening_balance_equity"
RETAINED_EARNINGS = "retained_earnings"
SALES = "sales"
OTHER_INCOME = "other_income"
COST_OF_SALES = "cost_of_sales"
STOCK_VARIANCE = "stock_variance"
PURCHASE_VARIANCE = "purchase_price_variance"
CASH_OVER_SHORT = "cash_over_short"
LOYALTY_EXPENSE = "loyalty_expense"

STARTING_ACCOUNTS = [
    StartingAccount(CASH, "1000", "Cash", "asset"),
    StartingAccount(BANK, "1010", "Bank account", "asset"),
    StartingAccount(MOBILE_MONEY_MTN, "1020", "MTN Mobile Money", "asset"),
    StartingAccount(MOBILE_MONEY_AIRTEL, "1030", "Airtel Money", "asset"),
    StartingAccount(CARD_CLEARING, "1040", "Card payments on the way", "asset"),
    StartingAccount(RECEIVABLE, "1100", "Owed by customers", "asset", True),
    StartingAccount(INVENTORY, "1200", "Stock", "asset", True),
    StartingAccount(GOODS_IN_TRANSIT, "1210", "Stock moving between branches", "asset", True),
    StartingAccount(INPUT_TAX, "1300", "Tax paid on purchases", "asset"),
    StartingAccount("equipment", "1500", "Equipment and vehicles", "asset", is_long_term=True),
    StartingAccount(PAYABLE, "2000", "Owed to suppliers", "liability", True),
    StartingAccount(
        GOODS_RECEIVED_NOT_INVOICED, "2010", "Goods received, bill not in", "liability", True
    ),
    StartingAccount(OUTPUT_TAX, "2100", "Tax collected on sales", "liability"),
    StartingAccount("loans", "2500", "Loans", "liability", is_long_term=True),
    StartingAccount(OWNER_CAPITAL, "3000", "Owner's capital", "equity"),
    StartingAccount(OWNER_DRAWINGS, "3010", "Taken out by the owner", "equity"),
    StartingAccount(OPENING_BALANCE, "3020", "Opening balances", "equity"),
    StartingAccount(RETAINED_EARNINGS, "3100", "Profit kept from past years", "equity"),
    StartingAccount(SALES, "4000", "Sales", "income"),
    StartingAccount(OTHER_INCOME, "4900", "Other income", "income"),
    StartingAccount(COST_OF_SALES, "5000", "Cost of goods sold", "expense"),
    StartingAccount(STOCK_VARIANCE, "5100", "Stock lost, damaged or found", "expense"),
    StartingAccount(PURCHASE_VARIANCE, "5110", "Purchase price differences", "expense"),
    StartingAccount(CASH_OVER_SHORT, "6000", "Till differences", "expense"),
    StartingAccount(LOYALTY_EXPENSE, "6010", "Loyalty rewards", "expense"),
    StartingAccount("rent", "6100", "Rent", "expense"),
    StartingAccount("wages", "6110", "Salaries and wages", "expense"),
    StartingAccount("utilities", "6120", "Electricity and water", "expense"),
    StartingAccount("transport", "6130", "Transport", "expense"),
    StartingAccount("communication", "6140", "Phone and internet", "expense"),
    StartingAccount("payment_fees", "6150", "Bank and mobile money fees", "expense"),
    StartingAccount("other_expenses", "6900", "Other expenses", "expense"),
]
