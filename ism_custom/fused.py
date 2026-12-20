"""Fused онлайн: _second (геометрия, не зависит от мика) один раз на батч,
далее на каждый микрофон — табличный lookup + биннинг. Экономит ~4x дорогой части."""
import numpy as np
from .online import _as_dev, _np, SPEED_OF_SOUND


def _rir_one(tr, ti, aa, bb, d0, pos, n, fs):
    xp = tr.xp
    T = pos.shape[0]
    r = xp.zeros((T, n), xp.float32)
    if aa.size:
        keys = aa * tr.P + bb
        loc = xp.clip(xp.searchsorted(tr.sk, keys), 0, tr.sk.size - 1)
        hit = tr.sk[loc] == keys
        if hit.any():
            ti2 = ti[hit]; aa2 = aa[hit]; d02 = d0[hit]
            st, cn = tr.st[loc[hit]], tr.cn[loc[hit]]
            total = int(cn.sum()); csum = xp.cumsum(cn)
            rep = xp.searchsorted(csum, xp.arange(total), side="right")
            base = csum[rep] - cn[rep]; pidx = st[rep] + (xp.arange(total) - base)
            dist = d02[rep] + tr.td[pidx]; energy = tr.te[pidx].copy()
            if tr.cfg.first_bounce_absorption:
                energy *= (1 - tr.absorption[aa2[rep]])
            if tr.cfg.spherical_spreading:
                energy /= xp.maximum(dist, 1e-6) ** 2
            samp = xp.rint(dist / SPEED_OF_SOUND * fs).astype(xp.int64)
            ok = (samp >= 0) & (samp < n) & (energy > 0)
            if ok.any():
                if xp is np:
                    np.add.at(r, (ti2[rep][ok], samp[ok]), np.sqrt(energy[ok]).astype(np.float32))
                else:
                    r = xp.bincount(ti2[rep][ok] * n + samp[ok], weights=xp.sqrt(energy[ok]),
                                    minlength=T * n).reshape(T, n).astype(xp.float32)
    if tr.cfg.include_direct:
        dd = xp.linalg.norm(pos - tr.mic[None, :], axis=1)
        ds = xp.rint(dd / SPEED_OF_SOUND * fs).astype(xp.int64)
        good = (ds >= 0) & (ds < n)
        amp = (1.0 / xp.maximum(dd, 1e-6)) if tr.cfg.spherical_spreading else xp.ones_like(dd)
        r[xp.arange(T)[good], ds[good]] += amp[good].astype(xp.float32)
    return r


def simulate_fused(tracers, pos, fs, dur):
    tr0 = tracers[0]; xp = tr0.xp
    pos = _as_dev(pos, xp).reshape(-1, 3)
    n = int(round(dur * fs)); T = pos.shape[0]
    ti, aa, bb, d0 = tr0._second(pos)
    per = [_np(_rir_one(tr, ti, aa, bb, d0, pos, n, fs)) for tr in tracers]
    return [np.stack([p[k] for p in per], 0) for k in range(T)]
