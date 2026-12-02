from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VisionMode = Literal["auto", "florence2", "demo"]


class Settings(BaseSettings):
    app_name: str = "drone-security-analyst"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173"
    )
    database_url: str = (
        "postgresql+psycopg://drone_app:CHANGE_ME_LOCAL_ONLY@localhost:5432/drone_security"
    )
    video_storage_dir: str = "./data/videos"
    frame_storage_dir: str = "./data/frames"
    telemetry_storage_dir: str = "./data/telemetry"

    # Video ingestion
    max_upload_size_bytes: int = 512 * 1024 * 1024
    video_extensions: str = ".mp4,.mov,.mkv,.avi,.webm"
    upload_chunk_size_bytes: int = 1024 * 1024

    # Frame sampling
    frame_sample_interval_seconds: float = 2.0
    max_frames_per_video: int = 500
    jpeg_quality: int = 88

    # Vision model (Florence-2)
    vision_mode: VisionMode = "auto"
    vision_model_id: str = "microsoft/Florence-2-base"
    vision_model_path: str | None = None
    vision_device: str = "auto"
    vision_allow_fp16: bool = True
    vision_fallback_to_demo: bool = True

    # Scene annotation used when sampling frames. This is operator-supplied metadata,
    # not inferred geolocation: the pipeline does not map frames onto maps.
    scene_location_label: str | None = None

    # Deterministic security rules
    restricted_zones: str = "main gate,warehouse"
    person_zone_severity: str = "high"
    vehicle_zone_severity: str = "medium"
    loitering_min_consecutive_frames: int = 3
    event_repeat_min_frames: int = 3
    meaningful_movement_ratio: float = 0.25

    # Telemetry ingestion
    telemetry_max_upload_bytes: int = 10 * 1024 * 1024
    telemetry_duplicate_window_seconds: float = 0.5
    telemetry_correlation_tolerance_seconds: float = 300.0

    # Optional MQTT live ingestion (docker compose --profile mqtt up -d mosquitto)
    mqtt_enabled: bool = False
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_topic: str = "drone/telemetry/+"
    mqtt_client_id: str = "drone-security-analyst"
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    # Security analyst agent / local LLM (Ollama, no paid API)
    agent_llm_mode: Literal["auto", "ollama", "template"] = "auto"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:1.5b-instruct"
    ollama_timeout_seconds: float = 45.0
    llm_probe_timeout_seconds: float = 1.5
    agent_context_message_limit: int = 12
    agent_max_evidence: int = 25

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("vision_mode", "agent_llm_mode", mode="before")
    @classmethod
    def _normalize_mode(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_extensions(self) -> frozenset[str]:
        return frozenset(
            extension.strip().lower()
            for extension in self.video_extensions.split(",")
            if extension.strip()
        )

    @property
    def restricted_zone_labels(self) -> tuple[str, ...]:
        return tuple(zone.strip() for zone in self.restricted_zones.split(",") if zone.strip())


settings = Settings()
