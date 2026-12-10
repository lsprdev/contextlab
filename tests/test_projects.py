import json
from pathlib import Path

import pytest

from contextlab.cli import main
from contextlab.manifest import ManifestError
from contextlab.projects import attempts, find_attempt, project_folder, read_project


@pytest.fixture
def project(tmp_path, monkeypatch):
    folder = tmp_path / "projects/simples"
    for name in ("src", "tests", "tutorial"):
        (folder / name).mkdir(parents=True)
    (folder / "src/calculo.py").write_text("def somar(a, b):\n    return a + b\n")
    source = "from calculo import somar\n\ndef test_soma():\n    assert somar(2, 3) == 5\n"
    (folder / "tests/test_calculo.py").write_text(source)
    (folder / "tutorial/simples__somar.py").write_text(source)
    monkeypatch.chdir(tmp_path)
    return folder


def register():
    return main(["create", "simples", "--target", "src/calculo.py:somar",
                 "--reference", "tests/test_calculo.py", "--mode", "demo",
                 "--conditions", "L", "--repetitions", "1"])


def test_create_links_project_function_and_sources_without_overwriting(project):
    assert register() == 0
    saved = (project / "contextlab.json").read_bytes()
    config = read_project(project)
    unit = config["projects"][0]
    assert unit["targets"][0]["import"] == "calculo:somar"
    assert unit["include"] == ["src/calculo.py"]
    assert "tests/test_calculo.py" in unit["evaluation_include"]
    assert "tutorial/simples__somar.py" not in unit["evaluation_include"]
    assert register() == 2
    assert (project / "contextlab.json").read_bytes() == saved


def test_create_keeps_unreadable_files_out_of_agent_view_but_in_evaluation(project, capsys):
    # Sintaxe que nenhuma versão aceita representa um arquivo de Python mais novo.
    (project / "src/novo.py").write_text("try:\n    pass\nexcept A B:\n    pass\n")
    assert register() == 0
    unit = read_project(project)["projects"][0]
    assert "src/novo.py" not in unit["include"]
    assert "src/novo.py" in unit["evaluation_include"]
    output = capsys.readouterr().out
    assert "não conseguiu ler 1 arquivo(s)" in output and "src/novo.py" in output
    assert main(["simples", "context", "--condition", "A"]) == 0


def test_interactive_pilot_create_asks_for_codex_login_path(project, monkeypatch):
    questions = []

    def ask(console, label, *, default=None, choices=None):
        questions.append(label)
        return default

    monkeypatch.setattr("contextlab.project_cli._ask", ask)
    monkeypatch.setattr("contextlab.project_cli.sys.stdin.isatty", lambda: True)
    assert main(["create", "simples", "--target", "src/calculo.py:somar", "--reference", "tests/test_calculo.py",
                 "--mode", "pilot", "--conditions", "L", "--repetitions", "1", "--model", "modelo-x"]) == 0
    assert questions == ["Arquivo de login do Codex (criado por codex login)"]
    assert read_project(project)["agents"][0]["auth_file"] == str(Path("~/.codex/auth.json").expanduser())


def test_create_invalid_reference_leaves_no_config(project):
    assert main(["create", "simples", "--target", "src/calculo.py:somar",
                 "--reference", "tests/ausente.py", "--mode", "demo",
                 "--conditions", "L", "--repetitions", "1"]) == 2
    assert not (project / "contextlab.json").exists()


def test_create_accepts_private_function_name(project):
    (project / "src/calculo.py").write_text("def _somar(a, b):\n    return a + b\n")
    (project / "tutorial/simples__alvo_somar.py").write_text(
        "from calculo import _somar\n\ndef test_soma():\n    assert _somar(2, 3) == 5\n")
    assert main(["create", "simples", "--target", "src/calculo.py:_somar",
                 "--reference", "tests/test_calculo.py", "--mode", "demo",
                 "--conditions", "L", "--repetitions", "1"]) == 0
    target = read_project(project)["projects"][0]["targets"][0]
    assert target["symbol"] == "_somar"
    assert target["import"] == "calculo:_somar"


def test_lookup_from_subdirectory_and_name_validation(project, monkeypatch):
    monkeypatch.chdir(project / "src")
    assert project_folder("simples") == project
    for name in ("../simples", "run", "/tmp", "Com Espaço"):
        with pytest.raises(ManifestError):
            project_folder(name)


def test_rejects_symlink_to_other_project(project):
    (project.parent / "atalho").symlink_to(project, target_is_directory=True)
    with pytest.raises(ManifestError, match="simbólico"):
        project_folder("atalho")


def test_configure_updates_plan_and_keeps_previous_when_invalid(project):
    assert register() == 0
    assert main(["simples", "configure", "--conditions", "L", "R", "A",
                 "--repetitions", "3"]) == 0
    from contextlab.manifest import plan
    assert len(plan(read_project(project))) == 9
    saved = (project / "contextlab.json").read_bytes()
    assert main(["simples", "configure", "--mode", "demo", "--conditions", "L",
                 "--repetitions", "0"]) == 2
    assert (project / "contextlab.json").read_bytes() == saved


def test_pilot_uses_codex_and_docker_without_calling_model(project, monkeypatch):
    assert register() == 0
    import contextlab.adapters
    monkeypatch.setattr(contextlab.adapters, "run_agent", lambda *a: pytest.fail("Modelo não deve ser chamado"))
    assert main(["simples", "configure", "--mode", "pilot", "--model", "modelo-teste",
                 "--conditions", "L", "--repetitions", "1"]) == 0
    config = read_project(project)
    assert config["evaluation"]["backend"] == "docker"
    assert config["agents"] == [{"id": "codex", "kind": "codex", "model": "modelo-teste"}]
    assert main(["simples", "plan"]) == 0
    assert main(["simples", "context", "--condition", "A"]) == 0


def test_run_requires_explicit_local_authorization(project):
    assert register() == 0
    assert main(["simples", "run"]) == 2
    assert not (project / "runs").exists()


def test_setup_prepares_configured_image_without_changing_mode_or_running_tests(project, monkeypatch, capsys):
    assert register() == 0
    saved = (project / "contextlab.json").read_bytes()
    calls = []
    monkeypatch.setattr("contextlab.environment.setup_image", lambda folder, config, console, recipe, context:
                        calls.append((folder, config["evaluation"]["image"], recipe)) or calls.append(context))
    import contextlab.runner
    monkeypatch.setattr(contextlab.runner, "execute", lambda *a, **k: pytest.fail("setup não executa tentativas"))
    assert main(["simples", "setup"]) == 0
    assert calls == [(project, "contextlab-evaluator:local", None), project.resolve()]
    assert (project / "contextlab.json").read_bytes() == saved
    assert not (project / "runs").exists()
    assert "continua em demo local" in capsys.readouterr().out


def test_run_listing_review_and_resume_preserve_submission(project, capsys):
    assert register() == 0
    assert main(["simples", "run", "--trusted-local"]) == 0
    rows = attempts(project)
    assert len(rows) == 1
    assert rows[0]["approval"] == "pending_review"
    assert rows[0]["collected"] == 1
    path = find_attempt(project, rows[0]["attempt_id"])
    submitted = (path / "test_generated.py").read_bytes()
    before = {p: p.read_bytes() for p in (project / "runs").rglob("*") if p.is_file()}
    assert main(["simples", "runs"]) == 0
    assert rows[0]["attempt_id"] in capsys.readouterr().out
    assert main(["simples", "show", rows[0]["attempt_id"]]) == 0
    shown = capsys.readouterr().out
    assert "1 passou" in shown
    assert "test_soma" in shown
    assert "Aguardando revisão" in shown
    assert main(["simples", "show", rows[0]["attempt_id"], "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["approval"] == "pending_review"
    assert main(["simples", "show", rows[0]["attempt_id"], "--code"]) == 0
    assert "Código entregue" in capsys.readouterr().out
    assert before == {p: p.read_bytes() for p in (project / "runs").rglob("*") if p.is_file()}
    assert main(["simples", "review", rows[0]["attempt_id"], "--reviewer", "Teste automatizado",
                 "--behavioral-assertions", "yes", "--no-target-mock", "yes",
                 "--no-production-changes", "yes", "--dependency-doubles", "yes", "--trusted-local"]) == 0
    assert attempts(project)[0]["approval"] == "approved"
    # Dublês das dependências são marcados, sem impedir a aprovação.
    from contextlab.reporting import read_report
    row = read_report(path.parent)["rows"][0]
    assert row["approved"] is True and row["dependency_doubles"] is True
    assert main(["simples", "run", "--resume", rows[0]["batch"], "--trusted-local"]) == 0
    assert len(attempts(project)) == 1
    assert (path / "test_generated.py").read_bytes() == submitted


def test_reference_failure_prevents_generation(project, monkeypatch):
    assert register() == 0
    (project / "tests/test_calculo.py").write_text("from calculo import somar\ndef test_erro():\n    assert somar(2, 3) == 99\n")
    import contextlab.runner
    monkeypatch.setattr(contextlab.runner, "execute", lambda *a, **k: pytest.fail("Não deveria gerar"))
    assert main(["simples", "run", "--trusted-local"]) == 2
    assert not attempts(project)
    assert main(["simples", "runs"]) == 0


def test_unknown_attempt_and_path_escape_are_rejected(project):
    with pytest.raises(ManifestError):
        find_attempt(project, "../01")
    with pytest.raises(ManifestError):
        find_attempt(project, "ausente/01")


def test_attempt_rejects_symlinked_results(project, tmp_path):
    batch = project / "runs/lote"
    batch.mkdir(parents=True)
    (batch / "results").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ManifestError, match="simbólico"):
        find_attempt(project, "lote/01")


@pytest.fixture
def own_project(tmp_path, monkeypatch):
    """Projeto do usuário fora de projects/, cadastrado na própria pasta."""
    folder = tmp_path / "meu-app"
    for name in ("src", "tests", "tutorial"):
        (folder / name).mkdir(parents=True)
    (folder / "src/calculo.py").write_text("def somar(a, b):\n    return a + b\n")
    source = "from calculo import somar\n\ndef test_soma():\n    assert somar(2, 3) == 5\n"
    (folder / "tests/test_calculo.py").write_text(source)
    (folder / "tutorial/meu-app__somar.py").write_text(source)
    monkeypatch.chdir(folder)
    return folder


def register_own(name="meu-app"):
    return main(["create", name, "--target", "src/calculo.py:somar",
                 "--reference", "tests/test_calculo.py", "--mode", "demo",
                 "--conditions", "L", "--repetitions", "1"])


def test_create_in_current_folder_and_run_from_subfolder(own_project, monkeypatch, capsys):
    assert register_own() == 0
    assert "runs/ ao .gitignore" in capsys.readouterr().out
    config = read_project(own_project)
    assert config["projects"][0]["id"] == "meu-app"
    monkeypatch.chdir(own_project / "src")
    assert project_folder("meu-app") == own_project
    assert main(["meu-app", "run", "--trusted-local"]) == 0
    # Os lotes ficam em runs/ e não entram na cópia avaliada nem no hash das fontes:
    # um segundo lote congela e executa normalmente.
    assert main(["meu-app", "run", "--trusted-local"]) == 0
    assert len(attempts(own_project)) == 2
    assert not any(p.startswith("runs/") for p in config["projects"][0]["evaluation_include"])


def test_create_in_current_folder_accepts_another_name(own_project, monkeypatch):
    assert main(["create", "outro", "--target", "src/calculo.py:somar", "--reference", "tests/test_calculo.py",
                 "--mode", "pilot", "--model", "modelo-x", "--conditions", "L", "--repetitions", "1"]) == 0
    assert read_project(own_project)["projects"][0]["id"] == "outro"
    monkeypatch.chdir(own_project / "src")
    assert project_folder("outro") == own_project
    assert main(["outro", "plan"]) == 0
    with pytest.raises(ManifestError, match="não encontrado"):
        project_folder("meu-app")


def test_create_with_root_imports_from_subfolder_and_keeps_runs_outside(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    backend = repo / "backend"
    for name in ("radar", "tests"):
        (backend / name).mkdir(parents=True)
    (backend / "radar/__init__.py").write_text("")
    (backend / "radar/texto.py").write_text("def limpar(valor):\n    return valor.strip()\n")
    source = "from radar.texto import limpar\n\ndef test_limpar():\n    assert limpar(' a ') == 'a'\n"
    (backend / "tests/test_texto.py").write_text(source)
    (repo / "tutorial").mkdir()
    (repo / "tutorial/glla__radar-texto-limpar.py").write_text(source)
    (repo / "frontend").mkdir()
    monkeypatch.chdir(repo)
    assert main(["create", "glla", "--root", "backend", "--target", "radar/texto.py:limpar",
                 "--reference", "tests/test_texto.py", "--mode", "demo", "--conditions", "L",
                 "--repetitions", "1"]) == 2
    assert "glla__limpar.py" in " ".join("".join(capsys.readouterr()).split())
    (repo / "tutorial/glla__limpar.py").write_text(source)
    assert main(["create", "glla", "--root", "backend", "--target", "radar/texto.py:limpar",
                 "--reference", "tests/test_texto.py", "--mode", "demo", "--conditions", "L",
                 "--repetitions", "1"]) == 0
    config = read_project(repo)
    unit = config["projects"][0]
    assert Path(unit["root"]) == backend.resolve()
    assert unit["targets"][0]["import"] == "radar.texto:limpar"
    assert unit["include"] == ["radar/__init__.py", "radar/texto.py"]
    monkeypatch.chdir(backend / "radar")
    assert main(["glla", "run", "--trusted-local"]) == 0
    rows = attempts(repo)
    assert rows[0]["collected"] == 1 and rows[0]["approval"] == "pending_review"
    assert (repo / "runs").is_dir() and not (backend / "runs").exists()


def test_create_rejects_root_outside_project(own_project):
    for root in ("..", "/tmp", "nao-existe"):
        assert main(["create", "meu-app", "--root", root, "--target", "src/calculo.py:somar",
                     "--reference", "tests/test_calculo.py", "--mode", "pilot", "--model", "m"]) == 2
    assert not (own_project / "contextlab.json").exists()


def test_create_several_targets_with_same_name_and_one_reference_each(own_project, monkeypatch):
    (own_project / "src/outro.py").write_text("def somar(a, b):\n    return b + a\n")
    (own_project / "tests/test_outro.py").write_text(
        "from outro import somar\n\ndef test_soma():\n    assert somar(1, 2) == 3\n")
    monkeypatch.setattr("contextlab.project_cli.sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("contextlab.picker.pick", lambda labels, title: [0, 1])
    answers = iter(["tests/test_calculo.py", "tests/test_outro.py"])
    questions = []

    def ask(console, label, *, default=None, choices=None):
        questions.append(label)
        return next(answers)

    monkeypatch.setattr("contextlab.project_cli._ask", ask)
    assert main(["create", "meu-app", "--mode", "pilot", "--model", "m", "--conditions", "L", "R",
                 "--repetitions", "2", "--auth-file", "~/.codex/auth.json"]) == 0
    targets = read_project(own_project)["projects"][0]["targets"]
    assert [t["id"] for t in targets] == ["src_calculo-somar", "src_outro-somar"]
    assert [t["reference_tests"] for t in targets] == [["tests/test_calculo.py"], ["tests/test_outro.py"]]
    assert len(questions) == 2 and all("somar" in q for q in questions)
    from contextlab.manifest import plan
    assert len(plan(read_project(own_project))) == 2 * 2 * 2


def test_picker_filters_marks_and_confirms():
    from contextlab.picker import Cancelled, Picker
    state = Picker(["api/auth.py  login", "radar/pdf_layout.py  clean_text", "radar/pdf_layout.py  wrap_text"])
    for key in "pdf":
        assert state.handle(key) is None
    assert state.visible == [1, 2]
    state.handle("down")
    state.handle(" ")
    assert state.handle("\r") == [2]
    state = Picker(["a  um", "b  dois", "b  tres"])
    for key in "b ":
        state.handle(key)
    assert state.marked == {1}
    state.handle("\x7f")
    state.handle("\x7f")
    state.handle("\t")
    assert state.marked == {0, 1, 2}
    assert state.handle("\r") == [0, 1, 2]
    state = Picker(["a  um"])
    assert state.handle("\r") == [0]
    with pytest.raises(Cancelled):
        state.handle("\x1b")
    assert any("1 de 1" in line for line in state.lines())


def test_text_answer_accepts_numbers_ranges_and_names():
    from contextlab.picker import parse_answer
    keys = ["api/auth.py:login", "radar/pdf.py:clean_text", "notes/pdf.py:clean_text", "radar/pdf.py:wrap"]
    assert parse_answer("4, 1-2", keys, keys) == [3, 0, 1]
    assert parse_answer("login radar/pdf.py:clean_text", keys, keys) == [0, 1]
    for wrong in ("clean_text", "9", "", "nada"):
        with pytest.raises(ValueError):
            parse_answer(wrong, keys, keys)


def test_projects_folder_still_has_priority_over_current_folder(project, monkeypatch):
    # Dentro de projects/simples, o nome da pasta coincide e o formato antigo continua valendo.
    monkeypatch.chdir(project)
    assert project_folder("simples", creating=True) == project


def test_interactive_create_insists_on_reference_and_skips_demo_without_fixtures(own_project, monkeypatch, capsys):
    monkeypatch.setattr("contextlab.project_cli.sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("contextlab.picker.pick", lambda labels, title: [0])
    answers = iter(["", "tests/nao_existe.py", "tests/test_calculo.py", "L", "1", "modelo-x"])
    questions = []

    def ask(console, label, *, default=None, choices=None):
        questions.append(label)
        return next(answers)

    monkeypatch.setattr("contextlab.project_cli._ask", ask)
    assert main(["create", "sem-demo", "--auth-file", "~/.codex/auth.json"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "Informe o arquivo" in out and "Arquivo não encontrado" in out and "Modo pilot" in out
    assert not any(q.startswith("Modo") for q in questions)
    config = read_project(own_project)
    assert config["phase"] == "pilot"
    assert config["projects"][0]["targets"][0]["reference_tests"] == ["tests/test_calculo.py"]


def test_demo_without_fixture_points_to_pilot(own_project, capsys):
    assert main(["create", "sem-demo", "--target", "src/calculo.py:somar", "--reference", "tests/test_calculo.py",
                 "--mode", "demo", "--conditions", "L", "--repetitions", "1"]) == 2
    assert "--mode pilot" in " ".join(capsys.readouterr().out.split())


def test_package_data_goes_to_evaluation_only_and_missing_file_is_explained(own_project, capsys):
    package = own_project / "src/pacote"
    (package / "assets").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "assets/fonte.ttf").write_bytes(b"fonte")
    (package / "assets/chave.pem").write_text("segredo")
    (package / ".env").write_text("SEGREDO=1")
    (own_project / "src/static").mkdir()
    (own_project / "src/static/app.css").write_text("body{}")
    (package / "leitura.py").write_text(
        "from pathlib import Path\nDADOS = (Path(__file__).parent / 'assets/fonte.ttf').read_bytes()\n\n"
        "def tamanho():\n    return len(DADOS)\n")
    (own_project / "tests/test_leitura.py").write_text(
        "from pacote.leitura import tamanho\n\ndef test_tamanho():\n    assert tamanho() == 5\n")
    (own_project / "tutorial/meu-app__tamanho.py").write_text(
        "from pacote.leitura import tamanho\n\ndef test_t():\n    assert tamanho() == 5\n")
    assert main(["create", "meu-app", "--target", "src/pacote/leitura.py:tamanho", "--reference",
                 "tests/test_leitura.py", "--mode", "demo", "--conditions", "L", "--repetitions", "1"]) == 0
    unit = read_project(own_project)["projects"][0]
    assert "src/pacote/assets/fonte.ttf" in unit["evaluation_include"]
    assert "src/pacote/assets/fonte.ttf" not in unit["include"]
    assert not any(name.endswith((".pem", ".env", ".css")) for name in unit["evaluation_include"])
    assert main(["meu-app", "run", "--trusted-local"]) == 0
    # Sem o arquivo de dados na cópia avaliada, a validação para e aponta o arquivo.
    config = json.loads((own_project / "contextlab.json").read_text())
    config["projects"][0]["evaluation_include"].remove("src/pacote/assets/fonte.ttf")
    (own_project / "contextlab.json").write_text(json.dumps(config))
    capsys.readouterr()
    assert main(["meu-app", "run", "--trusted-local"]) == 2
    assert "src/pacote/assets/fonte.ttf" in " ".join(capsys.readouterr().out.split())
