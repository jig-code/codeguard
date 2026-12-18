# Telemetry

codeguard sends a trace of each run, and there are two alternative ways to say where it
goes. Use one: `LOGFIRE_TOKEN` for Logfire, or OpenTelemetry variables for any backend.

**Logfire.** Set `LOGFIRE_TOKEN` to a Logfire write token. The token picks the Logfire
region, so no endpoint is needed; `LOGFIRE_BASE_URL` picks another region or instance. In
CI, pass the token as the action's `logfire-token` input.

**OpenTelemetry.** Set the standard OpenTelemetry variables, such as
`OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_HEADERS`, and codeguard sends to
that endpoint. This works with any backend, Logfire included: give Logfire's endpoint and
an `Authorization` header holding the token.

- **Inherited `OTEL_*` variables:** codeguard runs as a child of the agent, so it inherits
  the agent's environment. When the agent's `OTEL_*` variables are set (Claude Code sets
  them when its own telemetry is on), codeguard's trace goes to the agent's destination.
- **`CODEGUARD_OTEL_*` variables:** set any of them and codeguard drops every inherited
  `OTEL_*` variable in its own process, then reads each `CODEGUARD_OTEL_<NAME>` as
  `OTEL_<NAME>`. The agent's environment is unchanged, so codeguard's traces can go to a
  different destination from the agent's, such as another Logfire account or a backend
  that isn't Logfire. Any standard OpenTelemetry variable works, such as `ENDPOINT`,
  `HEADERS`, `PROTOCOL`, the per-signal endpoints, `TRACES_EXPORTER`, `METRICS_EXPORTER`,
  `LOGS_EXPORTER`, `RESOURCE_ATTRIBUTES` and `SERVICE_NAME`. Set
  `CODEGUARD_OTEL_TRACES_EXPORTER=none`, and likewise for metrics and logs, to turn
  codeguard's OpenTelemetry export off while the agent's stays on.

Set these where the agent runs: your shell profile, or `env` in `~/.claude/settings.json`.
codeguard sends nothing only when neither `LOGFIRE_TOKEN` nor an OpenTelemetry endpoint
is set in its environment.

For example, Claude Code sends to one Logfire account and codeguard to another in the
same region:

```
# the agent
OTEL_EXPORTER_OTLP_ENDPOINT=https://logfire-us.pydantic.dev
OTEL_EXPORTER_OTLP_HEADERS=Authorization=<token A>

# codeguard
CODEGUARD_OTEL_EXPORTER_OTLP_ENDPOINT=https://logfire-api.pydantic.dev
CODEGUARD_OTEL_EXPORTER_OTLP_HEADERS=Authorization=<token B>
```

When it's on, each trace holds the repository's name and, for every judge call, the
rule, the file's path, the model, the call's tokens and cost, and the paths the judge
read and the patterns it searched for. A rule judged with Gemini or on Bedrock also sends
its content: the prompt, which holds the rule's text and the changed code, what the
judge's tools returned, including the contents of the files it read, and its verdict.
Calls through the `claude` and `codex` CLIs send no content.

`codeguard eval` records each rule's run as an experiment named `<rule> on <model>`, so
runs of the same rule compare.

What each span records is in the code: [`cli/main.py`](../src/codeguard/cli/main.py) and each
provider's judge under [`src/codeguard/`](../src/codeguard/).
