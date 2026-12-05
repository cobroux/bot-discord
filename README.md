# paf-ia-mcp

Ce projet donne à Claude l'accès au salon **「🧠」ia-apprentissage** du serveur Discord *La Paf Patrouille* : les messages, les liens et les pièces jointes (PDF, images, fichiers texte et code).

Un seul programme Python fait deux choses :

1. **Un bot Discord en lecture seule** : il archive l'historique du salon puis chaque nouveau message (et les modifications et suppressions) dans une base SQLite. Il télécharge aussi les pièces jointes dans `data/files/`, parce que les liens de Discord expirent.
2. **Un serveur MCP** : Claude s'y branche et dispose de ces outils :

| Outil | Ce qu'il fait |
|---|---|
| `overview` | Nombre de messages et de pièces jointes, première et dernière date |
| `list_messages` | Parcourt les messages (filtres par date ou par auteur) |
| `search` | Recherche plein texte dans les messages **et** dans le contenu des PDF et fichiers texte (accents ignorés) |
| `get_message` | Affiche un message complet |
| `list_attachments` | Liste les pièces jointes (filtre `pdf`, `image`, `text`, `other`) |
| `read_attachment` | Lit le texte d'un PDF ou d'un fichier, ou montre une image à Claude |

Une fois branché, tu peux demander à Claude par exemple :
- « Résume ce qui a été posté dans ia-apprentissage cette semaine »
- « Cherche tout ce qui parle de RAG et fais-moi une fiche d'apprentissage »
- « Lis le dernier PDF posté et fais-en un résumé en 10 points »

---

## 1. Créer le bot sur Discord (5 min)

1. Va sur <https://discord.com/developers/applications> → **New Application** → nom : `Paf IA` → **Create**.
2. Onglet **Bot** :
   - **Reset Token**, puis copie le token. Garde-le secret : c'est le mot de passe du bot.
   - Section *Privileged Gateway Intents* : active **Message Content Intent**, puis **Save Changes**.
   - Désactive **Public Bot** pour que personne d'autre ne puisse l'inviter.
3. Onglet **General Information** : copie l'**Application ID**.

## 2. Inviter le bot (en lecture seule)

Ouvre cette adresse en remplaçant `APPLICATION_ID` :

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=66560
```

`66560` = **Voir les salons** + **Voir l'historique des messages**, rien d'autre : le bot ne peut ni écrire ni modifier quoi que ce soit.
Choisis *La Paf Patrouille*, puis **Autoriser**.

**Le salon est privé**, il faut donc encore donner l'accès au bot. Deux façons de faire :
- Paramètres du serveur → Membres → le bot → ajoute-lui le rôle **IA apprentissage** ;
- ou, dans les paramètres du salon → Permissions → ajoute le bot avec *Voir le salon* et *Voir l'historique des messages*.

## 3. Récupérer l'ID du salon

Discord → Paramètres utilisateur → **Avancés** → active **Mode développeur**.
Ensuite, clic droit sur le salon 「🧠」ia-apprentissage → **Copier l'identifiant du salon**.

## 4. Installer et lancer

Il faut Python 3.11 ou plus récent.

```bash
git clone https://github.com/cobroux/bot-discord.git
cd bot-discord
python -m venv .venv
# Windows : .venv\Scripts\activate      macOS/Linux : source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows : copy .env.example .env
```

Remplis `.env` avec `DISCORD_TOKEN` et `CHANNEL_IDS`. Ce fichier est ignoré par git, le token ne part donc jamais sur GitHub.

Pour vérifier que tout fonctionne sans Discord : `python test_paf.py` doit afficher `OK`.

## 5. Brancher sur Claude

Choisis **une** des trois options.

### Option A : Claude Desktop sur ton PC (le plus simple)

Claude Desktop lance le programme lui-même. À chaque démarrage, le bot rattrape les messages postés pendant son absence.

Claude Desktop → Paramètres → **Développeur** → **Modifier la config**, puis ajoute :

```json
{
  "mcpServers": {
    "paf-ia": {
      "command": "C:\\chemin\\vers\\paf-ia-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\chemin\\vers\\paf-ia-mcp\\paf_ia_mcp.py"]
    }
  }
}
```

Sur macOS ou Linux : `.../paf-ia-mcp/.venv/bin/python`. Le `.env` placé à côté du script est lu automatiquement. Redémarre ensuite Claude Desktop.

### Option B : Claude Code

```bash
claude mcp add paf-ia -- /chemin/vers/paf-ia-mcp/.venv/bin/python /chemin/vers/paf-ia-mcp/paf_ia_mcp.py
```

### Option C : hébergé (connecteur sur claude.ai, web et mobile)

Le bot tourne alors en continu sur ton serveur.

1. Dans `.env` : `MCP_TRANSPORT=http`, `PORT=8000` et un `MCP_SECRET` long, généré avec :
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`
2. Lance `python paf_ia_mcp.py` avec un gestionnaire qui le redémarre en cas d'arrêt (systemd, pm2, Docker…).
3. Mets-le derrière du **HTTPS** : un reverse proxy comme Caddy ou Nginx, ou l'HTTPS fourni par ton hébergeur. claude.ai exige HTTPS.
4. claude.ai → Paramètres → **Connecteurs** → **Ajouter un connecteur personnalisé** → URL :
   ```
   https://ton-domaine/MCP_SECRET/mcp
   ```

Le secret fait partie de l'URL : toute requête sans ce secret reçoit une erreur 404. Ne partage pas cette URL. Si elle fuite, change `MCP_SECRET`.

Les fichiers à conserver sur le serveur sont dans `data/` : la base `archive.db` et les pièces jointes.

---

## 6. (Option) Copier les ressources sur un Google Drive partagé

Le bot range déjà chaque pièce jointe dans `data/files/`. Pour en envoyer une copie sur un Drive privé que vous partagez, le plus simple est **rclone**. Ce programme gratuit synchronise un dossier vers Google Drive, et il n'y a rien à coder.

1. Installe rclone : <https://rclone.org/install/>.
2. Lance `rclone config` → `n` (nouveau) → nom `gdrive` → type `drive` → laisse vide *client_id* et *client_secret* → scope `1` (accès complet). Une page Google s'ouvre : connecte-toi avec le compte qui possède le Drive.
   Sur un serveur sans navigateur, réponds `n` à *auto config* et suis les instructions (`rclone authorize "drive"` sur ton PC).
3. Dans Google Drive, crée un dossier `Paf IA` et partage-le avec tes potes.
4. Copie les fichiers (ça ne réenvoie que les nouveaux) :
   ```bash
   rclone copy data/files "gdrive:Paf IA" --progress
   ```
5. Pour que ce soit automatique, lance la copie toutes les 10 minutes :
   - Linux (crontab -e) : `*/10 * * * * cd /chemin/vers/paf-ia-mcp && rclone copy data/files "gdrive:Paf IA"`
   - Windows : Planificateur de tâches → action `rclone` avec les arguments `copy C:\chemin\vers\paf-ia-mcp\data\files "gdrive:Paf IA"`

Un fichier supprimé sur Discord reste sur le Drive, parce que `copy` ne supprime rien. Pourquoi pas un « compte de service » Google ? Avec un compte Gmail perso, ces comptes n'ont pas d'espace de stockage et ne peuvent pas déposer de fichiers dans ton Drive.

---

## Sécurité et limites

- Le bot est en **lecture seule** et ne lit que les salons listés dans `CHANNEL_IDS`.
- Le token et le secret restent dans `.env` (non versionné). Si le token fuite : portail développeur → Bot → **Reset Token**.
- Les fichiers de plus de `MAX_FILE_MB` (25 Mo par défaut) sont référencés mais pas téléchargés.
- Le texte est extrait des PDF « numériques ». Un PDF scanné (image) n'en contient pas : Claude ne pourra pas le lire par cette voie.
- Les images sont montrées telles quelles à Claude, qui sait les lire (schémas, captures, texte dans l'image).
- Pour un lien posté, Claude voit l'URL et l'aperçu Discord (titre, description), mais ne télécharge pas la page.
- Les fils (threads) créés dans le salon ne sont pas archivés pour l'instant.
