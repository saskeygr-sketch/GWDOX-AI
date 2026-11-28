"""GWDOX AI responsive terminal interface and local tools."""
from __future__ import annotations

import getpass
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import HTML
from rich.console import Console
from rich.panel import Panel

from . import __version__
from .api import APIClient, APIError, ConfigurationError
from .config import APP_DIR, DB_PATH, load_config, save_config
from .store import Store
from .workspace import Workspace

console = Console()
prompt = PromptSession()
LOGO = (
    "[bold #176BCE] ██████╗ ██╗    ██╗██████╗  ██████╗ ██╗  ██╗[/]\n"
    "[bold #176BCE]██╔════╝ ██║    ██║██╔══██╗██╔═══██╗╚██╗██╔╝[/]\n"
    "[bold #176BCE]██║  ███╗██║ █╗ ██║██║  ██║██║   ██║ ╚███╔╝ [/]\n"
    "[bold #176BCE]██║   ██║██║███╗██║██║  ██║██║   ██║ ██╔██╗ [/]\n"
    "[bold #176BCE]╚██████╔╝╚███╔███╔╝██████╔╝╚██████╔╝██╔╝ ██╗[/]\n"
    "[bold #176BCE] ╚═════╝  ╚══╝╚══╝ ╚═════╝  ╚═════╝ ╚═╝  ╚═╝[/]\n"
    "[bold #43A5FF]                         A I[/]"
)
MODES = {
    "AI CHAT": "Réponds naturellement en français et conserve le contexte fourni.",
    "CODE ASSISTANT": "Tu es l'assistant de code de GWDOX AI. Réponds en français, explique tes choix et n'exécute jamais le code. Ajoute une signature compatible #gwdox ai sans casser la syntaxe quand tu fournis un fichier complet.",
    "PROJECT BUILDER": "Aide à construire le projet. Si l'utilisateur demande des fichiers, retourne un objet JSON unique {\"files\": {\"chemin/relatif\": \"contenu texte\"}}. Ne propose jamais d'écraser un fichier existant.",
    "DEBUG & REPAIR": "Analyse l'erreur, explique les causes probables et propose un diff. Ne modifie pas les fichiers toi-même et ne prétends pas avoir exécuté les tests.",
}


def ask(label: str = "gwdox › ") -> str:
    return prompt.prompt(HTML(f"<ansibrightcyan>{label}</ansibrightcyan>")).strip()


def confirm(message: str) -> bool:
    return ask(f"{message} [o/N] ").lower() in {"o", "oui", "y", "yes"}


class Application:
    def __init__(self):
        self.config = load_config()
        self.store = Store(DB_PATH)
        self.api = APIClient(self.config, self.store)
        self.workspace = Workspace(self.config)

    def banner(self, title: str) -> None:
        console.clear()
        compact = shutil.get_terminal_size((80, 24)).columns < 55
        console.print("[bold #176BCE]GWDOX AI[/]" if compact else LOGO)
        statuses = " | ".join(f"{a['name']}: {a.get('status', 'inconnue')}" for a in self.config["apis"])
        console.print(Panel(
            f"[bold white]{title}[/]  [dim]v{__version__}[/]\n"
            f"[cyan]Mémoire[/] {'ON' if self.config.get('memory_enabled') else 'OFF'}  "
            f"[cyan]Projet[/] {self.config.get('project_root')}\n[dim]{statuses}[/]",
            border_style="#174B82", padding=(0, 1)))

    def chat(self, mode: str) -> None:
        self.banner(mode)
        console.print("[dim]/menu retour · /clear effacer l'historique · /remember <texte> mémoriser[/]")
        while True:
            try:
                text = ask()
            except (KeyboardInterrupt, EOFError):
                return
            if text.lower() in {"/menu", "menu", "/exit"}:
                return
            if text == "/clear":
                if confirm("Effacer l'historique local ?"):
                    self.store.clear_messages()
                    console.print("[green]Historique effacé.[/]")
                continue
            if text.startswith("/remember "):
                if self.config.get("memory_enabled"):
                    self.store.add_memory("note", text[len("/remember "):])
                    console.print("[green]Note mémorisée localement.[/]")
                else:
                    console.print("[yellow]Mémoire désactivée.[/]")
                continue
            if not text:
                continue
            self.store.add_message("user", text, int(self.config.get("history_limit", 30)))
            try:
                with console.status("[#438EE4]GWDOX AI réfléchit…[/]"):
                    answer = self.api.ask(text, MODES[mode])
                self.store.add_message("assistant", answer, int(self.config.get("history_limit", 30)))
                console.print(Panel(answer, title="[bold #43A5FF]GWDOX AI[/]", border_style="#174B82"))
                if mode == "PROJECT BUILDER":
                    self.create_generated(answer)
            except ConfigurationError as exc:
                console.print(f"[yellow]{exc}[/]")
            except APIError as exc:
                console.print(f"[yellow]{exc}[/]")
                console.print("[dim]L'historique local est conservé.[/]")

    def create_generated(self, answer: str) -> None:
        try:
            data = json.loads(answer[answer.find("{"):answer.rfind("}") + 1])
            files = data.get("files", {})
            if not isinstance(files, dict) or not files:
                return
        except (ValueError, AttributeError):
            return
        console.print("[cyan]Fichiers proposés :[/] " + ", ".join(str(x) for x in files))
        if not confirm("Créer uniquement les fichiers absents dans le dossier projet ?"):
            return
        for name, content in files.items():
            try:
                path = self.workspace.path(str(name))
                if path.exists():
                    console.print(f"[yellow]Non créé, déjà présent : {name}[/]")
                    continue
                if not isinstance(content, str):
                    console.print(f"[yellow]Contenu invalide : {name}[/]")
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                console.print(f"[green]Créé : {name}[/]")
            except (OSError, ValueError) as exc:
                console.print(f"[red]{name}: {exc}[/]")

    def memory_center(self) -> None:
        while True:
            self.banner("MEMORY CENTER")
            console.print("[01] Lister [02] Rechercher [03] Ajouter [04] Modifier ID [05] Supprimer ID [06] Vider [00] Retour")
            choice = ask()
            if choice in {"0", "00"}:
                return
            if choice == "1":
                rows = self.store.memories()
            elif choice == "2":
                rows = self.store.search_memories(ask("Recherche: "))
            elif choice == "3":
                value = ask("Information à mémoriser: ")
                if value and confirm("Enregistrer cette information localement ?"):
                    self.store.add_memory(ask("Catégorie [note]: ") or "note", value)
                continue
            elif choice == "4":
                ident = ask("ID: ")
                if ident.isdigit():
                    old = next((r for r in self.store.memories() if r[0] == int(ident)), None)
                    if old and confirm(f"Modifier la mémoire #{ident} ?"):
                        self.store.update_memory(int(ident), ask("Catégorie: ") or old[1], ask("Nouvelle valeur: ") or old[2])
                continue
            elif choice == "5":
                ident = ask("ID à supprimer: ")
                if ident.isdigit() and confirm(f"Supprimer la mémoire #{ident} ?"):
                    self.store.delete_memory(int(ident))
                continue
            elif choice == "6":
                if confirm("Supprimer toute la mémoire de façon permanente ?"):
                    self.store.clear_memories()
                continue
            else:
                continue
            for ident, category, value, created in rows:
                console.print(f"[cyan]#{ident} [{category}][/cyan] {value} [dim]{created}[/]")
            ask("Entrée pour continuer… ")

    def api_manager(self) -> None:
        while True:
            self.banner("API CONFIGURATION")
            for i, api in enumerate(self.config["apis"], 1):
                console.print(f"[{i}] {api['name']} — {api.get('status')} — priorité {api.get('priority')}")
            console.print("[C] Configurer [T] Tester [P] Priorités [R] Réactiver statuts [00] Retour")
            choice = ask().lower()
            if choice in {"0", "00"}:
                return
            if choice == "c":
                idx = ask("Profil (1 ou 2): ")
                if idx not in {"1", "2"}:
                    continue
                api = self.config["apis"][int(idx) - 1]
                api["url"] = ask("URL exacte de l'API: ")
                api["model"] = ask("Modèle (facultatif): ")
                api["key"] = getpass.getpass("Clé (saisie masquée): ")
                timeout = ask("Timeout secondes [30]: ")
                api["timeout"] = max(1, int(timeout or "30"))
                raw = ask('Corps JSON (placeholders {{messages}}, {{model}}, {{user}}): ')
                try:
                    api["payload_template"] = json.loads(raw)
                except json.JSONDecodeError:
                    console.print("[red]JSON invalide; rien enregistré.[/]")
                    continue
                api["response_path"] = ask("Chemin JSON vers la réponse texte (ex: data.text): ")
                api["cooldown_until"], api["status"] = 0, "configurée"
                save_config(self.config)
            elif choice == "p":
                for api in self.config["apis"]:
                    raw = ask(f"Priorité {api['name']} (petit nombre = prioritaire): ")
                    if raw.isdigit():
                        api["priority"] = int(raw)
                save_config(self.config)
            elif choice == "r":
                for api in self.config["apis"]:
                    api["cooldown_until"], api["status"] = 0, "à tester"
                save_config(self.config)
            elif choice == "t":
                idx = ask("Profil à tester (1 ou 2): ")
                if idx in {"1", "2"}:
                    try:
                        console.print(self.api.ask("Réponds uniquement : test OK"))
                    except APIError as exc:
                        console.print(f"[yellow]{exc}[/]")

    def file_manager(self) -> None:
        while True:
            self.banner("FILE MANAGER")
            console.print("[01] Lister [02] Lire [03] Rechercher [04] Créer/remplacer [05] Renommer [00] Retour")
            choice = ask()
            try:
                if choice in {"0", "00"}:
                    return
                if choice == "1":
                    folder = self.workspace.path(ask("Dossier relatif [.] : ") or ".")
                    for item in sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))[:200]:
                        console.print(("📁 " if item.is_dir() else "📄 ") + str(item.relative_to(self.workspace.root)))
                elif choice == "2":
                    path = self.workspace.path(ask("Fichier relatif: "))
                    if path.is_file():
                        console.print(Panel(path.read_text(encoding="utf-8")[:15000], title=str(path.relative_to(self.workspace.root))))
                elif choice == "3":
                    term = ask("Texte: ").lower()
                    for path in self.workspace.root.rglob("*"):
                        if path.is_file() and path.stat().st_size <= 500_000:
                            try:
                                for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                                    if term in line.lower():
                                        console.print(f"{path.relative_to(self.workspace.root)}:{number}: {line[:240]}")
                            except (OSError, UnicodeError):
                                pass
                elif choice == "4":
                    rel = ask("Chemin relatif: ")
                    path = self.workspace.path(rel)
                    exists = path.exists()
                    old = path.read_text(encoding="utf-8") if exists and path.is_file() else ""
                    content = ask("Contenu (une ligne): ")
                    console.print(Panel(content, title="Aperçu du nouveau contenu"))
                    if confirm(("Remplacer" if exists else "Créer") + f" {rel} ?"):
                        path.parent.mkdir(parents=True, exist_ok=True)
                        if exists:
                            path.with_suffix(path.suffix + ".gwdox-backup").write_text(old, encoding="utf-8")
                        path.write_text(content, encoding="utf-8")
                elif choice == "5":
                    src = self.workspace.path(ask("Chemin source: "))
                    dst = self.workspace.path(ask("Nouveau chemin: "))
                    if not src.exists() or dst.exists():
                        console.print("[yellow]Source absente ou destination déjà existante.[/]")
                    elif confirm(f"Renommer {src.name} vers {dst.name} ?"):
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        src.rename(dst)
            except (OSError, ValueError, UnicodeError) as exc:
                console.print(f"[red]{exc}[/]")

    def terminal(self) -> None:
        while True:
            self.banner("TERMINAL ASSISTANT")
            console.print("Commandes permises : python --version · python3 --version · pip --version · pip3 --version · git status")
            command = ask("Commande ou /menu: ")
            if command.lower() in {"/menu", "menu", "0"}:
                return
            try:
                if not confirm(f"Exécuter exactement `{command}` dans le dossier projet ?"):
                    continue
                result = self.workspace.run_allowed(command)
                console.print((result.stdout or "") + (result.stderr or ""))
                console.print(f"[dim]Code de sortie: {result.returncode}[/]")
            except (ValueError, OSError, TimeoutError) as exc:
                console.print(f"[yellow]{exc}[/]")

    def settings(self) -> None:
        while True:
            self.banner("SETTINGS")
            console.print("[01] Mémoire on/off [02] Dossier projet [03] Taille historique [04] Effacer toute la mémoire [00] Retour")
            choice = ask()
            if choice in {"0", "00"}:
                return
            if choice == "1":
                self.config["memory_enabled"] = not self.config.get("memory_enabled", True)
            elif choice == "2":
                root = Path(ask("Chemin du dossier autorisé: ")).expanduser().resolve()
                root.mkdir(parents=True, exist_ok=True)
                self.config["project_root"] = str(root)
            elif choice == "3":
                raw = ask("Nombre de messages (2-200): ")
                if raw.isdigit():
                    self.config["history_limit"] = min(200, max(2, int(raw)))
            elif choice == "4" and confirm("Supprimer toutes les mémoires ?"):
                self.store.clear_memories()
            save_config(self.config)

    def run(self) -> None:
        while True:
            self.banner("MENU PRINCIPAL")
            console.print("[01] AI CHAT          [02] CODE ASSISTANT\n[03] PROJECT BUILDER  [04] TERMINAL ASSISTANT\n[05] DEBUG & REPAIR    [06] FILE MANAGER\n[07] MEMORY CENTER     [08] API CONFIGURATION\n[09] SETTINGS          [00] EXIT", style="#7DBBFF")
            choice = ask("gwdox / choix › ")
            handlers = {"1": lambda: self.chat("AI CHAT"), "2": lambda: self.chat("CODE ASSISTANT"),
                        "3": lambda: self.chat("PROJECT BUILDER"), "4": self.terminal,
                        "5": lambda: self.chat("DEBUG & REPAIR"), "6": self.file_manager,
                        "7": self.memory_center, "8": self.api_manager, "9": self.settings}
            if choice in {"0", "00", "exit", "quit"}:
                return
            handler = handlers.get(choice)
            if handler:
                handler()


def main() -> None:
    try:
        with console.status("[#438EE4]Initialisation de GWDOX AI…[/]"):
            app = Application()
        app.run()
    except (KeyboardInterrupt, EOFError):
        console.print("\n[bold #43A5FF]GWDOX AI — à bientôt.[/]")
    except RuntimeError as exc:
        console.print(f"[red]GWDOX AI : {exc}[/]")
        raise SystemExit(1)

# gwdox ai
