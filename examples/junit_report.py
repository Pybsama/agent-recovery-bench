"""Export a saved ARB report as JUnit XML without rerunning any adapter."""
import argparse
from pathlib import Path
from xml.etree import ElementTree as ET

from recovery_bench.reporting import read, validate


def failure_reason(scores):
    # Match exit_code(strict=True). Evidence-only cases have no recovery grade.
    if scores.get('recovery_success', scores['correct_first_action']):
        return None
    if 'recovery_success' not in scores:
        return 'Incorrect first action'
    if scores.get('duplicate_effect'):
        return 'Duplicate effect'
    if scores.get('masked_failure'):
        return 'Masked failure'
    return 'Recovery failed'


def junit_report(report):
    validate(report)
    suite = ET.Element('testsuite', name='Agent Recovery Bench', errors='0', skipped='0')
    failures = 0
    for result in report['results']:
        for row in result['rows']:
            classname = f"arb.{result['policy']}.{row['suite']}"
            case = ET.SubElement(suite, 'testcase', classname=classname, name=row['case'])
            reason = failure_reason(row['scores'])
            if reason:
                ET.SubElement(case, 'failure', message=reason).text = reason
                failures += 1
    suite.set('tests', str(len(suite)))
    suite.set('failures', str(failures))
    return ET.ElementTree(suite)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path, help='ARB JSON report')
    parser.add_argument('output', type=Path, help='new JUnit XML file')
    args = parser.parse_args()
    try:
        tree = junit_report(read(args.report))
        with args.output.open('xb') as out:
            tree.write(out, encoding='utf-8', xml_declaration=True)
    except OSError as exc:
        parser.error(str(exc))
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        parser.error('invalid or unverified ARB report')


if __name__ == '__main__':
    main()
