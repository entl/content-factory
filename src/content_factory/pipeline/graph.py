"""The LangGraph state machine: one thread per idea, its position the state.

Every node is one step (SFX and animation share one), and the edge after it goes
to the node the new position names. Invoked with `interrupt_after="*"`, the
graph runs one node and saves where it stands.
"""

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from content_factory.pipeline import rules
from content_factory.pipeline.desk import Desk
from content_factory.pipeline.executor import StepExecutor
from content_factory.pipeline.position import Node, Position
from content_factory.storage.records import Step

Advance = Callable[[Position], Position]


class PipelineState(TypedDict):
    """`Position.to_state`."""

    idea_id: int
    next: str
    episode: int
    episodes: int
    rounds: dict[str, int]
    script_rounds: int
    retakes: int
    fix_rounds: int
    take: int
    redo: list[str]
    feedback: str
    rebuy: list[str]
    send_again: bool
    asking: dict[str, Any] | None


Graph = CompiledStateGraph[PipelineState, None, PipelineState, PipelineState]


def nodes(executor: StepExecutor, desk: Desk) -> Mapping[Node, Advance]:
    def single(step: Step) -> Advance:
        def advance(position: Position) -> Position:
            run = executor.execute(step, position)
            if run is None:  # it waits for the plan
                return position
            return rules.after_step(position, step, run)

        return advance

    def media(position: Position) -> Position:
        # Both at once, and both finish, whatever becomes of the other.
        with ThreadPoolExecutor(max_workers=len(position.redo)) as pool:
            running = {
                piece: pool.submit(executor.execute, piece.value, position)
                for piece in position.redo
            }
        return rules.after_media(
            position, {piece: future.result() for piece, future in running.items()}
        )

    return {
        Node.SAFETY_CHECK: single("safety_check"),
        Node.VISION: single("vision"),
        Node.SCRIPT: single("script"),
        Node.VOICE: single("voice"),
        Node.MEDIA: media,
        Node.POST_PRODUCTION: single("post_production"),
        Node.FINAL_REVIEW: single("final_review"),
        Node.PUBLISHING: single("publishing"),
        Node.ASK: desk.ask,
        Node.ANSWER: desk.act,
    }


def build(advances: Mapping[Node, Advance], saver: BaseCheckpointSaver[str]) -> Graph:
    graph = StateGraph(PipelineState)
    targets = [*(str(node) for node in advances), END]

    def route(state: PipelineState) -> str:
        return END if state["next"] == Node.END else state["next"]

    for node, advance in advances.items():
        graph.add_node(str(node), partial(_run, advance))
        graph.add_conditional_edges(str(node), route, targets)
    graph.add_conditional_edges(START, route, targets)
    return graph.compile(checkpointer=saver)


def _run(advance: Advance, state: PipelineState) -> dict[str, Any]:
    return advance(Position.from_state(state)).to_state()
