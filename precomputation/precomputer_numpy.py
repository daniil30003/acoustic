"""Векторизованный предподсчёт (numpy): все лучи от микрофона одновременно.
Повторяет скалярный Precomputer теми же операциями на луч (цель — побитово)."""
import numpy as np
from precomputation.hash_map import PairHashMap


def precompute_numpy(room, mic_position, energy_threshold=0.01):
    mic = np.asarray(mic_position.to_numpy() if hasattr(mic_position, "to_numpy")
                     else mic_position, dtype=float)
    P = room.get_total_patches()
    centers = np.array([p.center.to_numpy() for p in room.patches], dtype=float)
    normals = np.array([p.normal.to_numpy() for p in room.patches], dtype=float)
    absarr = np.array([p.absorption for p in room.patches], dtype=float)
    dims = np.array([room.size_x, room.size_y, room.size_z], dtype=float)
    ps = float(room.patch_size)
    walls = room.walls
    W = len(walls)
    fa = np.array([w.fixed_axis for w in walls])
    fv = np.array([w.fixed_value for w in walls], dtype=float)
    sg = np.array([w.normal.to_numpy()[w.fixed_axis] for w in walls], dtype=float)
    l0 = np.array([w.live_axes[0] for w in walls])
    l1 = np.array([w.live_axes[1] for w in walls])
    na = np.array([w.n_a for w in walls]); nb = np.array([w.n_b for w in walls])
    st = np.array([w.start_patch_id for w in walls])
    mn = np.array([w.min_coords for w in walls], dtype=float)
    mx = np.array([w.max_coords for w in walls], dtype=float)

    def intersect(O, D):
        M = O.shape[0]
        best_t = np.full(M, np.inf); best_w = np.full(M, -1, dtype=int)
        with np.errstate(divide="ignore", invalid="ignore"):
            for w in range(W):
                denom = sg[w] * D[:, fa[w]]
                t = (fv[w] - O[:, fa[w]]) / D[:, fa[w]]
                hp = O + t[:, None] * D
                a = hp[:, l0[w]]; b = hp[:, l1[w]]
                valid = (denom < 0) & (np.abs(denom) >= 1e-6) & (t >= 0.01)
                valid &= (a >= mn[w, 0]) & (a <= mx[w, 0]) & (b >= mn[w, 1]) & (b <= mx[w, 1])
                upd = valid & (t < best_t)
                best_t[upd] = t[upd]; best_w[upd] = w
        hp = O + best_t[:, None] * D
        eps = 0.01
        for ax in range(3):
            x = hp[:, ax]
            near0 = np.abs(x) < eps
            nearL = np.abs(x - dims[ax]) < eps
            x[near0] = eps
            x[nearL & ~near0] = dims[ax] - eps
        return best_w, best_t, hp

    def patch_id(hp, w):
        ar = np.arange(hp.shape[0])
        a = hp[ar, l0[w]]; b = hp[ar, l1[w]]
        ai = ((a - mn[w, 0]) / ps).astype(int)
        bi = ((b - mn[w, 1]) / ps).astype(int)
        ai = np.clip(ai, 0, na[w] - 1); bi = np.clip(bi, 0, nb[w] - 1)
        return st[w] + ai * nb[w] + bi

    d = centers - mic
    dist = np.sqrt(d[:, 0] ** 2 + d[:, 1] ** 2 + d[:, 2] ** 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        dirn = d / dist[:, None]
    cur = np.arange(P)
    pos = centers.copy()
    direction = dirn
    acc = dist.copy()
    energy = 1.0 * (1.0 - absarr)
    alive = (dist >= 0.05) & (energy > energy_threshold)
    table = PairHashMap()
    while alive.any():
        idx = np.where(alive)[0]
        n = normals[cur[idx]]; dr = direction[idx]
        dp = dr[:, 0] * n[:, 0] + dr[:, 1] * n[:, 1] + dr[:, 2] * n[:, 2]
        bad = (dp >= 0) | (np.abs(dp) < 1e-6)
        rd = dr - n * (2 * dp)[:, None]
        rlen = np.sqrt(rd[:, 0] ** 2 + rd[:, 1] ** 2 + rd[:, 2] ** 2)
        with np.errstate(divide="ignore", invalid="ignore"):
            rd = rd / rlen[:, None]
        wi, hd, hp = intersect(pos[idx], rd)
        nohit = (wi < 0) | (hd < 0.05)
        stop = bad | nohit
        alive[idx[stop]] = False
        cl = np.where(~stop)[0]
        if cl.size == 0:
            continue
        cont = idx[cl]
        nxt = patch_id(hp[cl], wi[cl])
        acc[cont] += hd[cl]
        energy[cont] *= (1.0 - absarr[nxt])
        for j in range(cont.size):
            table.add_path(int(nxt[j]), int(cur[cont[j]]),
                           float(acc[cont[j]]), float(energy[cont[j]]))
        cur[cont] = nxt
        pos[cont] = hp[cl]
        direction[cont] = rd[cl]
        alive[cont] = energy[cont] > energy_threshold
    return table
