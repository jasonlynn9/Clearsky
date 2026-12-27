import ast, pathlib


def test_main_has_no_local_shadowing_of_modules():
    """A local 'from . import score' inside main() makes every 'score' in main() local and breaks the daily run."""
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("wxhist", "__main__.py").read_text()
    tree = ast.parse(src)
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    module_level = {a.asname or a.name for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    local = {a.asname or a.name for n in ast.walk(main) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert not (module_level & local), module_level & local
