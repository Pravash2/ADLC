# 0002: v2 fix sandbox (2026-12-10)

**Decision:** the Claude Agent SDK runs **inside** the Docker sandbox (design B). A proxy outside the box holds the model credentials.

**Why:** chosen by the project owner. The recommendation had been to keep our own loop on the host (smaller, already tested, no new dependency).

## How it fits together

- Only the **fix** stage uses the SDK. Triage and root cause keep our own loop on the host.
- The box sits on an internal Docker network (`adlc-sandbox`, no internet). The proxy is the only other thing on it.
- The box gets `ANTHROPIC_BASE_URL` pointing at the proxy and no key. The proxy adds the key, allows the model API only, logs each call and enforces the cost cap.
- One box per attempt: non-root (1000:1000), read-only root, `--cap-drop ALL`, `no-new-privileges`, CPU, memory and process limits. `HOME` is a tmpfs, because the SDK writes its session files there.
- The git token never enters the box. The host clones, and reads the diff afterwards.
- Allowed tools: Read, Edit, Grep, and Bash limited to the commands in the service catalog. The box, not the tool list, is the security boundary.

## What this changes

- New dependency `claude-agent-sdk`, in the sandbox image only. For Python it brings its own Claude Code binary, so no separate Node install for the SDK.
- Step 7.5 (the proxy) is now required.
- Step 7.6: file reading and editing come from the SDK. We still write the test and lint commands.
- Our `MockLLM` cannot drive the SDK. Tests need a fake model endpoint behind the proxy.
- The fix stage works with Claude only.

## Still open

- Credentials: Anthropic API key or Amazon Bedrock. Through a gateway, Bedrock needs `CLAUDE_CODE_USE_BEDROCK=1`, `CLAUDE_CODE_SKIP_BEDROCK_AUTH=1` and `ANTHROPIC_BEDROCK_BASE_URL`, and the proxy signs the requests (likely a new dependency, ask first).
- Check the SDK's cost and tool options against the installed version. The proxy enforces the cost cap either way.

Docs: [hosting](https://code.claude.com/docs/en/agent-sdk/hosting), [secure deployment](https://code.claude.com/docs/en/agent-sdk/secure-deployment), [gateway setup](https://code.claude.com/docs/en/llm-gateway-connect).
