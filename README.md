# GWDOX AI V2

Assistant personnel en terminal pour Android Termux : chat persistant, mémoire SQLite, modes code/projet/debug, gestion de fichiers confinée au dossier projet et 4 slots API optionnels avec failover. Identité affichée : **GWDOX AI**.

## Installation Termux

```sh
pkg update && pkg install python git
 git clone https://github.com/saskeygr-sketch/GWDOX-AI.git
cd GWDOX-AI
python -m pip install .
gwdox
```

Une seule API configurée suffit. Tous les slots sont facultatifs; les slots vides et désactivés sont ignorés.

## Configuration API

Dans le menu **09 CHANGE API**, sélectionnez un slot et fournissez l'URL, la clé masquée, le modèle, le corps JSON de requête et le chemin JSON du texte de réponse selon la documentation de votre API. Aucun endpoint ni schéma de requête n'est présupposé. Les placeholders pris en charge dans le JSON configuré sont `{{messages}}`, `{{model}}` et `{{user}}`; les paramètres optionnels sont fusionnés à la racine du corps JSON. `TEST ALL` sonde les slots configurés et actifs.

Les clés sont saisies sans écho et ne sont jamais affichées dans la TUI ou les messages d'erreur. Le fichier `~/.config/gwdox/config.json` contient les clés et est protégé par permissions privées autant que le système le permet : ne le partagez pas.

## Stockage et migration

- Configuration : `~/.config/gwdox/config.json`.
- Mémoire et historique SQLite : `~/.config/gwdox/memory.sqlite3`.
- Les configurations précédentes à deux slots sont migrées automatiquement en quatre slots; la base de mémoire n'est pas touchée.
- Export/import mémoire depuis **07 MEMORY CENTER**.

## Sécurité locale

Le Terminal Assistant n'utilise pas de shell et limite les commandes aux versions Python/pip et `git status`, avec confirmation. Les fichiers sont confinés au dossier projet configuré. Le Project Builder ne crée pas de fichiers existants. Les installations de dépendances et l'exécution de code généré ne sont pas automatiques. Les propositions de debug ne sont pas appliquées sans contrôle.

## Tests

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```
