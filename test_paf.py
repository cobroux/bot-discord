"""Auto-test sans Discord : python test_paf.py"""
import asyncio, tempfile
from pathlib import Path
import paf_ia_mcp as p

def make_pdf(text: str) -> bytes:
    """PDF d'une page contenant `text`, construit à la main (avec table xref)."""
    stream = f"BT /F1 12 Tf 10 50 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(stream) + stream + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj" % i + o + b"endobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)

PDF = make_pdf("Transformers attention")

def text_of(res):
    return " ".join(getattr(c, "text", "") or getattr(c, "type", "") for c in res.content)

async def main():
    tmp = Path(tempfile.mkdtemp())
    store = p.Store(tmp / "a.db")
    big = 1234567890123456789
    store.upsert_message({"id": big, "channel_id": 1, "channel_name": "ia", "author": "Enzo",
        "content": "Voici un cours sur les réseaux de neurones https://example.com", "embeds": "",
        "created_at": "2026-12-01T10:00:00+00:00", "edited_at": None, "url": "https://discord.com/x"})
    assert p.kind_of("cours.pdf", None) == "pdf" and p.kind_of("a.py", None) == "text" and p.kind_of("x.png", "image/png") == "image"
    pdf_text = p.extract_text("pdf", PDF)
    assert "Transformers" in pdf_text, pdf_text
    f = tmp / "cours.pdf"; f.write_bytes(PDF)
    store.upsert_attachment({"id": 42, "message_id": big, "filename": "cours.pdf", "content_type": "application/pdf",
        "size": len(PDF), "kind": "pdf", "path": str(f), "text": pdf_text})
    png = tmp / "img.png"; png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    store.upsert_attachment({"id": 43, "message_id": big, "filename": "img.png", "content_type": "image/png",
        "size": 28, "kind": "image", "path": str(png), "text": None})

    mcp = p.build_mcp(store)
    names = {t.name for t in await mcp.list_tools()}
    assert names == {"overview", "list_messages", "search", "get_message", "list_attachments", "read_attachment"}, names
    r = text_of(await mcp.call_tool("search", {"query": "reseaux"}))  # sans accent -> trouve "réseaux"
    assert str(big) in r, r
    r = text_of(await mcp.call_tool("search", {"query": "transformers"}))
    assert "piece_jointe" in r and "cours.pdf" in r, r
    r = text_of(await mcp.call_tool("search", {"query": 'bad "syntax'}))  # ne plante pas
    r = text_of(await mcp.call_tool("read_attachment", {"attachment_id": "42"}))
    assert "Transformers" in r, r
    r = await mcp.call_tool("read_attachment", {"attachment_id": "43"})
    assert r.content[0].type == "image", r
    r = text_of(await mcp.call_tool("list_messages", {"limit": 5}))
    assert "cours.pdf" in r and str(big) in r, r
    # assistant Discord (sans connexion)
    import assistant
    assert p.search_archive(store, "transformers")[0]["filename"] == "cours.pdf"
    seen = {}
    class FakeMessages:
        async def create(self, **kw):
            seen.update(kw)
            B = type("B", (), {})
            th, tx, r = B(), B(), B()
            th.type, tx.type, tx.text = "thinking", "text", "Réponse test"
            r.stop_reason, r.content = "end_turn", [th, tx]
            return r
    fake = type("C", (), {"beta": type("Beta", (), {"messages": FakeMessages()})()})()
    bot = p.ArchiveBot(store, {1})
    cmds = assistant.setup(bot, store, p.search_archive, p.overview_of, claude=fake)
    assert {c.name for c in cmds} == {"cherche", "derniers", "stats", "question"} and bot.hooks and bot.message_hooks
    assert await assistant.ask_claude(fake, store, p.search_archive, "c'est quoi les transformers ?", "Enzo") == "Réponse test"
    assert "cours.pdf" in seen["messages"][0]["content"], seen  # l'extrait du PDF est donné à Claude
    assert assistant.chunks("a" * 4500) == ["a" * 2000, "a" * 2000, "a" * 500]
    store.delete_message(big)
    assert text_of(await mcp.call_tool("search", {"query": "transformers"})).strip() in ("", "[]"), "suppression"
    print("OK")

asyncio.run(main())

# --- anniversaires (sans Discord) ---
import datetime as dt, birthdays as b
d = dt.date
assert b.valid_date(31, 4, None, d(2026, 12, 5)) == "Cette date n'existe pas."
assert b.valid_date(29, 2, None, d(2026, 12, 5)) is None          # 29 fév. accepté sans année
assert b.valid_date(29, 2, 2023, d(2026, 12, 5)) == "Cette date n'existe pas."
assert b.valid_date(1, 1, 2030, d(2026, 12, 5)) == "Cette année n'est pas valide."
assert b.valid_date(14, 7, 1999, d(2026, 12, 5)) is None
bs = b.BirthdayStore(Path(tempfile.mkdtemp()) / "b.db")
bs.set(1, 14, 7, 1999); bs.set(2, 29, 2, None); bs.set(3, 5, 12, 2000); bs.set(1, 15, 7, 1999)  # 1 est écrasé
assert len(bs.all()) == 3
assert b.due_today(bs.all(), d(2026, 12, 5)) == [(3, 26)]
assert b.due_today(bs.all(), d(2026, 2, 28)) == [(2, None)]       # 29 fév. fêté le 28 les années normales
assert b.due_today(bs.all(), d(2028, 2, 29)) == [(2, None)] and b.due_today(bs.all(), d(2028, 2, 28)) == []
assert [u for _, u in b.upcoming(bs.all(), d(2026, 12, 6))] == [2, 1, 3]  # 3 repasse à l'an prochain
assert bs.remove(2) and not bs.remove(2)
print("OK anniversaires")
