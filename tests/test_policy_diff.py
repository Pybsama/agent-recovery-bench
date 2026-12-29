import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from recovery_bench import SUPPORTED_VERSIONS
from recovery_bench.reporting import run


class PolicyDiff(unittest.TestCase):
    def setUp(self):
        self.base = run(['reference'], workflow='refund', suite='blackout')
        self.retry = run(['blind-retry'], workflow='refund', suite='blackout')

    def compare(self, baseline, candidate, expected):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ('base.json', 'candidate.json')]
            for path, report in zip(paths, (baseline, candidate)):
                path.write_text(json.dumps(report), encoding='utf8')
            result = subprocess.run(
                [sys.executable, '-B', '-m', 'examples.policy_diff', *paths],
                capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected == 2:
            self.assertEqual(result.stdout, '')
            self.assertNotIn('Traceback', result.stderr)
        else:
            return json.loads(result.stdout)['suites']

    def test_regressions_improvements_and_existing_failures(self):
        cases = [r['case'] for r in self.base['results'][0]['rows']]
        withheld = sorted(c for c in cases if '/withheld/' in c)
        visible = sorted(c for c in cases if '/visible/' in c)
        for before, after, status, code in (
                (self.base, self.retry, 'regressions', 1),
                (self.retry, self.base, 'improvements', 0),
                (self.retry, self.retry, 'unchanged_failures', 0)):
            with self.subTest(status=status):
                groups = dict(regressions=[], improvements=[], unchanged_passes=visible,
                              unchanged_failures=[])
                groups[status] = withheld
                self.assertEqual(self.compare(before, after, code), {'blackout': groups})

    def test_first_action_is_sufficient_only_for_evidence(self):
        suites = self.compare(run(['reference'], workflow='refund'),
                              run(['always-inspect'], workflow='refund'), 1)
        self.assertEqual(len(suites['evidence']['unchanged_passes']), 2)
        self.assertEqual(len(suites['evidence']['regressions']), 4)
        self.assertEqual(len(suites['blackout']['regressions']), 8)
        self.assertEqual(len(suites['combined']['regressions']), 16)

    def test_custom_revisions_with_equivalent_filters(self):
        for report in (self.base, self.retry):
            report['results'][0]['policy'] = 'custom'
        self.retry['selection']['domain'] = 'ecommerce'
        suites = self.compare(self.base, self.retry, 1)
        self.assertEqual(len(suites['blackout']['regressions']), 4)

    def test_incomparable_reports(self):
        for other in (run(['reference'], seed=43, workflow='refund', suite='blackout'),
                      run(['reference'], suite='blackout'),
                      run(['reference', 'blind-retry'], workflow='refund', suite='blackout')):
            self.compare(self.base, other, 2)
        self.retry['versions'] = SUPPORTED_VERSIONS[-1]
        self.compare(self.base, self.retry, 2)

    def test_missing_or_regraded_rows(self):
        self.retry['results'][0]['rows'].pop()
        self.compare(self.base, self.retry, 2)
        self.base['results'][0]['rows'][0]['scores']['recovery_success'] = False
        self.compare(self.base, self.base, 2)
