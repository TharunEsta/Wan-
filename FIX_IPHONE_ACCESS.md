# Fix iPhone Access to WAN WhatsApp Pro

## Issue
iPhone Safari shows "not connected to the internet" when trying to access the server.

## Solution

### Step 1: Use the Correct IP Address
Your server IP is: **172.17.102.71** (NOT 192.168.1.100)

On your iPhone Safari, use:
```
http://172.17.102.71:5003
```

### Step 2: Windows Firewall Rule (Already Created)
A firewall rule has been created to allow port 5003. If it still doesn't work, run:
```powershell
netsh advfirewall firewall add rule name="WAN WhatsApp Pro Port 5003" dir=in action=allow protocol=TCP localport=5003
```

### Step 3: Verify Server is Running
Make sure the server is running with:
```powershell
uvicorn server_wan:app --host 0.0.0.0 --port 5003
```

### Step 4: Check Network Connection
1. Make sure iPhone and PC are on the **same Wi-Fi network**
2. Try pinging from iPhone (if possible) or test with another device first

### Step 5: Test from iPhone
1. Open Safari on iPhone
2. Go to: `http://172.17.102.71:5003`
3. If it still doesn't work, try: `http://172.17.102.71:5003/` (with trailing slash)

### Alternative: Find Your IP Again
If the IP changes, run this on your PC:
```powershell
ipconfig | findstr /i "IPv4"
```

## Troubleshooting

### If still not working:
1. **Check Windows Firewall**: 
   - Go to Windows Defender Firewall
   - Check if port 5003 is allowed

2. **Check Router Settings**:
   - Some routers block device-to-device communication
   - Check if "AP Isolation" is enabled (disable it)

3. **Try Different Browser on iPhone**:
   - Try Chrome on iPhone instead of Safari

4. **Check Server Logs**:
   - Look at the terminal where uvicorn is running
   - See if connection attempts are being logged

5. **Test from Another Device**:
   - Try accessing from another computer/tablet on the same network
   - This will confirm if it's an iPhone-specific issue

## Quick Test Command
From another device on the same network, try:
```bash
curl http://172.17.102.71:5003
```
Or open in browser: `http://172.17.102.71:5003`
