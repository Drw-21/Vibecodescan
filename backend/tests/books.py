"""The checks that must hold for every business after anything happens."""

from typing import Any

import psycopg


def assert_books_agree(db: psycopg.Connection[Any], organization_id: str) -> None:
    def rows(query: str) -> list[Any]:
        return db.execute(query, {"org": organization_id}).fetchall()

    unbalanced = rows(
        "SELECT entry_id FROM journal_lines WHERE organization_id = %(org)s"
        " GROUP BY entry_id HAVING sum(debit) <> sum(credit)"
    )
    assert unbalanced == [], "a journal entry does not balance"

    assert (
        rows(
            """
        SELECT c.branch_id, c.variant_id, c.quantity, c.value, b.quantity, m.quantity, m.value
        FROM stock_costs c
        LEFT JOIN (SELECT branch_id, variant_id, sum(quantity) quantity FROM stock_balances
                   WHERE organization_id = %(org)s GROUP BY 1, 2) b USING (branch_id, variant_id)
        LEFT JOIN (SELECT branch_id, variant_id, sum(quantity) quantity, sum(value) AS value
                   FROM stock_movements WHERE organization_id = %(org)s
                   GROUP BY 1, 2) m USING (branch_id, variant_id)
        WHERE c.organization_id = %(org)s
          AND (c.quantity <> coalesce(b.quantity, 0) OR c.quantity <> coalesce(m.quantity, 0)
               OR c.value <> coalesce(m.value, 0) OR (c.quantity = 0 AND c.value <> 0))
        """
        )
        == []
    ), "stock balances, costs and movements differ"

    assert (
        rows(
            """
        SELECT branch_id, variant_id, batch_id, balance, moved FROM
          (SELECT branch_id, variant_id, batch_id, quantity balance FROM stock_balances
           WHERE organization_id = %(org)s) b
        JOIN (SELECT branch_id, variant_id, batch_id, sum(quantity) moved FROM stock_movements
              WHERE organization_id = %(org)s GROUP BY 1, 2, 3) m
          USING (branch_id, variant_id)
        WHERE b.batch_id IS NOT DISTINCT FROM m.batch_id AND balance <> moved
        """.replace("batch_id, balance", "b.batch_id, balance")
        )
        == []
    ), "a batch balance differs from its movements"

    stock, transit = rows(
        "SELECT (SELECT coalesce(sum(value), 0) FROM stock_costs WHERE organization_id = %(org)s),"
        " (SELECT coalesce(sum(l.value), 0) FROM stock_transfer_lines l JOIN stock_transfers t"
        "  ON t.id = l.transfer_id WHERE t.organization_id = %(org)s AND t.status = 'in_transit')"
    )[0]
    ledger = dict(
        rows(
            "SELECT a.system_key, sum(l.debit - l.credit) FROM journal_lines l"
            " JOIN accounts a ON a.id = l.account_id WHERE l.organization_id = %(org)s"
            " AND a.system_key IS NOT NULL GROUP BY 1"
        )
    )
    assert ledger.get("inventory", 0) == stock, "the stock account differs from the stock value"
    assert ledger.get("goods_in_transit", 0) == transit, "goods in transit differ"
