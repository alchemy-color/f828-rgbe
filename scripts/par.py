"""Share per-pixel work across the processor's cores: numpy and scipy release Python's lock, so threads are enough.
The image is cut into strips of rows, which also keeps the temporaries small. Results are the same as in one go."""
import os
from concurrent.futures import ThreadPoolExecutor

N = os.cpu_count() or 4
_pool = ThreadPoolExecutor(N, thread_name_prefix='par')


def each(f, items):
    """[f(x) for x in items], in parallel. Not from inside another each / rows (they share the threads)."""
    return list(_pool.map(f, items))


def rows(f, h, step=2, cuts=2 * N):
    """f(a, b) for strips a:b that cover 0:h; strips start at multiples of `step`. -> list of results, in order."""
    s = max(1, -(-h // (cuts * step))) * step
    return each(lambda a: f(a, min(h, a + s)), range(0, h, s))


def ahead(f, items, n=3):
    """f(x) for x in items, in order, up to n at a time in threads of their own: a network's tiles, so the graphics chip does not wait
    for the processor. No more than n results are held. f may not use each / rows from inside."""
    from collections import deque
    with ThreadPoolExecutor(n) as pool:
        q, it = deque(), iter(items)
        for x in it:
            q.append(pool.submit(f, x))
            if len(q) >= n: yield q.popleft().result()
        while q: yield q.popleft().result()
