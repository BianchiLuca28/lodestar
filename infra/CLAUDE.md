# Infra

AWS resources for the Telegram relay, defined with AWS SAM (`template.yaml`, `samconfig.toml`; ADR 0019). **Later phase:** v0.2 polls Telegram from the PC; the relay replaces that poller once the feature works locally. Deployed with `make deploy-relay`. Target cost: within the AWS free tier for one user.

**Never create, deploy or change AWS resources without the user's explicit OK, and state the expected cost when asking.**

## Relay contract

One Lambda function behind its **function URL** (ADR 0035); the code is `relay/src/relay.py`, tested with `make test-relay` (no AWS).

| Route | Caller | Behaviour |
| --- | --- | --- |
| `POST /telegram` | Telegram webhook | Verify `X-Telegram-Bot-Api-Secret-Token` and sender user ID (message, edit, button press); store the raw update in DynamoDB `inbound` (key `update_id`, TTL 30 days), once per `update_id`; reply "📥 Ricevuto…" in the response body (`sendMessage` / `answerCallbackQuery`); always answer 200. Photos and documents stay on Telegram as `file_id`s |
| `GET /inbound` | Local app | Return pending updates oldest first, max 100 |
| `POST /inbound/ack` | Local app | Delete the listed `update_id`s (idempotent) |

The local app authenticates with an API key held in `.env` (`Authorization: Bearer …`). The function never calls Telegram, so it holds no bot token.

## Rules

- The relay stores raw input only. Parsing and every AI call happen on the user's PC.
- Use on-demand and serverless resources only: Lambda with a function URL, DynamoDB on-demand. No API Gateway, no S3 (ADR 0035). Region `eu-central-1`.
- The webhook secret and the app key are `SecureString` SSM parameters, and the user ID a `String` one, under `/lodestar/relay/`; the function reads them once per cold start (`ssm:GetParameters`, default `aws/ssm` key). No value is ever written in the template or the repo. The bot token stays on the PC.
- `template.yaml` (SAM) and `samconfig.toml` (stack `lodestar-relay`, `eu-central-1`, `confirm_changeset`) are checked by `make lint-relay` (cfn-lint) and `relay/tests/test_template.py`. The function's code is `relay/src/`. `make deploy-relay` and `make relay-webhook` run only with the user's OK; the steps are in `docs/manual/operations/relay.md`.
