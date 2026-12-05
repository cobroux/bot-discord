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
    store.delete_message(big)
    assert text_of(await mcp.call_tool("search", {"query": "transformers"})).strip() in ("", "[]"), "suppression"
    print("OK")

asyncio.run(main())
