"""Curses-based TUI dashboard for SENTINEL-OS.

Provides a local-first terminal UI for monitoring agents, run logs,
and governance decisions. Built on the standard-library ``curses`` module
so it works on Python 3.8 without external dependencies.

Layout (fixed-width split panes):

    +---------------------------------------------------------------+
    |  SENTINEL-OS  v0.1.0a0   [ Local-first | Human-governed ]    |
    +----------+----------------------+-----------------------------+
    |  Agents  |   Run Log (events)   |   Governance (decisions)    |
    |          |                      |                             |
    |  • a-1   |  run_started         |  file_write -> pending      |
    |  • a-2   |  assistant_response  |  network_request -> denied  |
    |          |  tool_call           |                             |
    |          |  tool_result         |                             |
    +----------+----------------------+-----------------------------+
    |  q:quit  ↑↓:select  a:approve  d:deny  r:refresh             |
    +---------------------------------------------------------------+

Keys:
    q       Quit the dashboard
    ↑/↓     Select an agent in the agents pane
    Enter   View the selected agent's run log in the center pane
    a       Approve the highlighted governance decision
    d       Deny the highlighted governance decision
    r       Refresh all panes from the live store

The dashboard reads live state from ``sentinel_core`` (Config, LocalStore,
GovernanceLayer) and renders read-only views. Approval/denial writes
durable decision records via the governance layer.
"""

from __future__ import annotations

import curses
import textwrap
from typing import Any, Dict, List, Optional

from .config import AgentConfig, Config
from .governance import Decision, GovernanceLayer
from .store import LocalStore


# ---------------------------------------------------------------------------
# Palette / color pairs
# ---------------------------------------------------------------------------

COLOR_TITLE = 1
COLOR_PANE_HEADER = 2
COLOR_SELECTED = 3
COLOR_APPROVED = 4
COLOR_DENIED = 5
COLOR_PENDING = 6
COLOR_DIM = 7
COLOR_ERROR = 8


def _init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(COLOR_TITLE, curses.COLOR_CYAN, -1)
    curses.init_pair(COLOR_PANE_HEADER, curses.COLOR_YELLOW, -1)
    curses.init_pair(COLOR_SELECTED, curses.COLOR_BLACK, curses.COLOR_CYAN)
    curses.init_pair(COLOR_APPROVED, curses.COLOR_GREEN, -1)
    curses.init_pair(COLOR_DENIED, curses.COLOR_RED, -1)
    curses.init_pair(COLOR_PENDING, curses.COLOR_MAGENTA, -1)
    curses.init_pair(COLOR_DIM, curses.COLOR_WHITE, -1)
    curses.init_pair(COLOR_DIM, curses.COLOR_BLACK, -1)  # placeholder
    curses.init_pair(COLOR_ERROR, curses.COLOR_RED, -1)


# ---------------------------------------------------------------------------
# Data access helpers
# ---------------------------------------------------------------------------


def _load_agents(config: Config) -> List[AgentConfig]:
    return list(config.agents.values())


def _load_recent_events(store: LocalStore, agent_name: str, limit: int = 30) -> List[Dict[str, Any]]:
    runs = store.list_runs()
    events: List[Dict[str, Any]] = []
    for run_id in runs:
        for ev in store.read_run_events(run_id):
            if ev.get("agent") == agent_name or ev.get("type") in (
                "run_started",
                "run_ended",
            ):
                events.append(ev)
    events.sort(key=lambda e: e.get("timestamp", ""))
    return events[-limit:]


def _load_decisions(governance: GovernanceLayer, agent_name: Optional[str] = None) -> List[Dict[str, Any]]:
    return governance.list_decisions(agent_name=agent_name)


# ---------------------------------------------------------------------------
# Pane base class
# ---------------------------------------------------------------------------


class Pane:
    """A single curses sub-window with a header and scrollable content."""

    def __init__(self, win: "curses._CursesWindow", title: str):
        self.win = win
        self.title = title
        self.scroll = 0
        self.height = 0
        self.width = 0

    def resize(self, height: int, width: int) -> None:
        self.height = height
        self.width = width

    def header(self) -> str:
        return self.title

    def draw(self) -> None:
        raise NotImplementedError

    def clamp_scroll(self, content_lines: int) -> None:
        max_scroll = max(0, content_lines - (self.height - 2))
        self.scroll = max(0, min(self.scroll, max_scroll))


# ---------------------------------------------------------------------------
# Agents pane
# ---------------------------------------------------------------------------


class AgentsPane(Pane):
    """Lists configured agents; highlights the selected one."""

    def __init__(self, win, title: str = "Agents"):
        super().__init__(win, title)
        self.agents: List[AgentConfig] = []
        self.selected = 0

    def set_agents(self, agents: List[AgentConfig]) -> None:
        self.agents = agents
        if self.selected >= len(self.agents):
            self.selected = max(0, len(self.agents) - 1)

    def selected_agent(self) -> Optional[AgentConfig]:
        if not self.agents:
            return None
        return self.agents[self.selected]

    def draw(self) -> None:
        self.win.erase()
        self.win.box()
        self.win.addstr(0, 2, self.title, curses.color_pair(COLOR_PANE_HEADER) | curses.A_BOLD)

        inner_height = self.height - 2
        inner_width = self.width - 4
        self.clamp_scroll(len(self.agents))

        for i, agent in enumerate(self.agents):
            if i < self.scroll or i >= self.scroll + inner_height:
                continue
            row = i - self.scroll
            y = 1 + row
            name = agent.name
            model = agent.model
            mem = "on" if agent.memory_enabled else "off"
            line = f"  {name:<{max(0, inner_width - 20)}} model={model} mem={mem}"
            if i == self.selected:
                self.win.addstr(y, 2, line[:inner_width], curses.color_pair(COLOR_SELECTED) | curses.A_BOLD)
            else:
                self.win.addstr(y, 2, line[:inner_width])

        if not self.agents:
            self.win.addstr(1, 2, "(no agents)", curses.color_pair(COLOR_DIM))
        self.win.noutrefresh()


# ---------------------------------------------------------------------------
# Run log pane
# ---------------------------------------------------------------------------


class RunLogPane(Pane):
    """Shows the most recent events for the selected agent."""

    def __init__(self, win, title: str = "Run Log"):
        super().__init__(win, title)
        self.events: List[Dict[str, Any]] = []
        self.agent_name: Optional[str] = None

    def set_events(self, agent_name: Optional[str], store: LocalStore) -> None:
        self.agent_name = agent_name
        if agent_name is None:
            self.events = []
        else:
            self.events = _load_recent_events(store, agent_name)

    def draw(self) -> None:
        self.win.erase()
        self.win.box()
        subtitle = self.agent_name or "(no agent selected)"
        self.win.addstr(0, 2, f"{self.title} — {subtitle}", curses.color_pair(COLOR_PANE_HEADER) | curses.A_BOLD)

        inner_height = self.height - 2
        inner_width = self.width - 4
        self.clamp_scroll(len(self.events))

        for i, ev in enumerate(self.events):
            if i < self.scroll or i >= self.scroll + inner_height:
                continue
            row = i - self.scroll
            y = 1 + row
            ev_type = ev.get("type", "?")
            ts = ev.get("timestamp", "")[:16]
            payload = ev.get("payload", {})
            if isinstance(payload, dict):
                payload_str = str(payload)[: inner_width - 30]
            else:
                payload_str = str(payload)[: inner_width - 30]
            line = f"[{ts}] {ev_type:<18} {payload_str}"
            self.win.addstr(y, 2, line[:inner_width])

        if not self.events:
            self.win.addstr(1, 2, "(no events)", curses.color_pair(COLOR_DIM))
        self.win.noutrefresh()


# ---------------------------------------------------------------------------
# Governance pane
# ---------------------------------------------------------------------------


class GovernancePane(Pane):
    """Lists governance decisions; highlights pending ones for action."""

    def __init__(self, win, title: str = "Governance"):
        super().__init__(win, title)
        self.decisions: List[Dict[str, Any]] = []
        self.selected = 0

    def set_decisions(self, decisions: List[Dict[str, Any]]) -> None:
        self.decisions = decisions
        # Put pending decisions first
        self.decisions.sort(key=lambda d: d.get("decision") != "pending")
        if self.selected >= len(self.decisions):
            self.selected = max(0, len(self.decisions) - 1)

    def selected_decision(self) -> Optional[Dict[str, Any]]:
        if not self.decisions:
            return None
        return self.decisions[self.selected]

    def draw(self) -> None:
        self.win.erase()
        self.win.box()
        self.win.addstr(0, 2, self.title, curses.color_pair(COLOR_PANE_HEADER) | curses.A_BOLD)

        inner_height = self.height - 2
        inner_width = self.width - 4
        self.clamp_scroll(len(self.decisions))

        for i, d in enumerate(self.decisions):
            if i < self.scroll or i >= self.scroll + inner_height:
                continue
            row = i - self.scroll
            y = 1 + row
            decision = d.get("decision", "?")
            agent = d.get("agent_name", "?")
            action = d.get("action_type", "?")
            target = d.get("target", "")
            ts = d.get("timestamp", "")[:16]

            if decision == "approved":
                attr = curses.color_pair(COLOR_APPROVED)
            elif decision == "denied":
                attr = curses.color_pair(COLOR_DENIED)
            else:
                attr = curses.color_pair(COLOR_PENDING)

            line = f"{ts} {agent} {action:<16} {decision:<10} {target[:20]}"
            if i == self.selected:
                self.win.addstr(y, 2, line[:inner_width], attr | curses.A_BOLD)
            else:
                self.win.addstr(y, 2, line[:inner_width], attr)

        if not self.decisions:
            self.win.addstr(1, 2, "(no decisions)", curses.color_pair(COLOR_DIM))
        self.win.noutrefresh()


# ---------------------------------------------------------------------------
# Dashboard controller
# ---------------------------------------------------------------------------


class Dashboard:
    """Main TUI dashboard controller."""

    def __init__(self, stdscr: "curses._CursesWindow"):
        self.stdscr = stdscr
        self.config: Optional[Config] = None
        self.store: Optional[LocalStore] = None
        self.governance: Optional[GovernanceLayer] = None

        self.agents_pane: Optional[AgentsPane] = None
        self.runlog_pane: Optional[RunLogPane] = None
        self.gov_pane: Optional[GovernancePane] = None

        self.running = True
        self.status_msg = ""
        self.status_attr = 0

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def _init_runtime(self) -> None:
        self.config = Config()
        self.store = LocalStore(self.config.store_dir)
        self.governance = GovernanceLayer(self.config.governance, self.store)

    def _layout(self, height: int, width: int) -> None:
        # Header: 1 row, footer: 1 row, panes share the rest
        header_h = 1
        footer_h = 1
        pane_h = height - header_h - footer_h - 1  # -1 for borders between

        col_w = width // 3

        # Agents pane (left)
        self.agents_pane = AgentsPane(curses.newwin(pane_h, col_w, header_h + 1, 0), "Agents")
        self.agents_pane.resize(pane_h, col_w)

        # Run log pane (center)
        self.runlog_pane = RunLogPane(curses.newwin(pane_h, col_w, header_h + 1, col_w), "Run Log")
        self.runlog_pane.resize(pane_h, col_w)

        # Governance pane (right)
        gov_w = width - 2 * col_w
        self.gov_pane = GovernancePane(curses.newwin(pane_h, gov_w, header_h + 1, 2 * col_w), "Governance")
        self.gov_pane.resize(pane_h, gov_w)

    def _refresh_data(self) -> None:
        if not self.config or not self.store or not self.governance:
            return
        agents = _load_agents(self.config)
        if self.agents_pane:
            self.agents_pane.set_agents(agents)
        selected = self.agents_pane.selected_agent() if self.agents_pane else None
        if self.runlog_pane:
            self.runlog_pane.set_events(selected.name if selected else None, self.store)
        decisions = _load_decisions(self.governance)
        if self.gov_pane:
            self.gov_pane.set_decisions(decisions)

    def _draw_header(self, height: int, width: int) -> None:
        self.stdscr.addstr(0, 2, "SENTINEL-OS", curses.color_pair(COLOR_TITLE) | curses.A_BOLD)
        self.stdscr.addstr(0, 20, "v0.1.0a0", curses.color_pair(COLOR_DIM))
        self.stdscr.addstr(0, 30, "Local-first  |  Human-governed", curses.color_pair(COLOR_DIM))
        # Status message on the right of header
        if self.status_msg:
            self.stdscr.addstr(0, width - len(self.status_msg) - 2, self.status_msg, self.status_attr)

    def _draw_footer(self, height: int, width: int) -> None:
        help_text = "q:quit  ↑↓:select  Enter:view log  a:approve  d:deny  r:refresh"
        self.stdscr.addstr(height - 1, 2, help_text[: width - 4], curses.color_pair(COLOR_DIM))

    def _draw_all(self) -> None:
        height, width = self.stdscr.getmaxyx()
        self.stdscr.erase()
        self._draw_header(height, width)
        self._layout(height, width)
        self._refresh_data()
        if self.agents_pane:
            self.agents_pane.draw()
        if self.runlog_pane:
            self.runlog_pane.draw()
        if self.gov_pane:
            self.gov_pane.draw()
        self._draw_footer(height, width)
        self.stdscr.noutrefresh()
        curses.doupdate()

    # ------------------------------------------------------------------
    # Input handling
    # ------------------------------------------------------------------
    def _set_status(self, msg: str, attr: int = 0) -> None:
        self.status_msg = msg
        self.status_attr = attr

    def _handle_key(self, key: int) -> None:
        if key in (ord("q"), ord("Q")):
            self.running = False
            return

        if key in (curses.KEY_UP, ord("k"), ord("K")):
            if self.agents_pane and self.agents_pane.agents:
                self.agents_pane.selected = max(0, self.agents_pane.selected - 1)
            return

        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            if self.agents_pane and self.agents_pane.agents:
                self.agents_pane.selected = min(len(self.agents_pane.agents) - 1, self.agents_pane.selected + 1)
            return

        if key in (curses.KEY_ENTER, 10, 13):
            # Refresh run log for selected agent
            self._refresh_data()
            self._set_status("Refreshed run log", curses.color_pair(COLOR_DIM))
            return

        if key == ord("r"):
            self._refresh_data()
            self._set_status("Refreshed all panes", curses.color_pair(COLOR_DIM))
            return

        if key in (ord("a"), ord("A")):
            self._decide(Decision.APPROVED)
            return

        if key in (ord("d"), ord("D")):
            self._decide(Decision.DENIED)
            return

    def _decide(self, decision: Decision) -> None:
        if not self.gov_pane or not self.governance or not self.store:
            return
        dec = self.gov_pane.selected_decision()
        if dec is None:
            self._set_status("No decision selected", curses.color_pair(COLOR_ERROR))
            return

        agent_name = dec.get("agent_name", "")
        action_type = dec.get("action_type", "")
        target = dec.get("target", "")

        from sentinel_core.governance import ActionRequest, DecisionRecord

        req = ActionRequest(action_type=action_type, target=target, agent_name=agent_name)
        record = DecisionRecord(
            request=req,
            decision=decision,
            approved_by="human",
            reason=f"{decision.value} via TUI dashboard",
        )
        self.governance.record_decision(record)
        self._refresh_data()
        self._set_status(f"Decision {decision.value} recorded", curses.color_pair(COLOR_APPROVED))

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self) -> None:
        self._init_runtime()
        curses.curs_set(0)
        self.stdscr.keypad(True)
        self.stdscr.nodelay(False)
        _init_colors()

        while self.running:
            self._draw_all()
            try:
                key = self.stdscr.getch()
            except KeyboardInterrupt:
                break
            if key != -1:
                self._handle_key(key)


def main(stdscr: "curses._CursesWindow") -> None:
    Dashboard(stdscr).run()


def run_dashboard() -> None:
    """Entry point for the TUI dashboard (wraps curses)."""
    curses.wrapper(main)
