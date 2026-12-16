"""Catch arity mistakes in the Blender scene builders before a render job does.

Blender scripts only fail at runtime, so a 45-minute CI job is an expensive way
to discover that a call gained one positional argument too many.
"""
from __future__ import annotations

import ast
import builtins
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
Bpy_FREE = {"config.py", "render.py", "make_captions.py", "qc.py", "finalize.py",
            "make_narration.py", "make_audio.py", "make_docs.py", "make_assets.py",
            "export_blend.py", "draw.py"}


def _local_arities(tree):
    out = {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            out[n.name] = (len(n.args.args), n.args.vararg is not None,
                           {a.arg for a in n.args.args})
    return out


@pytest.mark.parametrize("path", sorted(SCRIPTS.glob("*.py")),
                         ids=lambda p: p.name)
def test_local_calls_do_not_exceed_arity(path):
    tree = ast.parse(path.read_text())
    arity = _local_arities(tree)
    bad = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)):
            continue
        hit = arity.get(n.func.id)
        if not hit:
            continue
        total, varargs, names = hit
        if len(n.args) > total and not varargs:
            bad.append((n.lineno, n.func.id, len(n.args), total))
        for kw in n.keywords:
            if kw.arg and kw.arg not in names:
                bad.append((n.lineno, n.func.id, "kw:" + kw.arg, sorted(names)))
    assert not bad, (path.name, bad)


def test_no_undefined_obvious_helpers_in_scene_modules():
    """Every Name called in a scene module is defined locally or imported."""
    for name in ("sets.py", "characters.py", "fx.py", "cinema.py", "shots.py"):
        tree = ast.parse((SCRIPTS / name).read_text())
        defined = {n.name for n in ast.walk(tree) if isinstance(
            n, (ast.FunctionDef, ast.ClassDef))}
        imported = set()
        for n in tree.body:
            if isinstance(n, ast.Import):
                imported.update(a.asname or a.name.split(".")[0] for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                imported.update(a.asname or a.name for a in n.names)
        assigned = {n.id for n in ast.walk(tree)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        safe = defined | imported | assigned | set(dir(builtins)) | {
            "bpy", "math", "random", "os", "json", "Vector", "SETS", "config"}
        calls = {n.func.id for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not (calls - safe), (name, sorted(calls - safe))


def test_cross_module_calls_match_known_arity():
    """Calls into draw.py/sets.py from other scene modules must fit the signature."""
    modules = ["draw.py", "sets.py", "characters.py", "fx.py", "cinema.py",
               "shots.py"]
    sig = {}
    trees = {}
    for name in modules:
        tree = ast.parse((SCRIPTS / name).read_text())
        trees[name] = tree
        for n in tree.body:
            if isinstance(n, ast.FunctionDef):
                args = n.args.args
                required = len(args) - len(n.args.defaults)
                sig.setdefault(n.name, (required, len(args),
                                        n.args.vararg is not None,
                                        {a.arg for a in args}))
    bad = []
    for name, tree in trees.items():
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)):
                continue
            hit = sig.get(n.func.id)
            if not hit:
                continue
            req, total, varargs, kw_names = hit
            if len(n.args) > total and not varargs:
                bad.append((name, n.lineno, n.func.id, len(n.args), total))
            if len(n.args) < req and not n.keywords and not varargs:
                bad.append((name, n.lineno, n.func.id, f"need>={req}",
                            len(n.args)))
            for kw in n.keywords:
                if kw.arg and kw.arg not in kw_names:
                    bad.append((name, n.lineno, n.func.id, "kw:" + kw.arg))
    assert not bad, bad[:20]
