"""GWDOX AI V2 terminal UI. Keeps every screen branded and all local actions explicit."""
from __future__ import annotations
import getpass
import json
import shutil
import time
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
    "AI CHAT": "Réponds naturellement en français et garde le contexte.",
    "CODE ASSISTANT": "Tu es l'assistant de code de GWDOX AI. Réponds en français, n'exécute jamais le code et termine le code complet par une signature commentaire compatible #gwdox ai.",
    "PROJECT BUILDER": "Aide à créer des projets. Pour les fichiers, réponds avec un objet JSON {\"files\":{\"chemin\":\"contenu\"}}. Ne demande jamais d'écraser sans validation.",
    "DEBUG & REPAIR": "Analyse l'erreur en français et propose un correctif/diff sans modifier de fichier automatiquement.",
}


def ask(label="gwdox › "):
    return prompt.prompt(HTML(f"<ansibrightcyan>{label}</ansibrightcyan>")).strip()


def ask_secret(label):
    return prompt.prompt(HTML(f"<ansibrightcyan>{label}</ansibrightcyan>"), is_password=True)


def confirm(message):
    return ask(f"{message} [o/N] ").lower() in {"o", "oui", "y", "yes"}


class Application:
    def __init__(self):
        self.config = load_config()
        self.store = Store(DB_PATH)
        self.api = APIClient(self.config, self.store)
        self.workspace = Workspace(self.config)

    def banner(self, title):
        console.clear()
        if shutil.get_terminal_size((80, 24)).columns < 55:
            console.print("[bold #176BCE]GWDOX AI[/]")
        else:
            console.print(LOGO)
        states = "  ".join(f"S{i}: {a.get('status', 'EMPTY')}" for i, a in enumerate(self.config["apis"], 1))
        console.print(Panel(f"[bold]{title}[/] · v{__version__}\nMémoire {'ON' if self.config.get('memory_enabled') else 'OFF'} · {states}", border_style="#174B82"))

    def chat(self, mode):
        self.banner(mode)
        console.print("[dim]/menu · /clear · /remember <note>[/]")
        while True:
            try:
                text = ask()
            except (EOFError, KeyboardInterrupt):
                return
            if text.lower() in {"/menu", "menu", "/exit"}:
                return
            if text == "/clear":
                if confirm("Effacer l'historique ?"):
                    self.store.clear_messages()
                continue
            if text.startswith("/remember "):
                if self.config.get("memory_enabled"):
                    self.store.add_memory("note", text[10:])
                    console.print("[green]Note mémorisée localement.[/]")
                else:
                    console.print("[yellow]Mémoire désactivée.[/]")
                continue
            if not text:
                continue
            self.store.add_message("user", text, self.config.get("history_limit", 30))
            try:
                with console.status("[#438EE4]GWDOX AI réfléchit…[/]"):
                    answer = self.api.ask(text, MODES[mode])
                self.store.add_message("assistant", answer, self.config.get("history_limit", 30))
                console.print(Panel(answer, title="[bold #43A5FF]GWDOX AI[/]", border_style="#174B82"))
                if mode == "PROJECT BUILDER":
                    self.create_generated(answer)
            except (APIError, ConfigurationError) as exc:
                console.print(f"[yellow]{exc}[/]\n[dim]Le message reste dans l'historique local.[/]")

    def create_generated(self, answer):
        try:
            data = json.loads(answer[answer.find("{"):answer.rfind("}") + 1])
            files = data.get("files", {})
        except (ValueError, AttributeError):
            return
        if not isinstance(files, dict) or not files:
            return
        console.print("Fichiers proposés: " + ", ".join(files))
        if not confirm("Créer les fichiers absents ?"):
            return
        for name, content in files.items():
            try:
                path = self.workspace.path(str(name))
                if path.exists():
                    console.print(f"[yellow]Existe déjà, ignoré: {name}[/]")
                    continue
                if not isinstance(content, str):
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                console.print(f"[green]Créé: {name}[/]")
            except (OSError, ValueError) as exc:
                console.print(f"[red]{name}: {exc}[/]")

    def memory_center(self):
        while True:
            self.banner("MEMORY CENTER")
            console.print("[1] Lister [2] Rechercher [3] Ajouter [4] Modifier ID [5] Supprimer ID [6] Vider [7] Exporter JSON [8] Restaurer JSON [0] Retour")
            c = ask()
            if c in {"0", "00"}:
                return
            if c == "1": rows = self.store.memories()
            elif c == "2": rows = self.store.search_memories(ask("Recherche: "))
            elif c == "3":
                value = ask("Information: ")
                if value and confirm("Enregistrer localement ?"): self.store.add_memory(ask("Catégorie [note]: ") or "note", value)
                continue
            elif c == "4":
                ident = ask("ID: ")
                old = next((r for r in self.store.memories() if str(r[0]) == ident), None)
                if old and confirm("Modifier cette mémoire ?"):
                    self.store.update_memory(old[0], ask(f"Catégorie [{old[1]}]: ") or old[1], ask("Nouvelle valeur: ") or old[2])
                continue
            elif c == "5":
                ident = ask("ID: ")
                if ident.isdigit() and confirm("Supprimer cette mémoire ?"): self.store.delete_memory(int(ident))
                continue
            elif c == "6":
                if confirm("Vider définitivement la mémoire ?"): self.store.clear_memories()
                continue
            elif c == "7":
                path = Path(ask("Fichier d'export JSON: ")).expanduser()
                if confirm(f"Exporter les mémoires vers {path} ?"):
                    path.write_text(json.dumps(self.store.export_memories(), ensure_ascii=False, indent=2), encoding="utf-8")
                continue
            elif c == "8":
                path = Path(ask("Fichier JSON à restaurer: ")).expanduser()
                if confirm("Importer les mémoires de ce fichier ?"):
                    records = json.loads(path.read_text(encoding="utf-8"))
                    console.print(f"{self.store.import_memories(records)} souvenirs importés.")
                continue
            else: continue
            for row in rows: console.print(f"#{row[0]} [{row[1]}] {row[2]} ({row[3]})")
            ask("Entrée pour continuer… ")

    def slot_status(self, slot):
        if not self.api.configured(slot): return "EMPTY"
        if slot.get("status") == "QUOTA EXHAUSTED" or float(slot.get("cooldown_until", 0)) > time.time(): return "QUOTA EXHAUSTED"
        if not slot.get("enabled", True): return "DISABLED"
        return slot.get("status") if slot.get("status") not in {"EMPTY", "non configurée"} else "CONFIGURED"

    def show_slots(self):
        for i, slot in enumerate(self.config["apis"], 1):
            marker = " PRIMARY" if slot.get("primary") else ""
            console.print(f"[cyan]API SLOT {i}[/] — {slot.get('provider_label') or slot.get('name')} — {self.slot_status(slot)}{marker} — modèle {slot.get('model') or '—'} — priorité {slot.get('priority', i)}")

    def edit_slot(self, index):
        slot = dict(self.config["apis"][index])
        self.banner(f"CHANGE API · SLOT {index + 1}")
        console.print("[dim]Entrée conserve la valeur. Clé masquée; elle ne sera jamais réaffichée.[/]")
        slot["name"] = f"API SLOT {index + 1}"
        slot["provider_label"] = ask(f"API name / provider label [{slot.get('provider_label', '')}]: ") or slot.get("provider_label", "")
        slot["url"] = ask(f"API base URL [{slot.get('url', '')}]: ") or slot.get("url", "")
        key = ask_secret("API key (vide = conserver): ")
        if key: slot["key"] = key
        slot["model"] = ask(f"AI model [{slot.get('model', '')}]: ") or slot.get("model", "")
        raw = ask("Optional parameters JSON (vide = conserver): ")
        if raw:
            try:
                slot["optional_parameters"] = json.loads(raw)
                if not isinstance(slot["optional_parameters"], dict): raise ValueError
            except (json.JSONDecodeError, ValueError):
                console.print("[red]Paramètres invalides (objet JSON requis).[/]"); return
        if not slot.get("payload_template"):
            raw = ask('Request JSON template fourni par votre service (placeholders {{messages}}, {{model}}, {{user}}): ')
            try:
                slot["payload_template"] = json.loads(raw)
                if not isinstance(slot["payload_template"], dict): raise ValueError
            except (json.JSONDecodeError, ValueError):
                console.print("[red]Modèle JSON invalide.[/]"); return
        path = ask(f"Response JSON path [{slot.get('response_path', '')}]: ")
        if path: slot["response_path"] = path
        enabled = ask(f"Enable? [Y/n] [{'Y' if slot.get('enabled') else 'n'}]: ").lower()
        slot["enabled"] = enabled not in {"n", "no", "non"} if enabled else bool(slot.get("enabled"))
        primary = ask(f"Set as primary? [y/N] [{'Y' if slot.get('primary') else 'n'}]: ").lower()
        if primary in {"y", "yes", "o", "oui"}: slot["primary"] = True
        action = ask("[S] SAVE  [T] TEST CONNECTION  [D] DELETE SLOT  [C] CANCEL: ").lower()
        if action in {"c", "cancel", ""}: return
        if action == "d":
            if confirm("Supprimer cette configuration API ?"):
                self.config["apis"][index] = {**self.config["apis"][index], "url": "", "key": "", "model": "", "payload_template": {}, "optional_parameters": {}, "enabled": False, "primary": index == 0, "status": "EMPTY", "cooldown_until": 0}
                save_config(self.config)
            return
        if action == "t":
            self.config["apis"][index] = slot
            try:
                result = self.api.test_slot(index)
                console.print(Panel(result, title="TEST CONNECTION · OK", border_style="#174B82"))
            except APIError as exc: console.print(f"[yellow]Test échoué: {exc}[/]")
            finally: self.config["apis"][index] = self.config["apis"][index] if self.config["apis"][index].get("status") == "ACTIVE" else slot
            action = ask("[S] SAVE  [C] CANCEL: ").lower()
        if action != "s": return
        slot["cooldown_until"] = 0
        slot["status"] = "CONFIGURED" if self.api.configured(slot) else "EMPTY"
        if slot.get("primary"):
            for i, other in enumerate(self.config["apis"]): other["primary"] = i == index
        self.config["apis"][index] = slot
        save_config(self.config)
        console.print("[green]Sauvegardé et appliqué immédiatement.[/]")

    def api_status(self):
        self.banner("API STATUS")
        self.show_slots()
        console.print(f"API actuellement utilisée: {self.config.get('active_api', 'aucune')}")
        ask("Entrée pour revenir… ")

    def api_manager(self):
        while True:
            self.banner("CHANGE API / API MANAGER")
            self.show_slots()
            console.print("[1-4] Configurer slot [T] TEST ALL [P] Priorités [A] APPLY CHANGES [0] Retour")
            choice = ask("CHANGE API › ").lower()
            if choice in {"0", "00"}: return
            if choice in {"1", "2", "3", "4"}: self.edit_slot(int(choice) - 1)
            elif choice == "t":
                results = self.api.test_all()
                if not results: console.print("[yellow]Aucun slot configuré et activé.[/]")
                for name, ok, message in results: console.print(f"{'[green]OK[/]' if ok else '[yellow]FAIL[/]'} {name}: {message}")
                ask("Entrée pour continuer… ")
            elif choice == "p":
                raw = ask("Ordre des slots, ex. 2,1,3,4: ")
                try:
                    order = [int(x.strip()) for x in raw.split(",")]
                    if sorted(order) != [1, 2, 3, 4]: raise ValueError
                    for priority, number in enumerate(order, 1): self.config["apis"][number - 1]["priority"] = priority
                    for slot in self.config["apis"]: slot["primary"] = False
                    self.config["apis"][order[0] - 1]["primary"] = True
                    save_config(self.config)
                except ValueError: console.print("[red]Ordre invalide.[/]")
            elif choice == "a":
                save_config(self.config)
                console.print("[green]Modifications appliquées sans redémarrage.[/]")
                ask("Entrée pour continuer… ")

    def terminal(self):
        allowed = {"python --version", "python3 --version", "pip --version", "pip3 --version", "git status"}
        while True:
            self.banner("TERMINAL ASSISTANT")
            console.print("Commandes autorisées: " + " · ".join(sorted(allowed)))
            cmd = ask("Commande ou /menu: ")
            if cmd.lower() in {"/menu", "menu", "0"}: return
            if cmd not in allowed:
                console.print("[yellow]Commande hors liste blanche.[/]"); continue
            if confirm(f"Exécuter `{cmd}` dans le dossier du projet ?"):
                try:
                    result = self.workspace.run_allowed(cmd)
                    console.print((result.stdout or "") + (result.stderr or ""))
                except Exception as exc: console.print(f"[yellow]{type(exc).__name__}[/]")

    def file_manager(self):
        while True:
            self.banner("FILE MANAGER")
            console.print("[1] Lister [2] Lire [3] Rechercher [4] Créer fichier [5] Renommer [0] Retour")
            c = ask()
            try:
                if c in {"0", "00"}: return
                if c == "1":
                    folder = self.workspace.path(ask("Dossier relatif [.]: ") or ".")
                    for p in list(folder.iterdir())[:200]: console.print(("DIR " if p.is_dir() else "FILE ") + str(p.relative_to(self.workspace.root)))
                elif c == "2":
                    p = self.workspace.path(ask("Fichier: ")); console.print(Panel(p.read_text(encoding="utf-8")[:12000]))
                elif c == "3":
                    needle = ask("Recherche: ").lower()
                    for p in self.workspace.root.rglob("*"):
                        if p.is_file() and p.stat().st_size < 500000:
                            try:
                                for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                                    if needle in line.lower(): console.print(f"{p.relative_to(self.workspace.root)}:{n}: {line[:200]}")
                            except (OSError, UnicodeError): pass
                elif c == "4":
                    rel = ask("Chemin: "); p = self.workspace.path(rel)
                    if p.exists(): console.print("[yellow]Existe déjà; aucun écrasement.[/]"); continue
                    content = ask("Contenu (une ligne): ")
                    console.print(Panel(content, title="Aperçu"))
                    if confirm(f"Créer {rel} ?"):
                        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content, encoding="utf-8")
                elif c == "5":
                    src = self.workspace.path(ask("Source: ")); dst = self.workspace.path(ask("Destination: "))
                    if src.exists() and not dst.exists() and confirm("Confirmer le renommage ?"):
                        dst.parent.mkdir(parents=True, exist_ok=True); src.rename(dst)
            except (OSError, ValueError) as exc: console.print(f"[red]{exc}[/]")

    def settings(self):
        while True:
            self.banner("SETTINGS")
            console.print("[1] Mémoire on/off [2] Dossier projet [3] Historique [4] Animations on/off [0] Retour")
            c = ask()
            if c in {"0", "00"}: return
            if c == "1": self.config["memory_enabled"] = not self.config.get("memory_enabled", True)
            elif c == "2":
                p = Path(ask("Dossier projet: ")).expanduser().resolve(); p.mkdir(parents=True, exist_ok=True); self.config["project_root"] = str(p); self.workspace = Workspace(self.config)
            elif c == "3":
                n = ask("Nombre de messages: ")
                if n.isdigit(): self.config["history_limit"] = min(200, max(2, int(n)))
            elif c == "4": self.config["animations"] = not self.config.get("animations", True)
            save_config(self.config)

    def run(self):
        while True:
            self.banner("MENU PRINCIPAL")
            console.print("[01] AI CHAT           [02] CODE ASSISTANT\n[03] PROJECT BUILDER   [04] TERMINAL ASSISTANT\n[05] DEBUG & REPAIR     [06] FILE MANAGER\n[07] MEMORY CENTER      [08] API STATUS\n[09] CHANGE API         [10] SETTINGS\n[00] EXIT", style="#7DBBFF")
            choice = ask("GWDOX AI / choix › ")
            if choice in {"0", "00", "exit", "quit"}: return
            handlers = {"1": lambda: self.chat("AI CHAT"), "2": lambda: self.chat("CODE ASSISTANT"), "3": lambda: self.chat("PROJECT BUILDER"), "4": self.terminal, "5": lambda: self.chat("DEBUG & REPAIR"), "6": self.file_manager, "7": self.memory_center, "8": self.api_status, "9": self.api_manager, "10": self.settings}
            if choice in handlers: handlers[choice]()


def main():
    try:
        with console.status("[#438EE4]Initialisation de GWDOX AI…[/]"): app = Application()
        app.run()
    except (KeyboardInterrupt, EOFError): console.print("\n[bold #43A5FF]GWDOX AI — à bientôt.[/]")
    except RuntimeError as exc:
        console.print(f"[red]GWDOX AI: {exc}[/]"); raise SystemExit(1)

# gwdox ai
