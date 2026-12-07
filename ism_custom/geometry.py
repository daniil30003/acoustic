"""Геометрия комнаты: патчи, стены, регулярные сетки, калибровка по Room.
Нумерация стен/патчей не угадывается — читается и сверяется с room.point_to_patch_id."""
from typing import Dict, List, Optional
import numpy as np


class RoomGeometry:
    def __init__(self, room):
        self.room = room
        self.P = int(room.get_total_patches())
        centers = np.empty((self.P, 3)); absorp = np.empty(self.P)
        for i in range(self.P):
            c = room.get_patch_center(i)
            centers[i] = (c.x, c.y, c.z)
            absorp[i] = float(room.patches[i].absorption)
        self.centers = centers; self.absorption = absorp
        self.dims = self._read_dims(room, centers); self.Lp = self.dims.tolist()
        self.wall, self.wall_value = self._classify(centers, self.dims)
        self.wall_patches = [np.where(self.wall == w)[0] for w in range(6)]
        self._grids = self._build_grids()
        self._their_wall: Dict[int, Optional[int]] = {}
        self.calibration: Dict[int, dict] = {}
        self._calibrate()
        self.walls, self.gridmeta, self.flatgrid = self._build_meta()

    @staticmethod
    def _read_dims(room, centers):
        for names in (("size_x", "size_y", "size_z"), ("width", "depth", "height")):
            if all(hasattr(room, n) for n in names):
                return np.array([float(getattr(room, n)) for n in names])
        return centers.max(axis=0)

    @staticmethod
    def _classify(centers, dims):
        tol = 1e-7 * max(1.0, float(dims.max()))
        onmin = np.abs(centers) <= tol; onmax = np.abs(centers - dims) <= tol
        on = onmin | onmax
        if np.any(on.sum(axis=1) != 1):
            raise ValueError("Неоднозначная стена патча")
        axis = np.argmax(on, axis=1)
        side = onmax[np.arange(centers.shape[0]), axis].astype(np.int64)
        return 2 * axis + side, np.array([0.0, dims[0], 0.0, dims[1], 0.0, dims[2]])

    def _build_grids(self):
        grids = []
        for w in range(6):
            idx = self.wall_patches[w]
            if idx.size == 0:
                grids.append(None); continue
            a = w // 2; u, v = [k for k in range(3) if k != a]
            us = np.unique(self.centers[idx, u]); vs = np.unique(self.centers[idx, v])
            grid = np.empty((us.size, vs.size), np.int64)
            grid[np.searchsorted(us, self.centers[idx, u]),
                 np.searchsorted(vs, self.centers[idx, v])] = idx
            cu = float(np.median(np.diff(us))) if us.size > 1 else self.Lp[u]
            cv = float(np.median(np.diff(vs))) if vs.size > 1 else self.Lp[v]
            grids.append(dict(u_ax=u, v_ax=v, grid=grid, nu=us.size, nv=vs.size,
                              cell=(cu, cv),
                              ub=us[0] - cu / 2 + np.arange(us.size + 1) * cu,
                              vb=vs[0] - cv / 2 + np.arange(vs.size + 1) * cv))
        return grids

    # ---------- калибровка ----------
    def _their_pid(self, pt, tw):
        from core.types import Vector3
        return int(self.room.point_to_patch_id(Vector3(*[float(x) for x in pt]), int(tw)))

    def _their_pid_safe(self, pt, tw):
        if tw is None: return -1
        try: return self._their_pid(pt, tw)
        except Exception: return -1

    def _calibrate(self, probes=96, seed=0):
        rng = np.random.default_rng(seed)
        for w in range(6):
            idx = self.wall_patches[w]
            if idx.size == 0: continue
            g = self._grids[w]
            pid = int(idx[idx.size // 2]); tw = None
            for cand in range(6):
                if self._their_pid_safe(self.centers[pid], cand) == pid:
                    tw = cand; break
            self._their_wall[w] = tw
            pts = np.empty((probes, 3)); pts[:, w // 2] = self.wall_value[w]
            pts[:, g["u_ax"]] = rng.uniform(0, self.Lp[g["u_ax"]], probes)
            pts[:, g["v_ax"]] = rng.uniform(0, self.Lp[g["v_ax"]], probes)
            mine = self._fast_ids(w, pts)
            theirs = np.array([self._their_pid_safe(p, tw) for p in pts], np.int64)
            self.calibration[w] = dict(their_wall=tw, cell=g["cell"],
                                       mismatch=int(np.count_nonzero(mine != theirs)), probes=probes)

    def _fast_ids(self, w, pts):
        g = self._grids[w]
        iu = np.searchsorted(g["ub"], pts[:, g["u_ax"]], side="right") - 1
        iv = np.searchsorted(g["vb"], pts[:, g["v_ax"]], side="right") - 1
        out = np.full(pts.shape[0], -1, np.int64)
        ok = (iu >= 0) & (iu < g["nu"]) & (iv >= 0) & (iv < g["nv"])
        out[ok] = g["grid"][iu[ok], iv[ok]]
        return out

    def patch_ids_on_wall(self, w, pts):
        """Для сверки/отладки (exact) или fast с делегированием вне сетки."""
        if self.grid_mode == "exact":
            tw = self._their_wall.get(w)
            return np.array([self._their_pid_safe(p, tw) for p in pts], np.int64)
        ids = self._fast_ids(w, pts)
        bad = ids < 0
        if bad.any():
            tw = self._their_wall.get(w)
            ids[bad] = [self._their_pid_safe(p, tw) for p in pts[bad]]
        return ids

    grid_mode = "fast"
    def set_grid_mode(self, m):
        assert m in ("fast", "exact"); self.grid_mode = m

    # ---------- метаданные для ускоренного онлайна ----------
    def _build_meta(self):
        walls = []; su, sv, cu, cv, nu, nv, goff, uax, vax, flats = [], [], [], [], [], [], [], [], [], []
        off = 0
        for w in range(6):
            g = self._grids[w]; idx = self.wall_patches[w]
            a = w // 2; v1 = float(self.wall_value[w]); Lv = self.Lp[a]
            vother = Lv - v1; v2 = 2 * v1 - vother
            side_w = 1 if abs(v1 - Lv) < 1e-9 else 0
            trans = [t for t in range(3) if t != a]
            sides = []
            for b in trans:
                c = [t for t in trans if t != b][0]
                for side in (0, 1):
                    sides.append((b, c, self.Lp[b] * side, 2 * b + side))
            walls.append(dict(idx=idx, a=a, v1=v1, vother=vother, v2=v2,
                              fpar=2 * a + (1 - side_w), trans=trans, sides=sides))
            if g is None:
                uax.append(0); vax.append(0); su.append(0.); sv.append(0.)
                cu.append(1.); cv.append(1.); nu.append(1); nv.append(1); goff.append(off)
                flats.append(np.zeros(1, np.int64)); off += 1
            else:
                uax.append(g["u_ax"]); vax.append(g["v_ax"])
                su.append(g["ub"][0]); sv.append(g["vb"][0])
                cu.append(g["cell"][0]); cv.append(g["cell"][1])
                nu.append(g["nu"]); nv.append(g["nv"]); goff.append(off)
                flats.append(g["grid"].ravel()); off += g["grid"].size
        meta = dict(uax=np.asarray(uax), vax=np.asarray(vax), su=np.asarray(su), sv=np.asarray(sv),
                    cu=np.asarray(cu), cv=np.asarray(cv), nu=np.asarray(nu), nv=np.asarray(nv),
                    goff=np.asarray(goff))
        return walls, meta, np.concatenate(flats)