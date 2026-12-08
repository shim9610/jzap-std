#!/usr/bin/env python3
"""Exhaustive Kani campaign over the internal-children merge and steal cases.

Issue #16 unit 3, owner decision of 2026-12-08 (docs/premise-proofs.md,
"Owner decisions of 2026-12-08: `Send`/`Sync` direction and the B-tree
internal-children forms", item 2). The internal-children forms of
`node::merge`, `node::steal_left` and `node::steal_right` verify in Kani only
with the separator index and both child occupancies fixed. This script
prepares the exhaustive campaign over every such case; running it on paid
machines needs the owner's explicit go-ahead at that time. Nothing here
changes a row's disposition: a complete campaign is evidence the owner may
later attach to the rule text.

Cases. `case_admitted(kind, index, left, right)` in
src/collections/btree_map/local_fact_proofs.rs is the joint range (kind 0
merge, 1 steal from the left, 2 steal from the right). Its compacted body is
pinned by scripts/btree_local.py (`CASE_RANGE`) together with its Python
reading `btree_local.case_admitted`, which `cases()` enumerates: 726 merge
cases and 1,331 cases per steal, 3,388 in all. `check_cases` refuses a list
that is not exactly that range (a missing, extra or repeated case).

One case is one run. For a case the runner writes a file with the four
constants `CASE_KIND`, `CASE_INDEX`, `CASE_LEFT`, `CASE_RIGHT`, and runs

    JZAP_BTREE_CASE=<that file> RUSTFLAGS="--cfg jzap_btree_case" \\
    cargo kani --lib --exact --harness \\
        collections::btree_map::proofs::local::campaign::campaign_case \\
        -Z unstable-options --solver kissat --cbmc-args --object-bits 10

in its own target directory. The harness (`campaign_case`, pinned by
btree_local.CAMPAIGN) runs the same step body as the free-word harnesses at a
free height above zero, with the parent count free above the index. A run
counts as `pass` only on Kani's complete success line with at least one cover
property satisfied (a fixed case can make the other cover unsatisfiable);
anything else (failure, out of memory, timeout, tool
error) is recorded as such and is not a pass.

Results. One JSON line per finished case in the result file, keyed by the
case id; a rerun skips the ids already recorded with outcome `pass`
(`--retry` reruns the other outcomes too). Several machines may run disjoint
shards (`--shard k/n`) into their own result files; `--summary` merges any
number of files and reports the campaign complete only when every case of
the range has a `pass` line made on the same source digest.

Measured on one 4-core, 15 GB machine on 2026-12-08: a fixed case of merge
takes about 14 minutes and of a steal 17 to 19 minutes with Kissat, at 7 to
8 GB (CBMC). The whole range is therefore on the order of 900 machine-hours;
run one case per machine with at least 16 GB, or two per 32 GB machine.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import resource
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import btree_local  # noqa: E402

HARNESS = 'collections::btree_map::proofs::local::campaign::campaign_case'
KINDS = {0: 'merge', 1: 'steal-left', 2: 'steal-right'}
EXPECTED = {0: 726, 1: 1331, 2: 1331}
SOURCES = [btree_local.FACTS, btree_local.HARNESSES, 'src/collections/btree_map/node.rs']
OUT = ROOT / 'target/btree-campaign'


def cases():
    """Every case of the pinned range, in a fixed order."""
    return [dict(id=f'{KINDS[k]}-i{i:02d}-l{l:02d}-r{r:02d}', kind=k, index=i, left=l, right=r)
            for k in range(3) for i in range(11) for l in range(12) for r in range(12)
            if btree_local.case_admitted(k, i, l, r)]


def check_cases(listed):
    """Refuse a case list that is not exactly the pinned range."""
    ids = [case['id'] for case in listed]
    assert len(ids) == len(set(ids)), 'a case is listed twice'
    expected = {case['id']: case for case in cases()}
    assert set(ids) == set(expected), ('case list is not the range', sorted(set(expected) - set(ids))[:5],
                                       sorted(set(ids) - set(expected))[:5])
    for case in listed:
        assert case == expected[case['id']], ('case words changed', case['id'])
    counts = {k: sum(1 for case in listed if case['kind'] == k) for k in KINDS}
    assert counts == EXPECTED, counts
    return len(ids)


def source_digest(root=ROOT):
    data = b''.join(name.encode() + b'\0' + (Path(root) / name).read_bytes() for name in SOURCES)
    return hashlib.sha256(data).hexdigest()


def tool_versions():
    def first_line(command):
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[0]
        except (OSError, IndexError, subprocess.SubprocessError):
            return 'unavailable'
    kani_home = Path.home() / '.kani'
    cbmc = sorted(kani_home.glob('kani-*/bin/cbmc'))
    return dict(kani=first_line(['cargo', 'kani', '--version']),
                cbmc=first_line([str(cbmc[-1]), '--version']) if cbmc else 'unavailable',
                kissat=first_line(['kissat', '--version']),
                rustc=first_line(['rustc', '--version']),
                machine=platform.machine(), system=platform.system())


def case_file(case, directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (case['id'] + '.rs')
    path.write_text(f"const CASE_KIND: usize = {case['kind']};\nconst CASE_INDEX: usize = {case['index']};\n"
                    f"const CASE_LEFT: usize = {case['left']};\nconst CASE_RIGHT: usize = {case['right']};\n")
    return path


def command():
    return ['cargo', 'kani', '--lib', '--exact', '--harness', HARNESS, '-Z', 'unstable-options',
            '--solver', 'kissat', '--cbmc-args', '--object-bits', '10']


def environment(path, target):
    return dict(os.environ, JZAP_BTREE_CASE=str(path.resolve()), RUSTFLAGS='--cfg jzap_btree_case',
                CARGO_TARGET_DIR=str(target))


def outcome(code, log, timed_out):
    if timed_out:
        return 'timeout'
    # The step bodies have two covers; a fixed case can make one of them
    # unsatisfiable (index 10, or a nonzero left child), so a pass needs at
    # least one satisfied cover: the success path was reached.
    covers = re.findall(r'(\d+) of (\d+) cover properties satisfied', log)
    if (code == 0 and 'VERIFICATION:- SUCCESSFUL' in log
            and 'Complete - 1 successfully verified harnesses, 0 failures, 1 total.' in log
            and covers and all(int(done) >= 1 for done, _ in covers)):
        return 'pass'
    if 'out of memory' in log:
        return 'out-of-memory'
    if 'error[E' in log or 'error: could not compile' in log:
        return 'build-error'
    if 'VERIFICATION:- FAILED' in log:
        return 'fail'
    return 'tool-error'


def run_case(case, out, timeout):
    path = case_file(case, out / 'cases')
    log_path = out / 'logs' / (case['id'] + '.log')
    log_path.parent.mkdir(parents=True, exist_ok=True)
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    started = time.time()
    timed_out = False
    with log_path.open('w') as log:
        process = subprocess.Popen(command(), cwd=ROOT, env=environment(path, out / 'target'), stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, 9)
            code = process.wait()
            timed_out = True
    text = log_path.read_text()
    return dict(case, outcome=outcome(code, text, timed_out), exit_code=code, seconds=round(time.time() - started, 1),
                peak_child_rss_mb=round(max(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, before) / 1024),
                log=str(log_path))


def recorded(paths):
    lines = {}
    for path in paths:
        path = Path(path)
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get('outcome') == 'pass' or row['id'] not in lines:
                    lines[row['id']] = row
    return lines


def shard(listed, spec):
    k, n = (int(part) for part in spec.split('/'))
    assert 0 <= k < n, spec
    return [case for position, case in enumerate(listed) if position % n == k]


def summary(paths, digest):
    rows = recorded(paths)
    listed = cases()
    passed = [case['id'] for case in listed
              if rows.get(case['id'], {}).get('outcome') == 'pass' and rows[case['id']].get('source') == digest]
    other = {}
    for case in listed:
        row = rows.get(case['id'])
        key = 'not run' if row is None else ('stale source' if row.get('source') != digest else row['outcome'])
        if key != 'pass':
            other[key] = other.get(key, 0) + 1
    return dict(cases=len(listed), passed=len(passed), other=other, complete=len(passed) == len(listed),
                source=digest, note='A complete campaign is evidence only; no row changes without the owner.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--list', action='store_true', help='print the case ids and exit')
    parser.add_argument('--dry-run', action='store_true', help='print the cases and commands of the shard, run nothing')
    parser.add_argument('--run', action='store_true', help='run the cases of the shard (paid runs need the owner)')
    parser.add_argument('--only', action='append', default=[], help='run only this case id (repeatable)')
    parser.add_argument('--shard', default='0/1', help='k/n: this machine runs every n-th case from k')
    parser.add_argument('--results', type=Path, default=OUT / 'results.jsonl')
    parser.add_argument('--retry', action='store_true', help='rerun recorded cases whose outcome is not pass')
    parser.add_argument('--timeout', type=int, default=3600, help='seconds per case')
    parser.add_argument('--summary', type=Path, nargs='*', help='merge result files and report')
    args = parser.parse_args()
    btree_local.check()
    listed = cases()
    check_cases(listed)
    digest = source_digest()
    if args.summary is not None:
        print(json.dumps(summary(args.summary or [args.results], digest), indent=1))
        return 0
    if args.list:
        print('\n'.join(case['id'] for case in listed))
        return 0
    selected = shard(listed, args.shard)
    if args.only:
        selected = [case for case in listed if case['id'] in set(args.only)]
        assert len(selected) == len(set(args.only)), 'unknown case id'
    done = recorded([args.results])
    todo = [case for case in selected
            if not (case['id'] in done and done[case['id']].get('source') == digest
                    and (done[case['id']]['outcome'] == 'pass' or not args.retry))]
    if args.dry_run or not args.run:
        print(json.dumps(dict(shard=args.shard, selected=len(selected), to_run=len(todo), source=digest,
                              command=command(), environment=dict(RUSTFLAGS='--cfg jzap_btree_case',
                                                                  JZAP_BTREE_CASE='<case file>',
                                                                  CARGO_TARGET_DIR=str(OUT / 'target')),
                              first=[case['id'] for case in todo[:5]]), indent=1))
        return 0
    versions = tool_versions()
    args.results.parent.mkdir(parents=True, exist_ok=True)
    for case in todo:
        row = run_case(case, OUT, args.timeout)
        row.update(source=digest, tools=versions, finished=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
        with args.results.open('a') as stream:
            stream.write(json.dumps(row) + '\n')
        print(row['id'], row['outcome'], row['seconds'], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
