"""ism_custom — синтез RIR: предподсчёт ray-tracing + ускоренный онлайн ISM
(гомотетия/тангенс, floor+gather), backend numpy/cupy."""
from .config import TracingConfig, adaptive_params, adaptive_patch_size, adaptive_energy_threshold, METHOD_NAME, SPEED_OF_SOUND
from .geometry import RoomGeometry
from .table import PathTable
from .precompute import build_room, build_table, apply_perwall
from .online import Tracer, FastISM, Hit, build_rir_from_hits
from .simulator import ISMSimulator

__all__ = ["TracingConfig", "adaptive_params", "adaptive_patch_size", "adaptive_energy_threshold",
           "METHOD_NAME", "SPEED_OF_SOUND", "RoomGeometry", "PathTable",
           "build_room", "build_table", "apply_perwall",
           "Tracer", "FastISM", "Hit", "build_rir_from_hits", "ISMSimulator"]