"""
WAN WhatsApp Pro - Single-File FastAPI WebSocket Application
Port 5003 - Worldwide Internet Video Calls
Database: wan_whatsapp.db
"""

import asyncio
import json
import sqlite3
import uuid
from datetime import datetime
from typing import Dict, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import HTMLResponse
import uvicorn

app = FastAPI()

# Database setup
DB_NAME = "wan_whatsapp.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, 
                  public_key TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS messages
                 (id TEXT PRIMARY KEY, sender_id TEXT, receiver_id TEXT, group_id TEXT,
                  message TEXT, encrypted INTEGER DEFAULT 1, timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY(sender_id) REFERENCES users(id),
                  FOREIGN KEY(receiver_id) REFERENCES users(id),
                  FOREIGN KEY(group_id) REFERENCES groups(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS groups
                 (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_by TEXT,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY(created_by) REFERENCES users(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS group_members
                 (id TEXT PRIMARY KEY, group_id TEXT, user_id TEXT,
                  joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY(group_id) REFERENCES groups(id),
                  FOREIGN KEY(user_id) REFERENCES users(id),
                  UNIQUE(group_id, user_id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS calls
                 (id TEXT PRIMARY KEY, caller_id TEXT, receiver_id TEXT, 
                  status TEXT, started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  ended_at TIMESTAMP,
                  FOREIGN KEY(caller_id) REFERENCES users(id),
                  FOREIGN KEY(receiver_id) REFERENCES users(id))''')
    conn.commit()
    conn.close()

init_db()

# Active connections
active_connections: Dict[str, WebSocket] = {}
user_info: Dict[str, dict] = {}  # {user_id: {name, email, websocket}}
pending_offers: Dict[str, dict] = {}  # {call_id: {offer, caller_id, receiver_id}}

class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
    
    async def connect(self, websocket: WebSocket, user_id: str):
        # WebSocket is already accepted in the endpoint, just store it
        self.active_connections[user_id] = websocket
    
    def disconnect(self, user_id: str):
        if user_id in self.active_connections:
            del self.active_connections[user_id]
        if user_id in user_info:
            del user_info[user_id]
    
    async def send_personal_message(self, message: dict, user_id: str):
        if user_id in self.active_connections:
            try:
                await self.active_connections[user_id].send_json(message)
            except:
                pass
    
    async def broadcast(self, message: dict, exclude_user: str = None):
        for user_id, connection in self.active_connections.items():
            if user_id != exclude_user:
                try:
                    await connection.send_json(message)
                except:
                    pass

manager = ConnectionManager()

def get_user_by_email(email: str):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, name, email FROM users WHERE email = ?", (email,))
    result = c.fetchone()
    conn.close()
    return {"id": result[0], "name": result[1], "email": result[2]} if result else None

def create_user(name: str, email: str):
    user_id = str(uuid.uuid4())
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO users (id, name, email) VALUES (?, ?, ?)", (user_id, name, email))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return get_user_by_email(email)
    conn.close()
    return {"id": user_id, "name": name, "email": email}

def get_all_users():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, name, email FROM users ORDER BY name")
    users = [{"id": row[0], "name": row[1], "email": row[2]} for row in c.fetchall()]
    conn.close()
    return users

def save_message(sender_id: str, receiver_id: str, message: str, group_id: str = None):
    msg_id = str(uuid.uuid4())
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("INSERT INTO messages (id, sender_id, receiver_id, group_id, message) VALUES (?, ?, ?, ?, ?)",
              (msg_id, sender_id, receiver_id, group_id, message))
    conn.commit()
    conn.close()
    return msg_id

def get_messages(user_id: str, other_user_id: str = None, group_id: str = None):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    if group_id:
        # Group messages
        c.execute("""SELECT m.id, m.sender_id, m.receiver_id, m.group_id, m.message, m.timestamp, u.name
                     FROM messages m
                     JOIN users u ON m.sender_id = u.id
                     WHERE m.group_id = ?
                     ORDER BY m.timestamp""", (group_id,))
    else:
        # Direct messages
        c.execute("""SELECT id, sender_id, receiver_id, group_id, message, timestamp 
                     FROM messages 
                     WHERE (sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?)
                     ORDER BY timestamp""",
                  (user_id, other_user_id, other_user_id, user_id))
    messages = []
    for row in c.fetchall():
        if group_id:
            messages.append({"id": row[0], "sender_id": row[1], "receiver_id": row[2], 
                           "group_id": row[3], "message": row[4], "timestamp": row[5], "sender_name": row[6]})
        else:
            messages.append({"id": row[0], "sender_id": row[1], "receiver_id": row[2], 
                           "group_id": row[3], "message": row[4], "timestamp": row[5]})
    conn.close()
    return messages

def create_group(name: str, created_by: str):
    group_id = str(uuid.uuid4())
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("INSERT INTO groups (id, name, created_by) VALUES (?, ?, ?)", (group_id, name, created_by))
    # Add creator as member
    member_id = str(uuid.uuid4())
    c.execute("INSERT INTO group_members (id, group_id, user_id) VALUES (?, ?, ?)", 
              (member_id, group_id, created_by))
    conn.commit()
    conn.close()
    return group_id

def add_group_member(group_id: str, user_id: str):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        member_id = str(uuid.uuid4())
        c.execute("INSERT INTO group_members (id, group_id, user_id) VALUES (?, ?, ?)", 
                  (member_id, group_id, user_id))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        conn.close()
        return False

def get_user_groups(user_id: str):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("""SELECT g.id, g.name, g.created_by, g.created_at
                 FROM groups g
                 JOIN group_members gm ON g.id = gm.group_id
                 WHERE gm.user_id = ?
                 ORDER BY g.created_at DESC""", (user_id,))
    groups = [{"id": row[0], "name": row[1], "created_by": row[2], "created_at": row[3]} 
              for row in c.fetchall()]
    conn.close()
    return groups

def get_group_members(group_id: str):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("""SELECT u.id, u.name, u.email
                 FROM users u
                 JOIN group_members gm ON u.id = gm.user_id
                 WHERE gm.group_id = ?""", (group_id,))
    members = [{"id": row[0], "name": row[1], "email": row[2]} for row in c.fetchall()]
    conn.close()
    return members

def get_recent_chats(user_id: str):
    """Get recent conversations (direct + groups) for chat list"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    
    # Get recent direct messages
    c.execute("""SELECT DISTINCT 
                    CASE WHEN sender_id = ? THEN receiver_id ELSE sender_id END as other_user_id,
                    MAX(timestamp) as last_message_time
                 FROM messages
                 WHERE (sender_id = ? OR receiver_id = ?) AND group_id IS NULL
                 GROUP BY other_user_id
                 ORDER BY last_message_time DESC
                 LIMIT 20""", (user_id, user_id, user_id))
    
    direct_chats = []
    for row in c.fetchall():
        other_id = row[0]
        c.execute("SELECT id, name, email FROM users WHERE id = ?", (other_id,))
        user = c.fetchone()
        if user:
            direct_chats.append({
                "type": "direct",
                "id": other_id,
                "name": user[1],
                "email": user[2],
                "last_message_time": row[1]
            })
    
    # Get groups user is member of
    c.execute("""SELECT g.id, g.name, MAX(m.timestamp) as last_message_time
                 FROM groups g
                 JOIN group_members gm ON g.id = gm.group_id
                 LEFT JOIN messages m ON g.id = m.group_id
                 WHERE gm.user_id = ?
                 GROUP BY g.id
                 ORDER BY COALESCE(last_message_time, g.created_at) DESC""", (user_id,))
    
    group_chats = []
    for row in c.fetchall():
        group_chats.append({
            "type": "group",
            "id": row[0],
            "name": row[1],
            "last_message_time": row[2]
        })
    
    conn.close()
    
    # Combine and sort by last message time
    all_chats = direct_chats + group_chats
    all_chats.sort(key=lambda x: x.get("last_message_time") or "", reverse=True)
    return all_chats

@app.get("/")
async def get():
    return HTMLResponse(content=HTML_CONTENT)

@app.get("/favicon.ico")
async def favicon():
    from fastapi.responses import Response
    # Return empty response for favicon to prevent 404 errors
    return Response(content="", media_type="image/x-icon")

@app.get("/test")
async def test_connection():
    """Test endpoint to verify server is accessible"""
    return {
        "status": "online",
        "message": "WAN WhatsApp Pro server is running!",
        "timestamp": datetime.now().isoformat()
    }

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    user_id = None
    try:
        await websocket.accept()
        print(f"WebSocket accepted from {websocket.client}")
        
        # Wait for initial registration with timeout
        try:
            data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
        except asyncio.TimeoutError:
            print("WebSocket registration timeout")
            await websocket.close(code=1008, reason="Registration timeout")
            return
        except Exception as e:
            print(f"Error receiving registration: {e}")
            await websocket.close(code=1002, reason="Error receiving data")
            return
        
        try:
            init_data = json.loads(data)
        except json.JSONDecodeError as e:
            print(f"Invalid JSON in registration: {e}")
            await websocket.send_json({"type": "error", "message": "Invalid JSON"})
            await websocket.close(code=1003, reason="Invalid data format")
            return
        
        if init_data.get("type") == "register":
            name = init_data.get("name", "").strip()
            email = init_data.get("email", "").strip().lower()
            
            if not name or not email or "@" not in email:
                print(f"Invalid registration: name={name}, email={email}")
                await websocket.send_json({"type": "error", "message": "Invalid name or email"})
                await websocket.close(code=1003, reason="Invalid registration")
                return
            
            # Get or create user
            try:
                user = get_user_by_email(email)
                if not user:
                    user = create_user(name, email)
            except Exception as e:
                print(f"Error creating/getting user: {e}")
                await websocket.send_json({"type": "error", "message": "Database error"})
                await websocket.close(code=1011, reason="Server error")
                return
            
            user_id = user["id"]
            user_info[user_id] = {"name": user["name"], "email": user["email"], "websocket": websocket}
            await manager.connect(websocket, user_id)
            print(f"User registered: {user['name']} ({user['email']})")
            
            # Send user info, contact list, and chat list
            try:
                all_users = get_all_users()
                chats = get_recent_chats(user_id)
                await websocket.send_json({
                    "type": "registered",
                    "user_id": user_id,
                    "name": user["name"],
                    "email": user["email"],
                    "contacts": [u for u in all_users if u["id"] != user_id],
                    "chats": chats
                })
            except Exception as e:
                print(f"Error sending registration response: {e}")
            
            # Broadcast new user online
            try:
                await manager.broadcast({
                    "type": "user_online",
                    "user_id": user_id,
                    "name": user["name"],
                    "email": user["email"]
                }, exclude_user=user_id)
            except Exception as e:
                print(f"Error broadcasting user online: {e}")
            
            # Send current online users to new user
            try:
                online_users = [{"id": uid, "name": info["name"], "email": info["email"]} 
                              for uid, info in user_info.items() if uid != user_id]
                if online_users:
                    await websocket.send_json({
                        "type": "online_users",
                        "users": online_users
                    })
            except Exception as e:
                print(f"Error sending online users: {e}")
        else:
            # Not a registration message
            print(f"Received non-registration message before registration: {init_data.get('type')}")
            await websocket.send_json({"type": "error", "message": "Please register first"})
            await websocket.close(code=1003, reason="Registration required")
            return
        
        # Handle messages only after successful registration
        if not user_id:
            return
            
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_text(), timeout=None)
            except asyncio.TimeoutError:
                continue
            except WebSocketDisconnect:
                break
            except Exception as e:
                print(f"Error receiving message: {e}")
                break
            
            try:
                message = json.loads(data)
            except json.JSONDecodeError as e:
                print(f"Invalid JSON in message: {e}")
                continue
            
            if message.get("type") == "message":
                receiver_id = message.get("receiver_id")
                text = message.get("message", "")  # Already encrypted on client side
                
                if receiver_id in manager.active_connections:
                    save_message(user_id, receiver_id, text)
                    await manager.send_personal_message({
                        "type": "message",
                        "sender_id": user_id,
                        "sender_name": user_info[user_id]["name"],
                        "message": text,  # Encrypted message
                        "timestamp": datetime.now().isoformat()
                    }, receiver_id)
                    
                    await websocket.send_json({
                        "type": "message_sent",
                        "message_id": "sent"
                    })
                    
                    # Update chat list for both users
                    chats = get_recent_chats(user_id)
                    await websocket.send_json({
                        "type": "chat_list",
                        "chats": chats
                    })
                    if receiver_id in manager.active_connections:
                        receiver_chats = get_recent_chats(receiver_id)
                        await manager.send_personal_message({
                            "type": "chat_list",
                            "chats": receiver_chats
                        }, receiver_id)
            
            elif message.get("type") == "call_offer":
                receiver_id = message.get("receiver_id")
                offer = message.get("offer")
                call_id = str(uuid.uuid4())
                
                # Save call to database
                conn = sqlite3.connect(DB_NAME)
                c = conn.cursor()
                c.execute("INSERT INTO calls (id, caller_id, receiver_id, status) VALUES (?, ?, ?, ?)",
                          (call_id, user_id, receiver_id, "ringing"))
                conn.commit()
                conn.close()
                
                if receiver_id in manager.active_connections:
                    pending_offers[call_id] = {
                        "offer": offer,
                        "caller_id": user_id,
                        "receiver_id": receiver_id
                    }
                    
                    # Send call notification - works even if user is not in chat
                    await manager.send_personal_message({
                        "type": "incoming_call",
                        "call_id": call_id,
                        "caller_id": user_id,
                        "caller_name": user_info[user_id]["name"],
                        "caller_email": user_info[user_id]["email"],
                        "offer": offer
                    }, receiver_id)
                else:
                    # User offline - update call status
                    conn = sqlite3.connect(DB_NAME)
                    c = conn.cursor()
                    c.execute("UPDATE calls SET status = ?, ended_at = CURRENT_TIMESTAMP WHERE id = ?",
                              ("missed", call_id))
                    conn.commit()
                    conn.close()
            
            elif message.get("type") == "call_answer":
                call_id = message.get("call_id")
                answer = message.get("answer")
                
                # Update call status to answered
                conn = sqlite3.connect(DB_NAME)
                c = conn.cursor()
                c.execute("UPDATE calls SET status = ? WHERE id = ?", ("answered", call_id))
                conn.commit()
                conn.close()
                
                if call_id in pending_offers:
                    caller_id = pending_offers[call_id]["caller_id"]
                    await manager.send_personal_message({
                        "type": "call_answer",
                        "call_id": call_id,
                        "answer": answer
                    }, caller_id)
            
            elif message.get("type") == "ice_candidate":
                receiver_id = message.get("receiver_id")
                candidate = message.get("candidate")
                
                if receiver_id in manager.active_connections:
                    await manager.send_personal_message({
                        "type": "ice_candidate",
                        "sender_id": user_id,
                        "candidate": candidate
                    }, receiver_id)
            
            elif message.get("type") == "call_end":
                receiver_id = message.get("receiver_id")
                call_id = message.get("call_id")
                
                # Update call status to ended
                if call_id:
                    conn = sqlite3.connect(DB_NAME)
                    c = conn.cursor()
                    c.execute("UPDATE calls SET status = ?, ended_at = CURRENT_TIMESTAMP WHERE id = ?",
                              ("ended", call_id))
                    conn.commit()
                    conn.close()
                
                if receiver_id in manager.active_connections:
                    await manager.send_personal_message({
                        "type": "call_end",
                        "sender_id": user_id
                    }, receiver_id)
            
            elif message.get("type") == "call_declined":
                call_id = message.get("call_id")
                caller_id = message.get("caller_id")
                
                # Update call status to declined
                if call_id:
                    conn = sqlite3.connect(DB_NAME)
                    c = conn.cursor()
                    c.execute("UPDATE calls SET status = ?, ended_at = CURRENT_TIMESTAMP WHERE id = ?",
                              ("declined", call_id))
                    conn.commit()
                    conn.close()
                
                if caller_id in manager.active_connections:
                    await manager.send_personal_message({
                        "type": "call_declined",
                        "call_id": call_id
                    }, caller_id)
            
            elif message.get("type") == "get_call_history":
                # Get call history for user
                conn = sqlite3.connect(DB_NAME)
                c = conn.cursor()
                c.execute("""SELECT c.id, c.caller_id, c.receiver_id, c.status, c.started_at, c.ended_at,
                             u1.name as caller_name, u2.name as receiver_name
                             FROM calls c
                             LEFT JOIN users u1 ON c.caller_id = u1.id
                             LEFT JOIN users u2 ON c.receiver_id = u2.id
                             WHERE c.caller_id = ? OR c.receiver_id = ?
                             ORDER BY c.started_at DESC
                             LIMIT 50""", (user_id, user_id))
                calls = []
                for row in c.fetchall():
                    is_outgoing = row[1] == user_id
                    other_user_name = row[7] if is_outgoing else row[6]
                    calls.append({
                        "id": row[0],
                        "caller_id": row[1],
                        "receiver_id": row[2],
                        "status": row[3],
                        "started_at": row[4],
                        "ended_at": row[5],
                        "other_user_name": other_user_name,
                        "is_outgoing": is_outgoing
                    })
                conn.close()
                await websocket.send_json({
                    "type": "call_history",
                    "calls": calls
                })
            
            elif message.get("type") == "get_contacts":
                all_users = get_all_users()
                await websocket.send_json({
                    "type": "contacts",
                    "contacts": [u for u in all_users if u["id"] != user_id]
                })
            
            elif message.get("type") == "get_messages":
                other_user_id = message.get("user_id")
                group_id = message.get("group_id")
                messages = get_messages(user_id, other_user_id, group_id)
                await websocket.send_json({
                    "type": "messages",
                    "messages": messages,
                    "user_id": other_user_id,
                    "group_id": group_id
                })
            
            elif message.get("type") == "create_group":
                group_name = message.get("name", "").strip()
                if group_name:
                    group_id = create_group(group_name, user_id)
                    group_info = {"id": group_id, "name": group_name, "created_by": user_id}
                    await websocket.send_json({
                        "type": "group_created",
                        "group": group_info
                    })
                    # Load chat list
                    chats = get_recent_chats(user_id)
                    await websocket.send_json({
                        "type": "chat_list",
                        "chats": chats
                    })
            
            elif message.get("type") == "add_group_member":
                group_id = message.get("group_id")
                member_email = message.get("email", "").strip().lower()
                if group_id and member_email:
                    member_user = get_user_by_email(member_email)
                    if member_user:
                        if add_group_member(group_id, member_user["id"]):
                            await websocket.send_json({
                                "type": "member_added",
                                "group_id": group_id,
                                "member": member_user
                            })
                            # Notify the added member
                            if member_user["id"] in manager.active_connections:
                                await manager.send_personal_message({
                                    "type": "added_to_group",
                                    "group_id": group_id,
                                    "group_name": message.get("group_name", "")
                                }, member_user["id"])
            
            elif message.get("type") == "get_chat_list":
                chats = get_recent_chats(user_id)
                await websocket.send_json({
                    "type": "chat_list",
                    "chats": chats
                })
            
            elif message.get("type") == "get_groups":
                groups = get_user_groups(user_id)
                await websocket.send_json({
                    "type": "groups",
                    "groups": groups
                })
            
            elif message.get("type") == "get_group_members":
                group_id = message.get("group_id")
                members = get_group_members(group_id)
                await websocket.send_json({
                    "type": "group_members",
                    "group_id": group_id,
                    "members": members
                })
            
            elif message.get("type") == "group_message":
                group_id = message.get("group_id")
                text = message.get("message", "")
                
                if group_id:
                    # Get all group members
                    members = get_group_members(group_id)
                    save_message(user_id, None, text, group_id)
                    
                    # Send to all online members except sender
                    for member in members:
                        if member["id"] != user_id and member["id"] in manager.active_connections:
                            await manager.send_personal_message({
                                "type": "group_message",
                                "group_id": group_id,
                                "sender_id": user_id,
                                "sender_name": user_info[user_id]["name"],
                                "message": text,
                                "timestamp": datetime.now().isoformat()
                            }, member["id"])
                    
                    await websocket.send_json({
                        "type": "message_sent",
                        "message_id": "sent"
                    })
            
            elif message.get("type") == "typing":
                receiver_id = message.get("receiver_id")
                is_typing = message.get("typing", False)
                if receiver_id in manager.active_connections:
                    await manager.send_personal_message({
                        "type": "typing",
                        "sender_id": user_id,
                        "typing": is_typing
                    }, receiver_id)
    
    except WebSocketDisconnect:
        print(f"WebSocket disconnected: {user_id}")
        if user_id:
            manager.disconnect(user_id)
            try:
                await manager.broadcast({
                    "type": "user_offline",
                    "user_id": user_id
                })
            except:
                pass
    except Exception as e:
        print(f"WebSocket error: {e}")
        import traceback
        traceback.print_exc()
        if user_id:
            try:
                manager.disconnect(user_id)
                await manager.broadcast({
                    "type": "user_offline",
                    "user_id": user_id
                })
            except:
                pass

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>WAN WhatsApp Pro</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        :root {
            --bg-primary: #111b21;
            --bg-secondary: #202c33;
            --bg-tertiary: #2a3942;
            --text-primary: #e9edef;
            --text-secondary: #8696a0;
            --accent-green: #00a884;
            --sent-bubble: #005c4b;
            --received-bubble: #202c33;
            --border: #313d45;
        }
        
        [data-theme="light"] {
            --bg-primary: #ffffff;
            --bg-secondary: #f0f2f5;
            --bg-tertiary: #ffffff;
            --text-primary: #111b21;
            --text-secondary: #667781;
            --sent-bubble: #d9fdd3;
            --received-bubble: #ffffff;
            --border: #e4e6eb;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            height: 100vh;
            overflow: hidden;
            transition: background 0.3s, color 0.3s;
        }
        
        #registrationModal {
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: rgba(0, 0, 0, 0.8);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 10000;
            padding: 20px;
        }
        
        .modal-content {
            background: var(--bg-secondary);
            border-radius: 12px;
            padding: 30px;
            max-width: 400px;
            width: 100%;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
        }
        
        .modal-content h2 {
            margin-bottom: 20px;
            color: var(--text-primary);
        }
        
        .modal-content input {
            width: 100%;
            padding: 12px;
            margin-bottom: 15px;
            border: 1px solid var(--border);
            border-radius: 8px;
            background: var(--bg-tertiary);
            color: var(--text-primary);
            font-size: 16px;
        }
        
        .modal-content button {
            width: 100%;
            padding: 12px;
            background: var(--accent-green);
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
        }
        
        .container {
            display: flex;
            height: 100vh;
            max-width: 1400px;
            margin: 0 auto;
        }
        
        .sidebar {
            width: 30%;
            min-width: 300px;
            background: var(--bg-secondary);
            border-right: 1px solid var(--border);
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }
        
        .sidebar-header {
            padding: 20px;
            background: var(--bg-tertiary);
            border-bottom: 1px solid var(--border);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        
        .sidebar-header h1 {
            font-size: 20px;
            color: var(--text-primary);
        }
        
        .theme-toggle, .user-count {
            padding: 8px 12px;
            background: var(--bg-secondary);
            border: 1px solid var(--border);
            border-radius: 6px;
            color: var(--text-primary);
            cursor: pointer;
            font-size: 12px;
        }
        
        .contacts-list {
            flex: 1;
            overflow-y: auto;
            padding: 10px;
        }
        
        .chat-item, .contact-item {
            padding: 15px;
            margin-bottom: 8px;
            background: var(--bg-tertiary);
            border-radius: 8px;
            cursor: pointer;
            transition: background 0.2s;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        
        .chat-item:hover, .contact-item:hover {
            background: var(--bg-secondary);
        }
        
        .chat-item.active, .contact-item.active {
            background: var(--accent-green);
        }
        
        .chat-info, .contact-info {
            flex: 1;
        }
        
        .chat-name, .contact-name {
            font-weight: 600;
            color: var(--text-primary);
            margin-bottom: 4px;
        }
        
        .chat-preview, .contact-email {
            font-size: 12px;
            color: var(--text-secondary);
        }
        
        .chat-badge {
            background: var(--accent-green);
            color: white;
            border-radius: 50%;
            width: 20px;
            height: 20px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 10px;
            margin-left: 8px;
        }
        
        .call-btn, .new-group-btn {
            padding: 8px 16px;
            background: var(--accent-green);
            color: white;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-weight: 600;
            font-size: 12px;
        }
        
        .new-group-btn {
            margin: 10px;
            width: calc(100% - 20px);
        }
        
        .group-modal {
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: rgba(0, 0, 0, 0.8);
            display: none;
            align-items: center;
            justify-content: center;
            z-index: 10001;
            padding: 20px;
        }
        
        .group-modal.active {
            display: flex;
        }
        
        .group-modal-content {
            background: var(--bg-secondary);
            border-radius: 12px;
            padding: 30px;
            max-width: 500px;
            width: 100%;
            max-height: 80vh;
            overflow-y: auto;
        }
        
        .group-modal-content h2 {
            margin-bottom: 20px;
            color: var(--text-primary);
        }
        
        .group-modal-content input {
            width: 100%;
            padding: 12px;
            margin-bottom: 15px;
            border: 1px solid var(--border);
            border-radius: 8px;
            background: var(--bg-tertiary);
            color: var(--text-primary);
            font-size: 16px;
        }
        
        .group-modal-content button {
            padding: 12px 24px;
            background: var(--accent-green);
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            margin-right: 10px;
        }
        
        .view-toggle {
            display: flex;
            gap: 10px;
            padding: 10px 20px;
            border-bottom: 1px solid var(--border);
        }
        
        .view-toggle button {
            flex: 1;
            padding: 10px;
            background: var(--bg-tertiary);
            border: 1px solid var(--border);
            border-radius: 6px;
            color: var(--text-primary);
            cursor: pointer;
            font-weight: 600;
        }
        
        .view-toggle button.active {
            background: var(--accent-green);
            color: white;
        }
        
        .main-chat {
            flex: 1;
            display: flex;
            flex-direction: column;
            background: var(--bg-primary);
        }
        
        .chat-header {
            padding: 15px 20px;
            background: var(--bg-tertiary);
            border-bottom: 1px solid var(--border);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        
        .chat-header-info h2 {
            font-size: 18px;
            color: var(--text-primary);
        }
        
        .chat-header-info p {
            font-size: 12px;
            color: var(--text-secondary);
        }
        
        .messages-container {
            flex: 1;
            overflow-y: auto;
            padding: 20px;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        
        .message {
            max-width: 70%;
            padding: 8px 12px;
            border-radius: 8px;
            word-wrap: break-word;
            position: relative;
        }
        
        .message.sent {
            background: var(--sent-bubble);
            align-self: flex-end;
            color: white;
        }
        
        .message.received {
            background: var(--received-bubble);
            align-self: flex-start;
            color: var(--text-primary);
            border: 1px solid var(--border);
        }
        
        .message-sender {
            font-size: 11px;
            font-weight: 600;
            margin-bottom: 4px;
            opacity: 0.9;
        }
        
        .message-text {
            font-size: 14px;
            line-height: 1.4;
        }
        
        .message-time {
            font-size: 10px;
            opacity: 0.7;
            margin-top: 4px;
            text-align: right;
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 4px;
        }
        
        .encrypted-badge {
            font-size: 8px;
            opacity: 0.6;
        }
        
        .typing-indicator {
            padding: 10px 15px;
            background: var(--received-bubble);
            border-radius: 8px;
            align-self: flex-start;
            display: none;
        }
        
        .typing-indicator.active {
            display: block;
        }
        
        .typing-dots {
            display: flex;
            gap: 4px;
        }
        
        .typing-dots span {
            width: 6px;
            height: 6px;
            background: var(--text-secondary);
            border-radius: 50%;
            animation: typing 1.4s infinite;
        }
        
        .typing-dots span:nth-child(2) {
            animation-delay: 0.2s;
        }
        
        .typing-dots span:nth-child(3) {
            animation-delay: 0.4s;
        }
        
        @keyframes typing {
            0%, 60%, 100% { transform: translateY(0); }
            30% { transform: translateY(-10px); }
        }
        
        .input-area {
            padding: 15px 20px;
            background: var(--bg-tertiary);
            border-top: 1px solid var(--border);
            display: flex;
            gap: 10px;
        }
        
        .input-area input {
            flex: 1;
            padding: 12px;
            border: 1px solid var(--border);
            border-radius: 24px;
            background: var(--bg-secondary);
            color: var(--text-primary);
            font-size: 14px;
        }
        
        .input-area button {
            padding: 12px 24px;
            background: var(--accent-green);
            color: white;
            border: none;
            border-radius: 24px;
            cursor: pointer;
            font-weight: 600;
        }
        
        .video-call-overlay {
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: #000;
            z-index: 9999;
            display: none;
            flex-direction: column;
        }
        
        .video-call-overlay.active {
            display: flex;
        }
        
        .call-notification {
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: var(--bg-secondary);
            padding: 30px;
            border-radius: 16px;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.5);
            z-index: 10000;
            display: none;
            flex-direction: column;
            align-items: center;
            gap: 20px;
            min-width: 300px;
        }
        
        .call-notification.active {
            display: flex;
        }
        
        .call-notification h3 {
            color: var(--text-primary);
            font-size: 20px;
            margin: 0;
        }
        
        .call-notification p {
            color: var(--text-secondary);
            margin: 0;
        }
        
        .call-notification-buttons {
            display: flex;
            gap: 15px;
        }
        
        .call-btn-accept {
            padding: 12px 30px;
            background: var(--accent-green);
            color: white;
            border: none;
            border-radius: 8px;
            font-weight: 600;
            cursor: pointer;
            font-size: 16px;
        }
        
        .call-btn-decline {
            padding: 12px 30px;
            background: #e53e3e;
            color: white;
            border: none;
            border-radius: 8px;
            font-weight: 600;
            cursor: pointer;
            font-size: 16px;
        }
        
        .video-container {
            flex: 1;
            display: flex;
            position: relative;
        }
        
        .remote-video {
            width: 100%;
            height: 100%;
            object-fit: cover;
            background: #000;
        }
        
        .local-video {
            position: absolute;
            top: 20px;
            right: 20px;
            width: 150px;
            height: 200px;
            border-radius: 12px;
            object-fit: cover;
            border: 2px solid white;
            z-index: 10;
            background: #000;
        }
        
        .video-container {
            position: relative;
            width: 100%;
            height: 100%;
        }
        
        .video-placeholder {
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            color: white;
            font-size: 18px;
            z-index: 5;
        }
        
        .call-controls {
            padding: 20px;
            background: rgba(0, 0, 0, 0.7);
            display: flex;
            justify-content: center;
            gap: 15px;
        }
        
        .call-btn-control {
            width: 50px;
            height: 50px;
            border-radius: 50%;
            border: none;
            cursor: pointer;
            font-size: 20px;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        
        .call-btn-mute {
            background: #4a5568;
            color: white;
        }
        
        .call-btn-switch {
            background: #4a5568;
            color: white;
        }
        
        .call-btn-camera {
            background: #4a5568;
            color: white;
        }
        
        .call-btn-end {
            background: #e53e3e;
            color: white;
        }
        
        @media (max-width: 768px) {
            .container {
                flex-direction: column;
            }
            
            .sidebar {
                width: 100%;
                height: 40vh;
            }
            
            .main-chat {
                height: 60vh;
            }
            
            .local-video {
                width: 100px;
                height: 133px;
            }
        }
    </style>
</head>
<body>
    <div id="registrationModal">
        <div class="modal-content">
            <h2>Join WAN WhatsApp Pro</h2>
            <p style="color: var(--text-secondary); margin-bottom: 20px;">Enter your name and email to join</p>
            <input type="text" id="regName" placeholder="Your Name" required>
            <input type="email" id="regEmail" placeholder="your@email.com" required>
            <button onclick="register()">Join</button>
        </div>
    </div>
    
    <div class="container" id="app" style="display: none;">
        <div class="sidebar">
            <div class="sidebar-header">
                <h1>WAN WhatsApp Pro</h1>
                <div style="display: flex; gap: 10px;">
                    <div class="user-count" id="userCount">Users: 0</div>
                    <button class="theme-toggle" onclick="toggleTheme()">🌓</button>
                </div>
            </div>
            <div class="view-toggle">
                <button id="chatsViewBtn" class="active" onclick="switchView('chats')">Chats</button>
                <button id="contactsViewBtn" onclick="switchView('contacts')">Contacts</button>
            </div>
            <button class="new-group-btn" onclick="showGroupModal()">+ New Group</button>
            <div class="contacts-list" id="contactsList"></div>
        </div>
        
        <div class="main-chat">
            <div class="chat-header" id="chatHeader">
                <div class="chat-header-info">
                    <h2>Select a contact</h2>
                    <p>Choose someone to start chatting</p>
                </div>
            </div>
            <div class="messages-container" id="messagesContainer"></div>
            <div class="typing-indicator" id="typingIndicator">
                <div class="typing-dots">
                    <span></span>
                    <span></span>
                    <span></span>
                </div>
            </div>
            <div class="input-area" id="inputArea" style="display: none;">
                <input type="text" id="messageInput" placeholder="Type a message..." onkeypress="handleKeyPress(event)" oninput="handleTyping()">
                <button onclick="sendMessage()">Send</button>
            </div>
        </div>
    </div>
    
    <div class="group-modal" id="groupModal">
        <div class="group-modal-content">
            <h2>Create New Group</h2>
            <input type="text" id="groupNameInput" placeholder="Group Name" required>
            <input type="email" id="addMemberInput" placeholder="Add member by email" onkeypress="if(event.key==='Enter') addGroupMember()">
            <button onclick="addGroupMember()" style="margin-bottom: 15px;">Add Member</button>
            <div id="groupMembersList" style="margin-bottom: 15px;"></div>
            <div>
                <button onclick="createGroup()">Create Group</button>
                <button onclick="closeGroupModal()" style="background: #666;">Cancel</button>
            </div>
        </div>
    </div>
    
    <!-- Audio elements for sounds -->
    <audio id="incomingCallSound" preload="auto" loop>
        <source src="data:audio/wav;base64,UklGRnoGAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQoGAACBhYqFbF1fdJivrJBhNjVgodDbq2EcBj+a2/LDciUFLIHO8tiJNwgZaLvt559NEAxQp+PwtmMcBjiR1/LMeSwFJHfH8N2QQAoUXrTp66hVFApGn+DyvmwhBSuBzvLZiTYIGWi77+efTRAMUKfj8LZjHAY4kdfyzHksBSR3x/DdkEAKFF606euoVRQKRp/g8r5sIQUrgc7y2Yk2CBlou+/nn00QDFCn4/C2YxwGOJHX8sx5LAUkd8fw3ZBAC" type="audio/wav">
    </audio>
    <audio id="groupCallSound" preload="auto" loop>
        <source src="data:audio/wav;base64,UklGRnoGAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQoGAACBhYqFbF1fdJivrJBhNjVgodDbq2EcBj+a2/LDciUFLIHO8tiJNwgZaLvt559NEAxQp+PwtmMcBjiR1/LMeSwFJHfH8N2QQAoUXrTp66hVFApGn+DyvmwhBSuBzvLZiTYIGWi77+efTRAMUKfj8LZjHAY4kdfyzHksBSR3x/DdkEAKFF606euoVRQKRp/g8r5sIQUrgc7y2Yk2CBlou+/nn00QDFCn4/C2YxwGOJHX8sx5LAUkd8fw3ZBAC" type="audio/wav">
    </audio>
    <audio id="messageSound" preload="auto">
        <source src="data:audio/wav;base64,UklGRnoGAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQoGAACBhYqFbF1fdJivrJBhNjVgodDbq2EcBj+a2/LDciUFLIHO8tiJNwgZaLvt559NEAxQp+PwtmMcBjiR1/LMeSwFJHfH8N2QQAoUXrTp66hVFApGn+DyvmwhBSuBzvLZiTYIGWi77+efTRAMUKfj8LZjHAY4kdfyzHksBSR3x/DdkEAKFF606euoVRQKRp/g8r5sIQUrgc7y2Yk2CBlou+/nn00QDFCn4/C2YxwGOJHX8sx5LAUkd8fw3ZBAC" type="audio/wav">
    </audio>
    <audio id="callEndSound" preload="auto">
        <source src="data:audio/wav;base64,UklGRnoGAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQoGAACBhYqFbF1fdJivrJBhNjVgodDbq2EcBj+a2/LDciUFLIHO8tiJNwgZaLvt559NEAxQp+PwtmMcBjiR1/LMeSwFJHfH8N2QQAoUXrTp66hVFApGn+DyvmwhBSuBzvLZiTYIGWi77+efTRAMUKfj8LZjHAY4kdfyzHksBSR3x/DdkEAKFF606euoVRQKRp/g8r5sIQUrgc7y2Yk2CBlou+/nn00QDFCn4/C2YxwGOJHX8sx5LAUkd8fw3ZBAC" type="audio/wav">
    </audio>
    
    <div class="call-notification" id="callNotification">
        <h3 id="callNotificationName">Incoming Call</h3>
        <p id="callNotificationType">Voice Call</p>
        <div class="call-notification-buttons">
            <button class="call-btn-accept" id="acceptCallBtn">Accept</button>
            <button class="call-btn-decline" id="declineCallBtn">Decline</button>
        </div>
    </div>
    
    <div class="video-call-overlay" id="videoCallOverlay">
        <div class="video-container">
            <video id="remoteVideo" class="remote-video" autoplay playsinline></video>
            <div id="remoteVideoPlaceholder" class="video-placeholder" style="display: none;">Waiting for remote video...</div>
            <video id="localVideo" class="local-video" autoplay playsinline muted></video>
        </div>
        <div class="call-controls">
            <button class="call-btn-control call-btn-mute" id="muteBtn" onclick="toggleMute()">🔇</button>
            <button class="call-btn-control call-btn-switch" id="switchBtn" onclick="switchCamera()">🔄</button>
            <button class="call-btn-control call-btn-camera" id="cameraBtn" onclick="toggleCamera()">📹</button>
            <button class="call-btn-control call-btn-end" onclick="endCall()">📞</button>
        </div>
    </div>
    
    <script>
        let ws = null;
        let currentUserId = null;
        let currentChatUserId = null;
        let currentChatType = null; // 'direct' or 'group'
        let currentGroupId = null;
        let contacts = [];
        let chats = [];
        let encryptionKeys = {}; // {user_id: CryptoKey} for direct chats
        let groupKeys = {}; // {group_id: CryptoKey} for groups
        let localStream = null;
        let remoteStream = null;
        let peerConnection = null;
        let pendingIceCandidates = []; // Store ICE candidates received before peerConnection is ready
        let isMuted = false;
        let isCameraOff = false;
        let currentFacingMode = 'user';
        let typingTimeout = null;
        let currentView = 'chats';
        let groupMembersToAdd = [];
        
        // COMPLETELY FREE STUN and TURN servers - No paid services
        // All servers listed here are 100% free and public
        // STUN: For NAT discovery (finding public IP)
        // TURN: For relay when direct peer-to-peer connection fails
        const STUN_SERVERS = {
            iceServers: [
                // Free STUN servers (Google, public)
                { urls: 'stun:stun.l.google.com:19302' },
                { urls: 'stun:stun1.l.google.com:19302' },
                { urls: 'stun:stun2.l.google.com:19302' },
                { urls: 'stun:stun.stunprotocol.org:3478' },
                
                // Free TURN servers (OpenRelay Project - completely free)
                // These relay traffic when direct connection isn't possible
                {
                    urls: 'turn:openrelay.metered.ca:80',
                    username: 'openrelayproject',
                    credential: 'openrelayproject'
                },
                {
                    urls: 'turn:openrelay.metered.ca:443',
                    username: 'openrelayproject',
                    credential: 'openrelayproject'
                },
                {
                    urls: 'turn:openrelay.metered.ca:443?transport=tcp',
                    username: 'openrelayproject',
                    credential: 'openrelayproject'
                }
            ],
            iceCandidatePoolSize: 10,
            iceTransportPolicy: 'all' // Try both relay and direct connections
        };
        
        // End-to-End Encryption using Web Crypto API
        async function generateKey() {
            return await crypto.subtle.generateKey(
                { name: 'AES-GCM', length: 256 },
                true,
                ['encrypt', 'decrypt']
            );
        }
        
        async function deriveKey(userId1, userId2) {
            // Create a shared key from user IDs (deterministic)
            const ids = [userId1, userId2].sort().join('');
            const encoder = new TextEncoder();
            const data = encoder.encode(ids);
            const hash = await crypto.subtle.digest('SHA-256', data);
            return await crypto.subtle.importKey(
                'raw',
                hash,
                { name: 'AES-GCM' },
                false,
                ['encrypt', 'decrypt']
            );
        }
        
        async function deriveGroupKey(groupId) {
            // Create a key for the group
            const encoder = new TextEncoder();
            const data = encoder.encode('group_' + groupId);
            const hash = await crypto.subtle.digest('SHA-256', data);
            return await crypto.subtle.importKey(
                'raw',
                hash,
                { name: 'AES-GCM' },
                false,
                ['encrypt', 'decrypt']
            );
        }
        
        async function encryptMessage(message, key) {
            const encoder = new TextEncoder();
            const data = encoder.encode(message);
            const iv = crypto.getRandomValues(new Uint8Array(12));
            const encrypted = await crypto.subtle.encrypt(
                { name: 'AES-GCM', iv: iv },
                key,
                data
            );
            // Combine IV and encrypted data
            const combined = new Uint8Array(iv.length + encrypted.byteLength);
            combined.set(iv);
            combined.set(new Uint8Array(encrypted), iv.length);
            // Convert to base64 for transmission
            return btoa(String.fromCharCode(...combined));
        }
        
        async function decryptMessage(encryptedData, key) {
            try {
                const combined = Uint8Array.from(atob(encryptedData), c => c.charCodeAt(0));
                const iv = combined.slice(0, 12);
                const encrypted = combined.slice(12);
                const decrypted = await crypto.subtle.decrypt(
                    { name: 'AES-GCM', iv: iv },
                    key,
                    encrypted
                );
                const decoder = new TextDecoder();
                return decoder.decode(decrypted);
            } catch (error) {
                console.error('Decryption error:', error);
                return '[Encrypted message - decryption failed]';
            }
        }
        
        // Request notification permission on load
        if ('Notification' in window && Notification.permission === 'default') {
            Notification.requestPermission();
        }
        
        // Theme management
        const theme = localStorage.getItem('theme') || 'dark';
        document.documentElement.setAttribute('data-theme', theme);
        
        function toggleTheme() {
            const currentTheme = document.documentElement.getAttribute('data-theme');
            const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
        }
        
        function register() {
            const name = document.getElementById('regName').value.trim();
            const email = document.getElementById('regEmail').value.trim().toLowerCase();
            
            if (!name || !email || !email.includes('@')) {
                alert('Please enter a valid name and email');
                return;
            }
            
            connectWebSocket(name, email);
        }
        
        let reconnectTimeout = null;
        let isReconnecting = false;
        
        function connectWebSocket(name, email) {
            if (ws && ws.readyState === WebSocket.OPEN) {
                return; // Already connected
            }
            
            if (ws && ws.readyState === WebSocket.CONNECTING) {
                return; // Already connecting
            }
            
            try {
                const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
                ws = new WebSocket(`${protocol}//${window.location.host}/ws`);
                
                ws.onopen = () => {
                    console.log('WebSocket connected');
                    isReconnecting = false;
                    if (reconnectTimeout) {
                        clearTimeout(reconnectTimeout);
                        reconnectTimeout = null;
                    }
                    
                    // Small delay to ensure connection is fully ready
                    setTimeout(() => {
                        if (ws && ws.readyState === WebSocket.OPEN) {
                            try {
                                ws.send(JSON.stringify({
                                    type: 'register',
                                    name: name,
                                    email: email
                                }));
                            } catch (error) {
                                console.error('Error sending registration:', error);
                            }
                        }
                    }, 100);
                };
                
                ws.onmessage = (event) => {
                    try {
                        const data = JSON.parse(event.data);
                        handleWebSocketMessage(data);
                    } catch (error) {
                        console.error('Error parsing message:', error);
                    }
                };
                
                ws.onerror = (error) => {
                    console.error('WebSocket error:', error);
                };
                
                ws.onclose = (event) => {
                    console.log('WebSocket closed', event.code, event.reason);
                    ws = null;
                    
                    // Only reconnect if not already reconnecting and not a normal closure
                    if (!isReconnecting && event.code !== 1000) {
                        isReconnecting = true;
                        reconnectTimeout = setTimeout(() => {
                            if (!ws || ws.readyState === WebSocket.CLOSED) {
                                console.log('Attempting to reconnect...');
                                connectWebSocket(name, email);
                            }
                        }, 3000);
                    }
                };
            } catch (error) {
                console.error('Error creating WebSocket:', error);
                isReconnecting = true;
                reconnectTimeout = setTimeout(() => {
                    connectWebSocket(name, email);
                }, 3000);
            }
        }
        
        function safeSend(data) {
            if (ws && ws.readyState === WebSocket.OPEN) {
                try {
                    ws.send(JSON.stringify(data));
                    return true;
                } catch (error) {
                    console.error('Error sending message:', error);
                    return false;
                }
            } else {
                console.warn('WebSocket not ready, message not sent:', data);
                return false;
            }
        }
        
        function switchView(view) {
            currentView = view;
            document.getElementById('chatsViewBtn').classList.toggle('active', view === 'chats');
            document.getElementById('contactsViewBtn').classList.toggle('active', view === 'contacts');
            if (view === 'chats') {
                updateChatList();
            } else {
                updateContactsList();
            }
        }
        
        function showGroupModal() {
            document.getElementById('groupModal').classList.add('active');
            groupMembersToAdd = [];
            document.getElementById('groupMembersList').innerHTML = '';
        }
        
        function closeGroupModal() {
            document.getElementById('groupModal').classList.remove('active');
            document.getElementById('groupNameInput').value = '';
            document.getElementById('addMemberInput').value = '';
        }
        
        function addGroupMember() {
            const email = document.getElementById('addMemberInput').value.trim().toLowerCase();
            if (email && !groupMembersToAdd.includes(email)) {
                groupMembersToAdd.push(email);
                const memberDiv = document.createElement('div');
                memberDiv.style.cssText = 'padding: 8px; background: var(--bg-tertiary); border-radius: 6px; margin-bottom: 8px; display: flex; justify-content: space-between;';
                memberDiv.innerHTML = `
                    <span>${escapeHtml(email)}</span>
                    <button onclick="removeGroupMember('${email}')" style="background: #e53e3e; padding: 4px 8px; border: none; border-radius: 4px; color: white; cursor: pointer;">Remove</button>
                `;
                document.getElementById('groupMembersList').appendChild(memberDiv);
                document.getElementById('addMemberInput').value = '';
            }
        }
        
        function removeGroupMember(email) {
            groupMembersToAdd = groupMembersToAdd.filter(e => e !== email);
            updateGroupMembersList();
        }
        
        function updateGroupMembersList() {
            const list = document.getElementById('groupMembersList');
            list.innerHTML = '';
            groupMembersToAdd.forEach(email => {
                const memberDiv = document.createElement('div');
                memberDiv.style.cssText = 'padding: 8px; background: var(--bg-tertiary); border-radius: 6px; margin-bottom: 8px; display: flex; justify-content: space-between;';
                memberDiv.innerHTML = `
                    <span>${escapeHtml(email)}</span>
                    <button onclick="removeGroupMember('${email}')" style="background: #e53e3e; padding: 4px 8px; border: none; border-radius: 4px; color: white; cursor: pointer;">Remove</button>
                `;
                list.appendChild(memberDiv);
            });
        }
        
        async function createGroup() {
            const name = document.getElementById('groupNameInput').value.trim();
            if (!name) {
                alert('Please enter a group name');
                return;
            }
            
            safeSend({
                type: 'create_group',
                name: name
            });
            
            // Add members after group is created
            if (groupMembersToAdd.length > 0) {
                // We'll handle this after group creation response
            }
            
            closeGroupModal();
        }
        
        function handleWebSocketMessage(data) {
            switch(data.type) {
                case 'registered':
                    currentUserId = data.user_id;
                    document.getElementById('registrationModal').style.display = 'none';
                    document.getElementById('app').style.display = 'flex';
                    contacts = data.contacts || [];
                    chats = data.chats || [];
                    updateChatList();
                    updateContactsList();
                    updateUserCount();
                    break;
                
                case 'chat_list':
                    chats = data.chats || [];
                    if (currentView === 'chats') {
                        updateChatList();
                    }
                    break;
                
                case 'group_created':
                    alert('Group created successfully!');
                    // Add members
                    if (groupMembersToAdd.length > 0) {
                        groupMembersToAdd.forEach(email => {
                            safeSend({
                                type: 'add_group_member',
                                group_id: data.group.id,
                                group_name: data.group.name,
                                email: email
                            });
                        });
                    }
                    break;
                
                case 'added_to_group':
                    alert(`You've been added to group: ${data.group_name}`);
                    // Refresh chat list
                    safeSend({ type: 'get_chat_list' });
                    break;
                
                case 'user_online':
                    if (!contacts.find(c => c.id === data.user_id)) {
                        contacts.push({id: data.user_id, name: data.name, email: data.email});
                    }
                    updateContactsList();
                    updateUserCount();
                    break;
                
                case 'user_offline':
                    contacts = contacts.filter(c => c.id !== data.user_id);
                    updateContactsList();
                    updateUserCount();
                    break;
                
                case 'online_users':
                    data.users.forEach(user => {
                        if (!contacts.find(c => c.id === user.id)) {
                            contacts.push(user);
                        }
                    });
                    updateContactsList();
                    updateUserCount();
                    break;
                
                case 'contacts':
                    contacts = data.contacts;
                    updateContactsList();
                    break;
                
                case 'message':
                    if (data.sender_id === currentChatUserId && currentChatType === 'direct') {
                        decryptAndDisplayMessage(data, false);
                        // Play notification sound if not in focus or different chat
                        if (document.hidden || currentChatUserId !== data.sender_id) {
                            playMessageSound();
                        }
                    } else if (data.sender_id !== currentUserId) {
                        // Message from someone else - play sound
                        playMessageSound();
                    }
                    break;
                
                case 'group_message':
                    if (data.group_id === currentGroupId && currentChatType === 'group') {
                        decryptAndDisplayGroupMessage(data, false);
                    } else {
                        // Group message from different group - play sound
                        playMessageSound();
                    }
                    break;
                
                case 'message_sent':
                    // Message sent confirmation
                    break;
                
                case 'messages':
                    displayMessages(data.messages, data.user_id, data.group_id);
                    break;
                
                case 'typing':
                    if (data.sender_id === currentChatUserId) {
                        showTypingIndicator(data.typing);
                    }
                    break;
                
                case 'incoming_call':
                    // Show call notification even if not in chat with caller
                    currentCallId = data.call_id;
                    handleIncomingCall(data);
                    break;
                
                case 'call_history':
                    displayCallHistory(data.calls);
                    break;
                
                case 'call_answer':
                    handleCallAnswer(data.answer);
                    break;
                
                case 'ice_candidate':
                    handleIceCandidate(data.candidate);
                    break;
                
                case 'call_end':
                    stopRingtone();
                    endCall();
                    break;
                
                case 'call_declined':
                    stopRingtone();
                    alert('Call was declined');
                    endCall();
                    break;
            }
        }
        
        function updateChatList() {
            const list = document.getElementById('contactsList');
            list.innerHTML = '';
            
            chats.forEach(chat => {
                const item = document.createElement('div');
                item.className = 'chat-item';
                const isActive = (chat.type === 'direct' && chat.id === currentChatUserId && currentChatType === 'direct') ||
                                 (chat.type === 'group' && chat.id === currentGroupId && currentChatType === 'group');
                if (isActive) {
                    item.classList.add('active');
                }
                
                const time = chat.last_message_time ? 
                    new Date(chat.last_message_time).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'}) : '';
                
                if (chat.type === 'group') {
                    item.innerHTML = `
                        <div class="chat-info">
                            <div class="chat-name">👥 ${escapeHtml(chat.name)}</div>
                            <div class="chat-preview">Group chat</div>
                        </div>
                    `;
                    item.onclick = () => selectGroup(chat.id, chat.name);
                } else {
                    item.innerHTML = `
                        <div class="chat-info">
                            <div class="chat-name">${escapeHtml(chat.name)}</div>
                            <div class="chat-preview">${escapeHtml(chat.email)} ${time ? '• ' + time : ''}</div>
                        </div>
                        ${chat.type === 'direct' ? `<button class="call-btn" onclick="event.stopPropagation(); startCall('${chat.id}')">CALL</button>` : ''}
                    `;
                    item.onclick = () => selectContact(chat.id);
                }
                list.appendChild(item);
            });
        }
        
        function updateContactsList() {
            const list = document.getElementById('contactsList');
            list.innerHTML = '';
            
            contacts.forEach(contact => {
                const item = document.createElement('div');
                item.className = 'contact-item';
                if (contact.id === currentChatUserId && currentChatType === 'direct') {
                    item.classList.add('active');
                }
                item.innerHTML = `
                    <div class="contact-info">
                        <div class="contact-name">${escapeHtml(contact.name)}</div>
                        <div class="contact-email">${escapeHtml(contact.email)}</div>
                    </div>
                    <button class="call-btn" onclick="event.stopPropagation(); startCall('${contact.id}')">CALL</button>
                `;
                item.onclick = () => selectContact(contact.id);
                list.appendChild(item);
            });
        }
        
        function updateUserCount() {
            const onlineCount = contacts.length + 1; // +1 for current user
            document.getElementById('userCount').textContent = `Users: ${onlineCount}`;
        }
        
        async function selectContact(userId) {
            currentChatUserId = userId;
            currentChatType = 'direct';
            currentGroupId = null;
            const contact = contacts.find(c => c.id === userId) || chats.find(c => c.id === userId && c.type === 'direct');
            
            if (!contact) return;
            
            document.getElementById('chatHeader').innerHTML = `
                <div class="chat-header-info">
                    <h2>${escapeHtml(contact.name)}</h2>
                    <p>${escapeHtml(contact.email)}</p>
                </div>
                <button class="call-btn" onclick="startCall('${userId}')">CALL</button>
            `;
            
            document.getElementById('inputArea').style.display = 'flex';
            document.getElementById('messagesContainer').innerHTML = '';
            
            // Derive encryption key for this conversation
            encryptionKeys[userId] = await deriveKey(currentUserId, userId);
            
            updateChatList();
            updateContactsList();
            
            // Load messages
            safeSend({
                type: 'get_messages',
                user_id: userId
            });
        }
        
        async function selectGroup(groupId, groupName) {
            currentGroupId = groupId;
            currentChatType = 'group';
            currentChatUserId = null;
            
            document.getElementById('chatHeader').innerHTML = `
                <div class="chat-header-info">
                    <h2>👥 ${escapeHtml(groupName)}</h2>
                    <p>Group chat</p>
                </div>
            `;
            
            document.getElementById('inputArea').style.display = 'flex';
            document.getElementById('messagesContainer').innerHTML = '';
            
            // Derive encryption key for this group
            if (!groupKeys[groupId]) {
                groupKeys[groupId] = await deriveGroupKey(groupId);
            }
            
            updateChatList();
            
            // Load messages
            safeSend({
                type: 'get_messages',
                group_id: groupId
            });
        }
        
        async function displayMessages(messages, otherUserId, groupId) {
            const container = document.getElementById('messagesContainer');
            container.innerHTML = '';
            
            const key = groupId ? groupKeys[groupId] : encryptionKeys[otherUserId];
            
            for (const msg of messages) {
                const isSent = msg.sender_id === currentUserId;
                let decryptedMessage = msg.message;
                
                // Decrypt if we have the key
                if (key) {
                    try {
                        decryptedMessage = await decryptMessage(msg.message, key);
                    } catch (e) {
                        console.error('Decryption error:', e);
                    }
                }
                
                if (groupId) {
                    // Group message
                    const senderName = isSent ? 'You' : (msg.sender_name || 'Unknown');
                    addMessage(senderName + ': ' + decryptedMessage, isSent, msg.timestamp);
                } else {
                    // Direct message
                    const senderName = isSent ? 'You' : (contacts.find(c => c.id === msg.sender_id)?.name || 'Unknown');
                    addMessage(senderName + ': ' + decryptedMessage, isSent, msg.timestamp);
                }
            }
            
            container.scrollTop = container.scrollHeight;
        }
        
        async function decryptAndDisplayMessage(data, isSent) {
            const key = encryptionKeys[data.sender_id];
            let decryptedMessage = data.message;
            if (key) {
                try {
                    decryptedMessage = await decryptMessage(data.message, key);
                } catch (e) {
                    console.error('Decryption error:', e);
                }
            }
            addMessage(data.sender_name + ': ' + decryptedMessage, isSent, data.timestamp);
        }
        
        async function decryptAndDisplayGroupMessage(data, isSent) {
            const key = groupKeys[data.group_id];
            let decryptedMessage = data.message;
            if (key) {
                try {
                    decryptedMessage = await decryptMessage(data.message, key);
                } catch (e) {
                    console.error('Decryption error:', e);
                }
            }
            addMessage(data.sender_name + ': ' + decryptedMessage, isSent, data.timestamp);
        }
        
        function addMessage(text, isSent, timestamp) {
            const container = document.getElementById('messagesContainer');
            const message = document.createElement('div');
            message.className = `message ${isSent ? 'sent' : 'received'}`;
            
            const time = timestamp ? new Date(timestamp).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'}) : new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
            
            message.innerHTML = `
                <div class="message-sender">${escapeHtml(text.split(':')[0])}</div>
                <div class="message-text">${escapeHtml(text.split(':').slice(1).join(':').trim())}</div>
                <div class="message-time">
                    <span class="encrypted-badge">🔒</span>
                    ${time}
                </div>
            `;
            
            container.appendChild(message);
            container.scrollTop = container.scrollHeight;
        }
        
        async function sendMessage() {
            const input = document.getElementById('messageInput');
            const text = input.value.trim();
            
            if (!text) return;
            
            if (currentChatType === 'group' && currentGroupId) {
                // Group message
                const key = groupKeys[currentGroupId];
                if (!key) {
                    groupKeys[currentGroupId] = await deriveGroupKey(currentGroupId);
                }
                const encrypted = await encryptMessage(text, groupKeys[currentGroupId]);
                
                safeSend({
                    type: 'group_message',
                    group_id: currentGroupId,
                    message: encrypted
                });
                
                addMessage('You: ' + text, true);
                input.value = '';
                clearTyping();
            } else if (currentChatUserId) {
                // Direct message
                const key = encryptionKeys[currentChatUserId];
                if (!key) {
                    encryptionKeys[currentChatUserId] = await deriveKey(currentUserId, currentChatUserId);
                }
                const encrypted = await encryptMessage(text, encryptionKeys[currentChatUserId]);
                
                safeSend({
                    type: 'message',
                    receiver_id: currentChatUserId,
                    message: encrypted
                });
                
                addMessage('You: ' + text, true);
                input.value = '';
                clearTyping();
            }
        }
        
        function handleKeyPress(event) {
            if (event.key === 'Enter') {
                sendMessage();
            }
        }
        
        let typingDebounce = null;
        
        function handleTyping() {
            if (currentChatType === 'group' && currentGroupId) {
                // Typing indicators not implemented for groups yet
                return;
            }
            if (!currentChatUserId) return;
            
            // Clear existing timeout
            if (typingDebounce) {
                clearTimeout(typingDebounce);
            }
            
            // Send typing true immediately
            safeSend({
                type: 'typing',
                receiver_id: currentChatUserId,
                typing: true
            });
            
            // Auto-hide typing indicator after 3 seconds of no typing
            typingDebounce = setTimeout(() => {
                safeSend({
                    type: 'typing',
                    receiver_id: currentChatUserId,
                    typing: false
                });
                typingDebounce = null;
            }, 3000);
        }
        
        function clearTyping() {
            if (typingDebounce) {
                clearTimeout(typingDebounce);
                typingDebounce = null;
            }
            // Send typing false when message is sent
            if (currentChatUserId && currentChatType !== 'group') {
                safeSend({
                    type: 'typing',
                    receiver_id: currentChatUserId,
                    typing: false
                });
            }
        }
        
        let typingIndicatorTimeout = null;
        
        function showTypingIndicator(show) {
            const indicator = document.getElementById('typingIndicator');
            
            // Clear existing timeout
            if (typingIndicatorTimeout) {
                clearTimeout(typingIndicatorTimeout);
                typingIndicatorTimeout = null;
            }
            
            if (show) {
                indicator.classList.add('active');
                // Auto-hide after 5 seconds if no update
                typingIndicatorTimeout = setTimeout(() => {
                    indicator.classList.remove('active');
                }, 5000);
            } else {
                indicator.classList.remove('active');
            }
        }
        
        async function startCall(userId) {
            if (!userId) return;
            
            try {
                localStream = await navigator.mediaDevices.getUserMedia({
                    video: { facingMode: currentFacingMode },
                    audio: true
                });
                
                document.getElementById('localVideo').srcObject = localStream;
                
                peerConnection = new RTCPeerConnection(STUN_SERVERS);
                
                localStream.getTracks().forEach(track => {
                    peerConnection.addTrack(track, localStream);
                    console.log('Added local track:', track.kind, track.id);
                });
                
                peerConnection.ontrack = (event) => {
                    console.log('Received remote track:', event.track.kind, event.track.id);
                    remoteStream = event.streams[0];
                    const remoteVideo = document.getElementById('remoteVideo');
                    const placeholder = document.getElementById('remoteVideoPlaceholder');
                    
                    remoteVideo.srcObject = remoteStream;
                    placeholder.style.display = 'none';
                    
                    remoteVideo.onloadedmetadata = () => {
                        remoteVideo.play().catch(e => console.error('Error playing remote video:', e));
                    };
                    
                    remoteVideo.onplay = () => {
                        console.log('Remote video is playing');
                        placeholder.style.display = 'none';
                    };
                };
                
                peerConnection.onconnectionstatechange = () => {
                    console.log('Connection state:', peerConnection.connectionState);
                };
                
                peerConnection.oniceconnectionstatechange = () => {
                    console.log('ICE connection state:', peerConnection.iceConnectionState);
                };
                
                peerConnection.onicecandidate = (event) => {
                    if (event.candidate) {
                        console.log('Sending ICE candidate:', event.candidate.candidate);
                        safeSend({
                            type: 'ice_candidate',
                            receiver_id: userId,
                            candidate: event.candidate
                        });
                    } else {
                        console.log('ICE candidate gathering complete');
                    }
                };
                
                const offer = await peerConnection.createOffer();
                await peerConnection.setLocalDescription(offer);
                
                // Wait a bit for ICE candidates to be gathered
                await new Promise(resolve => setTimeout(resolve, 500));
                
                safeSend({
                    type: 'call_offer',
                    receiver_id: userId,
                    offer: offer
                });
                
                document.getElementById('videoCallOverlay').classList.add('active');
                
                // Store current call info
                currentCallId = null; // Will be set by server response
                
            } catch (error) {
                console.error('Error starting call:', error);
                alert('Failed to start call. Please check camera/microphone permissions.');
            }
        }
        
        async function handleIncomingCall(data) {
            incomingCallData = data;
            
            // Stop any existing ringtone
            stopRingtone();
            
            // Determine if it's a group call (check if group_id exists)
            const isGroupCall = data.group_id !== undefined && data.group_id !== null;
            
            // Play appropriate ringtone
            if (isGroupCall) {
                playGroupCallRingtone();
            } else {
                playIncomingCallRingtone();
            }
            
            // Show browser notification if available
            if ('Notification' in window && Notification.permission === 'granted') {
                new Notification(`${data.caller_name} is calling`, {
                    body: isGroupCall ? 'Group Call' : 'Voice Call',
                    icon: '🔔'
                });
            }
            
            // Show custom call notification UI
            const notification = document.getElementById('callNotification');
            const nameEl = document.getElementById('callNotificationName');
            const typeEl = document.getElementById('callNotificationType');
            
            nameEl.textContent = `${data.caller_name} is calling`;
            typeEl.textContent = isGroupCall ? 'Group Call' : 'Voice Call';
            notification.classList.add('active');
            
            // Setup accept/decline buttons
            document.getElementById('acceptCallBtn').onclick = () => acceptIncomingCall();
            document.getElementById('declineCallBtn').onclick = () => declineIncomingCall();
        }
        
        async function acceptIncomingCall() {
            if (!incomingCallData) return;
            
            stopRingtone();
            document.getElementById('callNotification').classList.remove('active');
            
            const data = incomingCallData;
            incomingCallData = null;
            
            try {
                localStream = await navigator.mediaDevices.getUserMedia({
                    video: { facingMode: currentFacingMode },
                    audio: true
                });
                
                document.getElementById('localVideo').srcObject = localStream;
                
                peerConnection = new RTCPeerConnection(STUN_SERVERS);
                
                localStream.getTracks().forEach(track => {
                    peerConnection.addTrack(track, localStream);
                    console.log('Added local track:', track.kind, track.id);
                });
                
                peerConnection.ontrack = (event) => {
                    console.log('Received remote track:', event.track.kind, event.track.id);
                    remoteStream = event.streams[0];
                    const remoteVideo = document.getElementById('remoteVideo');
                    const placeholder = document.getElementById('remoteVideoPlaceholder');
                    
                    remoteVideo.srcObject = remoteStream;
                    placeholder.style.display = 'none';
                    
                    remoteVideo.onloadedmetadata = () => {
                        remoteVideo.play().catch(e => console.error('Error playing remote video:', e));
                    };
                    
                    remoteVideo.onplay = () => {
                        console.log('Remote video is playing');
                        placeholder.style.display = 'none';
                    };
                };
                
                peerConnection.onconnectionstatechange = () => {
                    console.log('Connection state:', peerConnection.connectionState);
                    if (peerConnection.connectionState === 'failed') {
                        console.error('Connection failed! Attempting to restart ICE...');
                        peerConnection.restartIce();
                    } else if (peerConnection.connectionState === 'disconnected') {
                        console.warn('Connection disconnected, may reconnect...');
                    } else if (peerConnection.connectionState === 'connected') {
                        console.log('✅ Connection established successfully!');
                    }
                };
                
                peerConnection.oniceconnectionstatechange = () => {
                    console.log('ICE connection state:', peerConnection.iceConnectionState);
                    if (peerConnection.iceConnectionState === 'failed') {
                        console.error('ICE connection failed! Restarting ICE...');
                        peerConnection.restartIce();
                    } else if (peerConnection.iceConnectionState === 'connected' || 
                               peerConnection.iceConnectionState === 'completed') {
                        console.log('✅ ICE connection established!');
                    }
                };
                
                peerConnection.onicegatheringstatechange = () => {
                    console.log('ICE gathering state:', peerConnection.iceGatheringState);
                };
                
                peerConnection.onicecandidate = (event) => {
                    if (event.candidate) {
                        console.log('Sending ICE candidate:', event.candidate.candidate);
                        safeSend({
                            type: 'ice_candidate',
                            receiver_id: data.caller_id,
                            candidate: event.candidate
                        });
                    } else {
                        console.log('ICE candidate gathering complete');
                    }
                };
                
                peerConnection.onconnectionstatechange = () => {
                    console.log('Connection state:', peerConnection.connectionState);
                    if (peerConnection.connectionState === 'failed') {
                        console.error('Connection failed! Attempting to restart ICE...');
                        peerConnection.restartIce();
                    } else if (peerConnection.connectionState === 'disconnected') {
                        console.warn('Connection disconnected, may reconnect...');
                    } else if (peerConnection.connectionState === 'connected') {
                        console.log('✅ Connection established successfully!');
                    }
                };
                
                peerConnection.oniceconnectionstatechange = () => {
                    console.log('ICE connection state:', peerConnection.iceConnectionState);
                    if (peerConnection.iceConnectionState === 'failed') {
                        console.error('ICE connection failed! Restarting ICE...');
                        peerConnection.restartIce();
                    } else if (peerConnection.iceConnectionState === 'connected' || 
                               peerConnection.iceConnectionState === 'completed') {
                        console.log('✅ ICE connection established!');
                    }
                };
                
                peerConnection.onicegatheringstatechange = () => {
                    console.log('ICE gathering state:', peerConnection.iceGatheringState);
                };
                
                await peerConnection.setRemoteDescription(new RTCSessionDescription(data.offer));
                // Add any pending ICE candidates now that remote description is set
                await addPendingIceCandidates();
                
                const answer = await peerConnection.createAnswer();
                await peerConnection.setLocalDescription(answer);
                
                safeSend({
                    type: 'call_answer',
                    call_id: data.call_id,
                    answer: answer
                });
                
                document.getElementById('videoCallOverlay').classList.add('active');
                
            } catch (error) {
                console.error('Error accepting call:', error);
                alert('Failed to accept call. Please check camera/microphone permissions.');
                stopRingtone();
            }
        }
        
        function declineIncomingCall() {
            stopRingtone();
            document.getElementById('callNotification').classList.remove('active');
            
            if (incomingCallData) {
                // Send decline message to caller
                safeSend({
                    type: 'call_declined',
                    call_id: incomingCallData.call_id,
                    caller_id: incomingCallData.caller_id
                });
                incomingCallData = null;
            }
        }
        
        async function handleCallAnswer(answer) {
            if (peerConnection) {
                try {
                    await peerConnection.setRemoteDescription(new RTCSessionDescription(answer));
                    console.log('Set remote description from answer');
                    // Add any pending ICE candidates now that remote description is set
                    await addPendingIceCandidates();
                } catch (error) {
                    console.error('Error setting remote description:', error);
                }
            }
        }
        
        async function handleIceCandidate(candidate) {
            if (peerConnection && peerConnection.remoteDescription) {
                try {
                    await peerConnection.addIceCandidate(new RTCIceCandidate(candidate));
                    console.log('Added ICE candidate:', candidate.candidate);
                } catch (error) {
                    console.error('Error adding ICE candidate:', error);
                    // Don't fail completely, some candidates might be invalid
                }
            } else {
                // Store candidate to add later when peerConnection is ready
                console.log('Storing ICE candidate for later (peerConnection not ready):', candidate.candidate);
                pendingIceCandidates.push(candidate);
            }
        }
        
        async function addPendingIceCandidates() {
            if (peerConnection && peerConnection.remoteDescription && pendingIceCandidates.length > 0) {
                console.log(`Adding ${pendingIceCandidates.length} pending ICE candidates`);
                for (const candidate of pendingIceCandidates) {
                    try {
                        await peerConnection.addIceCandidate(new RTCIceCandidate(candidate));
                        console.log('Added pending ICE candidate:', candidate.candidate);
                    } catch (error) {
                        console.error('Error adding pending ICE candidate:', error);
                    }
                }
                pendingIceCandidates = [];
            }
        }
        
        let currentCallId = null;
        let incomingCallData = null;
        let ringtoneInterval = null;
        
        // Audio elements
        const incomingCallAudio = document.getElementById('incomingCallSound');
        const groupCallAudio = document.getElementById('groupCallSound');
        const messageAudio = document.getElementById('messageSound');
        const callEndAudio = document.getElementById('callEndSound');
        
        // Generate simple beep sounds using Web Audio API
        function generateBeep(frequency, duration, type = 'sine') {
            const audioContext = new (window.AudioContext || window.webkitAudioContext)();
            const oscillator = audioContext.createOscillator();
            const gainNode = audioContext.createGain();
            
            oscillator.connect(gainNode);
            gainNode.connect(audioContext.destination);
            
            oscillator.frequency.value = frequency;
            oscillator.type = type;
            
            gainNode.gain.setValueAtTime(0.3, audioContext.currentTime);
            gainNode.gain.exponentialRampToValueAtTime(0.01, audioContext.currentTime + duration);
            
            oscillator.start(audioContext.currentTime);
            oscillator.stop(audioContext.currentTime + duration);
        }
        
        // Play ringtone for individual call
        function playIncomingCallRingtone() {
            if (ringtoneInterval) return; // Already playing
            
            ringtoneInterval = setInterval(() => {
                generateBeep(800, 0.3, 'sine');
                setTimeout(() => generateBeep(1000, 0.3, 'sine'), 400);
            }, 2000);
        }
        
        // Play ringtone for group call
        function playGroupCallRingtone() {
            if (ringtoneInterval) return;
            
            ringtoneInterval = setInterval(() => {
                generateBeep(600, 0.2, 'sine');
                setTimeout(() => generateBeep(800, 0.2, 'sine'), 250);
                setTimeout(() => generateBeep(1000, 0.2, 'sine'), 500);
            }, 2500);
        }
        
        // Stop ringtone
        function stopRingtone() {
            if (ringtoneInterval) {
                clearInterval(ringtoneInterval);
                ringtoneInterval = null;
            }
            if (incomingCallAudio) incomingCallAudio.pause();
            if (groupCallAudio) groupCallAudio.pause();
            if (incomingCallAudio) incomingCallAudio.currentTime = 0;
            if (groupCallAudio) groupCallAudio.currentTime = 0;
        }
        
        // Play message notification sound
        function playMessageSound() {
            generateBeep(400, 0.1, 'sine');
            setTimeout(() => generateBeep(600, 0.1, 'sine'), 150);
        }
        
        // Play call end sound
        function playCallEndSound() {
            generateBeep(300, 0.2, 'sine');
        }
        
        function endCall() {
            stopRingtone();
            playCallEndSound();
            
            if (localStream) {
                localStream.getTracks().forEach(track => track.stop());
                localStream = null;
            }
            
            if (peerConnection) {
                peerConnection.close();
                peerConnection = null;
            }
            
            // Clear pending ICE candidates
            pendingIceCandidates = [];
            
            document.getElementById('localVideo').srcObject = null;
            document.getElementById('remoteVideo').srcObject = null;
            document.getElementById('videoCallOverlay').classList.remove('active');
            document.getElementById('callNotification').classList.remove('active');
            
            if (currentChatUserId) {
                safeSend({
                    type: 'call_end',
                    receiver_id: currentChatUserId,
                    call_id: currentCallId
                });
            }
            currentCallId = null;
            incomingCallData = null;
        }
        
        function displayCallHistory(calls) {
            // This can be called to show call history in UI
            console.log('Call history:', calls);
            // You can add UI to display this later
        }
        
        function requestCallHistory() {
            safeSend({ type: 'get_call_history' });
        }
        
        function toggleMute() {
            if (localStream) {
                const audioTracks = localStream.getAudioTracks();
                audioTracks.forEach(track => {
                    track.enabled = isMuted;
                });
                isMuted = !isMuted;
                document.getElementById('muteBtn').textContent = isMuted ? '🔇' : '🔊';
            }
        }
        
        function toggleCamera() {
            if (localStream) {
                const videoTracks = localStream.getVideoTracks();
                videoTracks.forEach(track => {
                    track.enabled = isCameraOff;
                });
                isCameraOff = !isCameraOff;
                document.getElementById('cameraBtn').textContent = isCameraOff ? '📹' : '📵';
            }
        }
        
        async function switchCamera() {
            if (localStream) {
                currentFacingMode = currentFacingMode === 'user' ? 'environment' : 'user';
                const videoTrack = localStream.getVideoTracks()[0];
                if (videoTrack) {
                    videoTrack.stop();
                    const newStream = await navigator.mediaDevices.getUserMedia({
                        video: { facingMode: currentFacingMode },
                        audio: true
                    });
                    const newVideoTrack = newStream.getVideoTracks()[0];
                    localStream.removeTrack(videoTrack);
                    localStream.addTrack(newVideoTrack);
                    document.getElementById('localVideo').srcObject = localStream;
                }
            }
        }
        
        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
    </script>
</body>
</html>
"""
if __name__ == "__main__":
    import socket
    import urllib.request
    
    # Get local network IP
    local_ip = "localhost"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except:
        pass
    
    # Try to get public IP from external service
    public_ip = local_ip
    try:
        with urllib.request.urlopen('https://api.ipify.org', timeout=3) as response:
            public_ip = response.read().decode('utf-8').strip()
    except:
        try:
            with urllib.request.urlopen('https://ifconfig.me', timeout=3) as response:
                public_ip = response.read().decode('utf-8').strip()
        except:
            pass
    
    # SAFARI + ANDROID FRIENDLY PORTS
    SAFARI_PORTS = [80, 8080, 3000, 8000]  # Safari approved ports
    WAN_PORT = 8080  # DEFAULT SAFARI-FRIENDLY PORT
    
    print("\n" + "=" * 70)
    print(" " * 15 + "WAN WhatsApp Pro - Safari/Android Compatible!")
    print("=" * 70)
    print(f"\n✓ Server running on SAFARI-FRIENDLY port: {WAN_PORT}")
    print(f"✓ Database: {DB_NAME}")
    print(f"\n📍 YOUR ACCESS (Creator):")
    print(f"   → http://localhost:{WAN_PORT}")
    print(f"   → http://{local_ip}:{WAN_PORT}")
    print(f"\n🌐 WORLDWIDE ACCESS (All Phones):")
    print(f"   → http://{public_ip}:{WAN_PORT}")
    print(f"\n📱 iPhone Safari/Chrome/Android - ALL WORK:")
    print(f"   → http://{public_ip}:{WAN_PORT}")
    print(f"\n🔧 ROUTER PORT FORWARDING:")
    print(f"   External {WAN_PORT} → Internal {local_ip}:{WAN_PORT} (TCP)")
    print(f"\n✅ FIREWALL RULE (Run once):")
    print(f"   netsh advfirewall firewall add rule name=\"WANWhatsApp\" dir=in action=allow protocol=TCP localport={WAN_PORT}")
    print(f"\n🚀 MOBILE DATA TEST:")
    print(f"   iPhone: WiFi OFF → http://{public_ip}:{WAN_PORT}")
    print("=" * 70 + "\n")
    
    uvicorn.run(app, host="0.0.0.0", port=WAN_PORT)
