# Roles run through Claude Code, not deepagents

The project was first planned on LangChain's deepagents, which needs a pay-per-use Claude API key. Every role instead runs the real Claude Code program (`claude -p`) under the owner's own Claude plan, called from the LangGraph pipeline. This avoids a second bill and suits animation coding, but all roles share one plan limit, so the pipeline must be able to pause and resume when it is reached.

## Considered Options

- **deepagents with an API key**: rejected because of the extra cost.
- **deepagents through a proxy that exposes the plan login as an API**: rejected because Anthropic does not support that use of plan logins and has blocked it before.
- **deepagents on a cheap model, launching Claude Code as a tool**: workable, but still needs an API key.

## Consequences

The factory is for the owner's personal use. Offering it to other people would require API key authentication.
