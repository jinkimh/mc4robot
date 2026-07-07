"""Tests for LLM response parsers."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.llm.parsers import (
    _extract_json,
    parse_chain_suggestions,
    parse_policy_recommendation,
    parse_rmw_recommendation,
)


class TestExtractJson:
    def test_plain_json(self):
        raw = '{"key": "value", "n": 42}'
        data = _extract_json(raw)
        assert data == {"key": "value", "n": 42}

    def test_markdown_json_block(self):
        raw = """
Here is the result:
```json
{"chain": "camera_chain", "deadline_ms": 100}
```
That's all.
"""
        data = _extract_json(raw)
        assert data["chain"] == "camera_chain"
        assert data["deadline_ms"] == 100

    def test_markdown_code_block_no_lang(self):
        raw = """
```
[{"id": "c1"}, {"id": "c2"}]
```
"""
        data = _extract_json(raw)
        assert isinstance(data, list)
        assert len(data) == 2

    def test_no_json_raises(self):
        """Text without JSON should raise an exception."""
        with pytest.raises(Exception):
            _extract_json("This has no JSON at all.")

    def test_array_top_level(self):
        raw = '[{"id": "chain_1", "name": "camera_chain"}]'
        data = _extract_json(raw)
        assert isinstance(data, list)


class TestParseChainSuggestions:
    def test_list_of_chains(self):
        raw = """
```json
[
  {
    "id": "chain_camera",
    "name": "Camera Pipeline",
    "priority": "high",
    "deadline_ms": 100,
    "nodes": ["/camera_node", "/detector_node"],
    "topics": ["/camera/image"],
    "trigger": {"type": "timer", "period_ms": 33},
    "rationale": "Camera-to-detector chain"
  }
]
```
"""
        chains = parse_chain_suggestions(raw)
        assert len(chains) == 1
        assert chains[0].id == "chain_camera"
        assert chains[0].name == "Camera Pipeline"
        assert chains[0].priority == "high"
        assert chains[0].deadline_ms == 100
        assert chains[0].source == "llm"
        assert len(chains[0].nodes) == 2

    def test_wrapped_in_chains_dict(self):
        raw = '{"chains": [{"id": "c1", "name": "C1", "priority": "medium", "deadline_ms": 50, "nodes": [], "topics": [], "trigger": {"type": "timer"}, "rationale": "test"}]}'
        chains = parse_chain_suggestions(raw)
        assert len(chains) == 1
        assert chains[0].priority == "medium"
        assert chains[0].deadline_ms == 50

    def test_invalid_json_returns_empty(self):
        chains = parse_chain_suggestions("This is not valid JSON at all!!!")
        assert chains == []

    def test_preserves_trigger_period(self):
        raw = '[{"id": "c1", "name": "T", "priority": "high", "deadline_ms": 200, "nodes": [], "topics": [], "trigger": {"type": "timer", "period_ms": 20}, "rationale": ""}]'
        chains = parse_chain_suggestions(raw)
        assert chains[0].trigger.period_ms == 20


class TestParsePolicyRecommendation:
    def test_full_recommendation(self):
        raw = """
```json
{
  "percentile": 99.9,
  "margin_pct": 15,
  "outlier_removal": "IQR",
  "rationale": "Heavy tail detected in callback",
  "risk_callbacks": ["cb_detect"]
}
```
"""
        rec = parse_policy_recommendation(raw)
        assert rec["percentile"] == 99.9
        assert rec["margin_pct"] == 15
        assert "rationale" in rec
        assert rec["risk_callbacks"] == ["cb_detect"]

    def test_partial_recommendation(self):
        raw = '{"percentile": 99.5}'
        rec = parse_policy_recommendation(raw)
        assert rec.get("percentile") == 99.5


class TestParseRmwRecommendation:
    def test_full_recommendation(self):
        raw = """
```json
{
  "recommended_rmw": "rmw_cyclonedds_cpp",
  "conservatism_rationale": "Lowest p99 latency",
  "rmw_overhead": {"rmw_fastrtps_cpp": 5},
  "topics_at_risk": ["/camera/image"]
}
```
"""
        rec = parse_rmw_recommendation(raw)
        assert rec["recommended_rmw"] == "rmw_cyclonedds_cpp"
        assert "conservatism_rationale" in rec
        assert isinstance(rec.get("rmw_overhead"), dict)

    def test_missing_fields_use_defaults(self):
        raw = '{"recommended_rmw": "rmw_fastrtps_cpp"}'
        rec = parse_rmw_recommendation(raw)
        assert rec["recommended_rmw"] == "rmw_fastrtps_cpp"
        assert "topics_at_risk" in rec
