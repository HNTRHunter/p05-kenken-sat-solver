"""Core data models for KenKen SAT & CSP solvers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

Cell = Tuple[int, int]
Grid = List[List[int]]


@dataclass(frozen=True)
class Cage:
    """Represents one KenKen cage with an arithmetic target and cell list."""

    id: str
    op: str  # Normalized: '=', '+', '-', 'x', '/'
    target: int
    cells: Tuple[Cell, ...]


@dataclass(frozen=True)
class Puzzle:
    """Validated KenKen puzzle definition."""

    size: int
    cages: Tuple[Cage, ...]
    name: str = ""
    description: str = ""
    expected_status: str = ""
    expected_uniqueness: str = ""
    source: str = ""

    def cell_to_cage_map(self) -> Dict[Cell, Cage]:
        """Map each grid coordinate (r, c) to its owning Cage."""
        mapping: Dict[Cell, Cage] = {}
        for cage in self.cages:
            for cell in cage.cells:
                mapping[cell] = cage
        return mapping


@dataclass
class TraceEvent:
    """Single reasoning step recorded for GUI replay and debugging."""

    step: int
    kind: str  # init | propagate | decide | conflict | backtrack | solution | unsat | timeout
    cell: Optional[Tuple[int, int]] = None
    value: Optional[int] = None
    var_name: Optional[str] = None
    depth: int = 0
    detail: str = ""
    grid: Optional[Grid] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to JSON-serializable dict."""
        return asdict(self)


@dataclass
class SolverStats:
    """Quantitative metrics collected during solving."""

    num_vars: int = 0
    base_vars: int = 0
    aux_vars: int = 0
    num_clauses: int = 0
    decisions: int = 0
    propagations: int = 0
    backtracks: int = 0
    time_ms: float = 0.0
    peak_ram_kb: float = 0.0
    encoding_used: str = ""
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert to JSON-serializable dict."""
        return asdict(self)


@dataclass
class SolveResult:
    """Unified solver output payload."""

    solver: str
    status: str  # SAT | UNSAT | TIMEOUT | OUT_OF_MEMORY | INVALID
    uniqueness: str = "N/A"  # UNIQUE | MULTIPLE | UNKNOWN | N/A
    grid: Optional[Grid] = None
    second_grid: Optional[Grid] = None
    verification: Optional[Dict[str, Any]] = None
    stats: SolverStats = field(default_factory=SolverStats)
    trace: List[TraceEvent] = field(default_factory=list)
    trace_truncated: bool = False
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert to JSON-serializable dict."""
        data = asdict(self)
        data["trace"] = [ev.to_dict() for ev in self.trace]
        data["stats"] = self.stats.to_dict()
        return data
