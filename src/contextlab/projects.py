"""Projetos locais: configuração por nome e leitura de execuções preservadas.

Não substitui o manifesto nem o executor científico. Os projetos de aprendizado
usam os mesmos validadores; a matriz principal continua no fluxo por manifesto.
"""
from __future__ import annotations

import ast
import json
import re
import tempfile
from pathlib import Path

from .manifest import ManifestError, load_config, safe_file


RESERVED = {"create", "projects", "plan", "doctor", "prepare", "validate", "freeze",
            "run", "review", "report", "serve", "help"}
_EXCLUDED = {"tests", "test", "reference", "tutorial", "runs", "__pycache__",
             ".venv", "venv", ".git", "build", "dist", "node_modules"}


def _registered_id(folder: Path) -> str | None:
    """Nome do projeto cadastrado em folder/contextlab.json, sem validar o resto."""
    path = folder / "contextlab.json"
    if not path.is_file() or path.is_symlink():
        return None
    try:
        projects = json.loads(path.read_text(encoding="utf-8")).get("projects") or []
        return projects[0].get("id") if len(projects) == 1 else None
    except (OSError, ValueError, AttributeError):
        return None


def project_folder(name: str, cwd: Path | None = None, *, creating: bool = False) -> Path:
    """Localiza a pasta do cadastro do projeto NOME.

    No próprio projeto: a pasta atual, ou uma acima dela, com um contextlab.json
    cujo projeto se chama NOME. Em projects/NOME/: o formato dos projetos
    didáticos. Em create, sem projects/NOME/, a pasta atual recebe o cadastro.
    """
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name) or name in RESERVED:
        raise ManifestError("Use um nome como cambio ou meu-projeto, diferente dos comandos do ContextLab.")
    start = (cwd or Path.cwd()).resolve()
    for parent in (start, *start.parents):
        if _registered_id(parent) == name:
            return parent
    projects = next((parent / "projects" for parent in (start, *start.parents)
                     if (parent / "projects").is_dir()), None)
    if projects is not None:
        folder = projects / name
        if projects.is_symlink() or folder.is_symlink():
            raise ManifestError("A pasta de projetos não pode ser um link simbólico.")
        if folder.is_dir():
            return folder
        if creating and start == projects.parent:
            raise ManifestError(f"Coloque primeiro o código da aplicação em {folder}, ou rode o comando "
                                "dentro da pasta do seu projeto.")
    if creating:
        if (start / "contextlab.json").exists():
            raise ManifestError(f"Esta pasta já tem um cadastro ({_registered_id(start) or 'inválido'}); "
                                "nenhum arquivo foi sobrescrito.")
        return start
    raise ManifestError(f"Projeto {name} não encontrado. Rode o comando dentro da pasta onde fez "
                        f"contextlab create {name} (ou de uma subpasta), ou use projects/{name}/.")


def in_place(folder: Path) -> bool:
    """O projeto foi cadastrado na própria pasta, e não em projects/NOME/."""
    return folder.parent.name != "projects"


def code_root(folder: Path, config: dict) -> Path:
    """Pasta de onde partem os imports: a do cadastro ou uma subpasta dela (--root)."""
    return Path(config["projects"][0]["root"])


def _check_project(folder: Path, config: dict) -> None:
    if config["phase"] == "main" or len(config["projects"]) != 1:
        raise ManifestError("Este atalho atende demo/pilot de um projeto. Para a matriz principal, use o fluxo por manifesto.")
    project = config["projects"][0]
    root, base = Path(project["root"]), folder.resolve()
    if (not in_place(folder) and project["id"] != folder.name) or (root != base and base not in root.parents):
        raise ManifestError("O id deve coincidir com a pasta em projects/, e root deve ficar dentro da pasta do cadastro.")


def read_project(folder: Path) -> dict:
    path = safe_file(folder, "contextlab.json")
    config = load_config(path)
    _check_project(folder, config)
    return config


def save_project(folder: Path, config: dict, *, replace: bool = False) -> Path:
    """Validate before changing the public file; create never overwrites it."""
    destination = folder / "contextlab.json"
    if destination.is_symlink():
        raise ManifestError("A configuração não pode ser um link simbólico.")
    serialized = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", dir=folder, encoding="utf-8") as temporary:
        temporary.write(serialized)
        temporary.flush()
        checked = load_config(temporary.name)
        _check_project(folder, checked)
        if replace:
            # Keep the original untouched if validation fails.
            from .manifest import write_json
            write_json(destination, config)
        else:
            with destination.open("x", encoding="utf-8") as stream:
                stream.write(serialized)
    return destination


_SECRET = re.compile(r"(^\.env|\.(pem|key|p12|pfx|crt|cer|jks|keystore|sqlite3?|db|log|pyc|pyo)$|^id_(rsa|dsa|ecdsa|ed25519)"
                     r"|secret|credential|password|token)", re.IGNORECASE)
_DATA_LIMIT = 5 * 1024 * 1024


def package_data(code: Path, source: str) -> list[str]:
    """Arquivos de dados dentro dos pacotes Python (fontes, templates, JSON...).

    O código pode abri-los ao ser importado; sem eles, a avaliação quebra antes do teste.
    Ficam só em evaluation_include: o agente não os vê. Segredos e arquivos grandes ficam de fora.
    """
    result = []
    for path in sorted((code / source).rglob("*")):
        relative = path.relative_to(code)
        if (not path.is_file() or path.is_symlink() or path.suffix == ".py"
                or any(part in _EXCLUDED or part.startswith(".") for part in relative.parts)
                or _SECRET.search(path.name) or path.stat().st_size > _DATA_LIMIT):
            continue
        # Só dentro de pacotes: pastas como staticfiles/ ou media/ não são lidas na importação.
        package = path.parent
        while package != code and not (package / "__init__.py").is_file():
            package = package.parent
        if package != code:
            result.append(relative.as_posix())
    return result


def unreadable_files(folder: Path, paths: list[str]) -> list[str]:
    """Arquivos Python que a versão do Python em uso não consegue interpretar."""
    result = []
    for relative in paths:
        if not relative.endswith(".py"):
            continue
        try:
            ast.parse((folder / relative).read_text(encoding="utf-8"))
        except (SyntaxError, ValueError, UnicodeDecodeError):
            result.append(relative)
    return result


def discover_targets(folder: Path) -> list[dict]:
    source = folder / "src" if (folder / "src").is_dir() else folder
    result = []
    for path in sorted(source.rglob("*.py")):
        relative = path.relative_to(folder)
        if any(part in _EXCLUDED or part.startswith(".") for part in relative.parts):
            continue
        safe_file(folder, relative.as_posix())
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        module_parts = list(path.relative_to(source).with_suffix("").parts)
        if module_parts[-1] == "__init__":
            module_parts.pop()
        if not module_parts or any(not part.isidentifier() for part in module_parts):
            continue
        for node in tree.body:
            nodes = [(node, node.name)] if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else []
            if isinstance(node, ast.ClassDef):
                nodes = [(method, f"{node.name}.{method.name}") for method in node.body
                         if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))]
            for function, symbol in nodes:
                if function.body[0].lineno == function.lineno:
                    continue
                identifier = re.sub(r"[^a-zA-Z0-9_-]", "_", symbol.replace(".", "-"))
                if not identifier[0].isalnum():
                    identifier = "alvo" + identifier
                result.append({"id": identifier, "path": relative.as_posix(),
                               "symbol": symbol, "import": ".".join(module_parts) + ":" + symbol})
    return result


def new_config(folder: Path, targets: list[dict], references: dict[str, list[str]], *, mode: str,
               conditions: list[str], repetitions: int, model: str | None = None,
               fixture_dir: str = "tutorial", image: str = "contextlab-evaluator:local",
               project_id: str | None = None, root: str = ".") -> dict:
    """Cadastro inicial. folder recebe contextlab.json e runs/; o código parte de folder/root."""
    project_id = project_id or folder.name
    code = (folder / root).resolve()
    if mode == "demo":
        for target in targets:
            relative = f"{fixture_dir}/{project_id}__{target['id']}.py"
            if not (folder / relative).is_file():
                raise ManifestError(f"O modo demo usa um teste já escrito em {relative}, que não existe. "
                                    "Para o Codex gerar os testes, use --mode pilot.")
            safe_file(folder, relative)
        agents = [{"id": "fixture", "kind": "fixture", "fixture_dir": fixture_dir}]
    else:
        if not model or model == "SUBSTITUA_PELO_MODELO_CODEX":
            raise ManifestError("Informe o identificador do modelo do Codex com --model.")
        agents = [{"id": "codex", "kind": "codex", "model": model}]
    all_references = sorted({r for target in targets for r in references[target["id"]]})
    for reference in all_references:
        safe_file(code, reference.split("::")[0])
    source = "src" if (code / "src").is_dir() else "."
    # Enumerate actual production files. Do not offer tests or the tutorial to A.
    production = sorted({t["path"] for t in discover_targets(code)})
    for path in (code / source).rglob("*.py"):
        relative = path.relative_to(code)
        if not any(part in _EXCLUDED or part.startswith(".") for part in relative.parts):
            production.append(relative.as_posix())
    production = sorted(set(production))
    # A visão de A só oferece arquivos que o Python do ContextLab consegue ler.
    # Os ilegíveis (sintaxe de uma versão mais nova, por exemplo) continuam na
    # avaliação, que usa o código completo do projeto.
    readable = [path for path in production if path not in unreadable_files(code, production)]
    return {"schema_version": 1, "phase": mode, "seed": 42,
            "conditions": conditions, "repetitions": repetitions,
            "limits": {"context_chars": 30000, "tool_calls": 20,
                       "generation_seconds": 120, "evaluation_seconds": 20},
            "agents": agents,
            "evaluation": {"backend": "local" if mode == "demo" else "docker", "image": image},
            "projects": [{"id": project_id, "root": root, "source_roots": [source],
                          "include": readable,
                          "evaluation_include": sorted(set(production + package_data(code, source)
                                                           + [r.split("::")[0] for r in all_references])),
                          "targets": [{**target, "reference_tests": references[target["id"]], "defects": []}
                                      for target in targets]}]}


def unique_ids(targets: list[dict]) -> list[dict]:
    """Funções de mesmo nome em arquivos diferentes ganham o caminho no id."""
    counts: dict[str, int] = {}
    for target in targets:
        counts[target["id"]] = counts.get(target["id"], 0) + 1
    result = []
    for target in targets:
        if counts[target["id"]] > 1:
            prefix = re.sub(r"[^a-zA-Z0-9_-]", "_", target["path"].removesuffix(".py")).strip("_")
            target = {**target, "id": f"{prefix}-{target['id']}"}
        result.append(target)
    return result


def missing_files_hint(validation: Path, config: dict) -> list[str]:
    """Arquivos do projeto que a validação tentou abrir em /project e não estavam na cópia avaliada."""
    from .manifest import selected_files
    project = config["projects"][0]
    root = Path(project["root"])
    copied = {f.relative_to(root).as_posix() for f in selected_files(project)}
    found = []
    for log in sorted(validation.rglob("*.log")):
        if log.is_symlink():
            continue
        for match in re.finditer(r"/project/([^\s'\"`:,)]+)", log.read_text(errors="replace")):
            relative = match.group(1).rstrip(".")
            candidate = root / relative
            if (relative not in copied and relative not in found and ".." not in Path(relative).parts
                    and candidate.is_file() and not candidate.is_symlink()):
                found.append(relative)
    return found


def runs_folder(folder: Path) -> Path:
    result = folder / "runs"
    if result.is_symlink():
        raise ManifestError("runs/ não pode ser um link simbólico.")
    return result


def batch_folder(folder: Path, batch: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", batch):
        raise ManifestError("Identificador de lote inválido.")
    result = runs_folder(folder) / batch
    if result.is_symlink() or not result.is_dir():
        raise ManifestError("Lote não encontrado neste projeto.")
    return result


def attempts(folder: Path) -> list[dict]:
    """Read existing reports; listing never re-evaluates or writes report files."""
    from .reporting import read_report
    rows = []
    for batch in sorted(runs_folder(folder).glob("*/")):
        if batch.is_symlink():
            continue
        results = batch / "results"
        if not (results / "run.json").is_file():
            continue
        if results.is_symlink():
            raise ManifestError("Diretório de resultados não pode ser um link simbólico.")
        report = read_report(results)
        for row in report["rows"]:
            rows.append({**row, "attempt_id": f"{batch.name}/{row['order']:02}", "batch": batch.name})
    return rows


def find_attempt(folder: Path, identifier: str) -> Path:
    try:
        batch, order = identifier.split("/")
        if not order.isdecimal():
            raise ValueError
        results = batch_folder(folder, batch) / "results"
        if results.is_symlink():
            raise ManifestError("Diretório de resultados não pode ser um link simbólico.")
        header = json.loads(safe_file(results, "run.json").read_text())
        row = next(row for row in header["plan"] if row["order"] == int(order))
        return safe_file(results, row["id"] + "/record.json").parent
    except ManifestError:
        raise
    except (ValueError, StopIteration) as exc:
        raise ManifestError("Use o ID completo exibido por runs, no formato lote/01.") from exc
