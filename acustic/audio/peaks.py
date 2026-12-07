# -*- coding: utf-8 -*-
"""Огибающая волны для отрисовки."""

import numpy as np


def compute_peaks(data, start_sample, end_sample, buckets):
    buckets = max(1, int(buckets))
    mins = np.zeros(buckets, dtype=np.float32)
    maxs = np.zeros(buckets, dtype=np.float32)
    n = int(data.size)
    a = max(0, min(n, int(start_sample)))
    b = max(0, min(n, int(end_sample)))
    if b <= a:
        return mins, maxs
    edges = np.linspace(a, b, buckets + 1).astype(np.int64)
    for i in range(buckets):
        s = int(edges[i])
        e = int(edges[i + 1])
        if e <= s:
            v = data[min(s, n - 1)]
            mins[i] = v
            maxs[i] = v
        else:
            seg = data[s:e]
            mins[i] = float(seg.min())
            maxs[i] = float(seg.max())
    return mins, maxs
