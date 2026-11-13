from __future__ import annotations

import unittest

from core.math_utils import (
    euler_unity_to_vectors,
    vectors_to_euler_unity,
)


class MathUtilityTests(unittest.TestCase):
    def test_vertical_pose_preserves_yaw_and_recovers_roll(self) -> None:
        forward, up = euler_unity_to_vectors(90.0, 180.0, -8.0)
        pitch, yaw, roll = vectors_to_euler_unity(
            forward,
            up,
            fallback_yaw_deg=180.0,
        )

        self.assertAlmostEqual(pitch, 90.0, places=6)
        self.assertAlmostEqual(yaw, 180.0, places=6)
        self.assertAlmostEqual(roll, -8.0, places=6)

    def test_inverted_vertical_pose_preserves_yaw_and_recovers_roll(self) -> None:
        forward, up = euler_unity_to_vectors(-90.0, 33.0, 12.0)
        pitch, yaw, roll = vectors_to_euler_unity(
            forward,
            up,
            fallback_yaw_deg=33.0,
        )

        self.assertAlmostEqual(pitch, -90.0, places=6)
        self.assertAlmostEqual(yaw, 33.0, places=6)
        self.assertAlmostEqual(roll, 12.0, places=6)

    def test_full_turn_at_vertical_pole_does_not_shift_horizontal_pose(self) -> None:
        forward, up = euler_unity_to_vectors(90.0, 180.0, -8.0)
        pitch, yaw, roll = vectors_to_euler_unity(
            forward,
            up,
            fallback_yaw_deg=180.0,
        )
        yaw = (yaw + 360.0 + 180.0) % 360.0 - 180.0
        raised_forward, raised_up = euler_unity_to_vectors(80.0, yaw, roll)
        expected_forward, expected_up = euler_unity_to_vectors(
            80.0,
            180.0,
            -8.0,
        )

        for actual, expected in zip(
            (*raised_forward, *raised_up),
            (*expected_forward, *expected_up),
        ):
            self.assertAlmostEqual(actual, expected, places=6)


if __name__ == "__main__":
    unittest.main()
