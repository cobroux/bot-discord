# paf-ia-mcp

Ce projet donne à Claude l'accès au salon **「🧠」ia-apprentissage** du serveur Discord *La Paf Patrouille* : les messages, les liens et les pièces jointes (PDF, images, fichiers texte et code).

Un seul programme Python fait deux choses :

1. **Un bot Discord** : il archive l'historique du salon puis chaque nouveau message (et les modifications et suppressions) dans une base SQLite. Il télécharge aussi les pièces jointes dans `data/files/`, parce que les liens de Discord expirent. Il répond aussi aux membres dans le salon (section 9).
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

## 7. Déployer gratuitement (Oracle Cloud « Always Free »)

**Pourquoi celui-là ?** Parmi les offres gratuites, c'est la seule qui donne un vrai serveur toujours allumé avec un **disque permanent** (200 Go) sans jamais s'endormir, ce dont SQLite et les fichiers ont besoin. Les limites sont à connaître :

- Une **carte bancaire est demandée** pour vérifier ton identité (rien n'est débité tant que tu restes sur les ressources « Always Free »).
- Oracle peut **récupérer une machine gratuite jugée inactive** (pendant 7 jours, CPU, réseau et mémoire tous sous 20 %). Un bot Discord est très peu actif, donc le risque existe. Si tu passes ton compte en « Pay As You Go », tu restes à 0 € dans les limites gratuites. Les retours de la communauté disent que la récupération ne s'applique alors plus, mais la documentation ne le garantit pas : garde une copie de `data/` (la section 6 est faite pour ça).
- La création d'une machine ARM échoue parfois (« Out of capacity ») : réessaie plus tard ou prends une autre région.
- Les autres offres sont moins adaptées : Render gratuit s'endort et n'a pas de disque, Railway n'offre qu'un crédit d'essai de 5 $, et Fly.io, Koyeb ou Discloud changent souvent leurs conditions (vérifie sur leur page de prix avant de t'y fier).
- **Sans rien payer ni donner de carte :** un vieux PC ou un Raspberry Pi à la maison, avec la même procédure ci-dessous (en local, tu peux aussi utiliser simplement l'option A).

### Étapes

1. Crée un compte sur <https://www.oracle.com/cloud/free/> (carte bancaire et SMS demandés), en choisissant une région proche (ex. Paris ou Francfort).
2. Console Oracle → **Compute → Instances → Create instance** : image **Ubuntu 24.04**, forme **VM.Standard.A1.Flex** (1 cœur et 6 Go suffisent, mention « Always Free-eligible »). Ajoute ta clé SSH publique et télécharge-la ou garde-la.
3. Ouvre les ports **80** et **443** : dans le réseau de l'instance (VCN → Security List → Add Ingress Rules, source `0.0.0.0/0`, TCP, ports 80 et 443).
4. Connecte-toi en SSH, puis installe Docker et ouvre aussi le pare-feu de la machine :
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
   sudo apt-get install -y iptables-persistent   # accepte d'enregistrer les règles
   sudo usermod -aG docker $USER   # puis déconnecte-toi et reconnecte-toi
   ```
5. Il faut un nom de domaine pour le HTTPS (obligatoire pour claude.ai, géré automatiquement par Caddy). **Sans rien créer :** <https://sslip.io> résout `88-96-51-117.sslip.io` vers l'IP `88.96.51.117` (remplace par l'IP de ta machine, points → tirets). Tu peux aussi utiliser ton propre domaine, ou un nom gratuit sur <https://www.duckdns.org>.
6. Récupère le code et configure :
   ```bash
   git clone https://github.com/cobroux/bot-discord.git && cd bot-discord
   cp .env.example .env && nano .env
   ```
   Dans `.env`, renseigne `DISCORD_TOKEN`, `CHANNEL_IDS`, `DOMAIN=monbot.duckdns.org`, et **`MCP_SECRET`** (génère-le avec `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`). Le secret fait partie de l'URL du connecteur : sans lui, personne ne peut lire ton archive. `MCP_TRANSPORT` est déjà réglé sur `http` par le Dockerfile.
   Si le dépôt est privé, utilise un [token d'accès GitHub](https://github.com/settings/tokens) en lecture, ou copie les fichiers avec `scp`.
7. Lance :
   ```bash
   docker compose up -d --build
   docker compose logs -f bot     # tu dois voir « connecté en tant que Paf IA » puis le nombre de messages archivés
   ```
8. Ajoute le connecteur sur claude.ai (section 5, option C) avec l'URL `https://monbot.duckdns.org/TON_MCP_SECRET/mcp`.

Mise à jour du code : `git pull && docker compose up -d --build`. Les données restent dans `data/`.

## 8. (Option) Anniversaires pour tout le serveur

Le bot peut aussi souhaiter les anniversaires. Cette fonction est **indépendante de l'archive IA** : elle utilise une base séparée (`data/birthdays.db`), ne lit aucun message, et le serveur MCP n'y touche pas.

- `/anniversaire ajouter jour mois [annee]` : chacun enregistre **son** anniversaire (l'année est facultative, elle sert à afficher l'âge).
- `/anniversaire supprimer` : retire le sien.
- `/anniversaire liste` : les 10 prochains anniversaires.
- Chaque jour à **9h (heure de Paris)**, le bot poste « 🎂 Joyeux anniversaire @membre ! » dans le salon choisi. Un 29 février est fêté le 28 les années non bissextiles.

### Activation (une seule fois)

1. **Ré-invite le bot avec la portée « commandes slash »** (sans ça, Discord refuse d'enregistrer les commandes). Même lien qu'avant, avec `applications.commands` en plus (remplace `APPLICATION_ID`) :
   ```
   https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot%20applications.commands&permissions=66560&guild_id=ID_DU_SERVEUR&disable_guild_select=true
   ```
   Les permissions du serveur ne changent pas : le bot reste en lecture seule partout.
2. **Autorise le bot à écrire dans le salon des vœux, et seulement là** : clic droit sur le salon → Modifier le salon → Permissions → ajoute le bot → *Voir le salon* et **Envoyer des messages** (ni plus, ni moins).
3. Copie l'ID de ce salon (mode développeur, voir étape 3) et ajoute-le dans `.env` : `BIRTHDAY_CHANNEL_ID=…`.
4. Sur le serveur : `git pull && docker compose up -d --build`. Dans les logs, tu dois voir `anniversaires activés`.

Les membres tapent `/` dans n'importe quel salon où le bot est visible pour voir les commandes. Limites : si le bot est arrêté à 9h pile, les vœux de la journée sont perdus ; les commandes s'appliquent au serveur du salon choisi uniquement.

## 9. Le bot répond dans ia-apprentissage

Dans les salons de `CHANNEL_IDS` (et seulement là, pour ne rien montrer de l'archive privée ailleurs) :

| Commande | Ce qu'elle fait |
|---|---|
| `/cherche recherche` | Cherche dans les messages et le contenu des PDF/fichiers, avec les liens vers les messages (visible par tout le salon) |
| `/derniers [nombre]` | Les derniers messages archivés (visible par toi seul) |
| `/stats` | Nombre de messages et de pièces jointes archivés (visible par toi seul) |
| `/question texte` | Claude répond en s'appuyant sur l'archive du salon * |
| `@Paf IA ta question` | Pareil, en mentionnant le bot dans un message * |

\* Seulement si `ANTHROPIC_API_KEY` est rempli dans `.env` ; sinon le bot rappelle la liste des commandes. Clé à créer sur <https://platform.claude.com> → **API Keys**. Chaque question est facturée sur ce compte (en général quelques centimes) : mets une limite de dépense mensuelle dans la console. Le modèle se change avec `CLAUDE_MODEL`.

### Activation (une seule fois)

1. Si ce n'est pas déjà fait pour les anniversaires, ré-invite le bot avec `applications.commands` (lien de la section 8, étape 1).
2. Dans le salon ia-apprentissage → Modifier le salon → Permissions → le bot → coche **Envoyer des messages** (nécessaire pour répondre aux mentions ; les commandes slash marchent sans).
3. Facultatif : ajoute `ANTHROPIC_API_KEY=…` dans `.env`.
4. Sur le serveur : `git pull && docker compose up -d --build`. Dans les logs, tu dois voir `assistant activé`.

---

## Sécurité et limites

- Le bot n'archive que les salons listés dans `CHANNEL_IDS`. Il n'écrit que là où tu lui donnes *Envoyer des messages* (sections 8 et 9) et ne peut rien modifier ni supprimer.
- Les réponses de Claude ne mentionnent personne (pas de @everyone possible) et ne s'affichent que dans les salons archivés.
- Le token et le secret restent dans `.env` (non versionné). Si le token fuite : portail développeur → Bot → **Reset Token**.
- Les fichiers de plus de `MAX_FILE_MB` (25 Mo par défaut) sont référencés mais pas téléchargés.
- Le texte est extrait des PDF « numériques ». Un PDF scanné (image) n'en contient pas : Claude ne pourra pas le lire par cette voie.
- Les images sont montrées telles quelles à Claude, qui sait les lire (schémas, captures, texte dans l'image).
- Pour un lien posté, Claude voit l'URL et l'aperçu Discord (titre, description), mais ne télécharge pas la page.
- Les fils (threads) créés dans le salon ne sont pas archivés pour l'instant.
