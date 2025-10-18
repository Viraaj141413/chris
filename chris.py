import discord
from discord import app_commands
from discord.ext import commands, tasks
import sqlite3
import os
from datetime import timedelta, datetime
from typing import Optional
import json
import random
import asyncio
import time

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)
bot_start_time = datetime.now()

DB_FILE = "chrisbot_data.db"

def init_database():
    """Initialize the database with all required tables"""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS custom_commands (
        guild_id TEXT, name TEXT, response TEXT, creator_id TEXT, created_at TEXT,
        PRIMARY KEY (guild_id, name))''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS infractions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT, user_id TEXT,
        type TEXT, reason TEXT, moderator_id TEXT, duration TEXT, timestamp TEXT)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS reaction_roles (
        message_id TEXT PRIMARY KEY, guild_id TEXT, channel_id TEXT, title TEXT)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS reaction_role_mappings (
        message_id TEXT, emoji TEXT, role_id TEXT, PRIMARY KEY (message_id, emoji))''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS guild_settings (
        guild_id TEXT PRIMARY KEY, log_channel_id TEXT, mod_role_id TEXT,
        admin_role_id TEXT, welcome_channel_id TEXT, welcome_message TEXT,
        goodbye_channel_id TEXT, goodbye_message TEXT, leveling_enabled INTEGER DEFAULT 1,
        suggest_channel_id TEXT, verify_channel_id TEXT, verify_role_id TEXT,
        starboard_channel_id TEXT, starboard_threshold INTEGER DEFAULT 5)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS log_events (
        guild_id TEXT, event_type TEXT, enabled INTEGER DEFAULT 1,
        PRIMARY KEY (guild_id, event_type))''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS autoroles (
        guild_id TEXT, role_id TEXT, PRIMARY KEY (guild_id, role_id))''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS user_levels (
        guild_id TEXT, user_id TEXT, xp INTEGER DEFAULT 0, level INTEGER DEFAULT 0,
        last_xp_time TEXT, PRIMARY KEY (guild_id, user_id))''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS level_rewards (
        guild_id TEXT, level INTEGER, role_id TEXT,
        PRIMARY KEY (guild_id, level))''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS tickets (
        channel_id TEXT PRIMARY KEY, guild_id TEXT, user_id TEXT,
        ticket_number INTEGER, created_at TEXT, status TEXT DEFAULT 'open')''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS ticket_settings (
        guild_id TEXT PRIMARY KEY, category_id TEXT, ticket_counter INTEGER DEFAULT 0)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS quotes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT,
        quote TEXT, author TEXT, added_by TEXT, timestamp TEXT)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, channel_id TEXT,
        remind_time TEXT, message TEXT, created_at TEXT)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT, user_id TEXT,
        suggestion TEXT, message_id TEXT, status TEXT DEFAULT 'pending', timestamp TEXT)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS mutes (
        guild_id TEXT, user_id TEXT, muted_until TEXT,
        PRIMARY KEY (guild_id, user_id))''')
    
    conn.commit()
    conn.close()

init_database()

def get_db():
    return sqlite3.connect(DB_FILE)

async def log_event(guild_id, event_type, embed):
    """Log events to the configured log channel"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT log_channel_id FROM guild_settings WHERE guild_id = ?', (str(guild_id),))
    result = cursor.fetchone()
    
    if result and result[0]:
        cursor.execute('SELECT enabled FROM log_events WHERE guild_id = ? AND event_type = ?',
                      (str(guild_id), event_type))
        event_check = cursor.fetchone()
        
        if not event_check or event_check[0] == 1:
            try:
                channel = bot.get_channel(int(result[0]))
                if channel:
                    await channel.send(embed=embed)
            except:
                pass
    conn.close()

@bot.event
async def on_ready():
    print(f'🤖 {bot.user} is now online!')
    print(f'🔧 Chris-bot is ready to moderate!')
    print(f'📊 Using database: {DB_FILE}')
    try:
        synced = await bot.tree.sync()
        print(f'✅ Synced {len(synced)} command(s)')
    except Exception as e:
        print(f'❌ Failed to sync commands: {e}')
    check_reminders.start()
    check_mutes.start()

@bot.event
async def on_member_join(member):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT welcome_channel_id, welcome_message FROM guild_settings WHERE guild_id = ?',
                  (str(member.guild.id),))
    result = cursor.fetchone()
    
    if result and result[0] and result[1]:
        channel = bot.get_channel(int(result[0]))
        if channel:
            message = result[1].replace('{user}', member.mention).replace('{server}', member.guild.name)
            await channel.send(message)
    
    cursor.execute('SELECT role_id FROM autoroles WHERE guild_id = ?', (str(member.guild.id),))
    autoroles = cursor.fetchall()
    for (role_id,) in autoroles:
        role = member.guild.get_role(int(role_id))
        if role:
            try:
                await member.add_roles(role)
            except:
                pass
    conn.close()
    
    embed = discord.Embed(title="👋 Member Joined", color=discord.Color.green())
    embed.add_field(name="User", value=member.mention, inline=True)
    embed.add_field(name="Account Created", value=member.created_at.strftime("%Y-%m-%d"), inline=True)
    embed.set_thumbnail(url=member.display_avatar.url)
    await log_event(member.guild.id, 'member_join', embed)

@bot.event
async def on_member_remove(member):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT goodbye_channel_id, goodbye_message FROM guild_settings WHERE guild_id = ?',
                  (str(member.guild.id),))
    result = cursor.fetchone()
    
    if result and result[0] and result[1]:
        channel = bot.get_channel(int(result[0]))
        if channel:
            message = result[1].replace('{user}', str(member)).replace('{server}', member.guild.name)
            await channel.send(message)
    conn.close()
    
    embed = discord.Embed(title="👋 Member Left", color=discord.Color.red())
    embed.add_field(name="User", value=str(member), inline=True)
    embed.set_thumbnail(url=member.display_avatar.url)
    await log_event(member.guild.id, 'member_leave', embed)

@bot.event
async def on_message_delete(message):
    if message.author.bot or not message.guild:
        return
    embed = discord.Embed(title="🗑️ Message Deleted", color=discord.Color.orange())
    embed.add_field(name="Author", value=message.author.mention, inline=True)
    embed.add_field(name="Channel", value=message.channel.mention, inline=True)
    embed.add_field(name="Content", value=message.content[:1024] if message.content else "No content", inline=False)
    await log_event(message.guild.id, 'message_delete', embed)

@bot.event
async def on_message_edit(before, after):
    if before.author.bot or not before.guild or before.content == after.content:
        return
    embed = discord.Embed(title="✏️ Message Edited", color=discord.Color.blue())
    embed.add_field(name="Author", value=before.author.mention, inline=True)
    embed.add_field(name="Channel", value=before.channel.mention, inline=True)
    embed.add_field(name="Before", value=before.content[:512] if before.content else "No content", inline=False)
    embed.add_field(name="After", value=after.content[:512] if after.content else "No content", inline=False)
    await log_event(before.guild.id, 'message_edit', embed)

@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT leveling_enabled FROM guild_settings WHERE guild_id = ?', (str(message.guild.id),))
    result = cursor.fetchone()
    
    if not result or result[0] == 1:
        cursor.execute('SELECT xp, level, last_xp_time FROM user_levels WHERE guild_id = ? AND user_id = ?',
                      (str(message.guild.id), str(message.author.id)))
        user_data = cursor.fetchone()
        
        current_time = datetime.now()
        can_gain_xp = True
        
        if user_data and user_data[2]:
            last_xp = datetime.fromisoformat(user_data[2])
            if (current_time - last_xp).total_seconds() < 60:
                can_gain_xp = False
        
        if can_gain_xp:
            xp_gain = random.randint(15, 25)
            if user_data:
                new_xp = user_data[0] + xp_gain
                current_level = user_data[1]
                new_level = int(new_xp ** 0.5 / 10)
                
                cursor.execute('''UPDATE user_levels SET xp = ?, level = ?, last_xp_time = ?
                               WHERE guild_id = ? AND user_id = ?''',
                             (new_xp, new_level, current_time.isoformat(), str(message.guild.id), str(message.author.id)))
                
                if new_level > current_level:
                    await message.channel.send(f"🎉 {message.author.mention} leveled up to **Level {new_level}**!")
                    
                    cursor.execute('SELECT role_id FROM level_rewards WHERE guild_id = ? AND level = ?',
                                 (str(message.guild.id), new_level))
                    reward = cursor.fetchone()
                    if reward:
                        role = message.guild.get_role(int(reward[0]))
                        if role:
                            await message.author.add_roles(role)
                            await message.channel.send(f"🎁 {message.author.mention} earned the {role.mention} role!")
            else:
                cursor.execute('''INSERT INTO user_levels (guild_id, user_id, xp, level, last_xp_time)
                               VALUES (?, ?, ?, ?, ?)''',
                             (str(message.guild.id), str(message.author.id), xp_gain, 0, current_time.isoformat()))
        
        conn.commit()
    conn.close()
    
    if message.content.startswith("!"):
        command_name = message.content[1:].split()[0]
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT response FROM custom_commands WHERE guild_id = ? AND name = ?',
                      (str(message.guild.id), command_name))
        result = cursor.fetchone()
        conn.close()
        if result:
            await message.channel.send(result[0])
    
    await bot.process_commands(message)

@bot.event
async def on_raw_reaction_add(payload):
    if payload.user_id == bot.user.id:
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''SELECT role_id FROM reaction_role_mappings
                   WHERE message_id = ? AND emoji = ?''',
                 (str(payload.message_id), str(payload.emoji)))
    result = cursor.fetchone()
    conn.close()
    
    if result:
        guild = bot.get_guild(payload.guild_id)
        if not guild:
            return
        role = guild.get_role(int(result[0]))
        if role:
            try:
                member = await guild.fetch_member(payload.user_id)
                if member:
                    await member.add_roles(role)
            except:
                pass

@bot.event
async def on_raw_reaction_remove(payload):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''SELECT role_id FROM reaction_role_mappings
                   WHERE message_id = ? AND emoji = ?''',
                 (str(payload.message_id), str(payload.emoji)))
    result = cursor.fetchone()
    conn.close()
    
    if result:
        guild = bot.get_guild(payload.guild_id)
        if not guild:
            return
        role = guild.get_role(int(result[0]))
        if role:
            try:
                member = await guild.fetch_member(payload.user_id)
                if member:
                    await member.remove_roles(role)
            except:
                pass

@tasks.loop(minutes=1)
async def check_reminders():
    conn = get_db()
    cursor = conn.cursor()
    current_time = datetime.now()
    cursor.execute('SELECT id, user_id, channel_id, message FROM reminders WHERE remind_time <= ?',
                  (current_time.isoformat(),))
    reminders = cursor.fetchall()
    
    for reminder_id, user_id, channel_id, message in reminders:
        channel = bot.get_channel(int(channel_id))
        if channel:
            try:
                await channel.send(f"⏰ <@{user_id}> Reminder: {message}")
            except:
                pass
        cursor.execute('DELETE FROM reminders WHERE id = ?', (reminder_id,))
    
    conn.commit()
    conn.close()

@tasks.loop(minutes=1)
async def check_mutes():
    conn = get_db()
    cursor = conn.cursor()
    current_time = datetime.now()
    cursor.execute('SELECT guild_id, user_id FROM mutes WHERE muted_until <= ?', (current_time.isoformat(),))
    expired_mutes = cursor.fetchall()
    
    for guild_id, user_id in expired_mutes:
        guild = bot.get_guild(int(guild_id))
        if guild:
            member = guild.get_member(int(user_id))
            if member:
                mute_role = discord.utils.get(guild.roles, name="Muted")
                if mute_role and mute_role in member.roles:
                    try:
                        await member.remove_roles(mute_role)
                    except:
                        pass
        cursor.execute('DELETE FROM mutes WHERE guild_id = ? AND user_id = ?', (guild_id, user_id))
    
    conn.commit()
    conn.close()

@bot.tree.command(name="ban", description="Bans a user from the server")
@app_commands.describe(user="The user to ban", reason="Reason for the ban", delete_message_days="Number of days of messages to delete (0-7)")
async def ban(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = "No reason provided", delete_message_days: Optional[int] = 0):
    if not interaction.user.guild_permissions.ban_members:
        await interaction.response.send_message("❌ You don't have permission to ban members!", ephemeral=True)
        return
    
    try:
        days_to_delete = min(delete_message_days or 0, 7)
        await user.ban(reason=f"{reason} | Banned by {interaction.user}", delete_message_days=days_to_delete)
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO infractions (guild_id, user_id, type, reason, moderator_id, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?)''',
                     (str(interaction.guild_id), str(user.id), 'ban', reason, str(interaction.user.id), datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        await interaction.response.send_message(f"🔨 **{user}** has been banned!\n**Reason:** {reason}")
        
        embed = discord.Embed(title="🔨 User Banned", color=discord.Color.red())
        embed.add_field(name="User", value=user.mention, inline=True)
        embed.add_field(name="Moderator", value=interaction.user.mention, inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        await log_event(interaction.guild_id, 'member_ban', embed)
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to ban user: {e}", ephemeral=True)

@bot.tree.command(name="unban", description="Unbans a user from the server")
@app_commands.describe(user_id="The ID of the user to unban")
async def unban(interaction: discord.Interaction, user_id: str):
    if not interaction.user.guild_permissions.ban_members:
        await interaction.response.send_message("❌ You don't have permission to unban members!", ephemeral=True)
        return
    
    try:
        user = await bot.fetch_user(int(user_id))
        await interaction.guild.unban(user)
        await interaction.response.send_message(f"✅ **{user}** has been unbanned!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to unban user: {e}", ephemeral=True)

@bot.tree.command(name="kick", description="Kicks a user from the server")
@app_commands.describe(user="The user to kick", reason="Reason for the kick")
async def kick(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = "No reason provided"):
    if not interaction.user.guild_permissions.kick_members:
        await interaction.response.send_message("❌ You don't have permission to kick members!", ephemeral=True)
        return
    
    try:
        await user.kick(reason=f"{reason} | Kicked by {interaction.user}")
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO infractions (guild_id, user_id, type, reason, moderator_id, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?)''',
                     (str(interaction.guild_id), str(user.id), 'kick', reason, str(interaction.user.id), datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        await interaction.response.send_message(f"👢 **{user}** has been kicked!\n**Reason:** {reason}")
        
        embed = discord.Embed(title="👢 User Kicked", color=discord.Color.orange())
        embed.add_field(name="User", value=user.mention, inline=True)
        embed.add_field(name="Moderator", value=interaction.user.mention, inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        await log_event(interaction.guild_id, 'member_kick', embed)
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to kick user: {e}", ephemeral=True)

@bot.tree.command(name="timeout", description="Temporarily times out a user")
@app_commands.describe(user="The user to timeout", duration="Duration in minutes", reason="Reason for the timeout")
async def timeout(interaction: discord.Interaction, user: discord.Member, duration: int, reason: Optional[str] = "No reason provided"):
    if not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("❌ You don't have permission to timeout members!", ephemeral=True)
        return
    
    try:
        await user.timeout(timedelta(minutes=duration), reason=f"{reason} | Timed out by {interaction.user}")
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT INTO infractions (guild_id, user_id, type, reason, moderator_id, duration, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (str(interaction.guild_id), str(user.id), 'timeout', reason, str(interaction.user.id), f"{duration} minutes", datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        await interaction.response.send_message(f"⏰ **{user}** has been timed out for **{duration} minutes**!\n**Reason:** {reason}")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to timeout user: {e}", ephemeral=True)

@bot.tree.command(name="untimeout", description="Removes timeout from a user")
@app_commands.describe(user="The user to remove timeout from")
async def untimeout(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("❌ You don't have permission to manage timeouts!", ephemeral=True)
        return
    
    try:
        await user.timeout(None)
        await interaction.response.send_message(f"✅ **{user}**'s timeout has been removed!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to remove timeout: {e}", ephemeral=True)

@bot.tree.command(name="warn", description="Issues a warning to a user")
@app_commands.describe(user="The user to warn", reason="Reason for the warning")
async def warn(interaction: discord.Interaction, user: discord.Member, reason: str):
    if not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("❌ You don't have permission to warn members!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT INTO infractions (guild_id, user_id, type, reason, moderator_id, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                 (str(interaction.guild_id), str(user.id), 'warn', reason, str(interaction.user.id), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    
    try:
        await user.send(f"⚠️ You have been warned in **{interaction.guild.name}**\n**Reason:** {reason}")
    except:
        pass
    
    await interaction.response.send_message(f"⚠️ **{user}** has been warned!\n**Reason:** {reason}")

@bot.tree.command(name="infractions", description="Lists a user's warnings and punishments")
@app_commands.describe(user="The user to check infractions for")
async def infractions(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("❌ You don't have permission to view infractions!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''SELECT type, reason, moderator_id, timestamp, duration FROM infractions
                   WHERE guild_id = ? AND user_id = ? ORDER BY timestamp DESC LIMIT 10''',
                 (str(interaction.guild_id), str(user.id)))
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        await interaction.response.send_message(f"✅ **{user}** has no infractions!", ephemeral=True)
        return
    
    embed = discord.Embed(title=f"📋 Infractions for {user}", color=discord.Color.orange())
    for idx, (inf_type, reason, moderator_id, timestamp, duration) in enumerate(results, 1):
        try:
            moderator = await bot.fetch_user(int(moderator_id))
            mod_name = moderator.mention
        except:
            mod_name = f"<@{moderator_id}>"
        
        value = f"**Reason:** {reason}\n**Moderator:** {mod_name}\n**Date:** {timestamp[:10]}"
        if duration:
            value += f"\n**Duration:** {duration}"
        embed.add_field(name=f"{idx}. {inf_type.upper()}", value=value, inline=False)
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="clearinfractions", description="Clears all infractions for a user")
@app_commands.describe(user="The user to clear infractions for")
async def clearinfractions(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM infractions WHERE guild_id = ? AND user_id = ?',
                  (str(interaction.guild_id), str(user.id)))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    
    await interaction.response.send_message(f"✅ Cleared **{deleted}** infractions for **{user}**!")

@bot.tree.command(name="mute", description="Mutes a member")
@app_commands.describe(user="The user to mute", duration="Duration in minutes (0 for permanent)", reason="Reason for mute")
async def mute(interaction: discord.Interaction, user: discord.Member, duration: int, reason: Optional[str] = "No reason provided"):
    if not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("❌ You don't have permission to mute members!", ephemeral=True)
        return
    
    mute_role = discord.utils.get(interaction.guild.roles, name="Muted")
    if not mute_role:
        try:
            mute_role = await interaction.guild.create_role(name="Muted", color=discord.Color.dark_gray())
            for channel in interaction.guild.channels:
                await channel.set_permissions(mute_role, send_messages=False, speak=False)
        except:
            await interaction.response.send_message("❌ Failed to create Muted role!", ephemeral=True)
            return
    
    try:
        await user.add_roles(mute_role, reason=reason)
        
        if duration > 0:
            mute_until = (datetime.now() + timedelta(minutes=duration)).isoformat()
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('INSERT OR REPLACE INTO mutes (guild_id, user_id, muted_until) VALUES (?, ?, ?)',
                         (str(interaction.guild_id), str(user.id), mute_until))
            conn.commit()
            conn.close()
            await interaction.response.send_message(f"🔇 **{user}** has been muted for **{duration} minutes**!\n**Reason:** {reason}")
        else:
            await interaction.response.send_message(f"🔇 **{user}** has been muted permanently!\n**Reason:** {reason}")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to mute user: {e}", ephemeral=True)

@bot.tree.command(name="unmute", description="Unmutes a member")
@app_commands.describe(user="The user to unmute")
async def unmute(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("❌ You don't have permission to unmute members!", ephemeral=True)
        return
    
    mute_role = discord.utils.get(interaction.guild.roles, name="Muted")
    if not mute_role or mute_role not in user.roles:
        await interaction.response.send_message("❌ User is not muted!", ephemeral=True)
        return
    
    try:
        await user.remove_roles(mute_role)
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM mutes WHERE guild_id = ? AND user_id = ?',
                      (str(interaction.guild_id), str(user.id)))
        conn.commit()
        conn.close()
        await interaction.response.send_message(f"🔊 **{user}** has been unmuted!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to unmute user: {e}", ephemeral=True)

@bot.tree.command(name="purge", description="Deletes a number of recent messages")
@app_commands.describe(amount="Number of messages to delete (1-100)", user="Optional: Only delete messages from this user")
async def purge(interaction: discord.Interaction, amount: int, user: Optional[discord.Member] = None):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("❌ You don't have permission to manage messages!", ephemeral=True)
        return
    
    if amount < 1 or amount > 100:
        await interaction.response.send_message("❌ Please specify a number between 1 and 100!", ephemeral=True)
        return
    
    await interaction.response.defer(ephemeral=True)
    
    try:
        if user:
            deleted = await interaction.channel.purge(limit=amount, check=lambda m: m.author == user)
        else:
            deleted = await interaction.channel.purge(limit=amount)
        await interaction.followup.send(f"🗑️ Deleted **{len(deleted)}** messages!", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"❌ Failed to purge messages: {e}", ephemeral=True)

@bot.tree.command(name="slowmode", description="Sets slowmode in the current channel")
@app_commands.describe(seconds="Slowmode delay in seconds (0 to disable)")
async def slowmode(interaction: discord.Interaction, seconds: int):
    if not interaction.user.guild_permissions.manage_channels:
        await interaction.response.send_message("❌ You don't have permission to manage channels!", ephemeral=True)
        return
    
    try:
        await interaction.channel.edit(slowmode_delay=seconds)
        if seconds == 0:
            await interaction.response.send_message("✅ Slowmode has been disabled!")
        else:
            await interaction.response.send_message(f"🐌 Slowmode set to **{seconds} seconds**!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to set slowmode: {e}", ephemeral=True)

@bot.tree.command(name="lock", description="Locks a channel")
async def lock(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.manage_channels:
        await interaction.response.send_message("❌ You don't have permission to manage channels!", ephemeral=True)
        return
    
    try:
        await interaction.channel.set_permissions(interaction.guild.default_role, send_messages=False)
        await interaction.response.send_message("🔒 Channel has been locked!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to lock channel: {e}", ephemeral=True)

@bot.tree.command(name="unlock", description="Unlocks a channel")
async def unlock(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.manage_channels:
        await interaction.response.send_message("❌ You don't have permission to manage channels!", ephemeral=True)
        return
    
    try:
        await interaction.channel.set_permissions(interaction.guild.default_role, send_messages=None)
        await interaction.response.send_message("🔓 Channel has been unlocked!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to unlock channel: {e}", ephemeral=True)

@bot.tree.command(name="serverinfo", description="Displays server stats")
async def serverinfo(interaction: discord.Interaction):
    guild = interaction.guild
    embed = discord.Embed(title=f"📊 {guild.name}", color=discord.Color.blue())
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.add_field(name="👑 Owner", value=guild.owner.mention, inline=True)
    embed.add_field(name="👥 Members", value=guild.member_count, inline=True)
    embed.add_field(name="💬 Channels", value=len(guild.channels), inline=True)
    embed.add_field(name="🎭 Roles", value=len(guild.roles), inline=True)
    embed.add_field(name="📅 Created", value=guild.created_at.strftime("%Y-%m-%d"), inline=True)
    embed.add_field(name="🆔 ID", value=guild.id, inline=True)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="userinfo", description="Shows info about a member")
@app_commands.describe(user="The user to get info about")
async def userinfo(interaction: discord.Interaction, user: Optional[discord.Member] = None):
    target_user = user or interaction.user
    embed = discord.Embed(title=f"👤 {target_user}", color=target_user.color)
    embed.set_thumbnail(url=target_user.display_avatar.url)
    embed.add_field(name="🆔 ID", value=target_user.id, inline=True)
    embed.add_field(name="📛 Nickname", value=target_user.nick or "None", inline=True)
    embed.add_field(name="📅 Joined Server", value=target_user.joined_at.strftime("%Y-%m-%d"), inline=True)
    embed.add_field(name="📅 Account Created", value=target_user.created_at.strftime("%Y-%m-%d"), inline=True)
    embed.add_field(name="🎭 Roles", value=", ".join([role.mention for role in target_user.roles[1:]]) or "None", inline=False)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="nickname", description="Changes a user's nickname")
@app_commands.describe(user="The user to nickname", nickname="The new nickname")
async def nickname(interaction: discord.Interaction, user: discord.Member, nickname: str):
    if not interaction.user.guild_permissions.manage_nicknames:
        await interaction.response.send_message("❌ You don't have permission to manage nicknames!", ephemeral=True)
        return
    
    try:
        old_nick = user.nick or user.name
        await user.edit(nick=nickname)
        await interaction.response.send_message(f"📛 Changed **{old_nick}**'s nickname to **{nickname}**!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to change nickname: {e}", ephemeral=True)

cc_group = app_commands.Group(name="cc", description="Custom command management")

@cc_group.command(name="add", description="Creates a custom command")
@app_commands.describe(name="Command name", response="Command response")
async def cc_add(interaction: discord.Interaction, name: str, response: str):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message("❌ You don't have permission to manage custom commands!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO custom_commands (guild_id, name, response, creator_id, created_at)
                   VALUES (?, ?, ?, ?, ?)''',
                 (str(interaction.guild_id), name, response, str(interaction.user.id), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Custom command **{name}** has been created!")

@cc_group.command(name="edit", description="Edits a custom command")
@app_commands.describe(name="Command name", new_response="New response")
async def cc_edit(interaction: discord.Interaction, name: str, new_response: str):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message("❌ You don't have permission to manage custom commands!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE custom_commands SET response = ? WHERE guild_id = ? AND name = ?',
                  (new_response, str(interaction.guild_id), name))
    if cursor.rowcount == 0:
        await interaction.response.send_message(f"❌ Custom command **{name}** not found!", ephemeral=True)
    else:
        await interaction.response.send_message(f"✅ Custom command **{name}** has been updated!")
    conn.commit()
    conn.close()

@cc_group.command(name="delete", description="Deletes a custom command")
@app_commands.describe(name="Command name to delete")
async def cc_delete(interaction: discord.Interaction, name: str):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message("❌ You don't have permission to manage custom commands!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM custom_commands WHERE guild_id = ? AND name = ?', (str(interaction.guild_id), name))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    
    if deleted > 0:
        await interaction.response.send_message(f"🗑️ Custom command **{name}** has been deleted!")
    else:
        await interaction.response.send_message(f"❌ Custom command **{name}** not found!", ephemeral=True)

@cc_group.command(name="list", description="Lists all custom commands")
async def cc_list(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT name FROM custom_commands WHERE guild_id = ?', (str(interaction.guild_id),))
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        await interaction.response.send_message("📝 No custom commands found!", ephemeral=True)
        return
    
    embed = discord.Embed(title="📝 Custom Commands", color=discord.Color.green())
    for (name,) in results:
        embed.add_field(name=f"!{name}", value="Custom command", inline=True)
    await interaction.response.send_message(embed=embed)

@cc_group.command(name="show", description="Shows details of a custom command")
@app_commands.describe(name="Command name")
async def cc_show(interaction: discord.Interaction, name: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT response, creator_id, created_at FROM custom_commands WHERE guild_id = ? AND name = ?',
                  (str(interaction.guild_id), name))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        await interaction.response.send_message(f"❌ Custom command **{name}** not found!", ephemeral=True)
        return
    
    embed = discord.Embed(title=f"📝 !{name}", color=discord.Color.green())
    embed.add_field(name="Response", value=result[0], inline=False)
    embed.add_field(name="Created by", value=f"<@{result[1]}>", inline=True)
    embed.add_field(name="Created at", value=result[2][:10], inline=True)
    await interaction.response.send_message(embed=embed)

bot.tree.add_command(cc_group)

rr_group = app_commands.Group(name="rr", description="Reaction role management")

@rr_group.command(name="create", description="Creates a reaction role message")
@app_commands.describe(title="Title of the reaction role message", description="Description")
async def rr_create(interaction: discord.Interaction, title: str, description: str):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("❌ You don't have permission to manage reaction roles!", ephemeral=True)
        return
    
    embed = discord.Embed(title=title, description=description, color=discord.Color.purple())
    embed.set_footer(text="React to get roles!")
    message = await interaction.channel.send(embed=embed)
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT INTO reaction_roles (message_id, guild_id, channel_id, title)
                   VALUES (?, ?, ?, ?)''',
                 (str(message.id), str(interaction.guild_id), str(interaction.channel_id), title))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Reaction role message created! Message ID: {message.id}", ephemeral=True)

@rr_group.command(name="add", description="Adds a reaction role to a message")
@app_commands.describe(message_id="The message ID", emoji="The emoji", role="The role to assign")
async def rr_add(interaction: discord.Interaction, message_id: str, emoji: str, role: discord.Role):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("❌ You don't have permission to manage reaction roles!", ephemeral=True)
        return
    
    try:
        message = await interaction.channel.fetch_message(int(message_id))
        await message.add_reaction(emoji)
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''INSERT OR REPLACE INTO reaction_role_mappings (message_id, emoji, role_id)
                       VALUES (?, ?, ?)''', (message_id, emoji, str(role.id)))
        conn.commit()
        conn.close()
        await interaction.response.send_message(f"✅ Added reaction role: {emoji} → {role.mention}")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to add reaction role: {e}", ephemeral=True)

@rr_group.command(name="remove", description="Removes a reaction role")
@app_commands.describe(message_id="The message ID", emoji="The emoji to remove")
async def rr_remove(interaction: discord.Interaction, message_id: str, emoji: str):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("❌ You don't have permission to manage reaction roles!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM reaction_role_mappings WHERE message_id = ? AND emoji = ?', (message_id, emoji))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    
    if deleted > 0:
        await interaction.response.send_message(f"✅ Removed reaction role for {emoji}")
    else:
        await interaction.response.send_message(f"❌ No reaction role found for {emoji}", ephemeral=True)

@rr_group.command(name="list", description="Lists all reaction role messages")
async def rr_list(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''SELECT rr.message_id, rr.channel_id, rr.title, COUNT(rrm.emoji) as role_count
                   FROM reaction_roles rr LEFT JOIN reaction_role_mappings rrm ON rr.message_id = rrm.message_id
                   WHERE rr.guild_id = ? GROUP BY rr.message_id''', (str(interaction.guild_id),))
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        await interaction.response.send_message("📝 No reaction role messages found!", ephemeral=True)
        return
    
    embed = discord.Embed(title="🎭 Reaction Role Messages", color=discord.Color.purple())
    for msg_id, channel_id, title, role_count in results:
        channel = bot.get_channel(int(channel_id))
        embed.add_field(name=f"📝 {title}",
                       value=f"Message ID: {msg_id}\nChannel: {channel.mention if channel else 'Unknown'}\nRoles: {role_count}",
                       inline=False)
    await interaction.response.send_message(embed=embed)

@rr_group.command(name="clear", description="Removes all reaction roles from a message")
@app_commands.describe(message_id="The message ID")
async def rr_clear(interaction: discord.Interaction, message_id: str):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("❌ You don't have permission to manage reaction roles!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM reaction_role_mappings WHERE message_id = ?', (message_id,))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Removed {deleted} reaction roles from message!")

bot.tree.add_command(rr_group)

welcome_group = app_commands.Group(name="welcome", description="Welcome message management")

@welcome_group.command(name="set", description="Sets the welcome message")
@app_commands.describe(channel="The channel for welcome messages", message="Welcome message (use {user} and {server})")
async def welcome_set(interaction: discord.Interaction, channel: discord.TextChannel, message: str):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO guild_settings (guild_id, welcome_channel_id, welcome_message)
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET welcome_channel_id=?, welcome_message=?''',
                 (str(interaction.guild_id), str(channel.id), message, str(channel.id), message))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Welcome messages will be sent to {channel.mention}!")

@welcome_group.command(name="disable", description="Disables welcome messages")
async def welcome_disable(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE guild_settings SET welcome_channel_id = NULL, welcome_message = NULL WHERE guild_id = ?',
                  (str(interaction.guild_id),))
    conn.commit()
    conn.close()
    await interaction.response.send_message("✅ Welcome messages have been disabled!")

bot.tree.add_command(welcome_group)

goodbye_group = app_commands.Group(name="goodbye", description="Goodbye message management")

@goodbye_group.command(name="set", description="Sets the goodbye message")
@app_commands.describe(channel="The channel for goodbye messages", message="Goodbye message (use {user} and {server})")
async def goodbye_set(interaction: discord.Interaction, channel: discord.TextChannel, message: str):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO guild_settings (guild_id, goodbye_channel_id, goodbye_message)
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET goodbye_channel_id=?, goodbye_message=?''',
                 (str(interaction.guild_id), str(channel.id), message, str(channel.id), message))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Goodbye messages will be sent to {channel.mention}!")

@goodbye_group.command(name="disable", description="Disables goodbye messages")
async def goodbye_disable(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE guild_settings SET goodbye_channel_id = NULL, goodbye_message = NULL WHERE guild_id = ?',
                  (str(interaction.guild_id),))
    conn.commit()
    conn.close()
    await interaction.response.send_message("✅ Goodbye messages have been disabled!")

bot.tree.add_command(goodbye_group)

autorole_group = app_commands.Group(name="autorole", description="Autorole management")

@autorole_group.command(name="add", description="Adds a role to be given to new members")
@app_commands.describe(role="The role to auto-assign")
async def autorole_add(interaction: discord.Interaction, role: discord.Role):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('INSERT INTO autoroles (guild_id, role_id) VALUES (?, ?)',
                      (str(interaction.guild_id), str(role.id)))
        conn.commit()
        await interaction.response.send_message(f"✅ New members will receive {role.mention}!")
    except:
        await interaction.response.send_message(f"❌ {role.mention} is already an autorole!", ephemeral=True)
    conn.close()

@autorole_group.command(name="remove", description="Removes an autorole")
@app_commands.describe(role="The role to remove from autoroles")
async def autorole_remove(interaction: discord.Interaction, role: discord.Role):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM autoroles WHERE guild_id = ? AND role_id = ?',
                  (str(interaction.guild_id), str(role.id)))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    
    if deleted > 0:
        await interaction.response.send_message(f"✅ Removed {role.mention} from autoroles!")
    else:
        await interaction.response.send_message(f"❌ {role.mention} is not an autorole!", ephemeral=True)

@autorole_group.command(name="list", description="Lists all autoroles")
async def autorole_list(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT role_id FROM autoroles WHERE guild_id = ?', (str(interaction.guild_id),))
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        await interaction.response.send_message("📝 No autoroles configured!", ephemeral=True)
        return
    
    embed = discord.Embed(title="🎭 Autoroles", color=discord.Color.blue())
    for (role_id,) in results:
        role = interaction.guild.get_role(int(role_id))
        if role:
            embed.add_field(name=role.name, value=role.mention, inline=True)
    await interaction.response.send_message(embed=embed)

@autorole_group.command(name="clear", description="Removes all autoroles")
async def autorole_clear(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM autoroles WHERE guild_id = ?', (str(interaction.guild_id),))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Cleared {deleted} autoroles!")

bot.tree.add_command(autorole_group)

level_group = app_commands.Group(name="level", description="Leveling system")

@level_group.command(name="rank", description="Shows your or another user's rank")
@app_commands.describe(user="The user to check")
async def level_rank(interaction: discord.Interaction, user: Optional[discord.Member] = None):
    target_user = user or interaction.user
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT xp, level FROM user_levels WHERE guild_id = ? AND user_id = ?',
                  (str(interaction.guild_id), str(target_user.id)))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        await interaction.response.send_message(f"❌ **{target_user}** has no XP yet!", ephemeral=True)
        return
    
    xp, level = result
    next_level_xp = int(((level + 1) * 10) ** 2)
    
    embed = discord.Embed(title=f"📊 Rank for {target_user}", color=discord.Color.gold())
    embed.set_thumbnail(url=target_user.display_avatar.url)
    embed.add_field(name="Level", value=level, inline=True)
    embed.add_field(name="XP", value=f"{xp}/{next_level_xp}", inline=True)
    await interaction.response.send_message(embed=embed)

@level_group.command(name="leaderboard", description="Shows the XP leaderboard")
async def level_leaderboard(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''SELECT user_id, xp, level FROM user_levels WHERE guild_id = ?
                   ORDER BY xp DESC LIMIT 10''', (str(interaction.guild_id),))
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        await interaction.response.send_message("📝 No one has earned XP yet!", ephemeral=True)
        return
    
    embed = discord.Embed(title="🏆 XP Leaderboard", color=discord.Color.gold())
    for idx, (user_id, xp, level) in enumerate(results, 1):
        user = interaction.guild.get_member(int(user_id))
        if user:
            embed.add_field(name=f"{idx}. {user.name}",
                          value=f"Level {level} | {xp} XP",
                          inline=False)
    await interaction.response.send_message(embed=embed)

@level_group.command(name="set", description="Sets a user's XP manually")
@app_commands.describe(user="The user", amount="XP amount")
async def level_set(interaction: discord.Interaction, user: discord.Member, amount: int):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    new_level = int(amount ** 0.5 / 10)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO user_levels (guild_id, user_id, xp, level, last_xp_time)
                   VALUES (?, ?, ?, ?, ?)''',
                 (str(interaction.guild_id), str(user.id), amount, new_level, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Set **{user}**'s XP to **{amount}** (Level {new_level})!")

@level_group.command(name="reset", description="Resets a user's XP")
@app_commands.describe(user="The user to reset")
async def level_reset(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM user_levels WHERE guild_id = ? AND user_id = ?',
                  (str(interaction.guild_id), str(user.id)))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Reset **{user}**'s XP!")

@level_group.command(name="enable", description="Enables the leveling system")
async def level_enable(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO guild_settings (guild_id, leveling_enabled)
                   VALUES (?, 1)
                   ON CONFLICT(guild_id) DO UPDATE SET leveling_enabled=1''',
                 (str(interaction.guild_id),))
    conn.commit()
    conn.close()
    await interaction.response.send_message("✅ Leveling system enabled!")

@level_group.command(name="disable", description="Disables the leveling system")
async def level_disable(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO guild_settings (guild_id, leveling_enabled)
                   VALUES (?, 0)
                   ON CONFLICT(guild_id) DO UPDATE SET leveling_enabled=0''',
                 (str(interaction.guild_id),))
    conn.commit()
    conn.close()
    await interaction.response.send_message("✅ Leveling system disabled!")

bot.tree.add_command(level_group)

levelreward_group = app_commands.Group(name="levelreward", description="Level reward management")

@levelreward_group.command(name="add", description="Adds a level reward")
@app_commands.describe(role="The role to give", level="The level to reach")
async def levelreward_add(interaction: discord.Interaction, role: discord.Role, level: int):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('INSERT OR REPLACE INTO level_rewards (guild_id, level, role_id) VALUES (?, ?, ?)',
                  (str(interaction.guild_id), level, str(role.id)))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ {role.mention} will be given at level {level}!")

@levelreward_group.command(name="remove", description="Removes a level reward")
@app_commands.describe(level="The level")
async def levelreward_remove(interaction: discord.Interaction, level: int):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM level_rewards WHERE guild_id = ? AND level = ?',
                  (str(interaction.guild_id), level))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Removed level reward for level {level}!")

@levelreward_group.command(name="list", description="Lists all level rewards")
async def levelreward_list(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT level, role_id FROM level_rewards WHERE guild_id = ? ORDER BY level',
                  (str(interaction.guild_id),))
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        await interaction.response.send_message("📝 No level rewards configured!", ephemeral=True)
        return
    
    embed = discord.Embed(title="🎁 Level Rewards", color=discord.Color.gold())
    for level, role_id in results:
        role = interaction.guild.get_role(int(role_id))
        if role:
            embed.add_field(name=f"Level {level}", value=role.mention, inline=True)
    await interaction.response.send_message(embed=embed)

bot.tree.add_command(levelreward_group)

ticket_group = app_commands.Group(name="ticket", description="Ticket system")

@ticket_group.command(name="setup", description="Sets up the ticket system")
@app_commands.describe(category="The category for tickets")
async def ticket_setup(interaction: discord.Interaction, category: discord.CategoryChannel):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('INSERT OR REPLACE INTO ticket_settings (guild_id, category_id) VALUES (?, ?)',
                  (str(interaction.guild_id), str(category.id)))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Ticket system configured! Tickets will be created in {category.mention}")

@ticket_group.command(name="open", description="Opens a ticket")
@app_commands.describe(reason="Reason for opening ticket")
async def ticket_open(interaction: discord.Interaction, reason: Optional[str] = "No reason provided"):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT category_id, ticket_counter FROM ticket_settings WHERE guild_id = ?',
                  (str(interaction.guild_id),))
    result = cursor.fetchone()
    
    if not result:
        await interaction.response.send_message("❌ Ticket system not set up! Ask an admin to use /ticket setup", ephemeral=True)
        conn.close()
        return
    
    category_id, counter = result
    category = bot.get_channel(int(category_id))
    
    if not category:
        await interaction.response.send_message("❌ Ticket category not found!", ephemeral=True)
        conn.close()
        return
    
    new_counter = (counter or 0) + 1
    ticket_name = f"ticket-{new_counter}"
    
    overwrites = {
        interaction.guild.default_role: discord.PermissionOverwrite(read_messages=False),
        interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
        interaction.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
    }
    
    try:
        ticket_channel = await category.create_text_channel(name=ticket_name, overwrites=overwrites)
        
        cursor.execute('''INSERT INTO tickets (channel_id, guild_id, user_id, ticket_number, created_at, status)
                       VALUES (?, ?, ?, ?, ?, 'open')''',
                     (str(ticket_channel.id), str(interaction.guild_id), str(interaction.user.id),
                      new_counter, datetime.now().isoformat()))
        cursor.execute('UPDATE ticket_settings SET ticket_counter = ? WHERE guild_id = ?',
                      (new_counter, str(interaction.guild_id)))
        conn.commit()
        
        embed = discord.Embed(title=f"🎫 Ticket #{new_counter}", color=discord.Color.blue())
        embed.add_field(name="Opened by", value=interaction.user.mention, inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.set_footer(text="Use /ticket close to close this ticket")
        await ticket_channel.send(embed=embed)
        
        await interaction.response.send_message(f"✅ Ticket created! {ticket_channel.mention}", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to create ticket: {e}", ephemeral=True)
    
    conn.close()

@ticket_group.command(name="close", description="Closes the current ticket")
async def ticket_close(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT user_id FROM tickets WHERE channel_id = ? AND status = \'open\'',
                  (str(interaction.channel_id),))
    result = cursor.fetchone()
    
    if not result:
        await interaction.response.send_message("❌ This is not an active ticket channel!", ephemeral=True)
        conn.close()
        return
    
    cursor.execute('UPDATE tickets SET status = \'closed\' WHERE channel_id = ?',
                  (str(interaction.channel_id),))
    conn.commit()
    conn.close()
    
    await interaction.response.send_message("🔒 Ticket will be deleted in 5 seconds...")
    await asyncio.sleep(5)
    await interaction.channel.delete()

@ticket_group.command(name="add", description="Adds a user to the ticket")
@app_commands.describe(user="The user to add")
async def ticket_add(interaction: discord.Interaction, user: discord.Member):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT user_id FROM tickets WHERE channel_id = ?', (str(interaction.channel_id),))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        await interaction.response.send_message("❌ This is not a ticket channel!", ephemeral=True)
        return
    
    try:
        await interaction.channel.set_permissions(user, read_messages=True, send_messages=True)
        await interaction.response.send_message(f"✅ Added {user.mention} to the ticket!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to add user: {e}", ephemeral=True)

@ticket_group.command(name="remove", description="Removes a user from the ticket")
@app_commands.describe(user="The user to remove")
async def ticket_remove(interaction: discord.Interaction, user: discord.Member):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT user_id FROM tickets WHERE channel_id = ?', (str(interaction.channel_id),))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        await interaction.response.send_message("❌ This is not a ticket channel!", ephemeral=True)
        return
    
    try:
        await interaction.channel.set_permissions(user, overwrite=None)
        await interaction.response.send_message(f"✅ Removed {user.mention} from the ticket!")
    except Exception as e:
        await interaction.response.send_message(f"❌ Failed to remove user: {e}", ephemeral=True)

bot.tree.add_command(ticket_group)

@bot.tree.command(name="say", description="Makes the bot say a message")
@app_commands.describe(message="The message to send")
async def say(interaction: discord.Interaction, message: str):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("❌ You don't have permission to use this!", ephemeral=True)
        return
    
    await interaction.channel.send(message)
    await interaction.response.send_message("✅ Message sent!", ephemeral=True)

@bot.tree.command(name="roll", description="Rolls a random number")
@app_commands.describe(sides="Number of sides on the dice")
async def roll(interaction: discord.Interaction, sides: int = 6):
    result = random.randint(1, sides)
    await interaction.response.send_message(f"🎲 You rolled a **{result}** (1-{sides})")

@bot.tree.command(name="flip", description="Flips a coin")
async def flip(interaction: discord.Interaction):
    result = random.choice(['Heads', 'Tails'])
    await interaction.response.send_message(f"🪙 The coin landed on **{result}**!")

@bot.tree.command(name="avatar", description="Shows a user's avatar")
@app_commands.describe(user="The user")
async def avatar(interaction: discord.Interaction, user: Optional[discord.Member] = None):
    target_user = user or interaction.user
    embed = discord.Embed(title=f"{target_user}'s Avatar", color=discord.Color.blue())
    embed.set_image(url=target_user.display_avatar.url)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="remindme", description="Sets a reminder")
@app_commands.describe(minutes="Minutes from now", message="Reminder message")
async def remindme(interaction: discord.Interaction, minutes: int, message: str):
    remind_time = datetime.now() + timedelta(minutes=minutes)
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT INTO reminders (user_id, channel_id, remind_time, message, created_at)
                   VALUES (?, ?, ?, ?, ?)''',
                 (str(interaction.user.id), str(interaction.channel_id), remind_time.isoformat(),
                  message, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    
    await interaction.response.send_message(f"⏰ I'll remind you in {minutes} minutes!")

quote_group = app_commands.Group(name="quote", description="Quote management")

@quote_group.command(name="add", description="Adds a quote")
@app_commands.describe(quote="The quote", author="Author of the quote")
async def quote_add(interaction: discord.Interaction, quote: str, author: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT INTO quotes (guild_id, quote, author, added_by, timestamp)
                   VALUES (?, ?, ?, ?, ?)''',
                 (str(interaction.guild_id), quote, author, str(interaction.user.id), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Quote added!")

@quote_group.command(name="random", description="Shows a random quote")
async def quote_random(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT quote, author FROM quotes WHERE guild_id = ? ORDER BY RANDOM() LIMIT 1',
                  (str(interaction.guild_id),))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        await interaction.response.send_message("📝 No quotes found!", ephemeral=True)
        return
    
    quote, author = result
    embed = discord.Embed(description=f'"{quote}"', color=discord.Color.blue())
    embed.set_footer(text=f"- {author}")
    await interaction.response.send_message(embed=embed)

bot.tree.add_command(quote_group)

@bot.tree.command(name="ping", description="Checks the bot's latency")
async def ping(interaction: discord.Interaction):
    latency = round(bot.latency * 1000)
    await interaction.response.send_message(f"🏓 Pong! Latency: **{latency}ms**")

@bot.tree.command(name="uptime", description="Shows how long the bot has been online")
async def uptime(interaction: discord.Interaction):
    uptime_duration = datetime.now() - bot_start_time
    days = uptime_duration.days
    hours, remainder = divmod(uptime_duration.seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    
    uptime_str = f"{days}d {hours}h {minutes}m {seconds}s"
    await interaction.response.send_message(f"⏱️ Uptime: **{uptime_str}**")

log_group = app_commands.Group(name="log", description="Logging system")

@log_group.command(name="set", description="Sets the log channel")
@app_commands.describe(channel="The channel for logs")
async def log_set(interaction: discord.Interaction, channel: discord.TextChannel):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO guild_settings (guild_id, log_channel_id)
                   VALUES (?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET log_channel_id=?''',
                 (str(interaction.guild_id), str(channel.id), str(channel.id)))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Log channel set to {channel.mention}!")

@log_group.command(name="enable", description="Enables a log event")
@app_commands.describe(event="Event type (member_join, member_leave, message_delete, message_edit, member_ban, member_kick)")
async def log_enable(interaction: discord.Interaction, event: str):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('INSERT OR REPLACE INTO log_events (guild_id, event_type, enabled) VALUES (?, ?, 1)',
                  (str(interaction.guild_id), event))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Enabled logging for **{event}**!")

@log_group.command(name="disable", description="Disables a log event")
@app_commands.describe(event="Event type")
async def log_disable(interaction: discord.Interaction, event: str):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE log_events SET enabled = 0 WHERE guild_id = ? AND event_type = ?',
                  (str(interaction.guild_id), event))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Disabled logging for **{event}**!")

@log_group.command(name="list", description="Lists all log events")
async def log_list(interaction: discord.Interaction):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT event_type, enabled FROM log_events WHERE guild_id = ?',
                  (str(interaction.guild_id),))
    results = cursor.fetchall()
    conn.close()
    
    embed = discord.Embed(title="📋 Log Events", color=discord.Color.blue())
    if results:
        for event_type, enabled in results:
            status = "✅ Enabled" if enabled else "❌ Disabled"
            embed.add_field(name=event_type, value=status, inline=True)
    else:
        embed.description = "No log events configured. All events are enabled by default."
    await interaction.response.send_message(embed=embed)

bot.tree.add_command(log_group)

suggest_group = app_commands.Group(name="suggest", description="Suggestion system")

@suggest_group.command(name="setup", description="Sets up the suggestion system")
@app_commands.describe(channel="The channel for suggestions")
async def suggest_setup(interaction: discord.Interaction, channel: discord.TextChannel):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❌ You need administrator permission!", ephemeral=True)
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''INSERT OR REPLACE INTO guild_settings (guild_id, suggest_channel_id)
                   VALUES (?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET suggest_channel_id=?''',
                 (str(interaction.guild_id), str(channel.id), str(channel.id)))
    conn.commit()
    conn.close()
    await interaction.response.send_message(f"✅ Suggestion channel set to {channel.mention}!")

@suggest_group.command(name="submit", description="Submits a suggestion")
@app_commands.describe(suggestion="Your suggestion")
async def suggest_submit(interaction: discord.Interaction, suggestion: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT suggest_channel_id FROM guild_settings WHERE guild_id = ?',
                  (str(interaction.guild_id),))
    result = cursor.fetchone()
    
    if not result or not result[0]:
        await interaction.response.send_message("❌ Suggestion system not set up!", ephemeral=True)
        conn.close()
        return
    
    channel = bot.get_channel(int(result[0]))
    if not channel:
        await interaction.response.send_message("❌ Suggestion channel not found!", ephemeral=True)
        conn.close()
        return
    
    embed = discord.Embed(title="💡 New Suggestion", description=suggestion, color=discord.Color.blue())
    embed.set_author(name=str(interaction.user), icon_url=interaction.user.display_avatar.url)
    embed.set_footer(text="React with 👍 or 👎")
    
    msg = await channel.send(embed=embed)
    await msg.add_reaction("👍")
    await msg.add_reaction("👎")
    
    cursor.execute('''INSERT INTO suggestions (guild_id, user_id, suggestion, message_id, timestamp)
                   VALUES (?, ?, ?, ?, ?)''',
                 (str(interaction.guild_id), str(interaction.user.id), suggestion,
                  str(msg.id), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    
    await interaction.response.send_message(f"✅ Suggestion submitted to {channel.mention}!", ephemeral=True)

bot.tree.add_command(suggest_group)

@bot.tree.command(name="poll", description="Creates a poll")
@app_commands.describe(question="Poll question", option1="Option 1", option2="Option 2",
                      option3="Option 3 (optional)", option4="Option 4 (optional)")
async def poll(interaction: discord.Interaction, question: str, option1: str, option2: str,
              option3: Optional[str] = None, option4: Optional[str] = None):
    options = [option1, option2]
    if option3:
        options.append(option3)
    if option4:
        options.append(option4)
    
    embed = discord.Embed(title=f"📊 {question}", color=discord.Color.blue())
    reactions = ['1️⃣', '2️⃣', '3️⃣', '4️⃣']
    
    for idx, option in enumerate(options):
        embed.add_field(name=f"{reactions[idx]} {option}", value="\u200b", inline=False)
    
    embed.set_footer(text=f"Poll by {interaction.user}")
    
    msg = await interaction.channel.send(embed=embed)
    for idx in range(len(options)):
        await msg.add_reaction(reactions[idx])
    
    await interaction.response.send_message("✅ Poll created!", ephemeral=True)

@bot.tree.command(name="about", description="Shows info about the bot")
async def about(interaction: discord.Interaction):
    embed = discord.Embed(title="🤖 Chris-Bot", description="A powerful Discord moderation bot!",
                         color=discord.Color.blue())
    embed.add_field(name="Servers", value=len(bot.guilds), inline=True)
    embed.add_field(name="Commands", value=len(bot.tree.get_commands()), inline=True)
    embed.add_field(name="Uptime", value=f"{(datetime.now() - bot_start_time).seconds // 3600}h", inline=True)
    embed.set_footer(text="Made with discord.py")
    await interaction.response.send_message(embed=embed)

if __name__ == "__main__":
    TOKEN = os.getenv("DISCORD_BOT_TOKEN")
    
    if not TOKEN:
        print("=" * 60)
        print("🤖 CHRIS-BOT SETUP")
        print("=" * 60)
        print("\n❌ ERROR: DISCORD_BOT_TOKEN not found!")
        print("\n📝 SETUP INSTRUCTIONS:")
        print("\n1️⃣  CREATE YOUR BOT:")
        print("   → Go to: https://discord.com/developers/applications")
        print("   → Click 'New Application'")
        print("   → Name it 'Chris-bot'")
        print("   → Go to 'Bot' section")
        print("   → Click 'Reset Token' and copy it")
        print("\n2️⃣  ENABLE INTENTS:")
        print("   → In Bot settings, scroll to 'Privileged Gateway Intents'")
        print("   → Enable: SERVER MEMBERS INTENT")
        print("   → Enable: MESSAGE CONTENT INTENT")
        print("\n3️⃣  SET YOUR TOKEN:")
        print("   → Add your token as a secret in Replit")
        print("\n4️⃣  INVITE YOUR BOT:")
        print("   → Replace YOUR_CLIENT_ID in this URL:")
        print("   https://discord.com/oauth2/authorize?client_id=YOUR_CLIENT_ID&permissions=1099914348630&scope=bot%20applications.commands")
        print("\n5️⃣  RUN THE BOT:")
        print("   python chris.py")
        print("\n" + "=" * 60)
    else:
        print("🚀 Starting Chris-bot with ALL features...")
        print("📁 Database: chrisbot_data.db")
        bot.run(TOKEN)
