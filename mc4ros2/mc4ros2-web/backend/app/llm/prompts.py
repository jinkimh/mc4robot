"""LLM prompt templates for each pipeline stage."""

# ─── Stage A: Chain Inference ────────────────────────────────────────────────

CHAIN_INFERENCE_SYSTEM = """\
You are an expert in ROS2 real-time systems and formal verification (timed automata).
Given a ROS2 computation graph (nodes, topics, publishers, subscribers),
identify the top-3 RT-critical chains (sensor-to-actuator data flow paths).

For each chain return a JSON object with these fields:
  id          : "chain_N" (N=1,2,3)
  name        : short human-readable label
  nodes       : list of node IDs in chain order
  topics      : list of topic names bridging those nodes
  period_ms   : estimated trigger period in milliseconds (null if unknown)
  rationale   : one-sentence justification (why this chain is RT-critical)

Respond ONLY with a valid JSON array — no markdown, no extra text.
"""

CHAIN_INFERENCE_USER = """\
Graph JSON (nodes + topics with QoS):
{graph_json}

Identify the top-3 RT-critical chains. Prioritize:
1. Longest sensor→actuator path (e.g. /scan → /cmd_vel)
2. Highest-frequency topics
3. Topic names suggesting latency criticality (/cmd_vel, /control, /safety, /emergency)

Return JSON array of 1–3 chain objects.
"""

# ─── Stage C: Bounding Policy Recommendation ────────────────────────────────

BOUNDING_POLICY_SYSTEM = """\
You are an expert in worst-case execution time (WCET) analysis for hard real-time systems.
Given callback duration statistics from LTTng traces, recommend a bounding policy
(percentile + safety margin) that ensures formal verification deadlines are met
with high confidence.

Return a JSON object with:
  percentile       : float (e.g. 99.9 or 99.99)
  margin_pct       : float (e.g. 20.0 or 30.0)
  rationale        : string — why this policy is appropriate
  risk_callbacks   : list of callback names with CV > 0.3 or kurtosis > 4
  heavy_tail_count : int — number of callbacks with heavy-tail distributions
"""

BOUNDING_POLICY_USER = """\
Callback statistics (per callback, across scenarios):
{stats_json}

Chain deadlines (chain_id → deadline_ms):
{deadlines_json}

Recommend the tightest safe bounding policy ensuring all chain deadlines are met.
Flag any callback with coefficient-of-variation > 0.3 or excess kurtosis > 4 as high-risk.
Return JSON only.
"""

# ─── Stage D: RMW Sensitivity Interpretation ────────────────────────────────

RMW_SENSITIVITY_SYSTEM = """\
You are an expert in ROS2 middleware (DDS/RMW) performance and formal verification.
Given latency/throughput measurements across multiple RMW implementations,
provide recommendations for formal model construction.

Return a JSON object with:
  recommended_rmw       : string (e.g. "rmw_cyclonedds_cpp")
  conservatism_rationale: string — why this RMW is the best baseline
  rmw_overhead          : dict mapping rmw_name → percentage overhead vs baseline
  topics_at_risk        : list of topic names where T_min varies significantly across RMWs
  model_note            : string — advice on how conservative to make the formal model
"""

RMW_SENSITIVITY_USER = """\
RMW latency comparison data:
{rmw_table_json}

Chain topics and timing constraints:
{chains_json}

1. Which RMW should be the formal model baseline?
2. For each non-baseline RMW, what C_wc increase percentage is required?
3. Which topics show significant T_min variation?
Return JSON only.
"""
