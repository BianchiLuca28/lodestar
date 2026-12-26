"""One address and thinking setting per model (#273): a plain name keeps the default address;
a model may name its own OpenAI-compatible server and reasoning effort."""

import shutil
from pathlib import Path

import pytest
import yaml

from lodestar.config.loader import ConfigError, load_config
from lodestar.config.settings import Endpoint, Settings

EXAMPLE = Path(__file__).parents[3] / "config.example"
BASALT = "http://127.0.0.1:8081"


def config_with(tmp_path: Path, models: dict[str, object]) -> Path:
    target = tmp_path / "config"
    shutil.copytree(EXAMPLE, target)
    path = target / "settings.yaml"
    data = yaml.safe_load(path.read_text("utf-8"))
    data["models"] = models
    path.write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")
    return target


def test_a_plain_name_uses_the_default_address(tmp_path: Path) -> None:
    config = load_config(EXAMPLE)
    settings = Settings.from_config(config, environ={})
    assert settings.endpoint(config.settings.models.parse) == Endpoint(
        "gpt-oss:20b", "http://127.0.0.1:11434", None
    )


def test_a_model_names_its_own_address_and_effort(tmp_path: Path) -> None:
    folder = config_with(tmp_path, {
        "parse": {"name": "qwen4", "base_url": BASALT + "/", "reasoning_effort": "none"},
        "chat": {"name": "qwen4", "base_url": BASALT, "reasoning_effort": "high"},
        "vision": "glm-ocr",
        "embed": "bge-m3",
    })  # fmt: skip
    config = load_config(folder)
    settings = Settings.from_config(config, environ={})
    models = config.settings.models
    assert settings.endpoint(models.parse) == Endpoint("qwen4", BASALT, "none")
    assert settings.endpoint(models.chat) == Endpoint("qwen4", BASALT, "high")
    assert models.vision is not None
    assert settings.endpoint(models.vision) == Endpoint("glm-ocr", "http://127.0.0.1:11434")
    assert settings.endpoint(models.embed).base_url == "http://127.0.0.1:11434"


def test_the_docker_variable_changes_only_the_default(tmp_path: Path) -> None:
    folder = config_with(tmp_path, {"parse": {"name": "qwen4", "base_url": BASALT},
                                    "chat": "gpt-oss:20b", "embed": "bge-m3"})  # fmt: skip
    config = load_config(folder)
    environ = {"LODESTAR_LLM_BASE_URL": "http://host.docker.internal:11434"}
    settings = Settings.from_config(config, environ=environ)
    assert settings.endpoint(config.settings.models.parse).base_url == BASALT
    assert settings.endpoint(config.settings.models.chat).base_url == (
        "http://host.docker.internal:11434"
    )


@pytest.mark.parametrize(
    ("model", "field"),
    [
        ({"name": "qwen4", "base_url": "basalt:8081"}, "models.chat.base_url"),
        ({"name": "qwen4", "reasoning_effort": "max"}, "models.chat.reasoning_effort"),
        ({"name": "qwen4", "url": BASALT}, "models.chat.url"),
    ],
)
def test_a_wrong_model_field_names_the_file_and_field(
    tmp_path: Path, model: dict[str, str], field: str
) -> None:
    folder = config_with(tmp_path, {"parse": "gpt-oss:20b", "chat": model, "embed": "bge-m3"})
    with pytest.raises(ConfigError) as exc:
        load_config(folder)
    assert "settings.yaml" in str(exc.value) and field in str(exc.value)
