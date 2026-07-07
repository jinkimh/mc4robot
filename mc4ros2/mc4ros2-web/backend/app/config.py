"""Application configuration loaded from environment / .env file."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Session storage
    sessions_base_dir: Path = Path.home() / ".mc4ros2" / "sessions"
    contexts_base_dir: Path = Path.home() / ".mc4ros2" / "contexts"

    # Tool paths (relative to mc4ros2/ root)
    mc4ros2_root: Path = Path(__file__).parent.parent.parent.parent  # mc4ros2/
    tools_dir: Path = mc4ros2_root / "tools"

    ros2_tracing_dir: Path = tools_dir / "ros2_tracing"
    tracetools_analysis_dir: Path = tools_dir / "tracetools_analysis"
    performance_test_dir: Path = tools_dir / "performance_test"

    # Real performance_test wrapper (requires tools/performance_test/install/setup.bash)
    perf_test_exe: str = str(mc4ros2_root / "scripts" / "run_perf_test_real.sh")

    # LLM
    openai_api_key: str = ""
    llm_model: str = "gpt-4o"
    llm_enabled: bool = True

    # ROS2
    ros_domain_id: int = 0
    ros2_setup_script: str = "/opt/ros/humble/setup.bash"
    # tracing-enabled overlay (ros2_tracing built with LTTng UST support)
    tracing_overlay_setup: str = str(mc4ros2_root / ".tracing_overlay" / "ros2_tracing_humble" / "install" / "setup.bash")

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    # Multipart parser limits for folder upload.
    # Set <= 0 to disable each limit.
    upload_max_files: int = 0
    upload_max_fields: int = 0


settings = Settings()
