# Receipts are read in two steps: an OCR model transcribes, the parse model picks the fields

Amended by ADR 0028 (the purpose, the OCR text kept). Builds on ADR 0004 (one model per task, local) and ADR 0021 (fixed sequences are plain workflows); ADR 0007 still holds: a receipt becomes a draft.

**Context.** Receipt photos (F13, v0.4) need a local vision model that fits the user's 16 GB GPU. The design assumed a small all-in-one VLM (Ovis-class), to be picked on an eval set (#140). Ovis is not in Ollama's library; GLM-OCR (2.7 GB) is, and transcribes printed text well but is not built to fill a schema. The parse model (`gpt-oss:20b`, ADR 0020) already turns Italian text into validated fields. Receipts are read once in a while, so a few seconds more per photo do not matter (the user, 05/12/2026). The user also asked not to go deep on the comparison: the model is one line in `settings.yaml` and can change later.

**Decision.**
- **Two steps** in `ai/graphs/read_receipt.py`: the OCR model (`models.vision`, `glm-ocr`, prompt "Text Recognition:") transcribes the photo; the parse model (`models.parse`) copies merchant, date as printed, total as printed and payment (cash or card, only when printed) into `ReceiptReading` (prompt `read_receipt.md`).
- **Code computes** (`domain/receipts.py`): the total must be an exact positive amount and one of the amounts printed in the text; the date is resolved by `domain/dates.py` against the day the photo was sent, without the time, and never in the future. One retry with the errors; a field still invalid stays empty with a review note.
- **Eval:** `make eval-receipts` on 24 synthetic receipts in git (several layouts, rotated, blurred, faded, low resolution) and on the user's own photos in `evals/data/private/receipts/` (`--label-private` drafts their cases for the user to correct). Per-field exact accuracy and seconds per receipt.

Measured on the synthetic set (05/12/2026, prompt v1):

| OCR step | total | date | merchant | payment | all fields | s/receipt |
| --- | --- | --- | --- | --- | --- | --- |
| `glm-ocr` | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 2.4 |
| `gemma4:12b` | 0.958 | 0.625 | 0.958 | 0.958 | 0.583 | 24.1 |

**Considered:**
- One VLM reading the fields directly (Gemma 4, Qwen-VL, MiniCPM-V): one call, but the extraction rules and validation would live in a second, weaker prompt per model; not downloaded on the user's choice.
- Ovis: not available in Ollama's library.

**Consequences.** Provisional: the synthetic set is saturated by GLM-OCR, so the real test is the user's own photos once collected; another OCR model is tried with `make eval-receipts ARGS="--vision NAME"`. The OCR prompt is GLM-OCR's, so other models are measured at a disadvantage. Turning a reading into a draft is #141 (Telegram) and #142 (Inbox upload).
