"""Anniversaires du serveur : commandes /anniversaire + vœux quotidiens à 9h (Paris).

Indépendant de l'archive IA : base SQLite séparée, et le bot ne lit aucun message pour ça.
Activé seulement si BIRTHDAY_CHANNEL_ID est défini.
"""

import datetime as dt
import logging
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

log = logging.getLogger("paf-ia-mcp")
PARIS = ZoneInfo("Europe/Paris")
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]


class BirthdayStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS birthdays "
                        "(user_id INTEGER PRIMARY KEY, day INTEGER, month INTEGER, year INTEGER)")

    def set(self, user_id: int, day: int, month: int, year: int | None):
        self.db.execute("INSERT OR REPLACE INTO birthdays VALUES (?, ?, ?, ?)", (user_id, day, month, year))
        self.db.commit()

    def remove(self, user_id: int) -> bool:
        n = self.db.execute("DELETE FROM birthdays WHERE user_id = ?", (user_id,)).rowcount
        self.db.commit()
        return n > 0

    def all(self) -> list[tuple[int, int, int, int | None]]:
        return self.db.execute("SELECT user_id, day, month, year FROM birthdays").fetchall()


def valid_date(day: int, month: int, year: int | None, today: dt.date) -> str | None:
    """Renvoie un message d'erreur, ou None si la date est correcte (29 février accepté)."""
    try:
        dt.date(year or 2000, month, day)  # 2000 est bissextile
    except ValueError:
        return "Cette date n'existe pas."
    if year is not None and not (1900 <= year <= today.year):
        return "Cette année n'est pas valide."
    if year is not None and dt.date(year, month, min(day, 28)) > today:
        return "Cette date est dans le futur."
    return None


def birthday_this_year(day: int, month: int, year: int) -> dt.date:
    # shortcut: le 29 février est fêté le 28 les années non bissextiles
    try:
        return dt.date(year, month, day)
    except ValueError:
        return dt.date(year, 2, 28)


def due_today(rows, today: dt.date) -> list[tuple[int, int | None]]:
    """(user_id, âge ou None) de ceux dont c'est l'anniversaire aujourd'hui."""
    return [(uid, today.year - y if y else None)
            for uid, d, m, y in rows if birthday_this_year(d, m, today.year) == today]


def upcoming(rows, today: dt.date, limit: int = 10) -> list[tuple[dt.date, int]]:
    out = []
    for uid, d, m, _ in rows:
        nxt = birthday_this_year(d, m, today.year)
        if nxt < today:
            nxt = birthday_this_year(d, m, today.year + 1)
        out.append((nxt, uid))
    return sorted(out)[:limit]


def setup(bot: discord.Client, channel_id: int, db_path: Path):
    """Branche les commandes et la tâche quotidienne sur le bot (bot.tree et bot.hooks requis)."""
    store = BirthdayStore(db_path)
    group = app_commands.Group(name="anniversaire", description="Gère ton anniversaire", guild_only=True)

    @group.command(name="ajouter", description="Enregistre ton anniversaire")
    @app_commands.describe(jour="Jour (1-31)", mois="Mois (1-12)", annee="Année de naissance (facultatif, pour afficher ton âge)")
    async def ajouter(inter: discord.Interaction, jour: app_commands.Range[int, 1, 31],
                      mois: app_commands.Range[int, 1, 12], annee: int | None = None):
        today = dt.datetime.now(PARIS).date()
        if err := valid_date(jour, mois, annee, today):
            return await inter.response.send_message(err, ephemeral=True)
        store.set(inter.user.id, jour, mois, annee)  # toujours le compte de celui qui tape la commande
        await inter.response.send_message(f"C'est noté : {jour} {MONTHS[mois - 1]} 🎂", ephemeral=True)

    @group.command(name="supprimer", description="Supprime ton anniversaire")
    async def supprimer(inter: discord.Interaction):
        ok = store.remove(inter.user.id)
        await inter.response.send_message("Supprimé." if ok else "Tu n'avais pas d'anniversaire enregistré.", ephemeral=True)

    @group.command(name="liste", description="Les prochains anniversaires")
    async def liste(inter: discord.Interaction):
        today = dt.datetime.now(PARIS).date()
        rows = upcoming(store.all(), today)
        text = "\n".join(f"{d.day} {MONTHS[d.month - 1]} : <@{uid}>" for d, uid in rows) or "Aucun anniversaire enregistré."
        await inter.response.send_message(text, allowed_mentions=discord.AllowedMentions.none())

    @tasks.loop(time=dt.time(9, 0, tzinfo=PARIS))
    async def wish():
        channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
        for uid, age in due_today(store.all(), dt.datetime.now(PARIS).date()):
            suffix = f" Déjà {age} ans !" if age else ""
            try:
                await channel.send(f"🎂 Joyeux anniversaire <@{uid}> !{suffix}",
                                   allowed_mentions=discord.AllowedMentions(users=True))
            except discord.DiscordException as e:  # sinon la tâche s'arrêterait pour toujours
                log.error("vœux non envoyés (le bot peut-il écrire dans ce salon ?) : %s", e)

    async def start():
        channel = await bot.fetch_channel(channel_id)
        bot.tree.add_command(group, guild=channel.guild)
        await bot.tree.sync(guild=channel.guild)  # sur le serveur seulement : actif tout de suite
        wish.start()
        log.info("anniversaires activés (salon #%s, vœux à 9h Paris)", getattr(channel, "name", channel_id))

    bot.hooks.append(start)
    return store
