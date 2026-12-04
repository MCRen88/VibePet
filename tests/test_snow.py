"""Snow physics: flakes stick to top surfaces, slide off when the surface moves, pile up at the feet."""
from vibepet.ui.snow import MAX_STUCK, SnowField


def head_box(x0, x1, y0):
    """A solid block from y0 down: its top edge is a surface."""
    return lambda x, y: 255 if x0 <= x <= x1 and y >= y0 else 0


def run(field, seconds, alpha, floor=None):
    for _ in range(int(seconds * 30)):
        field.step(1 / 30, alpha, floor)


def test_flakes_settle_on_a_surface_and_on_the_ground():
    f = SnowField(100, 200, rand=__import__("random").Random(1).random)
    run(f, 40, head_box(0, 100, 120))
    assert f.stuck, "snow should collect on the top of the block"
    assert all(118 <= s.y <= 124 for s in f.stuck)  # on its top edge, not inside it
    g = SnowField(100, 200, rand=__import__("random").Random(2).random)
    run(g, 60, lambda x, y: 0, floor=190)
    assert max(g.drift) > 2 and max(g.drift) <= g.drift_cap(g.cols // 2) + 1e-6
    assert g.drift[g.cols // 2] > g.drift[0]  # a mound: higher in the middle


def test_snow_slides_off_when_the_surface_moves_away():
    f = SnowField(100, 200, rand=__import__("random").Random(3).random)
    run(f, 30, head_box(0, 100, 120))
    n = len(f.stuck)
    assert n
    f.step(1 / 30, lambda x, y: 0)  # she stepped away: nothing under the snow
    assert not f.stuck
    assert len([fl for fl in f.flakes if fl.y > 100]) >= n


def test_stuck_snow_melts_and_is_capped():
    f = SnowField(190, 400, rand=__import__("random").Random(4).random)
    run(f, 200, head_box(0, 190, 100))
    assert 0 < len(f.stuck) <= MAX_STUCK
    assert all(s.age < s.life for s in f.stuck)
