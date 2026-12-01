from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg

from .access import validate_access, list_accessible_projects
from .config import DatabaseConfig
from .context import ProjectContext, find_context, marker_path, write_context
from .db import connection
from .embeddings import prepare_embeddings
from .init_wizard import InitData, InitWizard
from .preferences import load_appearance
from .settings_ui import SettingsApp
from .splash import SplashApp
from .tui import TaskApp
from .admin_ui import AdminApp
from .repositories.admin_repository import AdminRepository
from .services.admin_service import AdminService
from .services.initialization_service import InitializationService
from .services.project_service import ProjectService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="workflowcli",
        description="Gerencia projetos e tarefas no terminal.",
    )
    subparsers = parser.add_subparsers(dest="command")
    init_parser = subparsers.add_parser("init", help="Cria um projeto e seu schema.")
    init_parser.add_argument("name", nargs="?")
    init_parser.add_argument("schema", nargs="?")
    init_parser.add_argument("--root", type=Path, default=Path.cwd())
    init_parser.add_argument("--participant-name")
    init_parser.add_argument("--participant-email")
    init_parser.add_argument("--participant-username")
    init_parser.add_argument("--description", help="Descrição opcional do projeto; também pode preencher o assistente.")
    init_parser.add_argument(
        "--role", choices=("gestor", "desenvolvedor", "colaborador"), default="gestor",
    )
    subparsers.add_parser("db-check", help="Testa a conexão com o PostgreSQL.")
    subparsers.add_parser("admin", help="Abre a administração do banco, mesmo sem projeto ou tabelas.")
    setup_parser = subparsers.add_parser("db-setup", help="Cria/atualiza as tabelas do workflowCLI no banco conectado.")
    setup_parser.add_argument("--demo", action="store_true", help="Também cria uma demonstração independente com dados fictícios.")
    seed_parser = subparsers.add_parser("db-seed", help="Carrega dados fictícios no projeto atual ou na demonstração independente.")
    seed_parser.add_argument("--demo", action="store_true", help="Usa a demonstração independente em vez do marcador local.")
    drop_parser = subparsers.add_parser("db-drop", help="Elimina TODAS as tabelas do workflowCLI no banco conectado.")
    drop_parser.add_argument("--confirm", required=True, help="Confirmação obrigatória: EXCLUIR seguida do nome exato do banco.")
    subparsers.add_parser("settings", help="Abre as configurações de aparência, sem precisar de banco.")
    subparsers.add_parser("projects", help="Lista os projetos acessíveis.")
    embeddings_parser = subparsers.add_parser("embeddings-prepare", help="Prepara o modelo local de embeddings e verifica a inferência.")
    embeddings_parser.add_argument("--offline", action="store_true", help="Usa somente o modelo já baixado.")
    open_parser = subparsers.add_parser("open", help="Abre a interface do projeto.")
    open_parser.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    recover_parser = subparsers.add_parser(
        "recover", help="Recupera o marcador de um projeto já cadastrado nesta pasta.",
    )
    recover_parser.add_argument("--root", type=Path, default=Path.cwd())
    return parser


def save_project_context(root: Path, context: ProjectContext, *, replace_existing: bool = False) -> None:
    try:
        if replace_existing:
            write_context(root, context, replace_existing=True)
        else:
            write_context(root, context)
    except (OSError, RuntimeError) as exc:
        raise RuntimeError(
            "O projeto está salvo no banco, mas o marcador não pôde ser gravado. "
            "Corrija a pasta e execute workflowcli recover --root "
            f'"{root}". Detalhe: {exc}'
        ) from exc


def init_project(data: InitData) -> ProjectContext:
    root = data.root.resolve()
    existing_context = find_context(root)[1] if marker_path(root).is_file() else None
    config = DatabaseConfig.from_environment()
    with connection(config) as conn:
        result = InitializationService(conn).create_project(
            root=root,
            project_name=data.project_name,
            schema=data.schema_name,
            participant_name=data.participant_name,
            participant_email=data.participant_email,
            participant_username=data.participant_username,
            role=data.role,
            description=data.project_description,
            existing_context=existing_context,
        )
    save_project_context(root, result.context, replace_existing=result.replace_marker)
    print(f"Projeto criado: {result.project_name} ({result.context.schema})")
    return result.context


def recover_project(root: Path) -> None:
    root = root.resolve()
    existing_context = find_context(root)[1] if marker_path(root).is_file() else None
    with connection(DatabaseConfig.from_environment()) as conn:
        result = InitializationService(conn).recover_project(root, existing_context)
    save_project_context(root, result.context, replace_existing=result.replace_marker)
    print(f"Marcador recuperado: {root}")


def check_database() -> None:
    with connection(DatabaseConfig.from_environment()) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT current_database(), session_user")
            database, user = cursor.fetchone()
    print(f"Conectado ao banco {database} como {user}.")

def show_projects() -> None:
    with connection(DatabaseConfig.from_environment()) as conn:
        projects = list_accessible_projects(conn)
    if not projects:
        print("Nenhum projeto acessível.")
        return
    for project_id, name, schema in projects:
        print(f"ID: {project_id} | Nome: {name} | Schema: {schema}")


def open_project(root: Path | None = None) -> None:
    root = (root or Path.cwd()).resolve()
    if not root.is_dir():
        raise ValueError("A pasta raiz deve existir e ser um diretório.")
    marker = find_context(root)
    project_root = marker[0] if marker else root
    context = None
    config = DatabaseConfig.from_environment()
    with psycopg.connect(config.dsn, autocommit=True) as conn:
        projects = ProjectService(conn)
        if AdminRepository(conn).catalog_exists():
            project = projects.find(marker[1]) if marker else projects.find_by_root(str(root))
            if project is not None:
                context, project_name = project.context, project.name
        if context is None:
            print("O projeto do marcador local não existe mais no banco. Vamos criar um novo."
                  if marker else "Nenhum projeto encontrado nesta pasta. Vamos criar o primeiro.")
            context = init_with_wizard(project_root, show_splash=False)
            if context is None:
                return
            project_name = projects.get(context).name
        elif marker is None:
            save_project_context(root, context)
            print(f"Marcador recuperado: {root}")
        TaskApp(conn, context, project_name=project_name).run()


def init_with_wizard(root: Path | None = None, *, show_splash: bool = True,
                     description: str | None = None) -> ProjectContext | None:
    if description is None:
        data = InitWizard(root or Path.cwd(), show_splash=show_splash).run()
    else:
        data = InitWizard(root or Path.cwd(), show_splash=show_splash, description=description).run()
    if data is None:
        print("Inicialização cancelada.")
        return
    return init_project(data)


def run_startup_animation() -> None:
    if (
        os.getenv("WORKFLOWCLI_NO_ANIMATION") != "1"
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    ):
        try:
            appearance = load_appearance()
        except RuntimeError as exc:
            print(f"Aviso: {exc}. Abra workflowcli settings para revisar.", file=sys.stderr)
            return
        if appearance.enabled:
            SplashApp(animation=appearance.animation).run()


def open_settings() -> None:
    SettingsApp().run()


def administer(command: str, *, demo: bool = False, confirmation: str = "") -> None:
    with psycopg.connect(DatabaseConfig.from_environment().dsn, autocommit=True) as conn:
        service = AdminService(conn)
        if command == "admin":
            try:
                marker = find_context(Path.cwd())
            except RuntimeError:
                marker = None
            context = marker[1] if marker else None
            if context:
                try:
                    with conn.transaction():
                        validate_access(conn, context)
                except (psycopg.errors.UndefinedTable, PermissionError):
                    context = None
            chosen = AdminApp(service, context).run()
            if chosen:
                name = ProjectService(conn).get(chosen).name
                TaskApp(conn, chosen, project_name=name).run()
        elif command == "db-setup":
            state = service.setup()
            print(f"Estrutura preparada em {state.database}: {len(state.tables)} tabelas.")
            if demo:
                context, added = service.seed()
                print(f"Demonstração pronta ({context.schema}): {added} tarefas adicionadas. Abra workflowcli admin para acessá-la.")
        elif command == "db-seed":
            marker = None if demo else find_context(Path.cwd())
            if not demo and marker is None:
                raise RuntimeError("Nenhum projeto encontrado. Use --demo para criar uma demonstração independente.")
            context, added = service.seed(marker[1] if marker else None)
            print(f"Demonstração pronta em {context.schema}: {added} tarefas adicionadas.")
        elif command == "db-drop":
            count = service.drop_all(confirmation)
            print(f"{count} tabelas removidas. O banco permanece; prepare a estrutura e recrie os marcadores locais antes de abrir projetos.")

def main() -> None:
    parser = build_parser()
    argv = sys.argv[1:]
    if argv and argv[0] == ".":
        argv = ["open", *argv]
    args = parser.parse_args(argv)
    explicit = ()
    if args.command == "init":
        explicit = (
            args.name, args.schema, args.participant_name,
            args.participant_email, args.participant_username,
        )
        if any(value is not None for value in explicit) and not all(explicit):
            parser.error("Informe nome, schema e os três campos --participant-*.")
    try:
        opens_tui = (
            args.command in (None, "open", "settings", "admin")
            or (args.command == "init" and not any(explicit))
        )
        if opens_tui:
            run_startup_animation()
        if args.command == "init":
            if any(value is not None for value in explicit):
                init_project(InitData(*explicit, args.role, args.root, project_description=args.description))
            else:
                init_with_wizard(args.root, show_splash=False, description=args.description)
        elif args.command == "db-check":
            check_database()
        elif args.command == "recover":
            recover_project(args.root)
        elif args.command == "settings":
            open_settings()
        elif args.command == "projects":
            show_projects()
        elif args.command == "embeddings-prepare":
            prepare_embeddings(offline=args.offline)
        elif args.command in {"admin", "db-setup", "db-seed", "db-drop"}:
            administer(args.command, demo=getattr(args, "demo", False), confirmation=getattr(args, "confirm", ""))
        else:
            open_project(getattr(args, "root", Path.cwd()).resolve())
    except (RuntimeError, ValueError, OSError, psycopg.Error) as exc:
        parser.exit(1, f"Erro: {exc}\n")
