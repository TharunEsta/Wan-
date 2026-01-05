# Install ngrok on Windows

## Method 1: Direct Download (Easiest)

1. **Download ngrok:**
   - Go to: https://ngrok.com/download
   - Click "Download for Windows"
   - Or direct link: https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip

2. **Extract the ZIP file:**
   - Extract `ngrok.exe` to: `C:\Users\APPLE\Downloads\Wan whatsapp model localhost\`
   - Or any folder you prefer

3. **Run ngrok:**
   ```powershell
   cd "C:\Users\APPLE\Downloads\Wan whatsapp model localhost"
   .\ngrok.exe http 8080
   ```

## Method 2: Using Chocolatey (If you have it)

```powershell
choco install ngrok
```

## Method 3: Using Scoop (If you have it)

```powershell
scoop install ngrok
```

## Quick Setup Steps:

1. **Download:** https://ngrok.com/download
2. **Extract** `ngrok.exe` to your project folder
3. **Run:** `.\ngrok.exe http 8080`
4. **Copy the URL** it gives you (like `https://abc123.ngrok-free.app`)
5. **Share that URL** instead of IP address

## Optional: Sign up for free account (Recommended)

1. Go to: https://dashboard.ngrok.com/signup
2. Sign up (free)
3. Get your authtoken
4. Run: `.\ngrok.exe config add-authtoken YOUR_TOKEN`
5. This removes connection limits

## After Installation:

```powershell
# Make sure you're in the project directory
cd "C:\Users\APPLE\Downloads\Wan whatsapp model localhost"

# Run ngrok
.\ngrok.exe http 8080
```

You'll see something like:
```
Forwarding   https://abc123.ngrok-free.app -> http://localhost:8080
```

Use that `https://abc123.ngrok-free.app` URL to access your server from anywhere!
