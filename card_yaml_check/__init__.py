"""Offline checks for card metadata."""
import datetime
import re
from .yaml_subset import Scalar, ParseError, parse


class InputError(Exception):
    pass


def val(x):
    return x.value if isinstance(x, Scalar) else None


def string(x):
    return isinstance(x, Scalar) and x.kind == 'str' and bool(x.value)


def scalar_value(x):
    return isinstance(x, Scalar) and x.kind != 'null'


def nonempty(x):
    return bool(x.value) if isinstance(x, Scalar) else bool(x)


def date_ok(x):
    if not isinstance(x, Scalar): return False
    if x.kind == 'date': return True
    if x.kind != 'str' or not x.quoted: return False
    match = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})(?:[Tt](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|([+-])(\d{2}):(\d{2}))?)?', x.value)
    if not match: return False
    try:
        datetime.date(*map(int, match.group(1, 2, 3)))
        if match.group(4) and (int(match.group(4)) > 23 or int(match.group(5)) > 59 or int(match.group(6)) > 59): return False
        if match.group(8) and (int(match.group(8)) > 23 or int(match.group(9)) > 59): return False
        return True
    except ValueError: return False


def check_virtual_dir(dir_label, files, benchmark_id=None):
    """Check a mapping of relative paths to text or bytes without disk access."""
    label = dir_label.rstrip('/') or '/'
    def path(p): return (label.rstrip('/') + '/' + p) if label != '/' else '/' + p
    findings = []; checked = []; card_type = 'model'; duplicate_files = set()
    def add(file, field, check, severity, message):
        findings.append(dict(path=path(file), field=field, check_id=check, severity=severity, message=message))
    def read(file):
        checked.append(path(file))
        try:
            raw = files[file]
            return raw.decode('utf-8') if isinstance(raw, bytes) else raw
        except UnicodeDecodeError as exc: raise InputError('invalid UTF-8 in ' + path(file)) from exc
    def load(file, text):
        try:
            data, duplicates = parse(text)
            if duplicates: duplicate_files.add(file)
            for key in duplicates: add(file, key, 'duplicate-key', 'error', 'duplicate mapping key')
            return data, True
        except ParseError as exc:
            add(file, '$', exc.check, 'warning' if exc.check == 'unsupported-yaml' else 'error', str(exc))
            return None, False
    readme = 'README.md'
    if readme not in files:
        add(readme, '$', 'missing-readme', 'info', 'README.md is missing')
        if 'config.json' in files: add(readme, 'library_name', 'missing-library-name', 'info', 'model with config.json should specify library_name')
    else:
        text = read(readme).replace('\r\n', '\n').replace('\r', '\n').split('\n')
        if text[0].rstrip(' \t') != '---':
            add(readme, '$', 'no-front-matter', 'info', 'README.md has no front matter')
            if 'config.json' in files: add(readme, 'library_name', 'missing-library-name', 'info', 'model with config.json should specify library_name')
        else:
            end = next((i for i in range(1, len(text)) if text[i].rstrip(' \t') == '---'), None)
            if end is None: raise InputError('unclosed front matter in ' + path(readme))
            data, clean = load(readme, '\n'.join(text[1:end]))
            if clean:
                if data is None: data = {}
                if not isinstance(data, dict): add(readme, '$', 'front-matter-not-mapping', 'error', 'front matter must be a mapping')
                else:
                    card_type = 'dataset' if any(k in data for k in ('task_categories', 'configs', 'dataset_info')) else 'model'
                    lists = ('language', 'tags', 'datasets', 'metrics', 'buckets', 'task_categories', 'task_ids', 'source_datasets', 'size_categories', 'annotations_creators', 'language_creators', 'language_details')
                    for key in lists:
                        if key in data and not isinstance(data[key], list): add(readme, key, 'list-field-type', 'error', key + ' must be a YAML list')
                        if key in ('datasets', 'buckets') and isinstance(data.get(key), list):
                            pattern = r'[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*' if key == 'buckets' else r'[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?'
                            expected_fmt = "'org/name'" if key == 'buckets' else "'name' or 'org/name'"
                            for i, x in enumerate(data[key]):
                                if not string(x) or not re.fullmatch(pattern, val(x)) or '..' in val(x): add(readme, f'{key}[{i}]', 'repo-id-format', 'error', f'{key} entry must match {expected_fmt}')
                    lic = data.get('license'); other = val(lic) == 'other' or isinstance(lic, list) and any(val(x) == 'other' for x in lic)
                    if other:
                        missing = [k for k in ('license_name', 'license_link') if not string(data.get(k))]
                        if missing: add(readme, 'license', 'license-other-missing-details', 'warning', "license is 'other' but missing " + ', '.join(missing))
                    if 'license_link' in data:
                        link = val(data['license_link'])
                        if not isinstance(link, str) or not (link in ('LICENSE', 'LICENSE.md') or re.fullmatch(r'https?://[A-Za-z0-9.-]+(?::[0-9]+)?(?:[/?#][^\s]*)?', link)):
                            add(readme, 'license_link', 'license-link-invalid', 'error', 'license_link must be a valid URL or license file')
                    if not other:
                        for k in ('license_name', 'license_link'):
                            if k in data: add(readme, k, 'license-extra-without-other', 'info', k + " is present without license 'other'")
                    if 'base_model_relation' in data:
                        if val(data['base_model_relation']) not in ('adapter', 'merge', 'quantized', 'finetune'): add(readme, 'base_model_relation', 'base-model-relation-invalid', 'error', 'base_model_relation must be one of adapter, merge, quantized, finetune')
                        base = data.get('base_model')
                        if base is None or base == [] or isinstance(base, Scalar) and base.value in (None, ''): add(readme, 'base_model_relation', 'base-model-relation-without-base', 'warning', 'base_model_relation requires base_model')
                    if 'release_date' in data and not date_ok(data['release_date']): add(readme, 'release_date', 'release-date-invalid', 'error', 'release_date must be a valid ISO 8601 date or datetime')
                    if card_type == 'model' and 'config.json' in files and (data.get('library_name') is None or isinstance(data['library_name'], Scalar) and data['library_name'].value in (None, '')): add(readme, 'library_name', 'missing-library-name', 'info', 'model with config.json should specify library_name')
                    if 'model-index' in data: model_index(data['model-index'], readme, add)
    evaluation = None; eval_clean = False
    if 'eval.yaml' in files:
        evaluation, eval_clean = load('eval.yaml', read('eval.yaml'))
        if eval_clean: eval_yaml(evaluation, 'eval.yaml', add)
    result_files = sorted(k for k in files if k.startswith('.eval_results/') and '/' not in k[len('.eval_results/'):] and k.endswith('.yaml'))
    results = []
    for file in result_files:
        data, clean = load(file, read(file))
        results.append((file, data, clean))
        if clean: eval_results(data, file, add)
    if benchmark_id and eval_clean and 'eval.yaml' not in duplicate_files and not any(f in duplicate_files for f, _, _ in results) and isinstance(evaluation, dict) and isinstance(evaluation.get('tasks'), list) and results and all(c for _, _, c in results):
        ids = {val(t.get('id')) for t in evaluation['tasks'] if isinstance(t, dict) and string(t.get('id'))}
        for file, data, _ in results:
            if isinstance(data, list):
                for i, entry in enumerate(data):
                    dataset = entry.get('dataset') if isinstance(entry, dict) else None
                    if isinstance(dataset, dict) and val(dataset.get('id')) == benchmark_id and string(dataset.get('task_id')) and val(dataset['task_id']) not in ids:
                        task = val(dataset['task_id']); add(file, f'[{i}].dataset.task_id', 'eval-results-unknown-task-id', 'error', f"task_id '{task}' is not defined in eval.yaml tasks for benchmark '{benchmark_id}'")
    return {'path': dir_label, 'card_type': card_type, 'files_checked': checked}, findings


def misplaced_verify_tokens(obj, path, role):
    """Return the paths of verifyToken keys in a model-index entry or result.

    verifyToken is valid only as a direct key of a metric item
    (results[j].metrics[k].verifyToken). The walk for an entry skips the
    items of a results list, because each result is walked on its own.
    The walk uses an explicit stack, so deep nesting cannot recurse too far.
    """
    found = []
    stack = [(obj, path, role)]
    while stack:
        node, p, kind = stack.pop()
        children = []
        if isinstance(node, dict):
            for key, child in node.items():
                q = p + '.' + key
                if key == 'verifyToken' and kind != 'metric': found.append(q)
                if kind == 'entry' and key == 'results' and isinstance(child, list): continue
                if kind == 'result' and key == 'metrics' and isinstance(child, list):
                    children.extend((item, q + f'[{k}]', 'metric') for k, item in enumerate(child))
                else:
                    children.append((child, q, None))
        elif isinstance(node, list):
            children.extend((item, p + f'[{i}]', None) for i, item in enumerate(node))
        stack.extend(reversed(children))
    return found


def model_index(data, file, add):
    def err(field, msg): add(file, field, 'model-index-missing-field', 'error', msg)
    if not isinstance(data, list): add(file, 'model-index', 'model-index-not-list', 'error', 'model-index must be a list'); return
    for i, entry in enumerate(data):
        p = f'model-index[{i}]'
        if not isinstance(entry, dict): add(file, p, 'model-index-entry-not-mapping', 'error', 'model-index entry must be a mapping'); continue
        if not string(entry.get('name')): err(p + '.name', 'model-index entry requires name')
        for field in misplaced_verify_tokens(entry, p, 'entry'): add(file, field, 'model-index-verify-token-placement', 'warning', 'verifyToken belongs in a metric')
        if not isinstance(entry.get('results'), list): err(p + '.results', 'model-index entry requires results'); continue
        for j, result in enumerate(entry['results']):
            q = p + f'.results[{j}]'
            if not isinstance(result, dict): add(file, q, 'model-index-result-not-mapping', 'error', 'model-index result must be a mapping'); continue
            for field in misplaced_verify_tokens(result, q, 'result'): add(file, field, 'model-index-verify-token-placement', 'warning', 'verifyToken belongs in a metric')
            for parent, child in (('task', 'type'), ('dataset', 'type'), ('dataset', 'name')):
                obj = result.get(parent)
                if not isinstance(obj, dict) or not string(obj.get(child)): err(q + '.' + parent + '.' + child, 'model-index result requires ' + parent + '.' + child)
            if not isinstance(result.get('metrics'), list): err(q + '.metrics', 'model-index result requires metrics')
            if 'source' in result and (not isinstance(result['source'], dict) or not string(result['source'].get('url'))): add(file, q + '.source.url', 'model-index-source-missing-url', 'error', 'source requires source.url')
            for k, metric in enumerate(result.get('metrics') if isinstance(result.get('metrics'), list) else []):
                m = q + f'.metrics[{k}]'
                if not isinstance(metric, dict): add(file, m, 'model-index-metric-not-mapping', 'error', 'metric must be a mapping'); continue
                if not string(metric.get('type')): err(m + '.type', 'model-index metric requires type')
                elif any(c in val(metric['type']) for c in ' ()'): add(file, m + '.type', 'model-index-metric-type-format', 'warning', 'metric type has unusual formatting')
                if not scalar_value(metric.get('value')): err(m + '.value', 'model-index metric requires value')


def eval_results(data, file, add):
    if not isinstance(data, list): add(file, '$', 'eval-results-not-list', 'error', '.eval_results root must be a list'); return
    def nested(obj, p):
        if isinstance(obj, dict):
            for key, v in obj.items():
                q = p + '.' + key
                if key == 'verifyToken': add(file, q, 'eval-results-nested-verify-token', 'warning', 'verifyToken belongs at entry level')
                nested(v, q)
        elif isinstance(obj, list):
            for i, v in enumerate(obj): nested(v, p + f'[{i}]')
    for i, entry in enumerate(data):
        p = f'[{i}]'
        if not isinstance(entry, dict): add(file, p, 'eval-results-entry-not-mapping', 'error', '.eval_results entry must be a mapping'); continue
        for key in entry:
            if key not in ('dataset', 'value', 'verifyToken', 'date', 'source', 'notes'): add(file, p + '.' + key, 'eval-results-unknown-key', 'info', 'unknown entry key')
        ds = entry.get('dataset')
        for k in ('id', 'task_id'):
            if not isinstance(ds, dict) or not string(ds.get(k)): add(file, p + '.dataset.' + k, 'eval-results-missing-field', 'error', '.eval_results entry requires dataset.' + k)
        if not scalar_value(entry.get('value')): add(file, p + '.value', 'eval-results-missing-field', 'error', '.eval_results entry requires value')
        if 'source' in entry and (not isinstance(entry['source'], dict) or not string(entry['source'].get('url'))): add(file, p + '.source.url', 'eval-results-source-missing-url', 'error', 'source requires source.url')
        if 'date' in entry:
            d = entry['date']
            if isinstance(d, Scalar) and d.kind == 'date': add(file, p + '.date', 'eval-results-date-unquoted', 'warning', 'date should be a quoted ISO 8601 string, not an unquoted YAML date')
            elif not date_ok(d): add(file, p + '.date', 'eval-results-date-invalid', 'error', 'date must be a quoted ISO 8601 string')
        for key, v in entry.items(): nested(v, p + '.' + key)


def eval_yaml(data, file, add):
    if not isinstance(data, dict): add(file, '$', 'eval-yaml-not-mapping', 'error', 'eval.yaml root must be a mapping'); return
    for key in ('name', 'description', 'tasks'):
        if not (isinstance(data.get(key), list) if key == 'tasks' else string(data.get(key))): add(file, key, 'eval-yaml-missing-field', 'error', 'eval.yaml requires ' + key)
    for i, task in enumerate(data.get('tasks') if isinstance(data.get('tasks'), list) else []):
        p = f'tasks[{i}]'
        if not isinstance(task, dict): add(file, p, 'eval-yaml-task-not-mapping', 'error', 'task must be a mapping')
        elif not string(task.get('id')): add(file, p + '.id', 'eval-yaml-missing-field', 'error', 'task requires id')
    if val(data.get('evaluation_framework')) == 'inspect-ai':
        fs = data.get('field_spec')
        for k, valid in (('field_spec', isinstance(fs, dict) and all(string(fs.get(x)) for x in ('input', 'target', 'choices'))), ('solvers', nonempty(data.get('solvers'))), ('scores', nonempty(data.get('scores')))):
            if not valid: add(file, k, 'eval-yaml-inspect-ai-missing', 'error', "evaluation_framework 'inspect-ai' requires " + k)
    if 'leaderboard' in data:
        board = data['leaderboard']
        if not isinstance(board, dict): add(file, 'leaderboard', 'eval-yaml-leaderboard-invalid', 'error', 'leaderboard must be a mapping')
        elif 'base_models_only' in board and (not isinstance(board['base_models_only'], Scalar) or board['base_models_only'].kind != 'bool'): add(file, 'leaderboard.base_models_only', 'eval-yaml-leaderboard-invalid', 'error', 'base_models_only must be a boolean')
