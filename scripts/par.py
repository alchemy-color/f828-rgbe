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
