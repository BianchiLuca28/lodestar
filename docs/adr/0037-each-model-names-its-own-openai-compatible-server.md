# Each model names its own OpenAI-compatible server; Ollama stays the default

Amends ADR 0004 (local LLMs via Ollama's OpenAI-compatible API). Decided with the user on 26/12/2026 (#273).

Every model call went to one address, `llm.base_url`, so all four tasks had to run on one engine. The user also runs Basalt, which serves a faster model for chat and parsing on the same GPU, but offers no embeddings. Now each of `models.parse`, `models.chat`, `models.vision` and `models.embed` may be a mapping that names **its own OpenAI-compatible server** (`base_url`) and **how much the model thinks** (`reasoning_effort`, sent only when set). A plain name still means `llm.base_url`, so existing `settings.yaml` files load unchanged, and Ollama stays the default. Health checks each distinct server and names the models on it. Invariant 4 holds: every call still goes to a local, configured OpenAI-compatible endpoint; only the number of endpoints changes.

## Considered Options

- **One address for everything, switch engines wholesale:** simplest, but embeddings would break on Basalt, and receipts' OCR model (`glm-ocr`) lives on Ollama.
- **A proxy in front of both engines** (LiteLLM and similar): one more service to run and configure, for something a field per model does.
- **Engine-specific clients** (Ollama's native API, Basalt's Anthropic mode): ties the code to engines; the OpenAI-compatible API is what they share.
