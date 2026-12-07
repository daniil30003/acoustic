import time
import numpy as np

from scene.room import Room
from precomputation.precomputer import Precomputer
from tracing.online_tracer import OnlineTracer
from core.types import Vector3

from ism_custom import ISMTracer, adaptive_params
from ism_custom.adapter import RoomAdapter, FlatPathTable


def compare(dims=(40.0, 25.0, 15.0), absorption=0.05,
            patch=None, thr=None, n_pos=20, fs=16000, dur=5.0):
    ps, th = adaptive_params(dims, absorption)
    patch = patch or ps
    thr = thr or th

    room = Room(size_x=dims[0], size_y=dims[1], size_z=dims[2],
                patch_size=patch, absorption=absorption)
    mic = Vector3(dims[0] / 2, dims[1] / 2, dims[2] / 2)

    t0 = time.perf_counter()
    table = Precomputer(room, mic, energy_threshold=thr).precompute()
    t_pre = time.perf_counter() - t0

    ad = RoomAdapter(room)
    ft = FlatPathTable(table, ad.P)
    new = ISMTracer(ad, ft, mic)

    print("Комната %.1fx%.1fx%.1f, патч %.2f, порог %.4g" % (*dims, patch, thr))
    print("Предподсчёт: %.3f с" % t_pre)
    print("Новый трейсер:", new.info())

    rng = np.random.default_rng(0)
    pos = rng.uniform([0.5, 0.5, 0.5],
                      [dims[0] - 0.5, dims[1] - 0.5, dims[2] - 0.5],
                      size=(n_pos, 3))

    old = OnlineTracer(room, table, mic)
    t0 = time.perf_counter()
    old_hits = [old.trace_for_position(Vector3(*p)) for p in pos]
    t_old = time.perf_counter() - t0

    t0 = time.perf_counter()
    new_hits = new.trace_batch(pos)
    t_new_obj = time.perf_counter() - t0

    t0 = time.perf_counter()
    rirs = new.compute_rir_batch(pos, fs, dur)
    t_new_rir = time.perf_counter() - t0

    print("\nПопадания (первые 5 позиций):")
    ratios = []
    for k in range(min(5, n_pos)):
        o, n = old_hits[k], new_hits[k]
        print("  #%d  old=%d  new=%d" % (k, len(o), len(n)))
        ot = np.sort(np.array([h.time for h in o]))
        nt = np.sort(np.array([h.time for h in n]))
        m = min(ot.size, nt.size)
        if m:
            dt = np.abs(ot[:m] - nt[:m])
            print("      медианная |dt| = %.3e с, max = %.3e с" % (np.median(dt), dt.max()))
        oe = np.array(sorted(h.energy for h in o))
        ne = np.array(sorted(h.energy for h in n))
        if m:
            r = ne[:m] / np.maximum(oe[:m], 1e-30)
            ratios.append(np.median(r))
    if ratios:
        r = float(np.median(ratios))
        print("\nМедианное отношение энергий new/old = %.4f" % r)
        if abs(r - 1.0) > 0.05:
            print("  Похоже на двойной учёт поглощения первого патча.")
            print("  Попробуй ISMTracer(..., first_bounce_absorption=False)")

    print("\nВремя на %d позиций:" % n_pos)
    print("  старый OnlineTracer        : %.4f с" % t_old)
    print("  новый, список объектов     : %.4f с  (%.1fx)" % (t_new_obj, t_old / max(t_new_obj, 1e-9)))
    print("  новый, сразу RIR           : %.4f с  (%.1fx)" % (t_new_rir, t_old / max(t_new_rir, 1e-9)))
    print("\nRIR: форма %s, ненулевых отсчётов %d" % (rirs.shape, int(np.count_nonzero(rirs))))
    return new, rirs


if __name__ == "__main__":
    for dims, a in [((5.0, 5.0, 3.0), 0.25),
                    ((10.0, 10.0, 4.0), 0.20),
                    ((40.0, 25.0, 15.0), 0.05)]:
        print("=" * 78)
        compare(dims=dims, absorption=a)