"""Параметры метода ism_custom и правило адаптивности."""
from dataclasses import dataclass
from typing import Optional, Tuple
import numpy as np

METHOD_NAME = "ism_custom"
SPEED_OF_SOUND = 343.0


@dataclass
class TracingConfig:
    backend: str = "numpy"            # 'numpy' | 'cupy'
    chunk_positions: int = 256        # позиций за батч (память vs скорость)
    include_direct: bool = True       # прямой путь (порядок 0)
    first_bounce_absorption: bool = False  # предподсчёт уже включает (1-alpha) первого патча
    spherical_spreading: bool = True   # физическое 1/r по амплитуде (1/r² по энергии)
    key_order: Optional[str] = None   # 'ab'|'ba'|None=авто
    grid_mode: str = "fast"           # 'fast'|'exact' (exact только для сверки)


def adaptive_patch_size(dims) -> float:
    return float(np.clip(max(dims) / 10.0, 0.5, 3.0))


def adaptive_energy_threshold(absorption: float) -> float:
    if absorption >= 0.2: return 0.005
    if absorption >= 0.1: return 0.01
    return 0.05


def adaptive_params(dims, absorption) -> Tuple[float, float]:
    return adaptive_patch_size(dims), adaptive_energy_threshold(absorption)