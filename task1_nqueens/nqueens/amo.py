from __future__ import annotations

from abc import ABC, abstractmethod
from itertools import combinations
from typing import Dict, List, Sequence, Tuple

Clause = List[int]


class AtMostOneEncoder(ABC):
    name = "abstract"

    @abstractmethod
    def encode(self, literals: Sequence[int], next_var: int) -> Tuple[List[Clause], int]:
        """Return (clauses, next_free_var)."""

    @abstractmethod
    def clause_count(self, k: int) -> int:
        """Number of clauses produced for k literals (used to verify the encoder)."""

    @abstractmethod
    def aux_var_count(self, k: int) -> int:
        """Number of auxiliary variables created for k literals."""


class PairwiseAMO(AtMostOneEncoder):
    name = "pairwise"

    def encode(self, literals, next_var):
        clauses = [[-a, -b] for a, b in combinations(literals, 2)]
        return clauses, next_var

    def clause_count(self, k):
        return k * (k - 1) // 2

    def aux_var_count(self, k):
        return 0


class SequentialCounterAMO(AtMostOneEncoder):

    name = "sequential"

    def encode(self, literals, next_var):
        k = len(literals)
        if k < 2:
            return [], next_var                  
        s = list(range(next_var, next_var + k - 1)) 
        clauses: List[Clause] = [[-literals[0], s[0]]]
        for i in range(1, k - 1):
            clauses.append([-literals[i], s[i]])       
            clauses.append([-s[i - 1], s[i]])          
            clauses.append([-literals[i], -s[i - 1]])   
        clauses.append([-literals[k - 1], -s[k - 2]])
        return clauses, next_var + k - 1

    def clause_count(self, k):
        return 3 * k - 4 if k >= 2 else 0

    def aux_var_count(self, k):
        return k - 1 if k >= 2 else 0


# Registry used by the factory / CLI to look encodings up by name.
AMO_ENCODERS: Dict[str, type] = {
    cls.name: cls for cls in (PairwiseAMO, SequentialCounterAMO)
}
