"""Guards for the Qt-only build (the Tkinter build was retired)."""
import ast
import builtins
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = sorted(p for p in glob.glob(os.path.join(ROOT, "VDS_*.py")))
SPECS = sorted(glob.glob(os.path.join(ROOT, "VDS_*.spec")))
LEGACY = ("#10182e", "#a8d8ff", "#1a2550", "#2a3560", "#dde6f0",
          "#e8eff8", "#b0c4de", "#4a6080", "#9d9db8", "#16213a")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_app_scripts_exist():
    assert APPS, "no VDS_*.py app script found"
    assert len(APPS) == len(SPECS)


def test_no_tkinter_left():
    for name in ("header_manager.py", "theme_manager.py", "logo_handler.py",
                 "partner_theme_runtime.py", "native_titlebar.py"):
        assert not os.path.exists(os.path.join(ROOT, name)), f"Tk module {name} came back"
    for path in APPS + glob.glob(os.path.join(ROOT, "*_qt.py")):
        src = _read(path)
        assert not re.search(r"^\s*(import|from)\s+tkinter", src, re.M), \
            f"{os.path.basename(path)} imports tkinter"


def test_no_qt_suffix_left():
    for path in APPS + SPECS + [os.path.join(ROOT, ".github", "workflows", "build.yml")]:
        assert "_Qt" not in _read(path).replace("_qt", ""), f"_Qt name left in {path}"


def test_specs_build_their_own_script():
    for spec in SPECS:
        app = os.path.splitext(os.path.basename(spec))[0]
        src = _read(spec)
        assert f"['{app}.py']" in src
        assert f"name='{app}'" in src
        assert "'tkinter'" in src, "spec must keep excluding tkinter"


def test_live_boot_splash_wired():
    for path in APPS:
        src = _read(path)
        assert "show_boot_splash" in src and ".finish(" in src, \
            f"{os.path.basename(path)}: live loading splash not wired"


def test_no_legacy_palette():
    for path in APPS:
        src = _read(path)
        for legacy in LEGACY:
            assert legacy not in src, f"{os.path.basename(path)}: legacy color {legacy}"


def test_app_scripts_import_clean():
    """Module-level NameError (missing import) must not return."""
    for app in APPS:
        tree = ast.parse(_read(app))
        defined = set(dir(builtins)) | {"__file__", "__name__", "__doc__"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                defined |= {(a.asname or a.name).split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                defined |= {(a.asname or a.name) for a in node.names if a.name != "*"}
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined.add(node.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                defined.add(node.id)
            elif isinstance(node, ast.arg):
                defined.add(node.arg)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                defined.add(node.name)
        used = {n.id for n in ast.walk(tree)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        missing = sorted(used - defined)
        assert not missing, f"{os.path.basename(app)}: undefined names {missing}"


def test_each_app_has_its_own_icon():
    for spec in SPECS:
        app = os.path.splitext(os.path.basename(spec))[0]
        assert os.path.exists(os.path.join(ROOT, app + ".ico")), f"{app}.ico missing"
        assert f"icon='{app}.ico'" in _read(spec)
        assert f'ICON_ICO_NAME = "{app}.ico"' in _read(os.path.join(ROOT, app + ".py"))
