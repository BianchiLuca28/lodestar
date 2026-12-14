"""The relay's SAM template (#242) matches its code and ADR 0035: no AWS needed."""

import re
from pathlib import Path
from typing import Any

import yaml

INFRA = Path(__file__).resolve().parents[2]
SOURCE = (INFRA / "relay" / "src" / "relay.py").read_text(encoding="utf-8")


class _Loader(yaml.SafeLoader):
    """Reads CloudFormation's short tags (!Ref, !Sub, !GetAtt) as plain values."""


_Loader.add_multi_constructor(
    "!",
    lambda loader, suffix, node: (
        loader.construct_scalar(node)
        if isinstance(node, yaml.ScalarNode)
        else loader.construct_sequence(node)
        if isinstance(node, yaml.SequenceNode)
        else loader.construct_mapping(node)
    ),
)

TEMPLATE: dict[str, Any] = yaml.load(  # noqa: S506 - a SafeLoader subclass
    (INFRA / "template.yaml").read_text(encoding="utf-8"), Loader=_Loader
)
RESOURCES: dict[str, Any] = TEMPLATE["Resources"]
FUNCTION: dict[str, Any] = RESOURCES["RelayFunction"]["Properties"]


def test_the_function_is_small_and_reached_through_its_own_url() -> None:
    assert FUNCTION["Runtime"] == "python3.12"
    assert FUNCTION["Architectures"] == ["arm64"]
    assert FUNCTION["MemorySize"] == 128 and FUNCTION["Timeout"] <= 15
    assert FUNCTION["Handler"] == "relay.handler" and FUNCTION["CodeUri"] == "relay/src/"
    assert FUNCTION["FunctionUrlConfig"] == {"AuthType": "NONE"}
    assert "RelayFunctionUrl.FunctionUrl" in TEMPLATE["Outputs"]["RelayUrl"]["Value"]


def test_no_api_gateway_and_no_s3_bucket() -> None:
    kinds = {r["Type"] for r in RESOURCES.values()}
    assert not any("ApiGateway" in k or "S3" in k for k in kinds)
    assert "Events" not in FUNCTION


def test_the_environment_names_what_the_code_reads() -> None:
    read = set(re.findall(r'os\.environ\["([A-Z_]+)"\]', SOURCE))
    assert set(FUNCTION["Environment"]["Variables"]) == read


def test_the_table_is_on_demand_keyed_by_update_id_and_expires_what_the_code_writes() -> None:
    table = RESOURCES["InboundTable"]["Properties"]
    assert table["BillingMode"] == "PAY_PER_REQUEST"
    assert table["KeySchema"] == [{"AttributeName": "update_id", "KeyType": "HASH"}]
    ttl = table["TimeToLiveSpecification"]
    assert ttl["Enabled"] is True and f'"{ttl["AttributeName"]}"' in SOURCE


def test_iam_allows_only_what_the_code_does() -> None:
    statements = FUNCTION["Policies"][0]["Statement"]
    actions = {a for s in statements for a in s["Action"]}
    assert actions == {"dynamodb:PutItem", "dynamodb:Scan", "dynamodb:DeleteItem",
                       "ssm:GetParameters"}  # fmt: skip
    ssm = next(s for s in statements if s["Action"] == ["ssm:GetParameters"])
    params = set(FUNCTION["Environment"]["Variables"].values()) - {"InboundTable"}
    assert {r.rsplit("parameter", 1)[1] for r in ssm["Resource"]} == params
    assert all("*" not in str(s["Resource"]) for s in statements)


def test_logs_are_kept_14_days() -> None:
    logs = RESOURCES["RelayLogs"]["Properties"]
    assert logs["RetentionInDays"] == 14
    assert FUNCTION["LoggingConfig"] == {"LogGroup": "RelayLogs"}


def test_the_template_and_settings_hold_no_secret_or_personal_value() -> None:
    for name in ("template.yaml", "samconfig.toml"):
        text = (INFRA / name).read_text(encoding="utf-8")
        assert not re.search(r"\b\d{6,}\b", text), name  # no Telegram or account ID
        assert not re.search(r"[A-Za-z0-9_-]{32,}", text), name  # nothing token-like
    config = (INFRA / "samconfig.toml").read_text(encoding="utf-8")
    assert 'region = "eu-central-1"' in config and "confirm_changeset = true" in config


def test_the_contract_in_infra_claude_md_matches_the_handler() -> None:
    contract = (INFRA / "CLAUDE.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `(GET|POST) (/[a-z/]+)`", contract, re.M))
    handled = set(re.findall(r'\("(GET|POST)", "(/[a-z/]+)"\)', SOURCE))
    assert documented == handled == {("POST", "/telegram"), ("GET", "/inbound"),
                                     ("POST", "/inbound/ack")}  # fmt: skip
