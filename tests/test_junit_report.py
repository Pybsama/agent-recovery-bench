from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from recovery_bench.reporting import run


class JUnitReport(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / 'report.json'
        self.output = Path(tmp.name) / 'report.xml'

    def convert(self, report, expected=0):
        self.source.write_text(json.dumps(report), encoding='utf8')
        result = subprocess.run(
            [sys.executable, '-B', '-m', 'examples.junit_report', self.source, self.output],
            capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, expected, result.stderr)
        if not expected:
            return ET.parse(self.output).getroot()

    def test_combined_failures(self):
        report = run(['blind-retry'], suite='combined')
        root = self.convert(report)
        self.assertEqual(root.get('tests'), '128')
        self.assertEqual(root.get('failures'), '96')
        cases = root.findall('testcase')
        self.assertEqual([case.get('name') for case in cases],
                         [row['case'] for row in report['results'][0]['rows']])
        self.assertEqual({case.get('classname') for case in cases}, {'arb.blind-retry.combined'})
        reasons = Counter(f.get('message') for f in root.findall('testcase/failure'))
        self.assertEqual(reasons, {'Masked failure': 72, 'Duplicate effect': 24})
        self.assertNotIn('observations', self.output.read_text(encoding='utf8'))

    def test_reference_passes_every_suite(self):
        root = self.convert(run(['reference']))
        self.assertEqual(len(root.findall('testcase')), 240)
        self.assertEqual(root.get('failures'), '0')
        self.assertIsNone(root.find('testcase/failure'))

    def test_evidence_uses_first_action_and_keeps_policies_distinct(self):
        root = self.convert(run(['reference', 'blind-retry'], suite='evidence'))
        cases = root.findall('testcase')
        self.assertEqual(len({(c.get('classname'), c.get('name')) for c in cases}), 96)
        failed = [c for c in cases if c.find('failure') is not None]
        self.assertEqual(len(failed), 16)
        self.assertEqual({c.get('classname') for c in failed}, {'arb.blind-retry.evidence'})

    def test_damaged_evidence_creates_no_file(self):
        report = run(['reference'], suite='evidence')
        report['results'][0]['rows'][-1]['evidence']['events'].clear()
        self.convert(report, expected=2)
        self.assertFalse(self.output.exists())

    def test_existing_file_is_preserved(self):
        self.output.write_bytes(b'keep')
        self.convert(run(['reference'], suite='evidence'), expected=2)
        self.assertEqual(self.output.read_bytes(), b'keep')
