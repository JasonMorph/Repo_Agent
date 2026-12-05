#!/usr/bin/env python3
"""Read GitHub repository metadata and preview documentation changes."""
import argparse
import difflib
import json
from pathlib import Path
import re
import subprocess
import sys

FIELDS = 'nameWithOwner,isPrivate,isArchived,isFork,isEmpty,defaultBranchRef,url'
DOCUMENTS = ('README.md', 'AGENTS.md', 'CHANGELOG.md', '.gitignore')
IGNORE_RULES = ('.env', '.env.*', '!.env.example', '*.pem', '*.key')


def gh(*args):
    result = subprocess.run(
        ['gh', *args], capture_output=True, text=True, timeout=60, check=False
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'GitHub CLI failed.')
    return json.loads(result.stdout)


def audit(owner, limit):
    repositories = gh('repo', 'list', owner, '--limit', str(limit + 1), '--json', FIELDS)
    records = []
    for repo in repositories[:limit]:
        branch = repo['defaultBranchRef'] or {}
        records.append({
            'repository': repo['nameWithOwner'],
            'url': repo['url'],
            'private': repo['isPrivate'],
            'archived': repo['isArchived'],
            'fork': repo['isFork'],
            'empty': repo['isEmpty'],
            'default_branch': branch.get('name'),
        })
    return {'owner': owner, 'truncated': len(repositories) > limit, 'repositories': records}


def plan(directory):
    if not directory.is_dir():
        raise ValueError('Посочи съществуваща директория.')
    git = subprocess.run(
        ['git', '-C', str(directory), 'rev-parse', '--show-toplevel'],
        capture_output=True, text=True, timeout=10, check=False,
    )
    if git.returncode or Path(git.stdout.strip()).resolve() != directory.resolve():
        raise ValueError('Посочи кореновата директория на локално Git хранилище.')
    print('Липсващи файлове: ' + (', '.join(
        name for name in DOCUMENTS if not (directory / name).is_file()
    ) or 'няма'), file=sys.stderr)
    path = directory / '.gitignore'
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('.gitignore трябва да е обикновен файл.')
    before = path.read_text(encoding='utf-8') if path.exists() else ''
    rules = set(before.splitlines())
    if set(IGNORE_RULES) <= rules:
        return
    additions = [rule for rule in IGNORE_RULES if rule not in rules]
    # Keep the optional example exception after any newly added secret rules.
    if '!.env.example' in rules and '.env.*' in additions:
        additions.append('!.env.example')
    after = before + ('\n' if before and not before.endswith('\n') else '')
    after += '\n'.join(additions) + '\n'
    diff = difflib.unified_diff(
        before.splitlines(), after.splitlines(),
        fromfile='a/.gitignore' if path.exists() else '/dev/null',
        tofile='b/.gitignore', n=0, lineterm='',
    )
    for line in diff:
        print(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    audit_args = commands.add_parser('audit', help='List repository metadata as JSON')
    audit_args.add_argument('owner')
    audit_args.add_argument('--limit', type=int, default=100)
    plan_args = commands.add_parser('plan', help='Preview changes to a local repository')
    plan_args.add_argument('directory', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'audit':
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}', args.owner):
                parser.error('Невалидно име на GitHub потребител или организация.')
            if not 1 <= args.limit <= 999:
                parser.error('--limit трябва да е между 1 и 999.')
            print(json.dumps(audit(args.owner, args.limit), ensure_ascii=False, indent=2))
        else:
            plan(args.directory)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
