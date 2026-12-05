import argparse
import json
import os
import sys
from . import InputError, check_virtual_dir


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--benchmark-id')
    parser.add_argument('directories', nargs='+')
    args = parser.parse_args()
    if args.benchmark_id == '': parser.error('--benchmark-id must not be empty')
    directories = []; findings = []
    try:
        for directory in args.directories:
            if not os.path.isdir(directory): raise InputError('not a directory: ' + directory)
            # Listing detects unreadable directories as well as missing inputs.
            names = os.listdir(directory)
            files = {}
            for name in ('README.md', 'eval.yaml'):
                p = os.path.join(directory, name)
                if name in names and os.path.isfile(p):
                    with open(p, 'rb') as f: files[name] = f.read()
            if os.path.isfile(os.path.join(directory, 'config.json')): files['config.json'] = b''
            result_dir = os.path.join(directory, '.eval_results')
            if os.path.isdir(result_dir):
                for name in sorted(os.listdir(result_dir)):
                    p = os.path.join(result_dir, name)
                    if name.endswith('.yaml') and os.path.isfile(p):
                        with open(p, 'rb') as f: files['.eval_results/' + name] = f.read()
            info, found = check_virtual_dir(directory, files, args.benchmark_id)
            directories.append(info); findings.extend(found)
    except (OSError, InputError) as exc:
        print('error: ' + str(exc), file=sys.stderr); return 2
    summary = {'directories': len(directories), 'errors': sum(f['severity'] == 'error' for f in findings), 'warnings': sum(f['severity'] == 'warning' for f in findings), 'info': sum(f['severity'] == 'info' for f in findings)}
    if args.json: print(json.dumps({'directories': directories, 'findings': findings, 'summary': summary}))
    else:
        for f in findings: print("{path}:{field} {check_id} {severity}: {message}".format(**f))
        print('Summary: {directories} dir(s), {errors} error(s), {warnings} warning(s), {info} info(s)'.format(**summary))
    return 1 if summary['errors'] else 0


if __name__ == '__main__': sys.exit(main())
