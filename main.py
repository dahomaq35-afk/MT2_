# -*- coding: utf-8 -*-
"""
MT2 Discord Bot
Python 3.10+ | discord.py 2.7.1
ضع DISCORD_TOKEN في متغيرات البيئة على Render.
"""

import os
import sqlite3
import asyncio
import traceback
from datetime import timedelta
from typing import Optional
from threading import Thread

import discord
from discord import app_commands
from discord.ext import commands
from flask import Flask

# -------------------- Flask --------------------

app = Flask(__name__)


@app.route("/")
def home():
    return "MT2 Bot is Online!", 200


@app.route("/health")
def health():
    return "OK", 200


def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, use_reloader=False)


def keep_alive():
    Thread(target=run_flask, daemon=True).start()


# -------------------- إعدادات البوت --------------------

BOT_NAME = "MT2"
DB_PATH = os.getenv("DB_PATH", "mt2_bot.db")
TOKEN = os.getenv("DISCORD_TOKEN")
DEFAULT_COLOR = 0x5865F2

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree


# -------------------- قاعدة البيانات --------------------

def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                guild_id INTEGER NOT NULL,
                key TEXT NOT NULL,
                value TEXT,
                PRIMARY KEY (guild_id, key)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                channel_id INTEGER PRIMARY KEY,
                guild_id INTEGER NOT NULL,
                opener_id INTEGER NOT NULL,
                claimed_by INTEGER
            )
        """)


def get_setting(guild_id: int, key: str, default=None):
    with db() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE guild_id=? AND key=?",
            (guild_id, key)
        ).fetchone()

    return row["value"] if row else default


def set_setting(guild_id: int, key: str, value):
    with db() as con:
        con.execute("""
            INSERT INTO settings(guild_id,key,value)
            VALUES(?,?,?)
            ON CONFLICT(guild_id,key)
            DO UPDATE SET value=excluded.value
        """, (guild_id, key, str(value)))


# -------------------- إصلاح الردود الخاصة --------------------

async def private(
    interaction: discord.Interaction,
    content=None,
    *,
    embed=None,
    embeds=None
):
    if embed is not None and embeds is not None:
        raise ValueError("استخدم embed أو embeds وليس الاثنين معاً.")

    kwargs = {"ephemeral": True}

    if content is not None:
        kwargs["content"] = content

    if embed is not None:
        kwargs["embed"] = embed

    if embeds is not None:
        kwargs["embeds"] = embeds

    try:
        if interaction.response.is_done():
            return await interaction.followup.send(**kwargs)

        return await interaction.response.send_message(**kwargs)

    except discord.HTTPException:
        traceback.print_exc()
        return None


# -------------------- إصلاح الألوان --------------------

def parse_color(value: str) -> discord.Color:
    value = str(value or "").strip()

    if value.startswith("#"):
        value = value[1:]
    elif value.lower().startswith("0x"):
        value = value[2:]

    if len(value) == 3:
        value = "".join(char * 2 for char in value)

    if (
        len(value) != 6
        or any(char not in "0123456789abcdefABCDEF" for char in value)
    ):
        raise ValueError(
            "اللون غير صحيح. اكتب HEX مثل #5865F2 أو 5865F2."
        )

    return discord.Color(int(value, 16))


def member_permissions():
    return app_commands.guild_only()


def has_bot_perms(**perms):
    return app_commands.checks.bot_has_permissions(**perms)


async def send_log(guild: discord.Guild, text: str):
    channel_id = get_setting(guild.id, "log_channel")

    if not channel_id:
        return

    try:
        channel = guild.get_channel(int(channel_id))
    except (ValueError, TypeError):
        return

    if channel:
        try:
            await channel.send(
                text,
                allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.HTTPException:
            traceback.print_exc()


# -------------------- أحداث البوت --------------------

@bot.event
async def on_ready():
    try:
        synced = await tree.sync()
        print(f"تم تسجيل {len(synced)} أمر Slash.")

    except Exception as exc:
        print(f"تعذر مزامنة الأوامر: {exc}")
        traceback.print_exc()

    print(f"{BOT_NAME} يعمل باسم {bot.user} ({bot.user.id})")


@bot.event
async def on_member_join(member: discord.Member):
    channel_id = get_setting(member.guild.id, "welcome_channel")

    if not channel_id:
        return

    try:
        channel = member.guild.get_channel(int(channel_id))
    except (ValueError, TypeError):
        return

    if not channel:
        return

    message = get_setting(
        member.guild.id,
        "welcome_text",
        "يا هلا {user} نورت سيرفر {server}!"
    )

    color_text = get_setting(
        member.guild.id,
        "welcome_color",
        "5865F2"
    )

    use_mention = get_setting(
        member.guild.id,
        "welcome_mention",
        "1"
    ) == "1"

    try:
        color = parse_color(color_text)
    except ValueError:
        color = discord.Color(DEFAULT_COLOR)

    description = (
        message.replace("{user}", member.mention)
        .replace("{server}", member.guild.name)
        .replace("{count}", str(member.guild.member_count or 0))
        .replace(
            "{name}",
            discord.utils.escape_markdown(member.display_name)
        )
    )

    embed = discord.Embed(
        title="أهلاً وسهلاً بك!",
        description=description,
        color=color
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(
        text=f"أنت العضو رقم {member.guild.member_count}"
    )

    try:
        await channel.send(
            content=member.mention if use_mention else None,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(
                users=True,
                roles=False,
                everyone=False
            )
        )
    except discord.HTTPException:
        traceback.print_exc()


@bot.event
async def on_member_remove(member: discord.Member):
    channel_id = get_setting(member.guild.id, "leave_channel")

    if not channel_id:
        return

    try:
        channel = member.guild.get_channel(int(channel_id))
    except (ValueError, TypeError):
        return

    if channel:
        text = get_setting(
            member.guild.id,
            "leave_text",
            "غادرنا {name}، نتمنى له التوفيق."
        )

        text = text.replace(
            "{name}",
            discord.utils.escape_markdown(member.display_name)
        )
        text = text.replace("{server}", member.guild.name)

        try:
            await channel.send(text)
        except discord.HTTPException:
            traceback.print_exc()


# -------------------- أوامر عامة --------------------

@tree.command(name="help", description="عرض قائمة أوامر MT2")
@app_commands.guild_only()
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="قائمة أوامر MT2",
        description="جميع الأوامر تبدأ بعلامة `/`، وردود تنفيذ الأوامر خاصة بك.",
        color=DEFAULT_COLOR
    )

    embed.add_field(
        name="التصميم",
        value="`/embed` إنشاء إمبد مخصص\n`/announce` إعلان\n`/say` إرسال نص",
        inline=False
    )

    embed.add_field(
        name="الترحيب",
        value="`/welcome_setup` إعداد الترحيب\n`/welcome_test` تجربة الترحيب\n`/leave_setup` إعداد المغادرة",
        inline=False
    )

    embed.add_field(
        name="الإدارة",
        value="`/ban` `/kick` `/timeout` `/untimeout`\n`/warn` `/warnings` `/clear` `/lock` `/unlock`\n`/hide` `/unhide` `/slowmode` `/nick` `/role` `/unrole`",
        inline=False
    )

    embed.add_field(
        name="السيرفر والأعضاء",
        value="`/serverinfo` `/userinfo` `/avatar` `/banner` `/ping`",
        inline=False
    )

    embed.add_field(
        name="التفاعل والتذاكر",
        value=(
            "`/poll` `/suggest` `/ticket_close` `/ticket_claim` `/afk`\n"
            "`/ticket_admin_role` تحديد رتبة إدارة التذاكر"
        ),
        inline=False
    )

    embed.add_field(
        name="إعدادات التذاكر",
        value="`/ticket_category` تحديد تصنيف التذاكر\n`/ticket_setup` إنشاء لوحة التذاكر",
        inline=False
    )

    embed.add_field(
        name="الإعدادات",
        value="`/set_logs` تحديد قناة سجل الإجراءات",
        inline=False
    )

    await private(interaction, embed=embed)


@tree.command(name="ping", description="معرفة سرعة استجابة البوت")
@app_commands.guild_only()
async def ping(interaction: discord.Interaction):
    await private(
        interaction,
        f"🏓 سرعة الاستجابة: `{round(bot.latency * 1000)}ms`"
    )


@tree.command(name="serverinfo", description="عرض معلومات السيرفر")
@app_commands.guild_only()
async def serverinfo(interaction: discord.Interaction):
    g = interaction.guild

    embed = discord.Embed(
        title=f"معلومات {g.name}",
        color=DEFAULT_COLOR
    )

    if g.icon:
        embed.set_thumbnail(url=g.icon.url)

    embed.add_field(
        name="المالك",
        value=g.owner.mention if g.owner else "غير معروف"
    )
    embed.add_field(name="الأعضاء", value=str(g.member_count))
    embed.add_field(name="القنوات", value=str(len(g.channels)))
    embed.add_field(name="الرتب", value=str(len(g.roles)))

    embed.add_field(
        name="تاريخ الإنشاء",
        value=discord.utils.format_dt(g.created_at, "D"),
        inline=False
    )

    await private(interaction, embed=embed)


@tree.command(name="userinfo", description="عرض معلومات عضو")
@app_commands.guild_only()
async def userinfo(
    interaction: discord.Interaction,
    العضو: Optional[discord.Member] = None
):
    member = العضو or interaction.user

    embed = discord.Embed(
        title=f"معلومات {member}",
        color=DEFAULT_COLOR
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="الاسم", value=member.mention)
    embed.add_field(name="المعرف", value=str(member.id))

    embed.add_field(
        name="أعلى رتبة",
        value=member.top_role.mention if member.top_role else "لا يوجد"
    )

    embed.add_field(
        name="انضم للسيرفر",
        value=discord.utils.format_dt(member.joined_at, "D")
        if member.joined_at else "غير معروف",
        inline=False
    )

    embed.add_field(
        name="أنشأ الحساب",
        value=discord.utils.format_dt(member.created_at, "D"),
        inline=False
    )

    await private(interaction, embed=embed)


@tree.command(name="avatar", description="عرض صورة حساب عضو")
@app_commands.guild_only()
async def avatar(
    interaction: discord.Interaction,
    العضو: Optional[discord.Member] = None
):
    user = العضو or interaction.user

    embed = discord.Embed(
        title=f"صورة {user}",
        color=DEFAULT_COLOR
    )
    embed.set_image(url=user.display_avatar.url)

    await private(interaction, embed=embed)


@tree.command(name="banner", description="عرض بانر حساب مستخدم")
@app_commands.guild_only()
async def banner(
    interaction: discord.Interaction,
    المستخدم: Optional[discord.User] = None
):
    user = المستخدم or interaction.user
    user = await bot.fetch_user(user.id)

    if not user.banner:
        return await private(
            interaction,
            "هذا الحساب لا يحتوي على بانر."
        )

    embed = discord.Embed(
        title=f"بانر {user}",
        color=DEFAULT_COLOR
    )
    embed.set_image(url=user.banner.url)

    await private(interaction, embed=embed)


# -------------------- الإمبد والإعلانات --------------------

@tree.command(name="embed", description="إنشاء إمبد مخصص وإرساله إلى قناة")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_messages=True)
async def embed_command(
    interaction: discord.Interaction,
    القناة: discord.TextChannel,
    اللون: str,
    العنوان: Optional[str] = None,
    الوصف: Optional[str] = None,
    النص_خارج_الإمبد: Optional[str] = None,
    الصورة: Optional[str] = None,
    الصورة_المصغرة: Optional[str] = None,
    الفوتر: Optional[str] = None,
    الكاتب: Optional[str] = None,
    الحقل1_العنوان: Optional[str] = None,
    الحقل1_النص: Optional[str] = None,
    الحقل2_العنوان: Optional[str] = None,
    الحقل2_النص: Optional[str] = None,
):
    try:
        color = parse_color(اللون)
    except ValueError as exc:
        return await private(interaction, str(exc))

    embed = discord.Embed(
        title=العنوان,
        description=الوصف,
        color=color
    ) if (
        العنوان or الوصف or الصورة or الصورة_المصغرة
        or الفوتر or الكاتب or الحقل1_العنوان or الحقل2_العنوان
    ) else None

    if embed is None and not النص_خارج_الإمبد:
        return await private(
            interaction,
            "أضف عنواناً أو وصفاً أو نصاً خارج الإمبد على الأقل."
        )

    if embed is not None and الصورة:
        embed.set_image(url=الصورة)

    if embed is not None and الصورة_المصغرة:
        embed.set_thumbnail(url=الصورة_المصغرة)

    if embed is not None and الفوتر:
        embed.set_footer(text=الفوتر)

    if embed is not None and الكاتب:
        embed.set_author(name=الكاتب)

    if embed is not None and الحقل1_العنوان and الحقل1_النص:
        embed.add_field(
            name=الحقل1_العنوان,
            value=الحقل1_النص,
            inline=False
        )

    if embed is not None and الحقل2_العنوان and الحقل2_النص:
        embed.add_field(
            name=الحقل2_العنوان,
            value=الحقل2_النص,
            inline=False
        )

    try:
        await القناة.send(
            content=النص_خارج_الإمبد,
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

        await private(
            interaction,
            f"تم إرسال الإمبد إلى {القناة.mention} بنجاح."
        )

    except discord.Forbidden:
        await private(
            interaction,
            "ما عندي صلاحية إرسال الرسائل أو الإمبدات في هذه القناة."
        )

    except discord.HTTPException:
        await private(
            interaction,
            "تعذر إرسال الإمبد. تأكد من صحة الروابط وطول النصوص."
        )


@tree.command(name="announce", description="إرسال إعلان بإمبد")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def announce(
    interaction: discord.Interaction,
    القناة: discord.TextChannel,
    العنوان: str,
    النص: str,
    اللون: str = "#5865F2",
    منشن_الجميع: bool = False
):
    try:
        color = parse_color(اللون)
    except ValueError as exc:
        return await private(interaction, str(exc))

    embed = discord.Embed(
        title=العنوان,
        description=النص,
        color=color
    )
    embed.set_footer(text=interaction.guild.name)

    try:
        await القناة.send(
            embed=embed,
            content="@everyone" if منشن_الجميع else None,
            allowed_mentions=discord.AllowedMentions(
                everyone=منشن_الجميع
            )
        )

        await private(
            interaction,
            f"تم إرسال الإعلان في {القناة.mention}."
        )

    except discord.Forbidden:
        await private(
            interaction,
            "البوت لا يملك صلاحية إرسال الإعلان في هذه القناة."
        )

    except discord.HTTPException:
        await private(
            interaction,
            "تعذر إرسال الإعلان. تحقق من محتواه وصلاحيات القناة."
        )


@tree.command(name="say", description="إرسال رسالة نصية في قناة")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_messages=True)
async def say(
    interaction: discord.Interaction,
    القناة: discord.TextChannel,
    النص: str
):
    try:
        await القناة.send(
            النص,
            allowed_mentions=discord.AllowedMentions.none()
        )

        await private(
            interaction,
            f"تم إرسال رسالتك في {القناة.mention}."
        )

    except discord.Forbidden:
        await private(interaction, "البوت لا يملك صلاحية الإرسال في القناة.")


# -------------------- الترحيب والمغادرة --------------------

@tree.command(name="welcome_setup", description="إعداد الترحيب التلقائي بإمبد")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def welcome_setup(
    interaction: discord.Interaction,
    القناة: discord.TextChannel,
    النص: str = "يا هلا {user} نورت سيرفر {server}!",
    اللون: str = "#5865F2",
    منشن_العضو: bool = True
):
    try:
        parse_color(اللون)
    except ValueError as exc:
        return await private(interaction, str(exc))

    set_setting(interaction.guild_id, "welcome_channel", القناة.id)
    set_setting(interaction.guild_id, "welcome_text", النص)
    set_setting(interaction.guild_id, "welcome_color", اللون)
    set_setting(
        interaction.guild_id,
        "welcome_mention",
        "1" if منشن_العضو else "0"
    )

    await private(
        interaction,
        "تم إعداد الترحيب بنجاح.\n"
        "المتغيرات المتاحة: `{user}` منشن العضو، `{name}` اسمه، "
        "`{server}` اسم السيرفر، `{count}` عدد الأعضاء."
    )


@tree.command(name="welcome_test", description="معاينة رسالة الترحيب")
@app_commands.guild_only()
async def welcome_test(interaction: discord.Interaction):
    channel_id = get_setting(
        interaction.guild_id,
        "welcome_channel"
    )

    if not channel_id:
        return await private(
            interaction,
            "إعداد الترحيب غير مكتمل. استخدم `/welcome_setup` أولاً."
        )

    try:
        channel = interaction.guild.get_channel(int(channel_id))
    except (ValueError, TypeError):
        channel = None

    if not channel:
        return await private(
            interaction,
            "قناة الترحيب المحفوظة غير موجودة."
        )

    text = get_setting(
        interaction.guild_id,
        "welcome_text",
        "يا هلا {user} نورت سيرفر {server}!"
    )

    color_text = get_setting(
        interaction.guild_id,
        "welcome_color",
        "5865F2"
    )

    try:
        color = parse_color(color_text)
    except ValueError:
        color = discord.Color(DEFAULT_COLOR)

    embed = discord.Embed(
        title="أهلاً وسهلاً بك!",
        description=text.replace("{user}", interaction.user.mention)
        .replace("{server}", interaction.guild.name)
        .replace("{count}", str(interaction.guild.member_count or 0))
        .replace("{name}", interaction.user.display_name),
        color=color
    )

    embed.set_thumbnail(url=interaction.user.display_avatar.url)

    try:
        await channel.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )
        await private(
            interaction,
            f"تم إرسال المعاينة إلى {channel.mention}."
        )
    except discord.Forbidden:
        await private(
            interaction,
            "البوت لا يملك صلاحية الإرسال في قناة الترحيب."
        )


@tree.command(name="leave_setup", description="إعداد رسالة مغادرة الأعضاء")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def leave_setup(
    interaction: discord.Interaction,
    القناة: discord.TextChannel,
    النص: str = "غادرنا {name}، نتمنى له التوفيق."
):
    set_setting(interaction.guild_id, "leave_channel", القناة.id)
    set_setting(interaction.guild_id, "leave_text", النص)

    await private(
        interaction,
        f"تم إعداد رسالة المغادرة في {القناة.mention}."
    )


@tree.command(name="set_logs", description="تحديد قناة سجل إجراءات الإدارة")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def set_logs(
    interaction: discord.Interaction,
    القناة: discord.TextChannel
):
    set_setting(interaction.guild_id, "log_channel", القناة.id)

    await private(
        interaction,
        f"تم تحديد قناة السجلات: {القناة.mention}."
    )


# -------------------- أدوات الإدارة --------------------

@tree.command(name="ban", description="حظر عضو من السيرفر")
@app_commands.guild_only()
@app_commands.checks.has_permissions(ban_members=True)
@app_commands.checks.bot_has_permissions(ban_members=True)
async def ban(
    interaction: discord.Interaction,
    العضو: discord.Member,
    السبب: str = "بدون سبب"
):
    if العضو.id == interaction.user.id or العضو.id == bot.user.id:
        return await private(interaction, "لا يمكنك حظر هذا العضو.")

    try:
        await العضو.ban(reason=f"{السبب} | بواسطة {interaction.user}")

        await send_log(
            interaction.guild,
            f"🔨 تم حظر عضو. المعرف: `{العضو.id}` | السبب: {السبب}"
        )

        await private(
            interaction,
            f"تم حظر {العضو.mention}.\nالسبب: {السبب}"
        )

    except discord.Forbidden:
        await private(
            interaction,
            "لا أملك صلاحية حظر هذا العضو. تحقق من ترتيب الرتب."
        )


@tree.command(name="kick", description="طرد عضو من السيرفر")
@app_commands.guild_only()
@app_commands.checks.has_permissions(kick_members=True)
@app_commands.checks.bot_has_permissions(kick_members=True)
async def kick(
    interaction: discord.Interaction,
    العضو: discord.Member,
    السبب: str = "بدون سبب"
):
    try:
        await العضو.kick(reason=f"{السبب} | بواسطة {interaction.user}")

        await send_log(
            interaction.guild,
            f"👢 تم طرد عضو. المعرف: `{العضو.id}` | السبب: {السبب}"
        )

        await private(
            interaction,
            f"تم طرد {العضو.mention}.\nالسبب: {السبب}"
        )

    except discord.Forbidden:
        await private(
            interaction,
            "لا أملك صلاحية طرد هذا العضو. تحقق من ترتيب الرتب."
        )


@tree.command(name="timeout", description="إعطاء عضو مهلة مؤقتة بالدقائق")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
@app_commands.checks.bot_has_permissions(moderate_members=True)
async def timeout(
    interaction: discord.Interaction,
    العضو: discord.Member,
    الدقائق: app_commands.Range[int, 1, 40320],
    السبب: str = "بدون سبب"
):
    if العضو.id == interaction.user.id:
        return await private(interaction, "لا يمكنك إعطاء نفسك مهلة.")

    try:
        await العضو.timeout(timedelta(minutes=الدقائق), reason=السبب)

        await send_log(
            interaction.guild,
            f"⏳ مهلة للعضو `{العضو.id}` لمدة {الدقائق} دقيقة. السبب: {السبب}"
        )

        await private(
            interaction,
            f"تم إعطاء {العضو.mention} مهلة لمدة {الدقائق} دقيقة."
        )
    except discord.Forbidden:
        await private(interaction, "لا أملك صلاحية إعطاء المهلة لهذا العضو.")


@tree.command(name="untimeout", description="إزالة المهلة عن عضو")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def untimeout(
    interaction: discord.Interaction,
    العضو: discord.Member
):
    try:
        await العضو.timeout(None)
        await private(interaction, f"تمت إزالة المهلة عن {العضو.mention}.")
    except discord.Forbidden:
        await private(interaction, "لا أملك صلاحية إزالة المهلة.")


@tree.command(name="warn", description="تسجيل تحذير على عضو")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def warn(
    interaction: discord.Interaction,
    العضو: discord.Member,
    السبب: str
):
    with db() as con:
        con.execute(
            """
            INSERT INTO warnings(guild_id,user_id,moderator_id,reason)
            VALUES(?,?,?,?)
            """,
            (interaction.guild_id, العضو.id, interaction.user.id, السبب)
        )

        count = con.execute(
            """
            SELECT COUNT(*) AS n
            FROM warnings
            WHERE guild_id=? AND user_id=?
            """,
            (interaction.guild_id, العضو.id)
        ).fetchone()["n"]

    await send_log(
        interaction.guild,
        f"⚠️ تحذير لـ `{العضو.id}`: {السبب} | إجمالي التحذيرات: {count}"
    )

    await private(
        interaction,
        f"تم تسجيل تحذير على {العضو.mention}. إجمالي تحذيراته: `{count}`."
    )


@tree.command(name="warnings", description="عرض تحذيرات عضو")
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def warnings(
    interaction: discord.Interaction,
    العضو: discord.Member
):
    with db() as con:
        rows = con.execute(
            """
            SELECT reason, moderator_id, created_at
            FROM warnings
            WHERE guild_id=? AND user_id=?
            ORDER BY id DESC
            LIMIT 10
            """,
            (interaction.guild_id, العضو.id)
        ).fetchall()

    if not rows:
        return await private(
            interaction,
            "هذا العضو ليس لديه تحذيرات مسجلة."
        )

    lines = [
        f"• {r['reason']} — بواسطة <@{r['moderator_id']}> ({r['created_at']})"
        for r in rows
    ]

    embed = discord.Embed(
        title=f"تحذيرات {العضو}",
        description="\n".join(lines),
        color=0xF1C40F
    )

    await private(interaction, embed=embed)


@tree.command(name="clear", description="حذف عدد من الرسائل")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_messages=True)
@app_commands.checks.bot_has_permissions(manage_messages=True)
async def clear(
    interaction: discord.Interaction,
    العدد: app_commands.Range[int, 1, 100]
):
    await interaction.response.defer(ephemeral=True)

    try:
        deleted = await interaction.channel.purge(limit=العدد)
        await interaction.followup.send(
            f"تم حذف `{len(deleted)}` رسالة.",
            ephemeral=True
        )
    except discord.Forbidden:
        await interaction.followup.send(
            "البوت لا يملك صلاحية حذف الرسائل.",
            ephemeral=True
        )
    except discord.HTTPException:
        await interaction.followup.send(
            "تعذر حذف الرسائل.",
            ephemeral=True
        )


@tree.command(name="lock", description="قفل القناة الحالية")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def lock(interaction: discord.Interaction):
    channel = interaction.channel
    overwrite = channel.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = False

    await channel.set_permissions(
        interaction.guild.default_role,
        overwrite=overwrite
    )
    await private(interaction, "تم قفل القناة.")


@tree.command(name="unlock", description="فتح القناة الحالية")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock(interaction: discord.Interaction):
    channel = interaction.channel
    overwrite = channel.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = None

    await channel.set_permissions(
        interaction.guild.default_role,
        overwrite=overwrite
    )
    await private(interaction, "تم فتح القناة.")


@tree.command(name="hide", description="إخفاء القناة عن @everyone")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def hide(interaction: discord.Interaction):
    overwrite = interaction.channel.overwrites_for(interaction.guild.default_role)
    overwrite.view_channel = False

    await interaction.channel.set_permissions(
        interaction.guild.default_role,
        overwrite=overwrite
    )

    await private(interaction, "تم إخفاء القناة عن @everyone.")


@tree.command(name="unhide", description="إظهار القناة لـ @everyone")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def unhide(interaction: discord.Interaction):
    overwrite = interaction.channel.overwrites_for(interaction.guild.default_role)
    overwrite.view_channel = None

    await interaction.channel.set_permissions(
        interaction.guild.default_role,
        overwrite=overwrite
    )

    await private(interaction, "تم إظهار القناة لـ @everyone.")


@tree.command(name="slowmode", description="تحديد مهلة الكتابة في القناة بالثواني")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def slowmode(
    interaction: discord.Interaction,
    الثواني: app_commands.Range[int, 0, 21600]
):
    await interaction.channel.edit(slowmode_delay=الثواني)
    await private(interaction, f"تم ضبط Slowmode على `{الثواني}` ثانية.")


@tree.command(name="nick", description="تغيير لقب عضو")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_nicknames=True)
async def nick(
    interaction: discord.Interaction,
    العضو: discord.Member,
    اللقب: str
):
    try:
        await العضو.edit(nick=اللقب)
        await private(interaction, f"تم تغيير لقب {العضو.mention}.")
    except discord.Forbidden:
        await private(interaction, "لا أملك صلاحية تغيير لقب هذا العضو.")


@tree.command(name="role", description="إعطاء رتبة لعضو")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_roles=True)
async def role(
    interaction: discord.Interaction,
    العضو: discord.Member,
    الرتبة: discord.Role
):
    bot_member = interaction.guild.me

    if not bot_member:
        return await private(interaction, "تعذر العثور على رتبة البوت.")

    if الرتبة >= bot_member.top_role:
        return await private(
            interaction,
            "رتبة البوت يجب أن تكون أعلى من الرتبة المطلوبة."
        )

    try:
        await العضو.add_roles(الرتبة, reason=f"بواسطة {interaction.user}")
        await private(
            interaction,
            f"تم إعطاء {الرتبة.mention} إلى {العضو.mention}."
        )
    except discord.Forbidden:
        await private(interaction, "لا أملك صلاحية إعطاء هذه الرتبة.")


@tree.command(name="unrole", description="سحب رتبة من عضو")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_roles=True)
async def unrole(
    interaction: discord.Interaction,
    العضو: discord.Member,
    الرتبة: discord.Role
):
    try:
        await العضو.remove_roles(الرتبة, reason=f"بواسطة {interaction.user}")
        await private(
            interaction,
            f"تم سحب {الرتبة.mention} من {العضو.mention}."
        )
    except discord.Forbidden:
        await private(interaction, "لا أملك صلاحية سحب هذه الرتبة.")


# -------------------- التفاعل والاقتراحات --------------------

@tree.command(name="poll", description="إنشاء تصويت بخيارين")
@app_commands.guild_only()
async def poll(
    interaction: discord.Interaction,
    السؤال: str,
    الخيار_الأول: str,
    الخيار_الثاني: str
):
    embed = discord.Embed(
        title="📊 تصويت جديد",
        description=السؤال,
        color=DEFAULT_COLOR
    )

    embed.add_field(
        name="الخيار الأول",
        value=f"🟢 {الخيار_الأول}",
        inline=False
    )
    embed.add_field(
        name="الخيار الثاني",
        value=f"🔴 {الخيار_الثاني}",
        inline=False
    )

    try:
        msg = await interaction.channel.send(embed=embed)
        await msg.add_reaction("🟢")
        await msg.add_reaction("🔴")
        await private(interaction, "تم إنشاء التصويت.")
    except discord.Forbidden:
        await private(interaction, "البوت لا يملك صلاحية إنشاء التصويت.")
    except discord.HTTPException:
        await private(interaction, "تعذر إنشاء التصويت.")


@tree.command(name="suggest", description="إرسال اقتراح إلى قناة الاقتراحات")
@app_commands.guild_only()
async def suggest(
    interaction: discord.Interaction,
    الاقتراح: str
):
    channel_id = get_setting(interaction.guild_id, "suggest_channel")

    try:
        channel = (
            interaction.guild.get_channel(int(channel_id))
            if channel_id else interaction.channel
        )
    except (ValueError, TypeError):
        channel = interaction.channel

    if not channel:
        return await private(interaction, "قناة الاقتراحات غير موجودة.")

    embed = discord.Embed(
        title="💡 اقتراح جديد",
        description=الاقتراح,
        color=0x2ECC71
    )

    embed.set_footer(text=f"اقتراح من {interaction.user.display_name}")

    try:
        msg = await channel.send(embed=embed)
        await msg.add_reaction("👍")
        await msg.add_reaction("👎")
        await private(
            interaction,
            f"تم إرسال اقتراحك إلى {channel.mention}."
        )
    except discord.Forbidden:
        await private(
            interaction,
            "البوت لا يملك صلاحية الإرسال في قناة الاقتراحات."
        )
    except discord.HTTPException:
        await private(interaction, "تعذر إرسال الاقتراح.")


@tree.command(name="suggest_setup", description="تحديد قناة الاقتراحات")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def suggest_setup(
    interaction: discord.Interaction,
    القناة: discord.TextChannel
):
    set_setting(interaction.guild_id, "suggest_channel", القناة.id)
    await private(
        interaction,
        f"تم تحديد قناة الاقتراحات: {القناة.mention}."
    )


# -------------------- نظام التذاكر --------------------

def get_ticket_admin_role(guild: discord.Guild):
    role_id = get_setting(guild.id, "ticket_admin_role")

    if not role_id:
        return None

    try:
        return guild.get_role(int(role_id))
    except (ValueError, TypeError):
        return None


def is_ticket_admin(member: discord.Member) -> bool:
    role = get_ticket_admin_role(member.guild)
    return role is not None and role in member.roles


def is_ticket_manager(member: discord.Member) -> bool:
    return (
        member.guild_permissions.manage_channels
        or is_ticket_admin(member)
    )


async def claim_ticket(interaction: discord.Interaction):
    if not isinstance(interaction.user, discord.Member):
        return await private(interaction, "هذا الأمر يعمل داخل السيرفر فقط.")

    if not is_ticket_admin(interaction.user):
        return await private(
            interaction,
            "هذا الأمر مخصص لرتبة إدارة التذاكر المحددة."
        )

    with db() as con:
        row = con.execute(
            """
            SELECT claimed_by
            FROM tickets
            WHERE channel_id=?
            """,
            (interaction.channel_id,)
        ).fetchone()

        if not row:
            return await private(interaction, "هذه القناة ليست تذكرة مسجلة.")

        if row["claimed_by"] is not None:
            return await private(
                interaction,
                "هذه التذكرة مستلمة بالفعل من إداري آخر."
            )

        cur = con.execute(
            """
            UPDATE tickets
            SET claimed_by=?
            WHERE channel_id=? AND claimed_by IS NULL
            """,
            (interaction.user.id, interaction.channel_id)
        )

        if cur.rowcount == 0:
            return await private(
                interaction,
                "سبق إداري آخر واستلم هذه التذكرة."
            )

    await interaction.channel.send(
        f"✅ تم استلام التذكرة من الإداري {interaction.user.mention}\n"
        "الرجاء احترام الإداري والتعاون معه.",
        allowed_mentions=discord.AllowedMentions(
            users=True,
            roles=False,
            everyone=False
        )
    )

    await private(interaction, "تم استلام التذكرة بنجاح.")


class TicketView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="فتح تذكرة",
        style=discord.ButtonStyle.green,
        emoji="🎫",
        custom_id="mt2:ticket_open"
    )
    async def open_ticket(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        guild = interaction.guild

        if guild is None:
            return await private(
                interaction,
                "هذا الزر يعمل داخل السيرفر فقط."
            )

        admin_role = get_ticket_admin_role(guild)

        if admin_role is None:
            return await private(
                interaction,
                "لم يتم تحديد رتبة إدارة التذاكر أو أن الرتبة المحفوظة لم تعد موجودة.\n"
                "استخدم `/ticket_admin_role` لتحديدها."
            )

        category_id = get_setting(guild.id, "ticket_category")

        try:
            category = (
                guild.get_channel(int(category_id))
                if category_id else None
            )
        except (ValueError, TypeError):
            category = None

        with db() as con:
            existing = con.execute(
                """
                SELECT channel_id
                FROM tickets
                WHERE guild_id=? AND opener_id=?
                """,
                (guild.id, interaction.user.id)
            ).fetchone()

        if existing:
            channel = guild.get_channel(existing["channel_id"])

            if channel:
                return await private(
                    interaction,
                    f"لديك تذكرة مفتوحة بالفعل: {channel.mention}"
                )

            with db() as con:
                con.execute(
                    "DELETE FROM tickets WHERE channel_id=?",
                    (existing["channel_id"],)
                )

        bot_member = guild.me

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False
            ),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            ),
            admin_role: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            )
        }

        if bot_member:
            overwrites[bot_member] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True
            )

        try:
            await interaction.response.defer(ephemeral=True)

            channel = await guild.create_text_channel(
                name=f"ticket-{interaction.user.name}".lower()[:90],
                category=category,
                overwrites=overwrites,
                reason=f"تذكرة بواسطة {interaction.user}"
            )

            with db() as con:
                con.execute(
                    """
                    INSERT INTO tickets(channel_id,guild_id,opener_id,claimed_by)
                    VALUES(?,?,?,NULL)
                    """,
                    (channel.id, guild.id, interaction.user.id)
                )

            await channel.send(
                content=(
                    f"{interaction.user.mention} {admin_role.mention}\n"
                    f"مرحباً {interaction.user.mention}، اشرح طلبك هنا "
                    "وسيتولى فريق الإدارة مساعدتك."
                ),
                view=TicketControlView(),
                allowed_mentions=discord.AllowedMentions(
                    users=True,
                    roles=[admin_role],
                    everyone=False
                )
            )

            await interaction.followup.send(
                f"تم فتح تذكرتك: {channel.mention}",
                ephemeral=True
            )

        except discord.Forbidden:
            await interaction.followup.send(
                "البوت لا يملك صلاحية إنشاء قنوات التذاكر أو منح الرتبة صلاحية الوصول.",
                ephemeral=True
            )

        except discord.HTTPException:
            traceback.print_exc()
            await interaction.followup.send(
                "تعذر إنشاء التذكرة.",
                ephemeral=True
            )


class TicketControlView(discord.ui.View):

    def __init__(self, claimed=False):
        super().__init__(timeout=None)

        # ضبط حالة الأزرار بعد إنشاء عناصر View.
        for child in self.children:
            if not isinstance(child, discord.ui.Button):
                continue

            if child.custom_id == "mt2:ticket_claim":
                child.disabled = claimed

            elif child.custom_id == "mt2:ticket_unclaim":
                child.disabled = not claimed

    @discord.ui.button(
        label="استلام التذكرة",
        style=discord.ButtonStyle.blurple,
        emoji="🖐️",
        custom_id="mt2:ticket_claim"
    )
    async def claim_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        if not isinstance(interaction.user, discord.Member):
            return await private(interaction, "هذا الزر يعمل داخل السيرفر فقط.")

        if not is_ticket_admin(interaction.user):
            return await private(
                interaction,
                "هذا الزر مخصص للرتبة المحددة لإدارة التذاكر."
            )

        with db() as con:
            row = con.execute(
                """
                SELECT claimed_by
                FROM tickets
                WHERE channel_id=?
                """,
                (interaction.channel_id,)
            ).fetchone()

            if not row:
                return await private(interaction, "هذه القناة ليست تذكرة مسجلة.")

            if row["claimed_by"] is not None:
                return await private(
                    interaction,
                    "هذه التذكرة مستلمة بالفعل من إداري آخر."
                )

            cur = con.execute(
                """
                UPDATE tickets
                SET claimed_by=?
                WHERE channel_id=? AND claimed_by IS NULL
                """,
                (interaction.user.id, interaction.channel_id)
            )

            if cur.rowcount == 0:
                return await private(
                    interaction,
                    "سبق إداري آخر واستلم هذه التذكرة."
                )

        try:
            await interaction.response.edit_message(
                view=TicketControlView(claimed=True)
            )
        except discord.HTTPException:
            traceback.print_exc()
            return

        await interaction.channel.send(
            f"✅ تم استلام التذكرة من الإداري {interaction.user.mention}\n"
            "الرجاء احترام الإداري والتعاون معه.",
            allowed_mentions=discord.AllowedMentions(
                users=True,
                roles=False,
                everyone=False
            )
        )

    @discord.ui.button(
        label="إلغاء استلام التذكرة",
        style=discord.ButtonStyle.secondary,
        emoji="↩️",
        custom_id="mt2:ticket_unclaim",
        disabled=True
    )
    async def unclaim_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        if not isinstance(interaction.user, discord.Member):
            return await private(interaction, "هذا الزر يعمل داخل السيرفر فقط.")

        if not is_ticket_admin(interaction.user):
            return await private(
                interaction,
                "هذا الزر مخصص للرتبة المحددة لإدارة التذاكر."
            )

        admin_role = get_ticket_admin_role(interaction.guild)

        with db() as con:
            row = con.execute(
                """
                SELECT claimed_by
                FROM tickets
                WHERE channel_id=?
                """,
                (interaction.channel_id,)
            ).fetchone()

            if not row:
                return await private(interaction, "هذه القناة ليست تذكرة مسجلة.")

            if row["claimed_by"] is None:
                return await private(
                    interaction,
                    "التذكرة غير مستلمة حالياً."
                )

            if row["claimed_by"] != interaction.user.id:
                return await private(
                    interaction,
                    "لا يمكنك إلغاء استلام تذكرة استلمها إداري آخر."
                )

            cur = con.execute(
                """
                UPDATE tickets
                SET claimed_by=NULL
                WHERE channel_id=? AND claimed_by=?
                """,
                (interaction.channel_id, interaction.user.id)
            )

            if cur.rowcount == 0:
                return await private(
                    interaction,
                    "تعذر إلغاء الاستلام، ربما تغيرت حالة التذكرة."
                )

        try:
            await interaction.response.edit_message(
                view=TicketControlView(claimed=False)
            )
        except discord.HTTPException:
            traceback.print_exc()
            return

        role_mention = admin_role.mention if admin_role else "الإدارة"

        await interaction.channel.send(
            f"↩️ تم إلغاء استلام التذكرة من الإداري {interaction.user.mention}\n"
            f"{role_mention}\n"
            "الرجاء الانتظار حتى يستلم شخص آخر التذكرة وعدم منشن أشخاص من العليا.",
            allowed_mentions=discord.AllowedMentions(
                users=True,
                roles=[admin_role] if admin_role else [],
                everyone=False
            )
        )

    @discord.ui.button(
        label="إغلاق",
        style=discord.ButtonStyle.red,
        emoji="🔒",
        custom_id="mt2:ticket_close"
    )
    async def close(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        with db() as con:
            row = con.execute(
                "SELECT opener_id FROM tickets WHERE channel_id=?",
                (interaction.channel_id,)
            ).fetchone()

        if not row:
            return await private(interaction, "هذه القناة ليست تذكرة مسجلة.")

        if (
            interaction.user.id != row["opener_id"]
            and not (
                isinstance(interaction.user, discord.Member)
                and is_ticket_manager(interaction.user)
            )
        ):
            return await private(interaction, "لا يمكنك إغلاق هذه التذكرة.")

        await interaction.response.send_message(
            "سيتم إغلاق التذكرة بعد لحظات.",
            ephemeral=True
        )

        await asyncio.sleep(3)

        with db() as con:
            con.execute(
                "DELETE FROM tickets WHERE channel_id=?",
                (interaction.channel_id,)
            )

        await interaction.channel.delete(
            reason=f"إغلاق بواسطة {interaction.user}"
        )


@tree.command(name="ticket_admin_role", description="تحديد رتبة إدارة التذاكر")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def ticket_admin_role(
    interaction: discord.Interaction,
    الرتبة: discord.Role
):
    if الرتبة.is_default():
        return await private(
            interaction,
            "لا يمكن تحديد رتبة @everyone لإدارة التذاكر."
        )

    set_setting(
        interaction.guild_id,
        "ticket_admin_role",
        الرتبة.id
    )

    await private(
        interaction,
        f"تم تحديد رتبة إدارة التذاكر بنجاح: {الرتبة.mention}\n"
        "أصبحت هذه الرتبة قادرة على مشاهدة التذاكر واستلامها وإلغاء استلامها."
    )


@tree.command(name="ticket_category", description="تحديد تصنيف قنوات التذاكر")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def ticket_category(
    interaction: discord.Interaction,
    التصنيف: discord.CategoryChannel
):
    set_setting(interaction.guild_id, "ticket_category", التصنيف.id)
    await private(
        interaction,
        f"تم تحديد تصنيف التذاكر: **{التصنيف.name}**."
    )


@tree.command(name="ticket_setup", description="إنشاء لوحة فتح التذاكر")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def ticket_setup(
    interaction: discord.Interaction,
    القناة: discord.TextChannel,
    العنوان: str = "الدعم الفني",
    الوصف: str = "اضغط الزر أدناه لفتح تذكرة جديدة."
):
    embed = discord.Embed(
        title=العنوان,
        description=الوصف,
        color=DEFAULT_COLOR
    )

    try:
        await القناة.send(embed=embed, view=TicketView())
        await private(
            interaction,
            f"تم إرسال لوحة التذاكر إلى {القناة.mention}."
        )
    except discord.Forbidden:
        await private(
            interaction,
            "البوت لا يملك صلاحية إرسال لوحة التذاكر."
        )


@tree.command(name="ticket_close", description="إغلاق التذكرة الحالية")
@app_commands.guild_only()
async def ticket_close(interaction: discord.Interaction):
    with db() as con:
        row = con.execute(
            "SELECT opener_id FROM tickets WHERE channel_id=?",
            (interaction.channel_id,)
        ).fetchone()

    if not row:
        return await private(interaction, "هذه القناة ليست تذكرة.")

    if (
        interaction.user.id != row["opener_id"]
        and not (
            isinstance(interaction.user, discord.Member)
            and is_ticket_manager(interaction.user)
        )
    ):
        return await private(interaction, "لا يمكنك إغلاق هذه التذكرة.")

    await interaction.response.send_message(
        "سيتم إغلاق التذكرة.",
        ephemeral=True
    )

    await asyncio.sleep(2)

    with db() as con:
        con.execute(
            "DELETE FROM tickets WHERE channel_id=?",
            (interaction.channel_id,)
        )

    await interaction.channel.delete(reason="إغلاق تذكرة")


@tree.command(name="ticket_claim", description="استلام التذكرة الحالية")
@app_commands.guild_only()
async def ticket_claim(interaction: discord.Interaction):
    await claim_ticket(interaction)


# -------------------- حالة AFK --------------------

@tree.command(name="afk", description="تفعيل حالة الغياب")
@app_commands.guild_only()
async def afk(
    interaction: discord.Interaction,
    السبب: str = "غير محدد"
):
    set_setting(
        interaction.guild_id,
        f"afk_{interaction.user.id}",
        السبب
    )
    await private(interaction, f"تم تفعيل AFK. السبب: {السبب}")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return

    own_afk = get_setting(
        message.guild.id,
        f"afk_{message.author.id}"
    )

    if own_afk is not None:
        with db() as con:
            con.execute(
                "DELETE FROM settings WHERE guild_id=? AND key=?",
                (message.guild.id, f"afk_{message.author.id}")
            )

        try:
            await message.reply(
                "تم إلغاء حالة AFK لعودتك.",
                mention_author=False
            )
        except discord.HTTPException:
            pass

    for mentioned in message.mentions[:5]:
        reason = get_setting(
            message.guild.id,
            f"afk_{mentioned.id}"
        )

        if reason is not None:
            try:
                await message.reply(
                    f"ℹ️ {mentioned.display_name} غير متواجد حالياً. السبب: {reason}",
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none()
                )
            except discord.HTTPException:
                pass


# -------------------- معالجة الأخطاء --------------------

@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):
    original = getattr(error, "original", error)

    print("\n========== MT2 COMMAND ERROR ==========")
    traceback.print_exception(
        type(original),
        original,
        original.__traceback__
    )
    print("=======================================\n")

    if isinstance(error, app_commands.MissingPermissions):
        message = "ليس لديك الصلاحيات اللازمة لاستخدام هذا الأمر."

    elif isinstance(error, app_commands.BotMissingPermissions):
        message = "البوت لا يملك الصلاحيات المطلوبة لتنفيذ الأمر."

    elif isinstance(error, app_commands.CommandOnCooldown):
        message = "انتظر قليلاً قبل استخدام الأمر مرة أخرى."

    elif isinstance(error, app_commands.CheckFailure):
        message = "لا يمكنك استخدام هذا الأمر هنا أو لا تملك صلاحية استخدامه."

    else:
        message = "حدث خطأ أثناء تنفيذ الأمر. راجع سجلات Render لمعرفة السبب."

    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=True
            )

    except discord.HTTPException:
        traceback.print_exc()


# -------------------- تشغيل البوت --------------------

async def main():
    if not TOKEN:
        raise RuntimeError(
            "لم يتم العثور على DISCORD_TOKEN في متغيرات البيئة."
        )

    init_db()

    print("جاري تشغيل MT2...")
    print(f"مسار قاعدة البيانات: {DB_PATH}")

    async with bot:
        bot.add_view(TicketView())
        bot.add_view(TicketControlView())
        await bot.start(TOKEN)


if __name__ == "__main__":
    keep_alive()
    asyncio.run(main())
