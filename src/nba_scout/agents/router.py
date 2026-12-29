"""Router node: decide which specialist agents should handle the question.

- rules  → NBA rulebook / CBA questions (answered from the knowledge base)
- stats  → player/team numbers, standings, leaders (answered from live tools)
A question can need both ("is a flagrant 2 an ejection, and who has the most?").
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..llm import get_chat_model
from .state import AssistantState

_VALID = {"rules", "stats"}


class _Route(BaseModel):
    agents: list[str] = Field(
        description="subset of ['rules', 'stats'] — which specialists to invoke"
    )
    reasoning: str = Field(description="one sentence explaining the choice")


_SYSTEM = (
    "You route NBA questions to specialist agents.\n\n"
    "- 'rules': how the game, league or contracts WORK — the rulebook and the "
    "Collective Bargaining Agreement: fouls, violations, timeouts, overtime, the "
    "play-in tournament FORMAT (which seeds play, who hosts), eligibility rules, "
    "salary cap, aprons, luxury tax, contract types, free agency.\n"
    "- 'stats': questions answered by DATA about real players, teams or seasons: "
    "career/season numbers, league leaders, standings, who won a specific game or "
    "award, box scores.\n\n"
    "Decide by what is being asked, not by keywords: a word like 'seeds', 'record', "
    "'season' or 'playoffs' does not by itself mean stats. Asking how a format or "
    "rule works is 'rules' even when it mentions standings positions.\n"
    "Return every agent that is needed; return both when a question has a rules "
    "part and a data part.\n\n"
    "Examples:\n"
    "- 'Which seeds play in the play-in tournament?' -> rules\n"
    "- 'How many games must a player appear in to be MVP-eligible?' -> rules\n"
    "- 'Who led the league in assists in 2022-23?' -> stats\n"
    "- 'What was the score of the Celtics game on 2024-06-17?' -> stats\n"
    "- 'How many technical fouls trigger a suspension, and who led the league in "
    "technicals?' -> rules, stats"
)


def route(state: AssistantState) -> AssistantState:
    llm = get_chat_model().with_structured_output(_Route)
    result: _Route = llm.invoke(
        [("system", _SYSTEM), ("human", state["question"])]
    )  # type: ignore[assignment]
    agents = [a for a in result.agents if a in _VALID] or ["rules"]
    return {"route": agents}


def route_selector(state: AssistantState) -> list[str]:
    """Conditional-edge function: the parallel branches to run next."""
    return state.get("route") or ["rules"]
