"""Bot Discord (lecture seule) + serveur MCP, dans un seul processus.

Le bot archive les messages et pièces jointes des salons choisis dans SQLite
(+ un dossier de fichiers). Le serveur MCP donne à Claude des outils pour
lister, chercher et lire cette archive.
"""

import asyncio
import io
import logging
import os
import re
import sqlite3
import sys
from pathlib import Path

import discord
from discord import app_commands
from mcp.server.mcpserver import Image, MCPServer
from dotenv import load_dotenv
from pypdf import PdfReader

import assistant
import birthdays

load_dotenv(Path(__file__).with_name(".env"))  # avant toute lecture de os.environ

# Les logs vont sur stderr : en mode stdio, stdout est réservé au protocole MCP.
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("paf-ia-mcp")

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).with_name("data")))
MAX_FILE_MB = float(os.environ.get("MAX_FILE_MB", "25"))
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".toml", ".ini", ".log", ".html", ".xml",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".h", ".cpp", ".cs", ".go", ".rs",
    ".rb", ".php", ".sh", ".ps1", ".bat", ".sql", ".css", ".kt", ".swift", ".ipynb",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


# ---------------------------------------------------------------- stockage

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, channel_id INTEGER, channel_name TEXT, author TEXT,
    content TEXT, embeds TEXT, created_at TEXT, edited_at TEXT, url TEXT
);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY, message_id INTEGER, filename TEXT, content_type TEXT,
    size INTEGER, kind TEXT, path TEXT, text TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(ref UNINDEXED, body, tokenize='unicode61 remove_diacritics 2');
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def _index(self, ref: str, body: str):
        self.db.execute("DELETE FROM fts WHERE ref = ?", (ref,))
        if body.strip():
            self.db.execute("INSERT INTO fts (ref, body) VALUES (?, ?)", (ref, body))

    def upsert_message(self, m: dict):
        self.db.execute(
            "INSERT OR REPLACE INTO messages VALUES (:id, :channel_id, :channel_name, :author, :content, :embeds, :created_at, :edited_at, :url)",
            m,
        )
        self._index(f"m:{m['id']}", f"{m['author']}\n{m['content']}\n{m['embeds']}")
        self.db.commit()

    def has_attachment(self, att_id: int) -> bool:
        return self.db.execute("SELECT 1 FROM attachments WHERE id = ?", (att_id,)).fetchone() is not None

    def upsert_attachment(self, a: dict):
        self.db.execute(
            "INSERT OR REPLACE INTO attachments VALUES (:id, :message_id, :filename, :content_type, :size, :kind, :path, :text)", a
        )
        self._index(f"a:{a['id']}", f"{a['filename']}\n{a['text'] or ''}")
        self.db.commit()

    def delete_message(self, msg_id: int):
        for (att_id,) in self.db.execute("SELECT id FROM attachments WHERE message_id = ?", (msg_id,)).fetchall():
            self.db.execute("DELETE FROM fts WHERE ref = ?", (f"a:{att_id}",))
        self.db.execute("DELETE FROM attachments WHERE message_id = ?", (msg_id,))
        self.db.execute("DELETE FROM fts WHERE ref = ?", (f"m:{msg_id}",))
        self.db.execute("DELETE FROM messages WHERE id = ?", (msg_id,))
        self.db.commit()

    def q(self, sql: str, args=()):
        return [dict(r) for r in self.db.execute(sql, args).fetchall()]


def kind_of(filename: str, content_type: str | None) -> str:
    ext = Path(filename).suffix.lower()
    ct = content_type or ""
    if ext == ".pdf" or ct == "application/pdf":
        return "pdf"
    if ext in IMAGE_EXTS or ct.startswith("image/"):
        return "image"
    if ext in TEXT_EXTS or ct.startswith("text/"):
        return "text"
    return "other"


def extract_text(kind: str, data: bytes) -> str | None:
    try:
        if kind == "pdf":
            reader = PdfReader(io.BytesIO(data))
            return "\n\n".join(f"--- page {i + 1} ---\n{p.extract_text() or ''}" for i, p in enumerate(reader.pages))
        if kind == "text":
            return data.decode("utf-8", errors="replace")
    except Exception as e:  # un PDF cassé ne doit pas bloquer l'archivage
        log.warning("extraction impossible: %s", e)
    return None


def overview_of(store: Store) -> dict:
    m = store.q("SELECT COUNT(*) n, MIN(created_at) first, MAX(created_at) last FROM messages")[0]
    kinds = store.q("SELECT kind, COUNT(*) n FROM attachments GROUP BY kind")
    return {"messages": m, "pieces_jointes": kinds}


def search_archive(store: Store, query: str, limit: int = 20) -> list[dict]:
    """Recherche FTS partagée par l'outil MCP et la commande /cherche."""
    sql = ("SELECT ref, snippet(fts, 1, '**', '**', '…', 24) AS extrait FROM fts "
           "WHERE fts MATCH ? ORDER BY rank LIMIT ?")
    try:
        hits = store.q(sql, (query, min(limit, 100)))
    except sqlite3.OperationalError:  # syntaxe FTS invalide : on cherche les mots tels quels
        words = " ".join(f'"{w}"' for w in query.replace('"', " ").split())
        hits = store.q(sql, (words, min(limit, 100))) if words else []
    out = []
    for h in hits:
        typ, ref_id = h["ref"].split(":")
        if typ == "m":
            m = store.q("SELECT id, author, created_at, url FROM messages WHERE id = ?", (int(ref_id),))
            out.append({"type": "message", **(m[0] if m else {"id": ref_id}), "extrait": h["extrait"]})
        else:
            a = store.q("SELECT a.id, a.filename, a.kind, a.message_id, m.author, m.created_at, m.url FROM attachments a "
                        "LEFT JOIN messages m ON m.id = a.message_id WHERE a.id = ?", (int(ref_id),))
            out.append({"type": "piece_jointe", **(a[0] if a else {"id": ref_id}), "extrait": h["extrait"]})
    return out


# ---------------------------------------------------------------- bot Discord

class ArchiveBot(discord.Client):
    def __init__(self, store: Store, channel_ids: set[int]):
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = True
        super().__init__(intents=intents)
        self.store = store
        self.channel_ids = channel_ids
        self.tree = app_commands.CommandTree(self)  # commandes slash (anniversaires, assistant)
        self.hooks = []  # fonctions async lancées au démarrage par les fonctions optionnelles
        self.message_hooks = []  # fonctions async appelées pour chaque nouveau message d'un salon archivé

    async def setup_hook(self):
        for hook in self.hooks:
            try:
                await hook()
            except discord.DiscordException as e:  # une option en panne ne doit pas arrêter l'archive
                log.error("option désactivée (permissions du bot ?) : %s", e)

    async def save(self, msg: discord.Message):
        embeds = "\n".join(
            filter(None, (f"{e.title or ''} {e.description or ''} {e.url or ''}".strip() for e in msg.embeds))
        )
        self.store.upsert_message({
            "id": msg.id, "channel_id": msg.channel.id, "channel_name": getattr(msg.channel, "name", ""),
            "author": msg.author.display_name, "content": msg.content, "embeds": embeds,
            "created_at": msg.created_at.isoformat(), "edited_at": msg.edited_at.isoformat() if msg.edited_at else None,
            "url": msg.jump_url,
        })
        for att in msg.attachments:
            if self.store.has_attachment(att.id):
                continue
            kind = kind_of(att.filename, att.content_type)
            path, text = None, None
            if att.size <= MAX_FILE_MB * 1024 * 1024:
                data = await att.read()  # les liens CDN Discord expirent : on garde une copie locale
                safe = re.sub(r"[^\w.\-]", "_", att.filename)
                path = DATA_DIR / "files" / f"{att.id}_{safe}"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                text = extract_text(kind, data)
            self.store.upsert_attachment({
                "id": att.id, "message_id": msg.id, "filename": att.filename, "content_type": att.content_type,
                "size": att.size, "kind": kind, "path": str(path) if path else None, "text": text,
            })

    async def on_ready(self):
        log.info("connecté en tant que %s", self.user)
        for cid in self.channel_ids:
            try:
                channel = self.get_channel(cid) or await self.fetch_channel(cid)
                n = 0
                async for msg in channel.history(limit=None, oldest_first=True):
                    await self.save(msg)
                    n += 1
                log.info("salon #%s : %d messages archivés", getattr(channel, "name", cid), n)
            except discord.DiscordException as e:
                log.error("salon %s illisible (le bot y a-t-il accès ?) : %s", cid, e)

    async def on_message(self, msg: discord.Message):
        if msg.channel.id in self.channel_ids:
            await self.save(msg)
            for hook in self.message_hooks:
                await hook(msg)

    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        if payload.channel_id in self.channel_ids:
            channel = self.get_channel(payload.channel_id)
            await self.save(await channel.fetch_message(payload.message_id))

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if payload.channel_id in self.channel_ids:
            self.store.delete_message(payload.message_id)


# ---------------------------------------------------------------- serveur MCP

def build_mcp(store: Store) -> MCPServer:
    mcp = MCPServer(
        "paf-ia",
        instructions=(
            "Archive du salon Discord ia-apprentissage (messages + pièces jointes). "
            "Utilise search pour trouver un sujet, list_messages pour parcourir, "
            "read_attachment pour lire un PDF, un fichier texte/code ou voir une image."
        ),
    )

    def att_summary(msg_id: int):
        return store.q("SELECT id, filename, kind, size FROM attachments WHERE message_id = ?", (msg_id,))

    def ids_as_str(rows: list[dict]) -> list[dict]:
        # les ids Discord dépassent la précision des nombres JSON côté client
        for r in rows:
            for k in ("id", "message_id", "channel_id"):
                if r.get(k) is not None:
                    r[k] = str(r[k])
        return rows

    @mcp.tool()
    def overview() -> dict:
        """Résumé de l'archive : nombre de messages et de pièces jointes, première et dernière date."""
        return overview_of(store)

    @mcp.tool()
    def list_messages(limit: int = 50, before: str | None = None, after: str | None = None, author: str | None = None) -> list[dict]:
        """Liste les messages, du plus récent au plus ancien.
        before/after : date ISO (ex. 2026-11-01). author : filtre sur le pseudo (partiel)."""
        sql, args = "SELECT * FROM messages WHERE 1=1", []
        if before:
            sql += " AND created_at < ?"; args.append(before)
        if after:
            sql += " AND created_at > ?"; args.append(after)
        if author:
            sql += " AND author LIKE ?"; args.append(f"%{author}%")
        sql += " ORDER BY created_at DESC LIMIT ?"; args.append(min(limit, 500))
        rows = store.q(sql, args)
        for r in rows:
            r["attachments"] = ids_as_str(att_summary(r["id"]))
        return ids_as_str(rows)

    @mcp.tool()
    def search(query: str, limit: int = 20) -> list[dict]:
        """Recherche plein texte dans les messages ET le contenu des pièces jointes (PDF, texte, code).
        Accepte plusieurs mots, "expression exacte", OR, préfixe*."""
        return ids_as_str(search_archive(store, query, limit))

    @mcp.tool()
    def get_message(message_id: str) -> dict:
        """Un message complet avec la liste de ses pièces jointes."""
        rows = store.q("SELECT * FROM messages WHERE id = ?", (int(message_id),))
        if not rows:
            return {"erreur": "message introuvable"}
        rows[0]["attachments"] = ids_as_str(att_summary(rows[0]["id"]))
        return ids_as_str(rows)[0]

    @mcp.tool()
    def list_attachments(kind: str = "all", limit: int = 50) -> list[dict]:
        """Liste les pièces jointes, plus récentes d'abord. kind : all, pdf, image, text, other."""
        sql = ("SELECT a.id, a.filename, a.kind, a.size, a.message_id, m.author, m.created_at, m.url "
               "FROM attachments a LEFT JOIN messages m ON m.id = a.message_id")
        args: list = []
        if kind != "all":
            sql += " WHERE a.kind = ?"; args.append(kind)
        sql += " ORDER BY m.created_at DESC LIMIT ?"; args.append(min(limit, 500))
        return ids_as_str(store.q(sql, args))

    @mcp.tool()
    def read_attachment(attachment_id: str, offset: int = 0, max_chars: int = 30000) -> str | Image:
        """Lit une pièce jointe : texte extrait d'un PDF ou d'un fichier texte/code (par morceaux avec offset),
        ou l'image elle-même pour que Claude la regarde."""
        rows = store.q("SELECT * FROM attachments WHERE id = ?", (int(attachment_id),))
        if not rows:
            return "pièce jointe introuvable"
        a = rows[0]
        if not a["path"] or not Path(a["path"]).exists():
            return f"{a['filename']} n'a pas été téléchargé (taille {a['size']} octets, limite {MAX_FILE_MB} Mo)."
        if a["kind"] == "image":
            return Image(path=a["path"])
        if a["text"] is None:
            return f"{a['filename']} ({a['kind']}) : pas de texte extractible."
        chunk = a["text"][offset:offset + max_chars]
        rest = len(a["text"]) - offset - len(chunk)
        return chunk + (f"\n\n[… encore {rest} caractères : rappelle read_attachment avec offset={offset + len(chunk)}]" if rest > 0 else "")

    return mcp


# ---------------------------------------------------------------- lancement

async def main():
    token = os.environ.get("DISCORD_TOKEN")
    channel_ids = {int(c) for c in os.environ.get("CHANNEL_IDS", "").replace(" ", "").split(",") if c}
    if not token or not channel_ids:
        sys.exit("DISCORD_TOKEN et CHANNEL_IDS sont obligatoires (voir .env.example).")

    store = Store(DATA_DIR / "archive.db")
    bot = ArchiveBot(store, channel_ids)
    assistant.setup(bot, store, search_archive, overview_of)
    if birthday_channel := os.environ.get("BIRTHDAY_CHANNEL_ID"):
        birthdays.setup(bot, int(birthday_channel), DATA_DIR / "birthdays.db")
    mcp = build_mcp(store)

    if os.environ.get("MCP_TRANSPORT", "stdio") == "stdio":
        server = mcp.run_stdio_async()
    else:
        secret = os.environ.get("MCP_SECRET", "")
        if len(secret) < 24:
            sys.exit("En mode http, MCP_SECRET (24 caractères ou plus) est obligatoire : il protège l'URL.")
        server = mcp.run_streamable_http_async(
            host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8000")),
            streamable_http_path=f"/{secret}/mcp",
        )

    tasks = [asyncio.create_task(bot.start(token)), asyncio.create_task(server)]
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for t in pending:
        t.cancel()
    await bot.close()
    for t in done:
        t.result()  # remonte l'erreur éventuelle (ex. token invalide)


if __name__ == "__main__":
    asyncio.run(main())
