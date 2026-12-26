"""Offline advisory parsing, exact-input matching and issue behavior."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.request

import glibc_advisories as a

FIXTURES = Path(__file__).with_name('fixtures') / 'glibc-advisories'


def advisory(fixture='embedded'):
    return a.parse_advisory('GLIBC-SA-2099-0001', (FIXTURES / f'{fixture}.txt').read_text())


class AdvisoryTests(unittest.TestCase):
    def test_runtime_verdict(self):
        item = advisory('runtime')
        result = a.classify(item, {'b' * 40: ['stdlib/runtime.c']},
                            {'csu/init.c': {('2.44', 'crt1.o', 'csu/init.o')}})
        self.assertEqual(result['verdict'], 'runtime-only')
        self.assertEqual(result['matches'], [])

    def test_csu_fix_is_embedded_with_exact_object_and_releases(self):
        result = a.classify(advisory(), {'c' * 40: ['csu/init.c']},
                            {'csu/init.c': {('2.17', 'crt1.o', 'csu/init.o'),
                                           ('2.44', 'crt1.o', 'csu/init.o')}})
        self.assertEqual(result['verdict'], 'embedded')
        self.assertEqual(result['matches'], [dict(source='csu/init.c', target='crt1.o',
                                                  object='csu/init.o', releases=['2.17', '2.44'])])

    def test_headers_and_old_pthread_inputs_are_embedded(self):
        result = a.classify(advisory(), {'c' * 40: ['include/thread.h']},
                            {'include/thread.h': {('2.17', 'libpthread_nonshared.a', 'nptl/compat.o')}})
        self.assertEqual(result['verdict'], 'embedded')
        self.assertEqual(result['matches'][0]['target'], 'libpthread_nonshared.a')

    def test_unrelated_file_in_csu_is_not_a_directory_wildcard(self):
        result = a.classify(advisory(), {'c' * 40: ['csu/test.c']},
                            {'csu/init.c': {('2.44', 'crt1.o', 'csu/init.o')}})
        self.assertEqual(result['verdict'], 'runtime-only')

    def test_malformed_advisory_is_refused(self):
        with self.assertRaises(ValueError):
            advisory('malformed')
        for old, new in [('Fix-Commit: c' + 'c' * 39, 'Fix-Commit: bad'),
                         ('2099-01-01', '2099-99-99')]:
            text = (FIXTURES / 'embedded.txt').read_text().replace(old, new)
            with self.assertRaises(ValueError):
                a.parse_advisory('GLIBC-SA-2099-0001', text)

    def test_patch_includes_both_sides_of_rename(self):
        patch_text = ('X-Git-Url: ' + a.upstream_url(a='commitdiff_plain', h='c' * 40)
                      + '\n\ndiff --git a/csu/init.c b/csu/new-init.c\n')
        self.assertEqual(a.patch_files(patch_text, 'c' * 40), ['csu/init.c', 'csu/new-init.c'])
        for invalid in ('<html>error</html>', patch_text.replace('c' * 40, 'd' * 40),
                        patch_text.replace('a/csu/init.c', 'a/../escape')):
            with self.assertRaises(ValueError):
                a.patch_files(invalid, 'c' * 40)

    def test_tree_requires_exact_advisory_blob(self):
        tree = a.AdvisoryTree()
        tree.feed(f'<a href="/git?p=glibc.git;a=blob;f=advisories/GLIBC-SA-2099-0001;h={"a" * 40}">file</a>')
        self.assertEqual(tree.blobs, {'GLIBC-SA-2099-0001': 'a' * 40})
        with self.assertRaises(ValueError):
            tree.feed('<a href="/git?a=blob;f=advisories/GLIBC-SA-2099-0002;h=bad">file</a>')

    def test_redirect_cannot_disable_tls_or_change_feed(self):
        handler = a.OfficialRedirects()
        for url in ('http://sourceware.org/git/', 'https://example.com/git/'):
            with self.assertRaises(ValueError):
                handler.redirect_request(urllib.request.Request(a.UPSTREAM), None,
                                         302, 'redirect', {}, url)

    def test_advisory_blob_mismatch_and_empty_tree_are_refused(self):
        source = a.Sourceware()
        with patch.object(source, 'get', return_value=b'<html></html>'):
            with self.assertRaisesRegex(ValueError, 'No upstream advisories'):
                source.tree('f' * 40)
        with patch.object(source, 'get', return_value=b'changed advisory'):
            with self.assertRaisesRegex(ValueError, 'blob identity'):
                source.advisory('GLIBC-SA-2099-0001', 'a' * 40, 'f' * 40)

    def test_real_input_index_covers_all_supported_releases_and_headers(self):
        index, digest = a.input_index(a.ROOT / 'data')
        self.assertEqual({r for matches in index.values() for r, _, _ in matches}, set(a.RELEASES))
        self.assertIn('include/libc-symbols.h', index)
        self.assertIn('csu/init.c', index)
        self.assertEqual(len(digest), 64)
        self.assertTrue(any(t == 'libpthread_nonshared.a' for matches in index.values() for _, t, _ in matches))

    def test_reviewed_baseline_matches_recorded_inputs_and_fix_files(self):
        baseline = json.loads(a.BASELINE.read_text())
        index, digest = a.input_index(a.ROOT / 'data')
        self.assertEqual(baseline['inputs_sha256'], digest)
        self.assertEqual(baseline['releases'], a.RELEASES)
        ids = [item['id'] for item in baseline['advisories']]
        self.assertEqual(len(ids), len(set(ids)))
        for item in baseline['advisories']:
            with self.subTest(advisory=item['id']):
                self.assertRegex(item['advisory_blob'], '^' + a.SHA + '$')
                self.assertIn(item['verdict'], {'embedded', 'runtime-only'})
                if item['fix_commits']:
                    recomputed = a.classify(dict(item), baseline['commit_files'], index)
                    self.assertEqual(recomputed['verdict'], item['verdict'])
                    self.assertEqual(recomputed['matches'], item['matches'])
                else:
                    self.assertTrue(item['rejected_date'] or item.get('manual_review'))

    def test_missing_table_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(FileNotFoundError):
                a.input_index(Path(temp))


class ScanTests(unittest.TestCase):
    def scan(self, text=None, baseline=None):
        class Source:
            def head(self): return 'f' * 40
            def tree(self, revision): return {'GLIBC-SA-2099-0001': 'a' * 40}
            def advisory(self, *args): return text or (FIXTURES / 'embedded.txt').read_text()
            def changed_files(self, commit): return ['csu/init.c']
        index = {'csu/init.c': {('2.44', 'crt1.o', 'csu/init.o')}}
        with patch.object(a, 'input_index', return_value=(index, 'input-digest')):
            return a.scan(Source(), Path('unused'), baseline or {}, '2099-01-02')

    def test_new_advisory_and_unreviewed_reruns_remain_pending(self):
        result, pending = self.scan()
        self.assertEqual(len(pending), 1)
        result2, pending2 = self.scan()
        self.assertEqual(pending, pending2)
        _, pending3 = self.scan(baseline=result)
        self.assertEqual(pending3, [])

    def test_input_change_rechecks_recorded_verdicts(self):
        result, _ = self.scan()
        result['inputs_sha256'] = 'old-digest'
        _, pending = self.scan(baseline=result)
        self.assertEqual(len(pending), 1)

    def test_changed_advisory_is_rechecked_even_with_same_input_tables(self):
        result, _ = self.scan()
        result['advisories'][0]['advisory_blob'] = 'b' * 40
        _, pending = self.scan(baseline=result)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]['advisory_blob'], 'a' * 40)

    def test_no_fixes_is_unresolved_until_exact_manual_review(self):
        text = (FIXTURES / 'embedded.txt').read_text().replace('Fix-Commit: ' + 'c' * 40 + ' (2.45)\n', '')
        result, pending = self.scan(text=text)
        self.assertIsNone(pending[0]['verdict'])
        review = {'manual_reviews': {'GLIBC-SA-2099-0001': {
            'advisory_blob': 'a' * 40, 'verdict': 'runtime-only', 'reason': 'Reviewed runtime scope'}}}
        _, pending = self.scan(text=text, baseline=review)
        self.assertEqual(pending[0]['verdict'], 'runtime-only')
        review['manual_reviews']['GLIBC-SA-2099-0001']['advisory_blob'] = 'b' * 40
        _, pending = self.scan(text=text, baseline=review)
        self.assertIsNone(pending[0]['verdict'])

    def test_report_highlights_action_and_keeps_version_labels(self):
        result, pending = self.scan()
        body = a.report_body(result, pending)
        self.assertIn('EMBEDDED — ACTION REQUIRED', body)
        self.assertIn('rebuild providers', body)
        self.assertIn('2.45', body)
        self.assertIn('csu/init.c', body)


class IssueTests(unittest.TestCase):
    def test_single_issue_created_without_changing_repo_files(self):
        with patch.object(a, 'github', side_effect=[[], {}]) as api:
            a.publish_issue('rustcommons/glibc-provider', a.MARKER + '\nreport')
        self.assertEqual(api.call_args.args[:3], ('POST', 'rustcommons/glibc-provider', 'issues'))

    def test_closed_tracking_issue_reopened_without_duplicate(self):
        existing = dict(number=42, title=a.TITLE, user={'login': 'github-actions[bot]'}, body=a.MARKER + '\nold')
        with patch.object(a, 'github', side_effect=[[existing], {}]) as api:
            a.publish_issue('rustcommons/glibc-provider', a.MARKER + '\nupdated')
        self.assertEqual(api.call_args.args[:3], ('PATCH', 'rustcommons/glibc-provider', 'issues/42'))
        self.assertEqual(api.call_args.args[3]['state'], 'open')

    def test_user_issue_is_not_overwritten(self):
        user_issue = dict(number=42, title=a.TITLE, user={'login': 'owner'}, body=a.MARKER + '\nold')
        with patch.object(a, 'github', side_effect=[[user_issue], {}]) as api:
            a.publish_issue('rustcommons/glibc-provider', a.MARKER + '\nnew')
        self.assertEqual(api.call_args.args[0], 'POST')


if __name__ == '__main__':
    unittest.main()
