import os
import sys
import time
import numpy as np

os.environ["DRJIT_NO_LLVM_JIT"] = "1"

try:
    from utils.cuda_setup import ensure_cuda_dlls

    ensure_cuda_dlls()
except ImportError:
    pass

from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
from simulators.pyroomacoustics_simulator import PyRoomAcousticsSimulator
from simulators.gpurir_simulator import GpuRIRSimulator
from scene.room import Room
from precomputation.precomputer import Precomputer
from tracing.online_tracer import OnlineTracer
from core.types import Vector3


def get_adaptive_custom_params(room_size, absorption):
    max_dim = max(room_size)
    patch_size = np.clip(max_dim / 10.0, 0.5, 3.0)

    if absorption >= 0.2:
        energy_threshold = 0.005
    elif absorption >= 0.1:
        energy_threshold = 0.01
    else:
        energy_threshold = 0.05

    return patch_size, energy_threshold


def generate_random_trajectory(room_size, num_steps):
    positions = []
    for _ in range(num_steps):
        x = np.random.uniform(0.5, room_size[0] - 0.5)
        y = np.random.uniform(0.5, room_size[1] - 0.5)
        z = np.random.uniform(0.5, room_size[2] - 0.5)
        positions.append(Vector3(x, y, z))
    return positions


def get_adaptive_max_order(room_size):
    max_dim = max(room_size)
    if max_dim <= 5:
        return 15
    elif max_dim <= 15:
        return 25
    else:
        return 35


def main():
    rooms = [
        {"name": "Маленькая (5x5x3)", "size": (5.0, 5.0, 3.0), "absorption": 0.25},
        {"name": "Средняя (10x10x4)", "size": (10.0, 10.0, 4.0), "absorption": 0.2},
        {"name": "Большая (40x25x15)", "size": (40.0, 25.0, 15.0), "absorption": 0.05},
    ]

    rir_durations = [3.0, 5.0, 20.0]
    num_trajectories = 10
    sample_rate = 16000

    step_duration_fixed = 0.05

    all_results = []

    test_mic_array = MicrophoneArray.tetrahedron(
        center=np.array([5.0, 5.0, 2.0], dtype=np.float32),
        radius=0.05
    )
    print(f"   Микрофонов в массиве: {test_mic_array.num_mics}")
    print(f"   Длительность шага траектории: {step_duration_fixed} сек")

    for room_info in rooms:
        room_size = room_info["size"]
        absorption = room_info["absorption"]
        adaptive_max_order = get_adaptive_max_order(room_size)
        custom_patch_size, custom_energy_threshold = get_adaptive_custom_params(room_size, absorption)

        print(f"\n{'=' * 100}")
        print(f"КОМНАТА: {room_info['name']} | Поглощение: {absorption}")
        print(
            f"АДАПТИВНЫЕ ПАРАМЕТРЫ Custom: patch_size={custom_patch_size:.1f}м, energy_threshold={custom_energy_threshold}")
        print(f"{'=' * 100}")

        for rir_duration in rir_durations:
            print(f"\n  ДЛИТЕЛЬНОСТЬ RIR: {rir_duration} сек")

            num_steps = max(1, int(rir_duration / step_duration_fixed))
            print(f"    Количество шагов в траектории: {num_steps}")

            mic_pos = Vector3(room_size[0] / 2, room_size[1] / 2, room_size[2] / 2)
            room_config = RoomConfig(dimensions=room_size, absorption=absorption)
            mic_array = MicrophoneArray.tetrahedron(
                center=np.array([mic_pos.x, mic_pos.y, mic_pos.z], dtype=np.float32),
                radius=0.05
            )

            # 1. PyRoomAcoustics
            sim_pra = PyRoomAcousticsSimulator(room_config, mic_array)
            pra_times = []

            for _ in range(num_trajectories):
                positions = generate_random_trajectory(room_size, num_steps)
                positions_np = np.array([[p.x, p.y, p.z] for p in positions], dtype=np.float32)
                trajectory = SourceTrajectory(positions_np, sample_rate, step_duration_fixed)

                start = time.time()
                sim_pra.simulate(trajectory, max_order=adaptive_max_order)
                pra_times.append(time.time() - start)

            pra_total = np.sum(pra_times)

            # 2. GpuRIR
            sim_gpu = GpuRIRSimulator(room_config, mic_array)
            gpu_times = []

            for _ in range(num_trajectories):
                positions = generate_random_trajectory(room_size, num_steps)
                positions_np = np.array([[p.x, p.y, p.z] for p in positions], dtype=np.float32)
                trajectory = SourceTrajectory(positions_np, sample_rate, step_duration_fixed)

                start = time.time()
                sim_gpu.simulate(trajectory, max_order=adaptive_max_order, tmax=rir_duration, tdiff=0.3)
                gpu_times.append(time.time() - start)

            gpu_total = np.sum(gpu_times)

            # 3. Custom Ray Tracing
            room = Room(size_x=room_size[0], size_y=room_size[1], size_z=room_size[2],
                        patch_size=custom_patch_size, absorption=absorption)

            start_precompute = time.time()
            precomputer = Precomputer(room, mic_pos, energy_threshold=custom_energy_threshold)
            table = precomputer.precompute()
            precompute_time = time.time() - start_precompute

            tracer = OnlineTracer(room, table, mic_pos)
            custom_online_times = []

            for _ in range(num_trajectories):
                positions = generate_random_trajectory(room_size, num_steps)

                start = time.time()
                for pos in positions:
                    tracer.trace_for_position(pos)
                custom_online_times.append(time.time() - start)

            custom_total = np.sum(custom_online_times)
            custom_total_with_precompute = precompute_time + custom_total

            print(
                f"    PyRoom: {pra_total:.2f}с | GpuRIR: {gpu_total:.2f}с | Custom: {custom_total_with_precompute:.2f}с (предподсчёт: {precompute_time:.2f}с, онлайн: {custom_total:.2f}с)")

            all_results.append({
                "room": room_info["name"],
                "rir_duration": rir_duration,
                "num_steps": num_steps,
                "custom_patch": custom_patch_size,
                "custom_energy": custom_energy_threshold,
                "pra_total": pra_total,
                "gpu_total": gpu_total,
                "custom_precompute": precompute_time,
                "custom_online_total": custom_total,
                "custom_total": custom_total_with_precompute,
            })

    # Итоговая таблица
    print(f"\n{'=' * 100}")
    print("ИТОГОВАЯ ТАБЛИЦА СРАВНЕНИЯ")
    print(f"{'=' * 100}")
    print(
        f"{'Комната':<25} | {'RIR (с)':<6} | {'Шагов':<6} | {'PyRoom':<8} | {'GpuRIR':<8} | {'Custom (всего)':<14} | {'Ускорение'}")
    print("-" * 100)

    for r in all_results:
        worst_time = max(r["pra_total"], r["gpu_total"])
        speedup = worst_time / r["custom_total"] if r["custom_total"] > 0 else 0

        print(
            f"{r['room']:<25} | {r['rir_duration']:<6.1f} | {r['num_steps']:<6} | {r['pra_total']:<8.2f} | {r['gpu_total']:<8.2f} | {r['custom_total']:<14.2f} | {speedup:.1f}x")

if __name__ == "__main__":
    main()