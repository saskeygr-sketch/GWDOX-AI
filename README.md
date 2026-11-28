# GWDOX AI

Assistant interactif pour Termux : chat avec historique local, mémoire SQLite, modes code/projet/debug, gestion de fichiers confinée au dossier choisi et commandes locales explicitement autorisées. Identité visible : **GWDOX AI**.

## Installation Termux

```sh
pkg update
pkg install python git
 git clone https://github.com/saskeygr-sketch/GWDOX-AI.git
cd GWDOX-AI
python -m pip install .
gwdox
```

Ou sans installation du paquet : `python -m gwdox_ai` après `python -m pip install -r requirements.txt` et `PYTHONPATH=src`.

## Configuration

Dans le menu **08 API CONFIGURATION**, configurez séparément les deux services avec l'URL exacte, le modèle, le corps JSON et le chemin JSON de réponse fournis par leur documentation. GWDOX AI n'invente pas de format/endpoints. Le JSON de requête accepte les placeholders `{{messages}}`, `{{model}}` et `{{user}}`. Exemple générique à adapter :

```json
{"messages":"{{messages}}","model":"{{model}}"}
```

La clé est saisie sans écho, masquée dans l'écran, conservée dans `~/.config/gwdox/config.json` avec permissions privées autant que possible et jamais écrite dans les journaux. Ne publiez ni ne partagez ce fichier. Aucune API n'est appelée avant configuration.

## Données locales et sécurité

- Mémoire et conversations : `~/.config/gwdox/memory.sqlite3`.
- Configuration : `~/.config/gwdox/config.json`.
- Le gestionnaire de fichiers est limité au dossier projet configuré. Les créations, remplacements et renommages requièrent une confirmation; les fichiers existants ne sont pas écrasés par le Project Builder.
- Le Terminal Assistant n'utilise aucun shell : seules quelques commandes d'information sont permises (versions Python/pip et `git status`) et nécessitent confirmation. Il ne lance jamais le code généré par l'IA.
- DEBUG & REPAIR fournit des diagnostics et propositions; il n'applique pas de patch automatiquement.

La rotation essaie l'API selon la priorité et bascule notamment en cas de quota, timeout, connexion indisponible ou erreur serveur. Les erreurs d'authentification/configuration ne provoquent pas de bascule silencieuse. Les limites de quota sont mises en pause temporairement; vous pouvez les réactiver depuis les paramètres API.

## Commandes de chat

Dans AI CHAT : `/menu` revient au menu, `/clear` efface l'historique après confirmation, `/remember texte` enregistre une note explicite. Le Memory Center permet de consulter, rechercher, modifier et supprimer des notes, ainsi que désactiver la mémoire et nettoyer son contenu.
