import unittest
from datetime import date

from sync_prs import render, validate


def pr(number, month):
    return {
        "number": number,
        "user": {"login": "taoran92"},
        "html_url": f"https://github.com/apache/paimon/pull/{number}",
        "pull_request": {"merged_at": f"2026-{month:02d}-01T00:00:00Z"},
        "title": "[python] Skip <unused> files & reads",
        "body": "### Performance\nPerformance summary: DV reads 4 → 2 (−50.0%).",
    }


def page(*items, total=2):
    return {"total_count": total, "incomplete_results": False, "items": items}


HTML = '''1 merged PRs across 1 repositories
<span class="snapshot-date">Updated <time datetime="2026-10-01">Oct 1, 2026</time></span>
<details>
<span class="pr-count">1 PRs</span>
                <ul id="paimon-prs">
                  <li>
                    <a href="https://github.com/apache/paimon/pull/1">Custom summary</a>
                  </li>
                </ul>
</details>'''


class SyncTests(unittest.TestCase):
    def test_new_pr_sorting_escaping_and_idempotence(self):
        records = validate("paimon", [page(pr(1, 10)), page(pr(2, 11))])
        result = render(HTML, {"paimon": records}, date(2026, 12, 3))
        self.assertIn('2 merged PRs across 1 repositories', result)
        self.assertIn('>2 PRs</span>', result)
        self.assertIn('Dec 3, 2026', result)
        self.assertIn('Nov 2026', result)
        self.assertIn('Skip &lt;unused&gt; files &amp; reads', result)
        self.assertIn('DV reads 4 → 2 (−50.0%).', result)
        self.assertLess(result.index('pull/2'), result.index('Custom summary'))
        self.assertEqual(result, render(result, {"paimon": records}, date(2026, 12, 4)))
        records[2].update(title='[perf] Use Arrow', body='Unrelated setup took 1 ms')
        revised = render(result, {"paimon": records}, date(2026, 12, 5))
        self.assertIn('Use Arrow', revised)
        self.assertNotIn('1 ms', revised)
        self.assertIn('Custom summary', revised)

    def test_reject_incomplete_or_unexpected_records(self):
        one, two = pr(1, 10), pr(2, 11)
        for invalid in [
            page(one), page(one, one), dict(page(one, two), incomplete_results=True),
            page(one, dict(two, user={"login": "someone-else"})),
            page(one, dict(two, pull_request={"merged_at": None})),
            page(one, dict(two, html_url='https://github.com/apache/flink/pull/2')),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate("paimon", [invalid])

    def test_reject_disappearing_pr(self):
        with self.assertRaises(ValueError):
            render(HTML, {"paimon": {2: pr(2, 12)}}, date.today())
