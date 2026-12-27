import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from app.core.config import get_settings
from app.modules.analyst import service
from app.modules.analyst.figures import unsupported
from app.modules.analyst.provider import ProviderError, Reply, ToolCall
from tests.client import Business

TODAY = datetime.now(UTC).date().isoformat()
PERIOD = {"since": TODAY, "until": TODAY}


class Script:
    """Stands in for the outside AI service and plays back prepared replies."""

    def __init__(self, *replies: str | tuple[str, dict[str, Any]] | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[list[dict[str, Any]]] = []
        self.system = ""
        self.tools: list[str] = []

    def reply(
        self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> Reply:
        self.system, self.tools = system, [tool["name"] for tool in tools]
        self.requests.append(list(messages))
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        text, calls = (item, []) if isinstance(item, str) else ("", [ToolCall("c1", *item)])
        return Reply(text, "fake", content=text or "…", calls=calls, input_tokens=5)

    @property
    def last_result(self) -> str:
        content: str = self.requests[-1][-1]["content"][0]["content"]
        return content


@pytest.fixture(autouse=True)
def configured(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("BUSINESSOS_ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.setenv("BUSINESSOS_ANALYST_MODEL", "fake")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
def shop(business: Business) -> Business:
    business.patch("/settings", {"analyst_enabled": True})
    business.sell([(business.product("Soap", "1500", stock="50"), "3")])
    return business


def ask(shop: Business, question: str, script: Script, **options: Any) -> dict[str, Any]:
    asked = shop.post("/analyst/questions", {"question": question, **options}, expect=202)
    assert asked["status"] == "working"
    service.answer(uuid.UUID(shop.id), uuid.UUID(asked["id"]), script)
    result: dict[str, Any] = shop.get(f"/analyst/questions/{asked['id']}")
    return result


def test_figures_must_come_from_a_lookup() -> None:
    evidence = [{"sales": "1234567", "margin": "0.125", "rows": [{"n": "4"}, {"n": "7"}, {}]}]
    for good in (
        "Sales were UGX 1,234,567.",
        "About 1.2 million, a margin of 12.5% (13% rounded).",
        "The 3 products are:\n1. Soap\n2. Sugar",
        "Between 1 and 27 December 2026, on 2026-12-01 and in March 2025, nothing changed.",
    ):
        assert unsupported(good, evidence) == [], good
    assert unsupported("Sales were 1,234,568, up 18%.", evidence) == ["1,234,568", "18%"]
    assert unsupported("You sold 5 units.", evidence) == ["5"]


def test_an_answer_with_looked_up_figures(shop: Business) -> None:
    script = Script(("sales_overview", PERIOD), "You sold UGX 4,500 today in 1 sale.")
    result = ask(shop, "How are sales today?", script)
    assert result["status"] == "answered"
    assert result["answer"] == "You sold UGX 4,500 today in 1 sale."
    assert result["evidence"][0]["tool"] == "sales_overview"
    assert result["evidence"][0]["result"]["figures"]["sales"] == "4500"
    assert "Main branch" in script.system


def test_invented_figures_are_never_shown(shop: Business) -> None:
    invented = "You sold UGX 9,999 today."
    script = Script(("sales_overview", PERIOD), invented, "You sold UGX 4,500 today.")
    assert ask(shop, "Sales today?", script)["answer"] == "You sold UGX 4,500 today."
    assert "9,999" in script.requests[-1][-1]["content"]

    result = ask(shop, "Sales today?", Script(invented, invented))
    assert result["status"] == "failed"
    assert result["answer"] is None
    assert "9,999" not in result["problem"]


def test_lookups_cannot_change_anything_and_follow_permissions(
    shop: Business, monkeypatch: pytest.MonkeyPatch
) -> None:
    accountant = shop.staff("Accountant")
    script = Script(("profit_and_loss", PERIOD), "Gross profit is 2,700.")
    assert ask(accountant, "Gross profit?", script)["status"] == "answered"
    manager = shop.staff("Manager")
    script = Script(("profit_and_loss", PERIOD), "I cannot see the accounts.")
    result = ask(manager, "Show the accounts", script)
    assert "profit_and_loss" not in script.tools
    assert "may not use it" in script.last_result
    assert result["evidence"] == []

    # Even a faulty lookup that tries to write is refused by the database.
    from sqlalchemy import text

    from app.modules.analyst import tools

    def write(ctx: Any, _data: Any) -> None:
        ctx.db.execute(text("UPDATE organizations SET name = 'Changed'"))

    faulty = tools.Tool("faulty", "", tools.BranchInput, tools.TOOLS[0].permission, write)
    monkeypatch.setattr(tools, "TOOLS", [faulty])
    with pytest.raises(Exception, match="read-only transaction"):
        ask(shop, "Change the name", Script(("faulty", {}), "Done"))


def test_wrong_input_is_explained_to_the_model(shop: Business) -> None:
    script = Script(("sales_overview", {"since": "yesterday"}), "I could not look that up.")
    assert ask(shop, "Sales?", script)["status"] == "answered"
    assert "Wrong input" in script.last_result
    script = Script(("trends", {"branch": "Nowhere"}), "There is no such branch.")
    ask(shop, "Trends at Nowhere?", script)
    assert "no branch called Nowhere" in script.last_result


def test_every_lookup_works(shop: Business) -> None:
    from app.modules.analyst.tools import TOOLS

    for tool in TOOLS:
        arguments: dict[str, Any] = {}
        if "since" in tool.input.model_fields:
            arguments = dict(PERIOD)
        if "show" in tool.input.model_fields:
            arguments = {"show": "reorder", "branch": "main branch"}
        script = Script((tool.name, arguments), "Done.")
        result = ask(shop, "Try", script)
        assert result["evidence"], script.last_result
        assert "_id" not in script.last_result


def test_follow_up_questions_and_failures(shop: Business) -> None:
    first = ask(shop, "Hello?", Script("Hello. Ask me about your sales."))
    script = Script("Your sales, for example.")
    ask(shop, "Like what?", script, conversation_id=first["conversation_id"])
    assert [message["content"] for message in script.requests[0]] == [
        "Hello?",
        "Hello. Ask me about your sales.",
        "Like what?",
    ]
    failed = ask(shop, "Hello?", Script(ProviderError("The AI service is busy.")))
    assert (failed["status"], failed["problem"]) == ("failed", "The AI service is busy.")


def test_questions_are_private_and_need_consent(
    shop: Business, new_business: Callable[..., Business], owner_db: psycopg.Connection[Any]
) -> None:
    asked = ask(shop, "Hello?", Script("Hello."))
    manager = shop.staff("Manager")
    manager.get(f"/analyst/questions/{asked['id']}", expect=404)
    assert manager.get("/analyst/questions") == []
    manager.post(
        "/analyst/questions",
        {"question": "And me?", "conversation_id": asked["conversation_id"]},
        expect=404,
    )
    shop.staff("Cashier").get("/analyst/status", expect=403)

    other = new_business()
    assert other.get("/analyst/status")["status"] == "switched_off"
    refused = other.post("/analyst/questions", {"question": "Hello?"}, expect=422)
    assert refused["code"] == "analyst_switched_off"
    other.get(f"/analyst/questions/{asked['id']}", expect=404)


def test_limits_and_missing_set_up(shop: Business, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUSINESSOS_ANALYST_DAILY_QUESTIONS", "1")
    get_settings.cache_clear()
    ask(shop, "Hello?", Script("Hello."))
    assert shop.get("/analyst/status") == {"status": "limit_reached", "questions_left": 0}
    monkeypatch.delenv("BUSINESSOS_ANTHROPIC_API_KEY")
    get_settings.cache_clear()
    assert shop.get("/analyst/status")["status"] == "not_configured"
    shop.post("/analyst/questions", {"question": "Hello?"}, expect=422)
