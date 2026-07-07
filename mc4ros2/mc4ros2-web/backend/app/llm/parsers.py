"""LLM response parsers — extract JSON from raw LLM text."""

import json
import re
from typing import Any

from app.models.stage_a import ChainDef, TriggerDef


def _extract_json(text: str) -> Any:
    """Extract first JSON object/array from LLM response, handling markdown code blocks."""
    # Strip ```json ... ``` or ``` ... ```
    match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
    if match:
        return json.loads(match.group(1))
    # Try parsing the whole response
    return json.loads(text.strip())


def parse_chain_suggestions(llm_response: str) -> list[ChainDef]:
    """Parse LLM JSON array of chain suggestions into ChainDef list."""
    try:
        data = _extract_json(llm_response)
        if isinstance(data, dict):
            # Handle {"chains": [...]} wrapper
            data = data.get("chains", [data])
        if not isinstance(data, list):
            data = [data]
        chains = []
        for i, item in enumerate(data):
            trigger_raw = item.get("trigger", {})
            trigger = TriggerDef(
                type=trigger_raw.get("type", "periodic"),
                period_ms=trigger_raw.get("period_ms", item.get("period_ms")),
            )
            chains.append(ChainDef(
                id=item.get("id", f"chain_llm_{i+1}"),
                name=item.get("name", f"LLM Chain {i+1}"),
                priority=item.get("priority", "medium"),
                deadline_ms=float(item.get("deadline_ms", 100.0)),
                nodes=item.get("nodes", []),
                topics=item.get("topics", []),
                trigger=trigger,
                rationale=item.get("rationale", ""),
                source="llm",
            ))
        return chains
    except (json.JSONDecodeError, KeyError, TypeError):
        return []


def parse_policy_recommendation(llm_response: str) -> dict:
    """Parse bounding policy recommendation from LLM response."""
    try:
        data = _extract_json(llm_response)
        return {
            "percentile": float(data.get("percentile", 99.9)),
            "margin_pct": float(data.get("margin_pct", 20.0)),
            "rationale": data.get("rationale", ""),
            "risk_callbacks": data.get("risk_callbacks", []),
            "heavy_tail_count": int(data.get("heavy_tail_count", 0)),
        }
    except (json.JSONDecodeError, KeyError, TypeError):
        return {
            "percentile": 99.9,
            "margin_pct": 20.0,
            "rationale": "LLM 파싱 실패 — 기본값 사용",
            "risk_callbacks": [],
            "heavy_tail_count": 0,
        }


def parse_rmw_recommendation(llm_response: str) -> dict:
    """Parse RMW sensitivity recommendation from LLM response."""
    try:
        data = _extract_json(llm_response)
        return {
            "recommended_rmw": data.get("recommended_rmw", "rmw_cyclonedds_cpp"),
            "conservatism_rationale": data.get("conservatism_rationale", ""),
            "rmw_overhead": data.get("rmw_overhead", {}),
            "topics_at_risk": data.get("topics_at_risk", []),
            "model_note": data.get("model_note", ""),
        }
    except (json.JSONDecodeError, KeyError, TypeError):
        return {
            "recommended_rmw": "rmw_cyclonedds_cpp",
            "conservatism_rationale": "LLM 파싱 실패 — 기본값 사용",
            "rmw_overhead": {},
            "topics_at_risk": [],
            "model_note": "",
        }
