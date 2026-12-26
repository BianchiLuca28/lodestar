# The Telegram relay (AWS)

Telegram keeps a message for your bot for 24 hours at most. If Lodestar is off for longer, messages sent in the meantime are lost (see [telegram.md](telegram.md)). The relay fixes that: a tiny function on your own AWS account receives every Telegram message, button press and photo while your PC is off, keeps it for up to 30 days, and Lodestar collects it as soon as it starts. Nothing is parsed in the cloud: the relay only stores what Telegram sent, and all the reading and AI stay on your PC (ADR 0035).

Lodestar reads the relay when `settings.yaml` has `telegram.source: relay` (default `polling`, see [settings.md](../configuration/settings.md)).

## How it works

1. Telegram sends each update to the relay's address. The relay checks Telegram's secret and that the sender is you, stores the update, and answers "📥 Ricevuto, lo elaboro appena il PC è acceso". Anything else is ignored.
2. While Lodestar runs, it asks the relay every 30 seconds for waiting updates, saves them like any Telegram message, then tells the relay to delete them.
3. Lodestar still sends drafts, buttons and digests straight to Telegram. No port is opened on your PC.

Photos and PDFs stay on Telegram: the relay keeps only their Telegram ID, and Lodestar downloads them when it collects the message, before telling the relay to delete it. If the download fails (no internet, Telegram down), the message stays on the relay and is collected at the next read. If Telegram no longer has the file, the bot says "📷 Questa foto non è più disponibile su Telegram: rimandala se vuoi registrarla." Your bot token never leaves your PC.

Lodestar doesn't answer "Ricevuto" a second time: the relay already did when you sent the message. A message collected twice (if the delete got lost on the way) is kept once.

## Checking it works

The sidebar shows **Relay collegato** when the last read worked in the last 5 minutes, and **Relay non raggiungibile** otherwise (hover it to see the error, for example a wrong key or a missing `.env` value). `/api/health` → `telegram` has the details: `source`, `relay_last_read` and `relay_error`. In relay mode there is no 24-hour warning: the relay keeps messages for 30 days.

If `telegram.source` is `relay` but `.env` lacks `LODESTAR_RELAY_URL` or `LODESTAR_RELAY_KEY`, Lodestar doesn't read Telegram at all (it never falls back to polling behind your back) and the sidebar shows the relay as unreachable, naming what's missing.

## What it costs: about €0 a month

| Piece | Why it's free or nearly |
| --- | --- |
| Lambda function | 1 million calls a month are free, permanently. Lodestar asks every 30 s only while it runs: at most about 90,000 calls a month. |
| DynamoDB table | Pay per request: a few hundred messages a month cost a fraction of a cent. Rows delete themselves after 30 days. |
| Logs | Kept 14 days; far below the 5 GB free. |
| SSM parameters | Standard parameters are free; the default key that encrypts the two secrets is free, and decrypting (once per cold start) stays within the 20,000 free requests a month. |
| SAM's deployment bucket | `sam deploy` keeps the function's zip (a few KB) in a small S3 bucket it creates: a fraction of a cent a year. |

Set a **€1 budget alert** in the AWS console (Billing → Budgets; the first two budgets are free), so you get an email if anything ever costs money.

## Setting it up

You need an AWS account and the AWS CLI logged in on your PC (`aws login`, or `aws configure` with a user that may manage CloudFormation, Lambda, DynamoDB, IAM roles, SSM and S3). Every command uses the region `eu-central-1` (Frankfurt).

**1. Create two secrets** (random strings) and keep them for the next steps:

```
uv run --no-project python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Run it twice: one is the **webhook secret** (Telegram sends it with every update), the other the **app key** (Lodestar sends it to collect messages).

**2. Store the relay's settings in SSM** (the secrets encrypted):

```
aws ssm put-parameter --region eu-central-1 --name /lodestar/relay/webhook-secret --type SecureString --value <webhook secret>
aws ssm put-parameter --region eu-central-1 --name /lodestar/relay/app-key --type SecureString --value <app key>
aws ssm put-parameter --region eu-central-1 --name /lodestar/relay/user-id --type String --value <your Telegram user ID>
```

**3. Deploy:** `make deploy-relay` (with `AWS_PROFILE` set to your profile, if you use one). It packages the function and shows what it will create (a function with its address, a table, a log group, a role); type `y` to confirm. At the end it prints `RelayUrl`, the relay's address.

**4. Add to `.env`:**

```
LODESTAR_RELAY_URL=<RelayUrl>
LODESTAR_RELAY_WEBHOOK_SECRET=<webhook secret>
LODESTAR_RELAY_KEY=<app key>
```

**5. Point Telegram at the relay:** `make relay-webhook MODE=relay`, then set `telegram.source: relay` in `settings.yaml` and restart (`docker compose restart backend`). Updates still waiting on Telegram go to the relay too, so none is lost.

## If the bot stops answering

- **You replaced the bot's token** (@BotFather → `/revoke`): Telegram forgets the webhook with the old token, so messages wait on Telegram and nobody answers. Put the new token in `.env` and run `make relay-webhook MODE=relay` again; the waiting messages then go to the relay (without a "Ricevuto", which is only sent live). The relay itself needs no change: it never uses the token.
- **The sidebar says "Relay non raggiungibile"**: hover it for the reason. A missing `.env` value names itself; `401` means `LODESTAR_RELAY_KEY` differs from the SSM parameter `/lodestar/relay/app-key`.
- **Messages get "Ricevuto" but never reach the Inbox**: check that `settings.yaml` has `telegram.source: relay` and that you rebuilt the app after updating (`make dev`).

## Switching back to polling

`make relay-webhook MODE=polling` removes the webhook, so Lodestar can read Telegram directly again; set `telegram.source: polling` and restart. Do it while Lodestar is running and has collected what was waiting, since the relay's queue isn't read in polling mode.

## Removing it

1. `make relay-webhook MODE=polling` (above).
2. `cd infra` then `uvx --from aws-sam-cli sam delete --stack-name lodestar-relay --region eu-central-1`: removes the function, the table and its messages, the logs and the role.
3. Delete the three SSM parameters: `aws ssm delete-parameters --region eu-central-1 --names /lodestar/relay/webhook-secret /lodestar/relay/app-key /lodestar/relay/user-id`.
4. Optionally, SAM's deployment bucket: delete the `aws-sam-cli-managed-default` stack in the CloudFormation console (empty its bucket first).
