"""The Docker image carries the manual the chat answers from (#194)."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_the_image_copies_the_manual_and_the_app_is_told_where_it_is() -> None:
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY --from=manual . ./manual" in dockerfile
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    backend = compose["services"]["backend"]
    assert backend["build"]["additional_contexts"]["manual"] == "./docs/manual"
    assert backend["environment"]["LODESTAR_MANUAL_DIR"] == "/app/manual"
    assert (ROOT / "docs" / "manual" / "pages" / "chat.md").is_file()
