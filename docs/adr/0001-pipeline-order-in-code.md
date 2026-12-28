# Pipeline order lives in code, not in the Director agent

A Director agent delegating to subagents is the obvious shape for this factory. We instead fix the order of steps, retries, parallel work and blocking in a LangGraph state machine and call each role as an agent at its step. The Director makes creative decisions (approve, reject, revise) but cannot skip or reorder steps. We gave up some flexibility so that unattended runs are predictable, can resume after a failure and are easy to show in the UI.
