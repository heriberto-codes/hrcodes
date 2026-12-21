from django.core.management.base import CommandError
from django.test.runner import DiscoverRunner


class NonEmptyDiscoverRunner(DiscoverRunner):
    """Fail CI when Django discovers an empty test suite."""

    def build_suite(self, test_labels=None, **kwargs):
        suite = super().build_suite(test_labels=test_labels, **kwargs)
        if suite.countTestCases() == 0:
            raise CommandError("No tests were discovered. Check the test labels.")
        return suite
