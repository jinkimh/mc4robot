"""Static run profile registry (MVP)."""

from __future__ import annotations

from app.models.run import ProfileCommand, ProfileHealthCheck, RunProfile


def built_in_profiles() -> list[RunProfile]:
    return [
        RunProfile(
            profile_id="run_best_sim",
            name="RL F1Tenth Best Sim",
            commands=[
                ProfileCommand(
                    command_id="launch_sim",
                    terminal_name="sim-main",
                    cmd="{script_path} {run_args}",
                    restart_policy="never",
                    depends_on=[],
                )
            ],
            health_checks=[
                ProfileHealthCheck(cmd="ros2 node list | rg /rl_gym_bridge_infer"),
            ],
        )
    ]


def profile_by_id(profile_id: str) -> RunProfile | None:
    for p in built_in_profiles():
        if p.profile_id == profile_id:
            return p
    return None
