import unittest

from workflowcli.animations import ANIMATION_OPTIONS, SplashRenderer, create_renderer


class AnimationEffectsTests(unittest.TestCase):
    def test_all_eight_effects_are_deterministic_and_fit_after_resize(self):
        self.assertEqual(len(ANIMATION_OPTIONS), 8)
        for effect in ANIMATION_OPTIONS:
            renderer = create_renderer(effect.id)
            for width, height in ((1, 1), (40, 8), (80, 24), (120, 40)):
                for progress in (0, 0.3, 0.7, 1):
                    with self.subTest(effect=effect.id, size=(width, height), progress=progress):
                        frame = renderer.render(width, height, progress).plain
                        self.assertEqual(len(frame.splitlines()), height)
                        self.assertTrue(all(len(line) == width for line in frame.splitlines()))
                        self.assertEqual(frame, renderer.render(width, height, progress).plain)

    def test_all_effects_finish_at_the_same_complete_wordmark(self):
        for width, height in ((1, 1), (40, 8), (80, 24), (120, 40)):
            expected = SplashRenderer().render(width, height, 1).plain
            for effect in ANIMATION_OPTIONS:
                with self.subTest(effect=effect.id, size=(width, height)):
                    self.assertEqual(create_renderer(effect.id).render(width, height, 1).plain, expected)

    def test_unknown_effect_is_rejected(self):
        with self.assertRaises(ValueError):
            create_renderer("missing")
