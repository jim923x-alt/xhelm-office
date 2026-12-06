# Model picker (xHelm Office demo) — added 2026-11-24

Right column → **Model** tab (signed-in users only; every /api/models* route returns 401 without the passcode cookie).

- **Main model**: Local (Ollama, default `llama3.1:8b`), Grok (xAI), Gemini (Google, OpenAI-compatible endpoint), OpenAI,
  Anthropic (native `/v1/messages`, `x-api-key`), Groq. Pick a provider, type a model name, paste the API key in the hidden
  field, **Save key**, **Test connection**, **Use this provider**. Only the last 4 characters of a key are ever shown.
- **Which tasks use which model**: routing fallback, learning summary, markup note, job/bid lookup note default to the
  **local model** (offline OK); "open questions no bot handles" uses the **main provider**. Each can be set to Local / Main / Scripted only.
  Keyword rules always run first; facts and math always come from code. A model note that contains any number not in the
  scripted answer is dropped (no-guessing guard). Model notes arrive a few seconds later as a dashed bubble.
- **Local models**: download Llama 3.2 1B / 3.2 3B / 3.1 8B through Ollama (`/api/pull`) with a size/RAM/disk warning first,
  progress bar and Cancel. Refuses if it would leave < 5 GB disk free or the model needs more than ~75% of RAM. Then **Use**.
- Any failure (no key, wrong key, provider down, timeout, bad reply) gives a plain message and the Chief falls back to scripted rules.

## Where keys live and how they're encrypted
- Master key: `~/.config/xhelm-demo/master.key` (32 random bytes, mode 600, folder 700) — outside this folder.
- Encrypted keys: `secrets/keys.enc.json` (mode 600, folder 700, gitignored, never served — the server only serves index.html).
- Settings (no secrets): `secrets/settings.json`.
- Cipher: Fernet if the `cryptography` package is installed; otherwise stdlib encrypt-then-MAC (HMAC-SHA256 counter-mode
  keystream + HMAC-SHA256 tag bound to the provider name, constant-time check). See the top of `llm.py`.
- Lose the master key = re-enter API keys (they can't be decrypted without it).

## Tests
- `modeltest/mt.py 3` — isolated copy on :3331 against local mocks (`modeltest/mocks.py`), no real keys, no cost.
- `modeltest/rt.py 3` — real Ollama: downloads/cancels/installs `smollm2:135m` (~270 MB) and removes it; real llama3.1:8b tasks.
- `modeltest/ui_model.py` — headless browser check of the panel on demo.xhelm.ai.
- `hardtest/ht.py all 3` and `hardtest/edges.py 3` — earlier hard-test suite (regressions).
- Env used only by tests: `XHD_TEST_BASE_URL`, `XHD_EXTRA_MODELS`, `XHD_SECRETS_DIR`, `XHD_MASTER_KEY_FILE`, `XHD_LLM_TIMEOUT`, `CHIEF_OLLAMA_URL`.
