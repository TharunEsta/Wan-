# WAN WhatsApp Pro

Complete single-file FastAPI WebSocket application for worldwide internet video calls.

## Features

- ✅ WebRTC peer-to-peer video calls with STUN servers (Google STUN)
- ✅ End-to-end encrypted text chat
- ✅ WhatsApp-style UI with green/gray message bubbles
- ✅ Contact list with CALL buttons
- ✅ Mobile-optimized responsive design
- ✅ Dark/light mode toggle
- ✅ Real-time user count and online status
- ✅ Typing indicators
- ✅ Name + Email registration (required on first visit)
- ✅ Independent SQLite database (`wan_whatsapp.db`)
- ✅ Runs on port 5003 (completely separate from LAN WhatsApp)

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

## Running the Server

```bash
uvicorn server_wan:app --host 0.0.0.0 --port 5003
```

Or run directly:
```bash
python server_wan.py
```

## Port Forwarding

For worldwide access, forward these ports on your router:

- **TCP 5003** - WebSocket signaling server
- **UDP 5004** - WebRTC media streams (if needed, though WebRTC uses dynamic ports)

## Database

The application uses SQLite database `wan_whatsapp.db` with three tables:
- `users` - User registration (name, email)
- `messages` - Chat messages
- `calls` - Call history

## Usage

1. Open browser to `http://YOUR_PUBLIC_IP:5003`
2. Enter your **Name** and **Email** on first visit
3. Select a contact from the sidebar
4. Click **CALL** button to start video call
5. Chat with encrypted messages
6. Toggle dark/light mode with 🌓 button

## WebRTC Configuration

- STUN servers: `stun.l.google.com:19302` and `stun1.l.google.com:19302`
- Automatic NAT traversal for cross-network calls
- Direct peer-to-peer video/audio streams

## Mobile Support

- Optimized for iPhone Safari and Android Chrome
- Responsive design adapts to screen size
- Camera/microphone permissions required

## Console Output

On startup, the server displays:
```
============================================================
WAN WhatsApp Pro Ready!
Port: 5003
Database: wan_whatsapp.db
Public IP: YOUR_IP
Ready! Open http://YOUR_IP:5003 on any device worldwide
============================================================
```

## Notes

- Completely independent from LAN WhatsApp Lite (port 5002)
- No external commands required - everything browser-based
- All users worldwide share the same contact list
- Messages are stored in database for history
- Video calls are peer-to-peer (no server relay)
