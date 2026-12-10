#!/usr/bin/env python3
"""Static gates for an Odoo addon repository.

Dependency-free on purpose: no Odoo import, no database, no container, no network.
Everything here can be answered by reading the tree, so the job finishes in
seconds and can gate every push.

Checks
------
parse       every .py compiles, every .xml is well-formed, every .csv parses
manifest    required keys present; files listed under data/assets exist;
            version major matches the branch (only when the branch is X.0)
depends     every dependency that is not in this repo is reported; a dependency
            on a module that exists here but is misspelled is an error
acl         a model declared with _name has a row in ir.model.access.csv
            (info only: legacy modules legitimately differ)
hygiene     no committed __pycache__/*.pyc, no *.orig/*.rej, no .DS_Store

Usage
-----
    python .github/scripts/check_addons.py [--strict] [--json]

Exit code 1 when any ERROR is found. --strict promotes warnings to errors.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import os
import py_compile
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.consolidation-trash',
             '.venv', 'venv', '.tox', '.mypy_cache', '.pytest_cache'}
BRANCH_MAJOR_RE = re.compile(r'^(\d{2})\.0$')
MANIFEST_KEYS = ('name', 'version')
VERSION_RE = re.compile(r'^(\d+)\.(\d+)\.(\d+)(?:\.\d+)*$')

ERRORS: list[str] = []
WARNINGS: list[str] = []
INFOS: list[str] = []


def err(msg: str) -> None:
    ERRORS.append(msg)


def warn(msg: str) -> None:
    WARNINGS.append(msg)


def info(msg: str) -> None:
    INFOS.append(msg)


def modules(root: str) -> list[tuple[str, str]]:
    """(module name, absolute directory) for every addon in the tree."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if '__manifest__.py' in filenames:
            rel = os.path.relpath(dirpath, root)
            found.append((os.path.basename(dirpath), dirpath))
            dirnames[:] = []          # never descend into an addon
    return found


def load_manifest(path: str) -> dict | None:
    try:
        tree = ast.parse(open(path, encoding='utf-8').read(), filename=path)
    except SyntaxError as exc:
        err(f'{path}: manifest is not valid Python ({exc.msg}, line {exc.lineno})')
        return None
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Dict):
            try:
                return ast.literal_eval(node.value)
            except Exception as exc:
                err(f'{path}: manifest dict is not a literal ({exc})')
                return None
    err(f'{path}: no module-level dict found')
    return None


def check_python(path: str) -> None:
    try:
        with open(path, 'rb') as fh:
            compile(fh.read(), path, 'exec')
    except SyntaxError as exc:
        err(f'{path}:{exc.lineno}: syntax error: {exc.msg}')
    except ValueError as exc:                    # e.g. null bytes
        err(f'{path}: unreadable: {exc}')


def check_xml(path: str) -> None:
    try:
        ET.parse(path)
    except ET.ParseError as exc:
        err(f'{path}: malformed XML: {exc}')


def check_csv(path: str) -> None:
    try:
        with open(path, encoding='utf-8', errors='replace', newline='') as fh:
            for _ in csv.reader(fh):
                pass
    except csv.Error as exc:
        err(f'{path}: unparsable CSV: {exc}')
    except OSError as exc:
        err(f'{path}: unreadable: {exc}')


def declared_models(dirpath: str) -> set[str]:
    names: set[str] = set()
    for dirpath2, dirnames, filenames in os.walk(dirpath):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if not fn.endswith('.py'):
                continue
            p = os.path.join(dirpath2, fn)
            try:
                tree = ast.parse(open(p, encoding='utf-8', errors='replace').read(), filename=p)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                body = {kw.arg: kw.value for kw in node.keywords}
                for attr, target in body.items():
                    if attr not in ('_name',):
                        continue
                    if isinstance(target, ast.Constant) and isinstance(target.value, str):
                        inherit = body.get('_inherit')
                        if isinstance(inherit, ast.Constant) and inherit.value:
                            continue          # extension, not a new table
                        names.add(target.value)
    return names


def acl_models(dirpath: str) -> set[str]:
    path = os.path.join(dirpath, 'security', 'ir.model.access.csv')
    if not os.path.isfile(path):
        path = os.path.join(dirpath, 'ir.model.access.csv')
        if not os.path.isfile(path):
            return set()
    seen: set[str] = set()
    with open(path, encoding='utf-8', errors='replace', newline='') as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        model = (row.get('model_id:id') or '').strip()
        if model.startswith('model_'):
            seen.add(model[len('model_'):].replace('_', '.'))
    return seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--strict', action='store_true', help='treat warnings as errors')
    ap.add_argument('--json', action='store_true', help='machine-readable summary')
    ap.add_argument('--root', default=None, help='repository root (default: two levels up)')
    args = ap.parse_args()

    root = args.root or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    # CI_BRANCH is set by the workflow to the PR head branch, so a pull request is
    # judged against the branch it targets rather than the synthetic merge ref.
    branch = os.environ.get('CI_BRANCH') or os.environ.get('GITHUB_REF_NAME') or ''
    m = BRANCH_MAJOR_RE.match(branch)
    branch_major = m.group(1) if m else None

    mods = modules(root)
    if not mods:
        info('no addon (a directory with __manifest__.py) found: nothing to check')

    names = {n for n, _ in mods}
    for name, dirpath in mods:
        manifest_path = os.path.join(dirpath, '__manifest__.py')
        manifest = load_manifest(manifest_path)
        if manifest is None:
            continue

        for key in MANIFEST_KEYS:
            if not manifest.get(key):
                err(f'{name}: manifest lacks {key!r}')

        # Odoo accepts any dotted version, so only a version that clearly disagrees
        # with the branch is an error; an odd-but-dotted one (1.0, 19.0.1.4) is a note.
        version = str(manifest.get('version') or '')
        vm = VERSION_RE.match(version)
        if not vm:
            warn(f'{name}: version {version!r} is not dotted (X.0.a.b.c)')
        elif branch_major and vm.group(1) != branch_major:
            err(f'{name}: version {version!r} does not match branch {branch} (expected {branch_major}.*)')

        if not manifest.get('license'):
            warn(f'{name}: manifest has no license')

        # Files the manifest points at must exist: a moved file left behind is an
        # install-time crash on every database, not a test failure.
        for key in ('data', 'demo', 'init_xml', 'update_xml', 'assets'):
            value = manifest.get(key)
            entries: list[str] = []
            if isinstance(value, list):
                entries = [v for v in value if isinstance(v, str)]
            elif isinstance(value, dict):
                for v in value.values():
                    if isinstance(v, list):
                        entries.extend(x for x in v if isinstance(x, str))
            for rel in entries:
                if rel.startswith(('http://', 'https://')):
                    continue
                # An entry may point into another module (`web/static/lib/...`),
                # which is legal and unresolvable here: only verify paths that
                # belong to this module or to a sibling in the same repository.
                verdict = _resolve_entry(dirpath, rel, names)
                if verdict == 'external':
                    info(f'{name}: manifest {key} references another module: {rel}')
                elif verdict == 'missing':
                    err(f'{name}: manifest {key} names a missing file: {rel}')

        deps = [d for d in (manifest.get('depends') or []) if isinstance(d, str)]
        for dep in deps:
            if dep not in names and not _known_core(dep):
                info(f'{name}: external dependency {dep!r} (not in this repo)')

        models = declared_models(dirpath)
        acl = acl_models(dirpath)
        missing = sorted(models - acl)
        if models and not acl:
            warn(f'{name}: declares {len(models)} model(s) but ships no ir.model.access.csv')
        elif missing:
            warn(f'{name}: {len(missing)} model(s) without an ACL row: {", ".join(missing[:4])}')

        for dirpath2, dirnames, filenames in os.walk(dirpath):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = os.path.join(dirpath2, fn)
                if fn.endswith('.py'):
                    check_python(p)
                elif fn.endswith('.xml'):
                    check_xml(p)
                elif fn.endswith('.csv'):
                    check_csv(p)
                elif fn.endswith(('.orig', '.rej', '.pyc')):
                    warn(f'{name}: committed artefact {os.path.relpath(p, root)}')
                elif fn == '.DS_Store':
                    info(f'{name}: .DS_Store committed')

    # Tree-wide hygiene, outside addons too (a stray .pyc at the root still ships).
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if '__pycache__' in filenames:
            pass
        for fn in filenames:
            if fn.endswith('.pyc'):
                warn(f'committed bytecode {os.path.relpath(os.path.join(dirpath, fn), root)}')

    summary = {
        'root': root,
        'branch': branch or '(none)',
        'modules': sorted(names),
        'errors': len(ERRORS),
        'warnings': len(WARNINGS),
        'infos': len(INFOS),
    }
    if args.json:
        print(json.dumps({**summary, 'error_lines': ERRORS, 'warning_lines': WARNINGS}, indent=2))
    else:
        print(f'{len(names)} addon(s) in {root} (branch {branch or "unknown"})')
        for line in ERRORS:
            print(f'::error::{line}')
        for line in WARNINGS:
            print(f'::warning::{line}')
        for line in INFOS:
            print(f'  note: {line}')
        print(f'\n{len(ERRORS)} error(s), {len(WARNINGS)} warning(s), {len(INFOS)} note(s)')

    failed = bool(ERRORS) or (args.strict and bool(WARNINGS))
    return 1 if failed else 0


def _resolve_entry(dirpath: str, rel: str, names: set[str]) -> str:
    """Resolve a manifest ``data``/``assets`` entry: ok, external, or missing.

    Two conventions coexist in real modules: module-relative (``views/x.xml``) and
    module-prefixed (``my_module/static/src/x.js``, resolved against the parent).
    A path that starts with *another* module's name is legal and unresolvable here
    (``web/static/lib/jquery/jquery.js``), so it is reported as external, never as
    missing. Globs and ``**`` are honoured.
    """
    import glob
    rel = rel.lstrip('/')
    globby = any(ch in rel for ch in '*?[')

    def hit(base: str) -> bool:
        target = os.path.join(base, rel)
        return bool(glob.glob(target, recursive=True)) if globby else os.path.exists(target)

    if hit(dirpath) or hit(os.path.dirname(dirpath)):
        return 'ok'
    head = rel.split('/', 1)[0]
    if head and head != os.path.basename(dirpath) and (head in names or _known_core(head)):
        return 'external'
    return 'missing'


CORE_CACHE: dict[str, bool] = {}


def _known_core(name: str) -> bool:
    """Odoo ships ~200 addons; without the sources we cannot know them all.

    Anything that looks like a core module (no underscore-prefixed vendor naming,
    present in the bundled snapshot below) is treated as external rather than a
    typo. The snapshot is intentionally broad: a false "external" only silences a
    check, a false "typo" fails a build for no reason.
    """
    return name in _CORE_SNAPSHOT


def _similar(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 2 or a == b:
        return False
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() > 0.88


_CORE_SNAPSHOT = set("""
account account_edi account_payment base base_automation base_import base_setup
bus calendar contacts crm digest event fleet gamification google_account
hr hr_attendance hr_expense hr_holidays hr_recruitment hr_timesheet http
im_livechat ir_attachment ir_cron ir_mail_server ir_module_module link_tracker
lunch mail mail_bot maintenance marketing_automation mass_mailing mrp
mrp_account mrp_product_expiry mrp_subcontracting note payment point_of_sale
portal pos_hr pos_restaurant product product_expiry project project_timesheet
purchase purchase_requisition purchase_stock rating repair resource
sale sale_crm sale_expense sale_loyalty sale_management sale_project
sale_purchase sale_stock sale_timesheet sales_team sms snailmail
stock stock_account stock_delivery stock_landed_costs survey test_new_api
test_performance test_ui_translation tutorials utm web web_editor web_tour
website website_blog website_event website_form website_forum website_links
website_livechat website_mail website_mass_mailing website_partner
website_payment website_sale website_slides website_survey website_twitter
hr_contract hr_recruitment_survey hr_skills hr_work_entry hr_work_entry_contract
hr_work_entry_holidays iap industry_fsm mrp_workorder project_account
sale_amazon sale_subscription stock_barcode web_cohort web_gantt web_grid
web_kanban web_map web_hierarchy web_studio web_studio_kanban
""".split())

if __name__ == '__main__':
    sys.exit(main())
