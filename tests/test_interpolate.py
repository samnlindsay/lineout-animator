import pytest

from src.interpolate import sample
from src.models import Keyframe, Position


@pytest.mark.parametrize(("time", "expected"), [
    (-1.0, 0.0), (0.5, 0.5), (1.0, 1.0), (1.5, 8.5), (3.0, 9.0),
])
def test_sample_holds_edges_and_selects_first_duplicate(time, expected):
    frames = [
        Keyframe(0, Position(0, 0)),
        Keyframe(1, Position(1, 0)),
        Keyframe(1, Position(8, 0)),
        Keyframe(2, Position(9, 0)),
    ]
    assert sample(frames, time)[0].x == pytest.approx(expected)
