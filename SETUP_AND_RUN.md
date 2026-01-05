# Setup and Run Commands

## Step 1: Navigate to Project Directory
```powershell
cd "C:\Users\APPLE\Downloads\Wan whatsapp model localhost"
```

## Step 2: Install Requirements
```powershell
pip install -r requirements.txt
```

## Step 3: Run the Server
```powershell
uvicorn server_wan:app --host 0.0.0.0 --port 5003
```

## Or Run Directly with Python
```powershell
python server_wan.py
```

## All in One (Copy and Paste)
```powershell
cd "C:\Users\APPLE\Downloads\Wan whatsapp model localhost"; pip install -r requirements.txt; uvicorn server_wan:app --host 0.0.0.0 --port 5003
```

## If Using Virtual Environment
If you're using a virtual environment (like `fsp-env`):

```powershell
# Activate virtual environment first
.\fsp-env\Scripts\Activate.ps1

# Then navigate and install
cd "C:\Users\APPLE\Downloads\Wan whatsapp model localhost"
pip install -r requirements.txt

# Run server
uvicorn server_wan:app --host 0.0.0.0 --port 5003
```
