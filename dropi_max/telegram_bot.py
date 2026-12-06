"""Bot de Telegram de DROPI MAX. Ejecuta: python -m dropi_max.telegram_bot

Variables: TELEGRAM_BOT_TOKEN (de @BotFather) y TELEGRAM_ALLOWED_IDS (IDs separados por coma).
Solo lectura: no crea pedidos ni manda mensajes a clientes.
"""
from __future__ import annotations

import asyncio
import html
import logging
import os

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from . import analytics as A
from .assistant import ask
from .data import load_dataset

log = logging.getLogger("dropi_max.bot")
ALLOWED = {int(x) for x in os.environ.get("TELEGRAM_ALLOWED_IDS", "").split(",") if x.strip()}
REFRESH_MIN = int(os.environ.get("DROPI_MAX_REFRESH_MIN", "15"))
STATE = {"ds": None, "panels": {}, "last": None, "cuenta": None, "chats": set()}


def ds():
    if STATE["ds"] is None:
        STATE["ds"] = load_dataset(STATE["cuenta"])
    return STATE["ds"]


async def cambiar_cuenta(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/cuenta para ver las cuentas, /cuenta ec para cambiar."""
    if not await guard(update):
        return
    from .cuentas import cuenta, cuentas
    cs = cuentas()
    if ctx.args:
        STATE["cuenta"] = cuenta(ctx.args[0]).id
        STATE["ds"], STATE["last"] = None, None
        STATE["last"] = _snapshot_keys()
    actual = cuenta(STATE["cuenta"]).id
    await update.message.reply_text("Cuentas de Dropi:\n" + "\n".join(
        f"{'👉' if c.id == actual else '  '} {c.bandera} {c.nombre} ({c.id}){'' if c.conectada else ' · sin conectar'}" for c in cs)
        + "\n\nCambia con /cuenta " + (cs[-1].id if cs else "mx"))


def allowed(update: Update) -> bool:
    return not ALLOWED or (update.effective_user and update.effective_user.id in ALLOWED)


def _recl(d) -> int:
    from . import reclamos as R
    return R.reclamables(d)["total"]


def _stock_alert(d) -> str:
    from .proveedores import stock
    try:
        av = stock(d)["avisos"]
    except Exception:  # noqa: BLE001
        return ""
    return "".join(f"📦 {html.escape(a['texto'])}\n" for a in av[:3])


def panel_text() -> str:
    d = ds()
    s = A.summary(d)
    sem = A.semaforo(d)
    radar = A.radar(d)
    g = {x["key"]: x["count"] for x in s["groups"]}
    return (
        f"📊 <b>DROPI MAX · panel en vivo</b>\n<i>{s['label']}</i>\n\n"
        f"✅ Entrega: <b>{s['delivery_rate']} %</b> ({s['delivered']}/{s['closed']} cerrados)\n"
        f"📦 Abiertos: <b>{s['open']}</b> · ${s['open_money']:,} MXN\n"
        f"🕓 Por confirmar: <b>{len(sem)}</b> (🔴 {sum(r['level']=='rojo' for r in sem)} · 🟡 {sum(r['level']=='amarillo' for r in sem)})\n"
        f"🚚 En tránsito: {g.get('transito', 0)} · Última milla: {g.get('ultima_milla', 0)}\n"
        f"⚠️ Novedades: {g.get('novedad', 0)} · Fuera de plazo: {len(radar)}\n"
        f"📝 Reclamables: <b>{_recl(d)}</b>\n"
        f"{_stock_alert(d)}"
        f"↩️ Devueltos: {g.get('devuelto', 0)} · Duplicados: {len(A.duplicates(d))}\n\n"
        f"Actualiza cada {REFRESH_MIN} min · datos al {s['as_of'].replace('T', ' ')}"
    )


async def guard(update: Update) -> bool:
    if not allowed(update):
        await update.effective_message.reply_text("No autorizado.")
        return False
    STATE["chats"].add(update.effective_chat.id)  # recibe el resumen diario
    return True


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    await update.message.reply_text(
        "Hola, soy DROPI MAX 🚀\n/panel panel en vivo\n/resumen · /riesgo · /parados · /mapa · /duplicados · /reclamables · /hoy · /cobro · /productos · /stock · /catalogo · /horarios · /clientes · /paqueterias · /impacto · /cuenta\n"
        "/direccion 64000 Monterrey Centro, Monterrey\nO pregúntame en texto libre."
    )


async def panel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    msg = await update.message.reply_text(panel_text(), parse_mode=ParseMode.HTML)
    STATE["panels"][update.effective_chat.id] = msg.message_id
    try:
        await ctx.bot.pin_chat_message(update.effective_chat.id, msg.message_id, disable_notification=True)
    except Exception:  # noqa: BLE001 - en chats privados fijar puede fallar
        pass


def _reply(fn_question: str):
    async def handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not await guard(update):
            return
        await update.message.reply_text(ask(ds(), fn_question)["answer"][:4000])
    return handler


async def direccion(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    await update.message.reply_text(ask(ds(), " ".join(ctx.args) or "direccion")["answer"][:4000])


async def free_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    await update.message.chat.send_action("typing")
    answer = await asyncio.to_thread(lambda: ask(ds(), update.message.text)["answer"])
    await update.message.reply_text(answer[:4000])


def _snapshot_keys():
    return {o.order_id: o.status for o in ds().orders}


async def refresher(app: Application):
    """Cada REFRESH_MIN minutos relee los datos, edita el panel fijado y avisa solo de cambios."""
    from .data import ESTADO_CONEXION
    while True:
        cid = ds().cuenta
        caido = ESTADO_CONEXION.get(cid, {}).get("ok") is False
        await asyncio.sleep(60 if caido else REFRESH_MIN * 60)  # sin conexión: reintenta cada minuto
        before = STATE["last"] or _snapshot_keys()
        STATE["ds"] = await asyncio.to_thread(load_dataset, STATE["cuenta"])
        ahora = ESTADO_CONEXION.get(cid, {}).get("ok")
        if caido != (ahora is False):
            txt = ("🔌 Se perdió la conexión con el MCP de Dropi. Sigo mostrando la última lectura buena y reintento solo cada minuto."
                   if ahora is False else "✅ Conexión con el MCP de Dropi recuperada sola. Datos al día.")
            for chat_id in set(STATE["chats"]) | set(STATE["panels"]):
                try:
                    await app.bot.send_message(chat_id, txt)
                except Exception:  # noqa: BLE001
                    pass
        after = _snapshot_keys()
        STATE["last"] = after
        await _avisar_stock(app)
        new = [k for k in after if k not in before]
        changed = [k for k in after if k in before and after[k] != before[k]]
        for chat_id, msg_id in list(STATE["panels"].items()):
            try:
                await app.bot.edit_message_text(panel_text(), chat_id, msg_id, parse_mode=ParseMode.HTML)
            except Exception as exc:  # noqa: BLE001
                log.info("panel sin cambios o no editable: %s", exc)
            if new or changed:
                lines = [f"🆕 {len(new)} pedidos nuevos"] if new else []
                lines += [f"🔄 {k}: {before[k]} → {after[k]}" for k in changed[:10]]
                await app.bot.send_message(chat_id, "\n".join(lines))


async def _avisar_stock(app: Application):
    """Manda un mensaje solo cuando aparece un aviso de stock nuevo o empeora (bajo → crítico → agotado)."""
    from .proveedores import stock
    try:
        avisos = {a["id"]: a for a in stock(ds())["avisos"]}
    except Exception as exc:  # noqa: BLE001
        log.info("stock no disponible: %s", exc)
        return
    prev = STATE.setdefault("stock_avisos", {})
    nuevos = [a for pid, a in avisos.items() if prev.get(pid) != a["nivel"]]
    STATE["stock_avisos"] = {pid: a["nivel"] for pid, a in avisos.items()}
    if not nuevos:
        return
    txt = "\n".join(("⛔ " if a["nivel"] == "agotado" else "⚠️ ") + a["texto"] for a in nuevos)
    for chat_id in list(STATE["panels"]):
        await app.bot.send_message(chat_id, "📦 Aviso de stock\n" + txt + "\n(Solo aviso: DROPI MAX no hace pedidos.)")


async def hoy(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await guard(update):
        return
    from .resumen_diario import texto
    await update.message.reply_text(texto(ds())[:4000])


async def catalogo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/catalogo [palabra]: productos de Dropi con stock y el precio mínimo para no perder."""
    if not await guard(update):
        return
    from .catalogo import resumen_texto
    await update.message.reply_text(resumen_texto(ds(), texto=" ".join(ctx.args))[:4000])


async def resumen_diario_loop(app: Application):
    """Todos los días a DROPI_MAX_RESUMEN_HORA (8 AM hora de México por defecto) manda el resumen del día."""
    from .resumen_diario import segundos_hasta_envio, texto
    while True:
        await asyncio.sleep(segundos_hasta_envio())
        try:
            STATE["ds"] = await asyncio.to_thread(load_dataset, STATE["cuenta"])
            msg = texto(ds())[:4000]
        except Exception as exc:  # noqa: BLE001
            log.warning("resumen diario no generado: %s", exc)
            continue
        for chat_id in set(STATE["chats"]) | set(STATE["panels"]) | set(ALLOWED):
            try:
                await app.bot.send_message(chat_id, msg)
            except Exception as exc:  # noqa: BLE001 - el usuario aún no abrió chat con el bot
                log.info("no se pudo enviar el resumen a %s: %s", chat_id, exc)
        await asyncio.sleep(60)


async def post_init(app: Application):
    asyncio.create_task(resumen_diario_loop(app))
    STATE["last"] = _snapshot_keys()
    asyncio.create_task(refresher(app))


def main():
    logging.basicConfig(level=logging.INFO)
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("panel", panel))
    app.add_handler(CommandHandler("resumen", _reply("resumen")))
    app.add_handler(CommandHandler("riesgo", _reply("¿qué confirmo hoy?")))
    app.add_handler(CommandHandler("parados", _reply("¿qué está parado?")))
    app.add_handler(CommandHandler("mapa", _reply("¿dónde pongo la pauta?")))
    app.add_handler(CommandHandler("cuenta", cambiar_cuenta))
    app.add_handler(CommandHandler("cobro", _reply("dinero por cobrar")))
    app.add_handler(CommandHandler("productos", _reply("ganancia por producto")))
    app.add_handler(CommandHandler("stock", _reply("stock del proveedor")))
    app.add_handler(CommandHandler("hoy", hoy))
    app.add_handler(CommandHandler("catalogo", catalogo))
    app.add_handler(CommandHandler("horarios", _reply("mejores horarios")))
    app.add_handler(CommandHandler("clientes", _reply("clientes que repiten")))
    app.add_handler(CommandHandler("paqueterias", _reply("cotizar paqueterías")))
    app.add_handler(CommandHandler("reclamables", _reply("reclamables")))
    app.add_handler(CommandHandler("duplicados", _reply("duplicados")))
    app.add_handler(CommandHandler("impacto", _reply("impacto")))
    app.add_handler(CommandHandler("direccion", direccion))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, free_text))
    app.run_polling()


if __name__ == "__main__":
    main()
