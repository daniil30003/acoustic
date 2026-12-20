"""Ускоренный онлайн ism_custom.

Второе пересечение в развёртке — замкнутые формулы:
  параллельная стена: гомотетия  h_t = S_t + k (O_t - S_t),  k = d2/d1;
  перпендикулярная:  тангенс    t = (u - S_b)/d_b,  h_a = S_a + t d_a.
Выбор: min положительный t < k среди 4 перпендикулярных, иначе параллельный.
Id патча: floor + gather по регулярной сетке. Далее lookup таблицы и биннинг.
Всё поэлементно над (T, Pw) -> backend numpy/cupy.
"""
import contextlib
from dataclasses import dataclass
from typing import Optional
import numpy as np

from .config import TracingConfig, SPEED_OF_SOUND
from .geometry import RoomGeometry
from .table import PathTable

@dataclass
class Hit:
    time: float; energy: float; distance: float

def build_rir_from_hits(hits, fs, dur):
    n = int(round(dur * fs)); r = np.zeros(n, np.float32)
    for h in hits:
        k = int(round(h.time * fs))
        if 0 <= k < n: r[k] += np.sqrt(h.energy)
    return r

def _as_xyz(p):
    if hasattr(p, "x"): return np.array([float(p.x), float(p.y), float(p.z)])
    return np.asarray(p, float).reshape(3)

def _np(x):
    """device -> host."""
    return x.get() if hasattr(x, "get") else np.asarray(x)

def _as_dev(x, xp):
    """host или device -> device (без неявной конверсии cupy->numpy)."""
    if hasattr(x, "get"):
        return x if xp is not np else np.asarray(x.get())
    return xp.asarray(np.asarray(x, float))

class Tracer:
    """Онлайн для одного микрофона. backend='numpy'|'cupy'."""

    def __init__(self, geometry, table, mic, config: Optional[TracingConfig] = None):
        self.cfg = config or TracingConfig()
        self.xp = np if self.cfg.backend == "numpy" else __import__("cupy")
        self.geom = geometry if isinstance(geometry, RoomGeometry) else RoomGeometry(geometry)
        self.geom.set_grid_mode(self.cfg.grid_mode)
        self.table = table if isinstance(table, PathTable) else PathTable(table, self.geom.P)
        self.mic = self.xp.asarray(_as_xyz(mic))
        self.P = self.geom.P
        self.Lp = self.geom.Lp
        self.centers = self.xp.asarray(self.geom.centers)
        self.absorption = self.xp.asarray(self.geom.absorption)
        self.walls = self.geom.walls
        self.wp = [self.xp.asarray(w["idx"]) for w in self.walls]
        gm = self.geom.gridmeta
        self.uax = self.xp.asarray(gm["uax"]); self.vax = self.xp.asarray(gm["vax"])
        self.su = self.xp.asarray(gm["su"]); self.sv = self.xp.asarray(gm["sv"])
        self.cu = self.xp.asarray(gm["cu"]); self.cv = self.xp.asarray(gm["cv"])
        self.nu = self.xp.asarray(gm["nu"]); self.nv = self.xp.asarray(gm["nv"])
        self.goff = self.xp.asarray(gm["goff"])
        self.flatgrid = self.xp.asarray(self.geom.flatgrid)
        # 'ab' — физически верный порядок ключей (цепь mic->...->B->A);
        # автопроба выбирала 'ba' и давала неверные задержки.
        self.key_order = self.cfg.key_order or "ab"
        sk, st, cn = self.table.view(self.key_order)
        self.sk = self.xp.asarray(sk); self.st = self.xp.asarray(st); self.cn = self.xp.asarray(cn)
        self.td = self.xp.asarray(self.table.dist); self.te = self.xp.asarray(self.table.energy)

    def _detect_key_order(self):
        probe = (self.geom.dims * np.array([0.37, 0.61, 0.43]))[None, :]
        _, aa, bb, _ = self._second(self.xp.asarray(probe))
        if aa.size == 0: return "ab"
        keys = aa * self.P + bb
        score = {}
        for name in ("ab", "ba"):
            sk = self.xp.asarray(self.table.view(name)[0])
            if sk.size == 0: score[name] = 0; continue
            loc = self.xp.clip(self.xp.searchsorted(sk, keys), 0, sk.size - 1)
            score[name] = int(self.xp.count_nonzero(sk[loc] == keys))
        return "ab" if score["ab"] >= score["ba"] else "ba"

    # ---------- второе пересечение ----------
    def _second(self, S):
        xp = self.xp; T = S.shape[0]
        ti_l, aa_l, bb_l, d0_l = [], [], [], []
        for w, idx in zip(self.walls, self.wp):
            if idx.size == 0: continue
            # numpy>=2.0: экземпляр np.errstate одноразовый (повторный вход запрещён),
            # поэтому создаём контекст заново для каждой стены.
            err = np.errstate(divide="ignore", invalid="ignore") if xp is np else contextlib.nullcontext()
            Pw = idx.size; a = w["a"]; v1 = w["v1"]
            O = self.centers[idx]
            d = O[None, :, :] - S[:, None, :]
            d0 = xp.linalg.norm(O[None, :, :] - S[:, None, :], axis=2)
            k = (w["v2"] - S[:, a]) / (v1 - S[:, a])
            green = [S[:, t, None] + k[:, None] * (O[None, :, t] - S[:, t, None]) for t in w["trans"]]
            bt = xp.full((T, Pw), xp.inf); bf = xp.full((T, Pw), -1, xp.int64)
            bb_ = xp.zeros((T, Pw), xp.int64); bc = xp.zeros((T, Pw), xp.int64); bu = xp.zeros((T, Pw))
            with err:
                for b, c, u, fid in w["sides"]:
                    t = (u - S[:, b, None]) / d[:, :, b]
                    hc = S[:, c, None] + t * d[:, :, c]
                    ok = (t > 0) & (t < k[:, None]) & (hc >= 0) & (hc <= self.Lp[c])
                    t = xp.where(ok, t, xp.inf)
                    better = t < bt
                    bt = xp.where(better, t, bt); bf = xp.where(better, fid, bf)
                    bb_ = xp.where(better, b, bb_); bc = xp.where(better, c, bc); bu = xp.where(better, u, bu)
            perp = bf >= 0
            f = xp.where(perp, bf, w["fpar"])
            tu = xp.where(perp, bt, k[:, None])
            h = xp.empty((T, Pw, 3))
            h[:, :, a] = xp.where(perp, 2 * v1 - (S[:, a, None] + tu * d[:, :, a]), w["vother"])
            for j, t in enumerate(w["trans"]):
                h[:, :, t] = xp.where(perp & (bb_ == t), bu,
                             xp.where(perp & (bc == t), S[:, t, None] + tu * d[:, :, t], green[j]))
            K = T * Pw
            hf = h.reshape(K, 3); ff = f.reshape(K)
            hu = xp.take_along_axis(hf, self.uax[ff][:, None], axis=1)[:, 0]
            hv = xp.take_along_axis(hf, self.vax[ff][:, None], axis=1)[:, 0]
            iu = xp.floor((hu - self.su[ff]) / self.cu[ff]).astype(xp.int64)
            iv = xp.floor((hv - self.sv[ff]) / self.cv[ff]).astype(xp.int64)
            iu = xp.minimum(xp.maximum(iu, 0), self.nu[ff] - 1)
            iv = xp.minimum(xp.maximum(iv, 0), self.nv[ff] - 1)
            bb = self.flatgrid[self.goff[ff] + iu * self.nv[ff] + iv]
            arK = xp.arange(K)
            ti_l.append(arK // Pw)
            aa_l.append(idx[arK % Pw])
            bb_l.append(bb); d0_l.append(d0.ravel())
        if not ti_l:
            z = xp.empty(0, xp.int64); zf = xp.empty(0)
            return z, z, z, zf
        return xp.concatenate(ti_l), xp.concatenate(aa_l), xp.concatenate(bb_l), xp.concatenate(d0_l)

    # ---------- пути ----------
    def paths(self, positions):
        xp = self.xp
        pos = _as_dev(positions, xp).reshape(-1, 3)
        ti, aa, bb, d0 = self._second(pos)
        if aa.size == 0: return xp.empty(0, xp.int64), xp.empty(0), xp.empty(0)
        keys = aa * self.P + bb
        loc = xp.clip(xp.searchsorted(self.sk, keys), 0, self.sk.size - 1)
        hit = self.sk[loc] == keys
        if not hit.any(): return xp.empty(0, xp.int64), xp.empty(0), xp.empty(0)
        ti, aa, d0 = ti[hit], aa[hit], d0[hit]
        st, cn = self.st[loc[hit]], self.cn[loc[hit]]
        total = int(cn.sum())
        csum = xp.cumsum(cn)
        rep = xp.searchsorted(csum, xp.arange(total), side="right")
        base = csum[rep] - cn[rep]
        pidx = st[rep] + (xp.arange(total) - base)
        dist = d0[rep] + self.td[pidx]
        energy = self.te[pidx].copy()
        if self.cfg.first_bounce_absorption:
            energy *= (1 - self.absorption[aa[rep]])
        if self.cfg.spherical_spreading:
            energy /= xp.maximum(dist, 1e-6) ** 2
        return ti[rep], dist, energy

    # ---------- RIR ----------
    def rirs(self, positions, fs, dur):
        xp = self.xp
        pos = _as_dev(positions, xp).reshape(-1, 3)
        n = int(round(dur * fs)); out = []
        chunk = self.cfg.chunk_positions if xp is np else max(self.cfg.chunk_positions, pos.shape[0])
        for s in range(0, pos.shape[0], chunk):
            blk = pos[s:s + chunk]
            ti, dist, energy = self.paths(blk)
            r = xp.zeros((blk.shape[0], n), xp.float32)
            if ti.size:
                samp = xp.rint(dist / SPEED_OF_SOUND * fs).astype(xp.int64)
                ok = (samp >= 0) & (samp < n) & (energy > 0)
                if ok.any():
                    if xp is np:
                        np.add.at(r, (ti[ok], samp[ok]), np.sqrt(energy[ok]).astype(np.float32))
                    else:
                        r = xp.bincount(ti[ok] * n + samp[ok], weights=xp.sqrt(energy[ok]),
                                        minlength=blk.shape[0] * n).reshape(blk.shape[0], n).astype(xp.float32)
            if self.cfg.include_direct:
                dd = xp.linalg.norm(blk - self.mic[None, :], axis=1)
                ds = xp.rint(dd / SPEED_OF_SOUND * fs).astype(xp.int64)
                good = (ds >= 0) & (ds < n)
                amp = (1.0 / xp.maximum(dd, 1e-6)) if self.cfg.spherical_spreading else xp.ones_like(dd)
                r[xp.arange(blk.shape[0])[good], ds[good]] += amp[good].astype(xp.float32)
            out.append(r if xp is not np else _np(r))
        if xp is np:
            return np.concatenate(out, 0)
        return _np(xp.concatenate(out, 0))

    # ---------- совместимый API ----------
    def trace_for_position(self, p):
        pos = _as_xyz(p)[None, :]
        ti, dist, energy = self.paths(pos)
        dist = _np(dist); energy = _np(energy)
        hits = [Hit(dist[i] / SPEED_OF_SOUND, energy[i], dist[i]) for i in range(dist.size)]
        if self.cfg.include_direct:
            dd = float(np.linalg.norm(pos[0] - _np(self.mic)))
            e = 1.0 / max(dd, 1e-6) ** 2 if self.cfg.spherical_spreading else 1.0
            hits.insert(0, Hit(dd / SPEED_OF_SOUND, e, dd))
        hits.sort(key=lambda h: h.time)
        return hits

    def trace_batch(self, positions):
        pos = np.asarray(positions, float).reshape(-1, 3)
        out = [[] for _ in range(pos.shape[0])]
        for s in range(0, pos.shape[0], self.cfg.chunk_positions):
            blk = pos[s:s + self.cfg.chunk_positions]
            ti, dist, energy = self.paths(blk)
            ti = _np(ti); dist = _np(dist); energy = _np(energy)
            for i in range(dist.size):
                out[s + int(ti[i])].append(Hit(dist[i] / SPEED_OF_SOUND, energy[i], dist[i]))
        if self.cfg.include_direct:
            for k, p in enumerate(pos):
                dd = float(np.linalg.norm(p - _np(self.mic)))
                e = 1.0 / max(dd, 1e-6) ** 2 if self.cfg.spherical_spreading else 1.0
                out[k].insert(0, Hit(dd / SPEED_OF_SOUND, e, dd))
        for h in out: h.sort(key=lambda x: x.time)
        return out

    def info(self):
        return dict(method="ism_custom", backend=self.cfg.backend, patches=self.P,
                    pairs=self.table.num_pairs, paths=self.table.num_paths,
                    key_order=self.key_order, config=self.cfg.__dict__)

FastISM = Tracer  # алиас