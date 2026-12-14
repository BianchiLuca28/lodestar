# The relay: a Lambda function URL in front of a DynamoDB queue; files stay on Telegram

Amends ADR 0003 (the relay's shape; its purpose is unchanged). Decided with the user on 12/12/2026 (#241).

Telegram keeps undelivered updates for 24 hours, so a relay stores them until the PC is on (ADR 0003, ADR 0019). It is **one Lambda function behind its own function URL**, not API Gateway: function URLs are free for good, while API Gateway's free tier ends after 12 months, and there is one less piece. The function checks Telegram's secret header and the app's key itself, in constant time. **DynamoDB is the queue** (key `update_id`, TTL 30 days, on-demand): the app reads the waiting updates oldest first and deletes each one it saved, so nothing is lost while the PC stays off and nothing is read twice. **No S3:** a photo or document is stored as its Telegram `file_id`, and the PC downloads it with `getFile` as the poller does today. The function replies "📥 Ricevuto" in the webhook's own response body, which Telegram supports, so **it never calls Telegram and holds no bot token**: the token stays on the PC. Region `eu-central-1` (Frankfurt): the data stays in the EU without enabling an opt-in region.

**Secrets (#242):** the webhook secret and the app key are `SecureString` SSM parameters and the user ID a `String` one; the function reads them once per cold start, because CloudFormation can't put a `SecureString` into a Lambda's environment and a plain one would show in the console. "No S3" means no bucket for the user's files: `sam deploy` still keeps the function's few-KB zip in its own managed bucket.

## Considered Options

- **SNS** (what the user first named): it forwards messages but does not keep them until a reader comes, so it cannot be the queue.
- **SQS:** keeps messages 14 days at most and fits the "read, save, delete each" flow less well than a keyed table.
- **API Gateway HTTP API** (ADR 0003): a cost after the first year, and one more resource.
- **S3 for files** (ADR 0003): a few cents a year and one more resource; the relay would need the bot token to download. Telegram does not document how long it keeps files, but `file_id`s stay valid far longer than the 30 days a message may wait; a download that fails keeps the message with a note.
- **Milan (`eu-south-1`):** data in Italy, but an opt-in region to enable first.
