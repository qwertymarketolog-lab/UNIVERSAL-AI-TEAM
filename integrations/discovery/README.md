# Read-only Discovery (M2)

`ReadOnlyDiscoveryAdapter` inventories a conservative allowlist of AI CLI executables in `PATH`, probes a small set of known **loopback-only** model-runtime HTTP endpoints, and extracts configured provider base URLs from allowlisted JSON configuration files.

## Safety contract

- No install, update, launch, stop, process signaling, config writes, authentication, or model inference.
- No remote endpoint is contacted. Only fixed loopback URLs are probed, with bounded GET requests and no credentials.
- Config parsing is limited to known JSON files. YAML/JSONC are skipped rather than parsed unsafely.
- Only provider name and sanitized base URL are retained. API keys, tokens, query strings, fragments and URL userinfo are discarded.
- Detection does not imply health, model availability, or successful inference. Unknown remains unknown.
- This is a local adapter: it must be run on the host whose applications are being inventoried. A GitHub/ChatGPT run cannot inspect another machine's PATH or home directory.

## Supported initial inventory

Executables: OpenCode, Hermes CLI, Ollama CLI, LM Studio CLI, llama.cpp server, vLLM, LocalAI, Aider, Claude Code, Codex CLI and Continue CLI.

Loopback probes: Ollama, LM Studio, vLLM, llama.cpp, LocalAI and Jan default ports.

JSON config sources: OpenCode user config and Continue config. LiteLLM YAML is intentionally skipped pending a safe YAML parser and schema-specific extraction.

## Use

Register the adapter explicitly with `AdapterLoader`, then call `registry.discover("adapter.read-only-discovery")` on the target host. Discovery only records what the adapter can observe; it never invokes lifecycle methods.
