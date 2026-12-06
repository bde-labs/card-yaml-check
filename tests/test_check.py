import json
import io
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from card_yaml_check import InputError, check_virtual_dir
from card_yaml_check.__main__ import main
from card_yaml_check.yaml_subset import parse


def cli(*args):
    return subprocess.run([sys.executable, '-B', '-m', 'card_yaml_check', *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def check(text, file='README.md', **files):
    if file == 'README.md': text = '---\n' + text + '\n---\n'
    return check_virtual_dir('virtual', {file: text, **files})[1]


def ids(findings): return [f['check_id'] for f in findings]


class Tests(unittest.TestCase):
    def test_cli_missing_dir_exits_2(self):
        r = cli(); self.assertEqual(r.returncode, 2); self.assertTrue(r.stderr)
    def test_cli_unknown_option_exits_2(self):
        for arg in ('--bogus', '--j', '--benchmark-i'): self.assertEqual(cli(arg, 'samples/good-model').returncode, 2)
    def test_cli_benchmark_id_missing_value_exits_2(self):
        for arg in ('--benchmark-id', '--benchmark-id='): self.assertEqual(cli(arg).returncode, 2)
    def test_cli_unreadable_or_missing_dir_exits_2(self):
        for p in ('not-present', 'samples/good-model/README.md'): self.assertEqual(cli(p).returncode, 2)
    def test_cli_good_model_sample_exits_0(self):
        self.assertIn('0 error(s), 0 warning(s), 0 info(s)', cli('samples/good-model').stdout)
        r = cli('--json', 'samples/good-model'); self.assertEqual(r.returncode, 0); self.assertEqual(json.loads(r.stdout)['findings'], [])
    def test_cli_bad_model_sample_exits_1(self):
        r = cli('--json', 'samples/bad-model'); self.assertEqual(r.returncode, 1)
        found = json.loads(r.stdout)
        self.assertEqual([(f['field'], f['check_id'], f['severity']) for f in found['findings']], [
            ('language', 'list-field-type', 'error'), ('datasets[0]', 'repo-id-format', 'error'),
            ('license', 'license-other-missing-details', 'warning'), ('base_model_relation', 'base-model-relation-invalid', 'error'),
            ('model-index[0].results[0].dataset.name', 'model-index-missing-field', 'error'),
            ('model-index[0].results[0].source.url', 'model-index-source-missing-url', 'error'),
            ('[0].dataset.task_id', 'eval-results-missing-field', 'error'), ('[0].date', 'eval-results-date-unquoted', 'warning'),
            ('[1].source.url', 'eval-results-source-missing-url', 'error')])
        self.assertEqual(found['summary'], {'directories': 1, 'errors': 7, 'warnings': 2, 'info': 0})
    def test_cli_good_dataset_sample_exits_0(self):
        r = cli('--json', '--benchmark-id', 'org/bench', 'samples/good-dataset')
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(data['directories'][0]['card_type'], 'dataset')
        self.assertEqual(data['findings'], [])
        self.assertEqual((data['summary']['errors'], data['summary']['warnings'], data['summary']['info']), (0, 0, 0))
    def test_cli_bad_dataset_sample_exits_1(self):
        r = cli('--benchmark-id', 'org/bench', 'samples/bad-dataset'); self.assertEqual(r.returncode, 1); self.assertIn('3 error(s)', r.stdout); self.assertNotIn('unknown-task-id', cli('samples/bad-dataset').stdout)
    def test_yaml_unsupported_constructs_warn_and_skip(self):
        for x in ('a: &a x', 'a: *a', '<<: x', 'a: !!str x', 'a: |', 'a: >', 'source: {name: x}', 'a: [[x]]', 'a: [x,\n y]', '%YAML 1.2', 'language: en\n?foo', 'language: en\n!foo', 'language: en\n&a', 'language: en\n{a: 1}', 'language: [en: English]', 'language: [en:]', 'language: [en:, fr]', 'language: [en: English: invalid]'):
            self.assertEqual(ids(check(x)), ['unsupported-yaml'], x)
        parsed, _ = parse('tags: [https://example.org/a, a:b, "en: English", "en:"]')
        self.assertEqual([item.value for item in parsed['tags']], ['https://example.org/a', 'a:b', 'en: English', 'en:'])

    def test_yaml_compact_mapping_multi_space_after_dash(self):
        entry = '-   dataset:\n      id: x\n      task_id: y\n    value: 0'
        self.assertEqual(ids(check(entry, '.eval_results/a.yaml')), ['missing-readme'])
        parsed, _ = parse(entry)
        self.assertEqual(parsed[0]['dataset']['id'].value, 'x')
        self.assertEqual(parsed[0]['dataset']['task_id'].value, 'y')
        self.assertEqual(parsed[0]['value'].value, 0)
        self.assertIn('yaml-syntax', ids(check('-   a: 1\n  b: 2')))
        for bad in ('- \ta: 1', '-\ta: 1', 'items:\n-\ta: 1', 'items:\n  -\ta: 1', '- a: 1\n-\tb: 2', '- -\ta: 1'):
            findings = check(bad)
            self.assertEqual([(f['check_id'], f['severity']) for f in findings], [('yaml-syntax', 'error')], bad)
    def test_yaml_duplicate_key_errors_and_continues(self):
        f = check('language: en\nlanguage: [en]\ntags: x'); self.assertEqual(ids(f).count('list-field-type'), 2); self.assertIn('duplicate-key', ids(f))
    def test_yaml_syntax_errors_and_allowlist_edge_cases(self):
        for x in ('a:\n\tb: x', 'a: "oops', 'a: "\\q"', 'a: [a, ]', '"unclosed: value', "'unclosed: value"): self.assertIn('yaml-syntax', ids(check(x)), x)
        self.assertEqual(check('language:\n- en\ntags: [x]\ndatasets:\n- org/name\nmetrics: [accuracy]'), [])
        self.assertEqual(check('a: https://example.org/run?a=1&b=2\nb: 95%\nc: n<1K\nd: 0\ne: 0.0\nf: "true"'), [])
        parsed, _ = parse('tags: [it\'s, say"hello, "quoted # value"] # comment\na: it\'s fine # comment\nb: say"hello # comment')
        self.assertEqual([item.value for item in parsed['tags']], ["it's", 'say"hello', 'quoted # value'])
        self.assertEqual(parsed['a'].value, "it's fine")
        self.assertEqual(parsed['b'].value, 'say"hello')
        digits = '9' * 5000
        parsed, _ = parse('a: ' + digits)
        self.assertEqual(parsed['a'].kind, 'int')
        self.assertEqual(parsed['a'].value % 1000000000, 999999999)
        with patch('sys.argv', ['card_yaml_check', 'virtual']), \
             patch('os.path.isdir', return_value=True), \
             patch('os.listdir', return_value=['README.md']), \
             patch('os.path.isfile', side_effect=lambda p: p.endswith('README.md')), \
             patch('builtins.open', unittest.mock.mock_open(read_data=('---\na: ' + digits + '\n---').encode())), \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 0)
    def test_unclosed_front_matter_and_invalid_utf8_exit_2(self):
        for data in ('---\na: b', b'\xff\xfe'):
            with self.assertRaises(InputError): check_virtual_dir('x', {'README.md': data})
            payload = data.encode() if isinstance(data, str) else data
            original_open = open
            def open_file(path, *args, **kwargs):
                if path == 'virtual/README.md': return io.BytesIO(payload)
                return original_open(path, *args, **kwargs)
            import os
            original_isdir, original_listdir, original_isfile = os.path.isdir, os.listdir, os.path.isfile
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch('sys.argv', ['card_yaml_check', 'samples/bad-model', 'virtual']), \
                 patch('os.path.isdir', side_effect=lambda p: p == 'virtual' or original_isdir(p)), \
                 patch('os.listdir', side_effect=lambda p: ['README.md'] if p == 'virtual' else original_listdir(p)), \
                 patch('os.path.isfile', side_effect=lambda p: p == 'virtual/README.md' or original_isfile(p)), \
                 patch('builtins.open', side_effect=open_file), redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(main(), 2)
            self.assertEqual(stdout.getvalue(), '')
            self.assertTrue(stderr.getvalue().startswith('error: '))
    def test_front_matter_missing_and_no_front_matter_info(self):
        self.assertIn('missing-readme', ids(check_virtual_dir('x', {})[1])); self.assertIn('no-front-matter', ids(check_virtual_dir('x', {'README.md': 'hello'})[1])); self.assertIn('front-matter-not-mapping', ids(check('- item'))); self.assertEqual(check(''), [])
        for files in ({'config.json': ''}, {'README.md': 'hello', 'config.json': ''}):
            self.assertIn('missing-library-name', ids(check_virtual_dir('x', files)[1]))
    def test_front_matter_list_keys_and_repo_ids(self):
        self.assertEqual(ids(check('language: en\ndatasets: x\nbuckets: x\nsize_categories: x')).count('list-field-type'), 4)
        self.assertEqual(ids(check('buckets: [Org Name, a/b/c, org/.., 1, my-bucket]')).count('repo-id-format'), 5)
        self.assertEqual(check('buckets: [org/my-bucket]\ndatasets: [my-dataset, org/my-dataset]'), [])
        self.assertEqual(ids(check('language: en\nsize_categories: x\ndatasets: [Org Name, a/b/c, org/.., 1]')).count('repo-id-format'), 4)
    def test_front_matter_license_rules(self):
        self.assertIn('license-other-missing-details', ids(check('license: other'))); self.assertIn('license-link-invalid', ids(check('license_link: bad')))
        self.assertEqual(ids(check('license_name: x\nlicense_link: LICENSE')).count('license-extra-without-other'), 2)
        self.assertIn('license-other-missing-details', ids(check('license: other\nlicense_name: x')))
        for link in ('LICENSE', 'LICENSE.md', 'https://example.org/lic'): self.assertNotIn('license-link-invalid', ids(check('license_link: ' + link)))
    def test_front_matter_base_model_release_date_and_config_json(self):
        self.assertIn('base-model-relation-invalid', ids(check('base_model_relation: wrong')))
        self.assertNotIn('missing-library-name', ids(check('configs: []', **{'config.json': ''})))
        self.assertNotIn('missing-library-name', ids(check('library_name: x', **{'config.json': ''})))
        self.assertIn('release-date-invalid', ids(check('release_date: 2026-01-01T12:00:00Z')))
        self.assertIn('base-model-relation-without-base', ids(check('base_model_relation: adapter')))
        for date in ('2026-01-01', '"2026-01-01T12:00:00Z"', '"2026-01-01T12:00:00+00:00"'): self.assertNotIn('release-date-invalid', ids(check('release_date: ' + date)))
        self.assertIn('release-date-invalid', ids(check('release_date: 2026-02-30'))); self.assertIn('missing-library-name', ids(check('', **{'config.json': ''})))
    def test_model_index_rules(self):
        self.assertIn('model-index-not-list', ids(check('model-index: x')))
        f = check('model-index:\n  - name: x\n    results:\n      - task:\n          type: x\n        dataset:\n          type: x\n          name: x\n        metrics:\n          - type: accuracy\n            value: 0'); self.assertEqual(f, [])
        for text, expected in (
            ('model-index:\n  - x', 'model-index-entry-not-mapping'),
            ('model-index:\n  - name: x', 'model-index-missing-field'),
            ('model-index:\n  - results:\n      - x', 'model-index-result-not-mapping'),
            ('model-index:\n  - name: x\n    verifyToken: x\n    results:\n      - verifyToken: x\n        source:\n          name: x\n        metrics:\n          - x\n          - type: "bad (type)"', 'model-index-metric-type-format')):
            self.assertIn(expected, ids(check(text)))
        f = check('model-index:\n  - name: x\n    verifyToken: x\n    results:\n      - verifyToken: x\n        source:\n          name: x\n        metrics:\n          - x\n          - type: "bad (type)"')
        self.assertEqual(ids(f).count('model-index-verify-token-placement'), 2)
        self.assertIn('model-index-source-missing-url', ids(f)); self.assertIn('model-index-metric-not-mapping', ids(f))
        fields = [x['field'] for x in f if x['check_id'] == 'model-index-missing-field']
        for suffix in ('.task.type', '.dataset.type', '.dataset.name', '.value'): self.assertTrue(any(x.endswith(suffix) for x in fields))
        missing_metrics = check('model-index:\n  - name: x\n    results:\n      - task:\n          type: x\n        dataset:\n          type: x\n          name: x')
        self.assertTrue(any(x['check_id'] == 'model-index-missing-field' and x['field'].endswith('.metrics') for x in missing_metrics))
        self.assertIn('model-index-missing-field', ids(check('model-index:\n  - name: x\n    results:\n      - metrics:\n          - value: 0')))
        valid = 'model-index:\n  - name: x\n    results:\n      - task:\n          type: x\n        dataset:\n          type: x\n          name: x\n        metrics:\n          - type: accuracy\n            value: 0.0\n            verifyToken: x'
        self.assertEqual(check(valid), [])
    def test_model_index_verify_token_in_any_non_metric_subtree(self):
        head = 'model-index:\n  - name: x\n    results:\n      - task:\n          type: x\n'
        tail = '        metrics:\n          - type: accuracy\n            value: 0\n'
        cases = (
            (head + '          verifyToken: x\n        dataset:\n          type: x\n          name: x\n' + tail, 'model-index[0].results[0].task.verifyToken'),
            (head + '        dataset:\n          type: x\n          name: x\n          verifyToken: x\n' + tail, 'model-index[0].results[0].dataset.verifyToken'),
            (head + '        dataset:\n          type: x\n          name: x\n        source:\n          url: x\n          verifyToken: x\n' + tail, 'model-index[0].results[0].source.verifyToken'),
            (head + '        dataset:\n          type: x\n          name: x\n          args:\n            - verifyToken: x\n' + tail, 'model-index[0].results[0].dataset.args[0].verifyToken'),
            (head + '        dataset:\n          type: x\n          name: x\n' + tail + '            args:\n              verifyToken: x\n', 'model-index[0].results[0].metrics[0].args.verifyToken'),
            ('model-index:\n  - name: x\n    extra:\n      verifyToken: x\n    results:\n      - task:\n          type: x\n        dataset:\n          type: x\n          name: x\n' + tail, 'model-index[0].extra.verifyToken'),
        )
        for text, field in cases:
            with self.subTest(field=field):
                f = check(text)
                self.assertEqual([(x['check_id'], x['field']) for x in f], [('model-index-verify-token-placement', field)])
        ok = head + '        dataset:\n          type: x\n          name: x\n' + tail + '            verifyToken: x\n'
        self.assertEqual(check(ok), [])

    def test_license_link_query_or_fragment_after_authority(self):
        for link in ('https://example.com?license=custom', 'https://example.com#license', 'http://example.com:8080?x=1', 'https://example.com/', 'https://example.com'):
            with self.subTest(link=link):
                self.assertNotIn('license-link-invalid', ids(check('license: other\nlicense_name: x\nlicense_link: "' + link + '"')))
        for link in ('https://', 'https://example.com x', 'ftp://example.com', 'https://exa mple.com', 'https://example.com@'):
            with self.subTest(link=link):
                self.assertIn('license-link-invalid', ids(check('license: other\nlicense_name: x\nlicense_link: "' + link + '"')))

    def test_eval_results_rules(self):
        self.assertIn('eval-results-not-list', ids(check('x: y', '.eval_results/a.yaml')))
        f = check('- dataset:\n    id: x\n    task_id: y\n  value: 0\n  date: 2026-01-01', '.eval_results/a.yaml'); self.assertIn('eval-results-date-unquoted', ids(f)); self.assertNotIn('eval-results-missing-field', ids(f))
        self.assertIn('eval-results-entry-not-mapping', ids(check('- x', '.eval_results/a.yaml')))
        f = check('- dataset:\n    revision: x\n  unknown: x', '.eval_results/a.yaml')
        self.assertEqual(ids(f).count('eval-results-missing-field'), 3); self.assertIn('eval-results-unknown-key', ids(f))
        base = '- dataset:\n    id: x\n    task_id: y\n    revision: r\n  value: 0\n  verifyToken: x\n  notes: x'
        for source in ('source:', 'source:\n    name: x', 'source:\n    user: x', 'source:\n    org: x'):
            self.assertIn('eval-results-source-missing-url', ids(check(base + '\n  ' + source, '.eval_results/a.yaml')))
        for date in ('"2026-01-01"', '"2026-01-01T12:00:00Z"', '"2026-01-01T12:00:00+00:00"'):
            self.assertEqual(ids(check(base + '\n  date: ' + date, '.eval_results/a.yaml')), ['missing-readme'])
        for date in ('2026-02-30', '2026-01-01T12:00:00Z'):
            self.assertIn('eval-results-date-invalid', ids(check(base + '\n  date: ' + date, '.eval_results/a.yaml')))
        self.assertIn('eval-results-nested-verify-token', ids(check(base + '\n  source:\n    url: x\n    verifyToken: x', '.eval_results/a.yaml')))
    def test_eval_yaml_and_cross_file_rules(self):
        self.assertIn('eval-yaml-not-mapping', ids(check('- x', 'eval.yaml')))
        files = {'eval.yaml': 'name: x\ndescription: x\ntasks:\n  - id: t1', '.eval_results/a.yaml': '- dataset:\n    id: org/bench\n    task_id: t2\n  value: 0'}
        self.assertIn('eval-results-unknown-task-id', ids(check_virtual_dir('x', files, 'org/bench')[1]))
        self.assertNotIn('eval-results-unknown-task-id', ids(check_virtual_dir('x', files, 'other')[1]))
        for target in ('eval.yaml', '.eval_results/a.yaml'):
            broken = dict(files); broken[target] += '\n' + ('name: duplicate' if target == 'eval.yaml' else '  value: 1')
            found = ids(check_virtual_dir('x', broken, 'org/bench')[1])
            self.assertIn('duplicate-key', found); self.assertNotIn('eval-results-unknown-task-id', found)
        self.assertIn('unsupported-yaml', ids(check('{}', 'eval.yaml')))
        self.assertEqual(ids(check('name: x', 'eval.yaml')).count('eval-yaml-missing-field'), 2)
        self.assertIn('eval-yaml-task-not-mapping', ids(check('tasks: [x]', 'eval.yaml')))
        self.assertIn('eval-yaml-missing-field', ids(check('tasks:\n  - split: test', 'eval.yaml')))
        self.assertEqual(ids(check('evaluation_framework: inspect-ai', 'eval.yaml')).count('eval-yaml-inspect-ai-missing'), 3)
        valid_inspect = 'name: x\ndescription: x\ntasks:\n  - id: t1\nevaluation_framework: inspect-ai\nfield_spec:\n  input: text\n  target: answer\n  choices: options\nsolvers: [x]\nscores: [x]'
        self.assertNotIn('eval-yaml-inspect-ai-missing', ids(check(valid_inspect, 'eval.yaml')))
        partial_inspect = 'name: x\ndescription: x\ntasks:\n  - id: t1\nevaluation_framework: inspect-ai\nfield_spec:\n  input: text\nsolvers: [x]\nscores: [x]'
        self.assertIn('eval-yaml-inspect-ai-missing', ids(check(partial_inspect, 'eval.yaml')))
        image_only_inspect = 'name: x\ndescription: x\ntasks:\n  - id: t1\nevaluation_framework: inspect-ai\nfield_spec:\n  input_image: img\nsolvers: [x]\nscores: [x]'
        self.assertIn('eval-yaml-inspect-ai-missing', ids(check(image_only_inspect, 'eval.yaml')))
        matched = dict(files); matched['.eval_results/a.yaml'] = matched['.eval_results/a.yaml'].replace('task_id: t2', 'task_id: t1')
        self.assertNotIn('eval-results-unknown-task-id', ids(check_virtual_dir('x', matched, 'org/bench')[1]))
        self.assertIn('eval-yaml-leaderboard-invalid', ids(check('leaderboard: x', 'eval.yaml')))
        self.assertIn('eval-yaml-leaderboard-invalid', ids(check('leaderboard:\n  base_models_only: "true"', 'eval.yaml')))
        self.assertNotIn('eval-yaml-leaderboard-invalid', ids(check('leaderboard:\n  base_models_only: true', 'eval.yaml')))


if __name__ == '__main__': unittest.main()
