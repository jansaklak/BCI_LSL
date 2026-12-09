import unittest

import numpy as np

from p300.baseline import correct_baseline


class BaselineTests(unittest.TestCase):
    def test_each_epoch_and_channel_has_zero_baseline_sum_without_mutating_input(self):
        time = np.arange(-100, 301) / 500
        rng = np.random.default_rng(42)
        pre = (time >= -0.2) & (time <= 0.)
        for offset in (-900., 0., 1200.):
            data = rng.normal(size=(len(time), 4)) + np.array([1., 10., -20., 500.]) + offset
            original = data.copy()
            corrected, baseline = correct_baseline(data, time)
            np.testing.assert_allclose(corrected[pre].sum(axis=0), 0., atol=1e-9)
            np.testing.assert_allclose(corrected[pre].mean(axis=0), 0., atol=1e-11)
            np.testing.assert_allclose(corrected, original - baseline)
            np.testing.assert_array_equal(data, original)

    def test_zero_time_is_included_and_samples_after_baseline_are_excluded(self):
        time = np.array([-0.2, -0.1, 0., 0.1])
        data = np.array([[1.], [2.], [3.], [100.]])
        corrected, baseline = correct_baseline(data, time)
        np.testing.assert_array_equal(baseline, [2.])
        np.testing.assert_array_equal(corrected[:, 0], [-1., 0., 1., 98.])

    def test_missing_or_nonfinite_baseline_is_rejected(self):
        for data, time in ((np.ones((2, 1)), np.array([0.1, 0.2])),
                           (np.array([[np.nan], [1.]]), np.array([-0.1, 0.1]))):
            with self.subTest(time=time), self.assertRaises(ValueError):
                correct_baseline(data, time)


if __name__ == "__main__":
    unittest.main()
