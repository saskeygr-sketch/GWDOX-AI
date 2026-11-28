"""GWDOX AI responsive terminal interface and local tools."""
from __future__ import annotations

import getpass
import json
import shutil
from pathlib import Path
from typing import Any

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import HTML
from rich.console import Console
from rich.panel import Panel

from . import __version__
from .api import APIClient, APIError, ConfigurationError
from .config import DB_PATH, load_config, save_config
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


def ask_secret(label: str) -> str:
    return prompt.prompt(HTML(f"<ansibrightcyan>{label}</ansibrightcyan>"), is_password=True)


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
        statuses = " | ".join(
            f"S{i}: {a.get('status', 'EMPTY')}" for i, a in enumerate(self.config["apis"], 1)
        )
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

    def _slot_status(self, api: dict[str, Any], index: int) -> str:
        if not api.get("url") or not api.get("payload_template"):
            return "EMPTY"
        if api.get("status") == "QUOTA EXHAUSTED" or float(api.get("cooldown_until", 0)) > __import__("time").time():
            return "QUOTA EXHAUSTED"
        if not api.get("enabled", True):
            return "DISABLED"
        if api.get("primary"):
            return "ACTIVE / PRIMARY"
        return api.get("status") or "CONFIGURED"

    def _render_slots(self) -> None:
        for index, api in enumerate(self.config["apis"], 1):
            label = api.get("provider_label") or api.get("name") or f"API SLOT {index}"
            console.print(f"[cyan][{index}] API SLOT {index}[/] — {label} — {self._slot_status(api, index)} — modèle: {api.get('model') or '—'}")

    def _configure_slot(self, index: int) -> None:
        original = dict(self.config["apis"][index])
        slot = dict(original)
        self.banner(f"CHANGE API · API SLOT {index + 1}")
        console.print("[dim]Entrée conserve la valeur actuelle. Saisie de clé masquée.[/]")
        slot["name"] = f"API SLOT {index + 1}"
        slot["provider_label"] = ask(f"Provider label [{slot.get('provider_label', '')}]: ") or slot.get("provider_label", "")
        slot["url"] = ask(f"API base URL [{slot.get('url', '')}]: ") or slot.get("url", "")
        new_key = ask_secret("API key [vide = conserver]: ")
        if new_key:
            slot["key"] = new_key
        slot["model"] = ask(f"AI model [{slot.get('model', '')}]: ") or slot.get("model", "")
        raw_params = ask("Optional parameters JSON [vide = conserver]: ")
        if raw_params:
            try:
                parsed = json.loads(raw_params)
                if not isinstance(parsed, dict):
                    raise ValueError("Les paramètres optionnels doivent être un objet JSON.")
                slot["optional_parameters"] = parsed
            except (json.JSONDecodeError, ValueError) as exc:
                console.print(f"[red]Paramètres invalides : {exc}[/]")
                return
        # Keep the existing request contract; user-provided request template is not inferred.
        if not slot.get("payload_template"):
            raw_template = ask('Request JSON template (required; placeholders {{messages}}, {{model}}, {{user}}): ')
            try:
                parsed = json.loads(raw_template)
                if not isinstance(parsed, dict):
                    raise ValueError("Le modèle de requête doit être un objet JSON.")
                slot["payload_template"] = parsed
            except (json.JSONDecodeError, ValueError) as exc:
                console.print(f"[red]Modèle invalide : {exc}[/]")
                return
        path = ask(f"Response JSON path [{slot.get('response_path', '')}]: ")
        if path:
            slot["response_path"] = path
        timeout = ask(f"Timeout seconds [{slot.get('timeout', 30)}]: ")
        if timeout:
            try:
                slot["timeout"] = max(1, int(timeout))
            except ValueError:
                console.print("[red]Timeout invalide.[/]")
                return
        enabled_answer = ask(f"Enable? [Y/n] [{'Y' if slot.get('enabled', bool(slot.get('url'))) else 'n'}]: ").lower()
        slot["enabled"] = enabled_answer not in {"n", "no", "non"} if enabled_answer else bool(slot.get("enabled", bool(slot.get("url"))))
        primary_answer = ask(f"Set as primary? [y/N] [{'Y' if slot.get('primary') else 'n'}]: ").lower()
        if primary_answer in {"y", "yes", "o", "oui"}:
            slot["primary"] = True
        action = ask("[S] SAVE  [T] TEST CONNECTION  [C] CANCEL: ").lower()
        if action in {"c", "cancel", ""}:
            return
        if action == "t":
            self.config["apis"][index] = slot
            try:
                result = self.api.test_slot(index)
                console.print(Panel(result, title="[green]TEST CONNECTION OK[/]", border_style="#174B82"))
                slot["status"] = "CONFIGURED"
            except APIError as exc:
                # Do not echo request/response data or secrets.
                console.print(f"[yellow]Test échoué : {exc}[/]")
            self.config["apis"][index] = original
            action = ask("[S] SAVE  [C] CANCEL: ").lower()
            if action != "s":
                return
        elif action != "s":
            console.print("[yellow]Action annulée.[/]")
            return
        slot["cooldown_until"] = 0
        slot["status"] = "CONFIGURED" if slot.get("url") and slot.get("payload_template") else "EMPTY"
        if slot.get("primary"):
            for i, other in enumerate(self.config["apis"]):
                other["primary"] = i == index
        self.config["apis"][index] = slot
        save_config(self.config)
        # APIClient holds the same config object: updates are live without restart.
        console.print("[green]Configuration enregistrée et appliquée immédiatement.[/]")

    def api_manager(self) -> None:
        while True:
            self.banner("CHANGE API / API MANAGER")
            self._render_slots()
            console.print("[01–04] Ouvrir un slot  [T] TEST ALL  [P] Priorités  [A] APPLY CHANGES  [00] Retour")
            choice = ask("CHANGE API › ").lower()
            if choice in {"0", "00"}:
                return
            if choice in {"1", "2", "3", "4"}:
                self._configure_slot(int(choice) - 1)
            elif choice == "t":
                results = self.api.test_all()
                if not results:
                    console.print("[yellow]Aucun slot configuré et activé à tester.[/]")
                for name, ok, message in results:
                    console.print(f"{'[green]OK[/]' if ok else '[yellow]FAIL[/]'} {name}: {message}")
                ask("Entrée pour continuer… ")
            elif choice == "p":
                for index, api in enumerate(sorted(self.config["apis"], key=lambda item: int(item.get("priority", 99))), 1):
                    console.print(f"{index}. {api.get('provider_label') or api['name']} (slot {self.config['apis'].index(api) + 1})")
                raw = ask("Nouvel ordre des slots, ex. 2,1,3,4: ")
                try:
                    order = [int(item.strip()) for item in raw.split(",")]
                    if sorted(order) != [1, 2, 3, 4]:
                        raise ValueError
                    for priority, slot_no in enumerate(order, 1):
                        self.config["apis"][slot_no - 1]["priority"] = priority
                    if confirm("Définir le premier slot de l'ordre comme API primaire ?"):
                        for i, api in enumerate(self.config["apis"]):
                            api["primary"] = i == order[0] - 1
                except ValueError:
                    console.print("[red]Ordre invalide.[/]")
            elif choice == "a":
                save_config(self.config)
                console.print("[green]Changements appliqués immédiatement.[/]")
                ask("Entrée pour continuer… ")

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
            console.print("[01] AI CHAT          [02] CODE ASSISTANT\n[03] PROJECT BUILDER  [04] TERMINAL ASSISTANT\n[05] DEBUG & REPAIR    [06] FILE MANAGER\n[07] MEMORY CENTER     [08] SETTINGS\n[09] CHANGE API        [00] EXIT", style="#7DBBFF")
            choice = ask("gwdox / choix › ")
            handlers = {"1": lambda: self.chat("AI CHAT"), "2": lambda: self.chat("CODE ASSISTANT"),
                        "3": lambda: self.chat("PROJECT BUILDER"), "4": self.terminal,
                        "5": lambda: self.chat("DEBUG & REPAIR"), "6": self.file_manager,
                        "7": self.memory_center, "8": self.settings, "9": self.api_manager}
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
